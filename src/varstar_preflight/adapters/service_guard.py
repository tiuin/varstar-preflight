"""Traffic limits per service shared by every varstar-preflight process (TP-52).

``PoliteClient`` spaces and retries the requests of one process. A script
that runs the CLI in a loop starts a new process each time, so the limits
that protect the services live on disk instead: one small JSON state file per
service under ``<cache dir>/services/``, read and updated under an exclusive
file lock. Before each request ``ServiceGuard.admit`` checks:

- a cool-down set after the service rate-limited us or failed every attempt;
- the ``daily_request_budget`` for the current UTC day;
- the next free request slot (``min_request_interval_s`` after the previous
  one, whichever process sent it), reserving it and sleeping until it.

A refused request is reported, never sent; the caller maps it to
``NOT_CHECKED`` (``RATE_LIMITED``). If the state cannot be read or written
(say, a read-only cache directory) requests are refused too: the guard fails
closed. Time is injected (``now``: UTC wall clock, ``sleep``); wall time is
needed because monotonic clocks are not shared between processes.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from varstar_preflight.config import Config
from varstar_preflight.models import Source

logger = logging.getLogger(__name__)

STATE_DIR = "services"
STATE_FORMAT = 1


@dataclass(frozen=True)
class GuardLimits:
    """One service's traffic limits from config (SPEC 5)."""

    min_request_interval_s: float
    daily_request_budget: int
    cooldown_after_rate_limit_s: float
    cooldown_after_error_s: float

    @classmethod
    def for_source(cls, config: Config, source: Source) -> GuardLimits:
        name = source.value
        return cls(
            min_request_interval_s=config.min_request_interval_s.get(name),
            daily_request_budget=config.daily_request_budget.get(name),
            cooldown_after_rate_limit_s=config.cooldown_after_rate_limit_s.get(name),
            cooldown_after_error_s=config.cooldown_after_error_s.get(name),
        )


@dataclass(frozen=True)
class _State:
    next_request_utc: datetime | None = None
    cooldown_until_utc: datetime | None = None
    cooldown_reason: str | None = None
    day: str | None = None
    requests: int = 0

    def to_json(self) -> str:
        def stamp(value: datetime | None) -> str | None:
            return None if value is None else value.isoformat()

        return json.dumps(
            {
                "format": STATE_FORMAT,
                "next_request_utc": stamp(self.next_request_utc),
                "cooldown_until_utc": stamp(self.cooldown_until_utc),
                "cooldown_reason": self.cooldown_reason,
                "day": self.day,
                "requests": self.requests,
            },
            sort_keys=True,
            indent=2,
        )

    @classmethod
    def from_json(cls, text: str) -> _State:
        data = json.loads(text)
        if not isinstance(data, dict) or data.get("format") != STATE_FORMAT:
            raise ValueError("unknown state format")

        def stamp(key: str) -> datetime | None:
            value = data.get(key)
            if value is None:
                return None
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError(f"{key} has no time zone")
            return parsed

        requests = data.get("requests", 0)
        if not isinstance(requests, int) or requests < 0:
            raise ValueError("requests must be a non-negative integer")
        reason = data.get("cooldown_reason")
        day = data.get("day")
        return cls(
            next_request_utc=stamp("next_request_utc"),
            cooldown_until_utc=stamp("cooldown_until_utc"),
            cooldown_reason=reason if isinstance(reason, str) else None,
            day=day if isinstance(day, str) else None,
            requests=requests,
        )


class ServiceGuard:
    """Admits or refuses requests to one service, across processes."""

    def __init__(
        self,
        root: Path,
        source: Source,
        limits: GuardLimits,
        *,
        now: Callable[[], datetime],
        sleep: Callable[[float], None],
    ) -> None:
        self.source = source
        self.limits = limits
        self._state_path = root / STATE_DIR / f"{source.value}.json"
        self._lock_path = root / STATE_DIR / f"{source.value}.lock"
        self._now = now
        self._sleep = sleep

    def admit(self, *, max_wait_s: float) -> str | None:
        """Reserve the next request slot and wait for it; ``None`` means send.

        Otherwise returns why the request must not be sent: a cool-down, the
        daily budget, a slot later than ``max_wait_s`` from now, or a state
        file that cannot be used.
        """
        name = self.source.value
        try:
            with self._locked():
                now = self._utc_now()
                state = self._read()
                if state.cooldown_until_utc and state.cooldown_until_utc > now:
                    until = state.cooldown_until_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
                    return (
                        f"{name} is cooling down until {until} "
                        f"({state.cooldown_reason or 'earlier failures'}); "
                        "no request sent"
                    )
                today = now.date().isoformat()
                used = state.requests if state.day == today else 0
                budget = self.limits.daily_request_budget
                if used >= budget:
                    return (
                        f"the daily budget of {budget} {name} requests "
                        f"(daily_request_budget.{name}) is used up for {today} "
                        "UTC; no request sent"
                    )
                slot = max(now, state.next_request_utc or now)
                wait_s = (slot - now).total_seconds()
                if wait_s > max_wait_s:
                    return (
                        f"the next free {name} request slot is {wait_s:.0f} s "
                        "away, beyond the query's time budget (other "
                        "varstar-preflight runs are using it); no request sent"
                    )
                interval = timedelta(seconds=self.limits.min_request_interval_s)
                self._write(
                    replace(
                        state,
                        next_request_utc=slot + interval,
                        day=today,
                        requests=used + 1,
                    )
                )
        except OSError as exc:
            logger.error("%s: service limits unavailable: %s", name, exc)
            return (
                f"the {name} request limits could not be read or updated in the "
                f"cache directory ({exc.strerror or exc}); no request sent"
            )
        if wait_s > 0:
            logger.debug("%s: waiting %.1f s for the next request slot", name, wait_s)
            self._sleep(wait_s)
        return None

    def cool_down(self, seconds: float, reason: str) -> None:
        """Send this service nothing for ``seconds`` (extends, never shortens)."""
        name = self.source.value
        try:
            with self._locked():
                now = self._utc_now()
                state = self._read()
                until = now + timedelta(seconds=seconds)
                if state.cooldown_until_utc and state.cooldown_until_utc >= until:
                    return
                self._write(
                    replace(state, cooldown_until_utc=until, cooldown_reason=reason)
                )
        except OSError as exc:
            logger.error("%s: could not record cool-down: %s", name, exc)
            return
        logger.warning("%s: no requests for %.0f s (%s)", name, seconds, reason)

    def _utc_now(self) -> datetime:
        now = self._now()
        if now.tzinfo is None:
            raise ValueError("now() must return an aware UTC datetime")
        return now.astimezone(UTC)

    def _read(self) -> _State:
        try:
            text = self._state_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return _State()
        try:
            return _State.from_json(text)
        except ValueError as exc:  # json.JSONDecodeError is a ValueError
            logger.warning("ignoring unreadable %s: %s", self._state_path, exc)
            return _State()

    def _write(self, state: _State) -> None:
        directory = self._state_path.parent
        fd, temp = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(state.to_json() + "\n")
            os.replace(temp, self._state_path)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._lock_path, "a+b") as handle:
            _lock(handle.fileno())
            try:
                yield
            finally:
                _unlock(handle.fileno())


if sys.platform == "win32":
    import msvcrt

    def _lock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_LOCK, 1)  # retries for ~10 s, then OSError

    def _unlock(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _lock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX)

    def _unlock(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)
