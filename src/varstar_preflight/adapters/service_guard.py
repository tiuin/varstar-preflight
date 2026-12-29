"""Traffic limits per service shared by every varstar-preflight process (TP-52).

``PoliteClient`` spaces and retries the requests of one process. A script
that runs the CLI in a loop starts a new process each time, so the limits
that protect the services live on disk instead: one small JSON state file per
service under ``<cache dir>/services/``, read and updated under an exclusive
file lock. Before each request ``ServiceGuard.admit`` checks:

- a cool-down of the host about to be asked, set after it rate-limited us or
  a query to it failed (per host: one mirror being down does not stop the
  others of the same service, TP-56);
- the ``daily_request_budget`` for the current UTC day, and
- the next free request slot (``min_request_interval_s`` after the previous
  one, whichever process sent it), reserving it and sleeping until it; both
  are per service, shared by all its hosts (the stricter choice).

A refused request is reported, never sent; the caller maps it to
``NOT_CHECKED`` (``RATE_LIMITED``). If the state cannot be read or written
(say, a read-only cache directory) or its contents are damaged, requests are
refused too: the guard fails closed. A damaged file is never overwritten; the
refusal names it, so the user can look at it and delete it. Time is injected
(``now``: UTC wall clock, ``sleep``); wall time is needed because monotonic
clocks are not shared between processes.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from varstar_preflight.adapters.cache import write_text_atomic
from varstar_preflight.config import Config

logger = logging.getLogger(__name__)

STATE_DIR = "services"
# 2: cool-downs per host (TP-56). A file in any other format is refused as
# damaged, so a new format needs a step that upgrades older files (TP-60).
STATE_FORMAT = 2


class DamagedStateError(Exception):
    """A state file whose contents cannot be understood."""


@dataclass(frozen=True)
class GuardLimits:
    """One service's traffic limits from config (SPEC 5)."""

    min_request_interval_s: float
    daily_request_budget: int
    cooldown_after_rate_limit_s: float
    cooldown_after_error_s: float

    @classmethod
    def for_service(cls, config: Config, service: str) -> GuardLimits:
        name = service
        return cls(
            min_request_interval_s=config.min_request_interval_s.get(name),
            daily_request_budget=config.daily_request_budget.get(name),
            cooldown_after_rate_limit_s=config.cooldown_after_rate_limit_s.get(name),
            cooldown_after_error_s=config.cooldown_after_error_s.get(name),
        )


@dataclass(frozen=True)
class _CoolDown:
    """A host's rest period, and when it started failing (kept until it
    answers again, so persistent failures can be reported)."""

    until_utc: datetime
    reason: str
    failing_since_utc: datetime


@dataclass(frozen=True)
class _State:
    next_request_utc: datetime | None = None
    cooldowns: Mapping[str, _CoolDown] = field(default_factory=dict)  # by host
    day: str | None = None
    requests: int = 0

    def to_json(self) -> str:
        return json.dumps(
            {
                "format": STATE_FORMAT,
                "next_request_utc": (
                    None
                    if self.next_request_utc is None
                    else self.next_request_utc.isoformat()
                ),
                "cooldowns": {
                    host: {
                        "until_utc": c.until_utc.isoformat(),
                        "reason": c.reason,
                        "failing_since_utc": c.failing_since_utc.isoformat(),
                    }
                    for host, c in self.cooldowns.items()
                },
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

        def stamp(value: object) -> datetime:
            if not isinstance(value, str):
                raise ValueError(f"not a timestamp: {value!r}")
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError(f"{value} has no time zone")
            return parsed

        requests = data.get("requests", 0)
        if not isinstance(requests, int) or requests < 0:
            raise ValueError("requests must be a non-negative integer")
        raw = data.get("cooldowns", {})
        if not isinstance(raw, dict):
            raise ValueError("cooldowns must be an object")
        cooldowns = {
            str(host): _CoolDown(
                stamp(entry["until_utc"]),
                str(entry["reason"]),
                stamp(entry["failing_since_utc"]),
            )
            for host, entry in raw.items()
        }
        day = data.get("day")
        next_request = data.get("next_request_utc")
        return cls(
            next_request_utc=None if next_request is None else stamp(next_request),
            cooldowns=cooldowns,
            day=day if isinstance(day, str) else None,
            requests=requests,
        )


class ServiceGuard:
    """Admits or refuses requests to one service, across processes.

    Keyed by service (``Source.service``), so sources read from the same
    service (VSX and the known-variable catalogs, both on VizieR) share its
    request slot, daily budget and host cool-downs.
    """

    def __init__(
        self,
        root: Path,
        service: str,
        limits: GuardLimits,
        *,
        now: Callable[[], datetime],
        sleep: Callable[[float], None],
    ) -> None:
        self.service = service
        self.limits = limits
        self._state_path = root / STATE_DIR / f"{service}.json"
        self._lock_path = root / STATE_DIR / f"{service}.lock"
        self._now = now
        self._sleep = sleep

    def admit(self, host: str, *, max_wait_s: float) -> str | None:
        """Reserve the next request slot for ``host`` and wait for it;
        ``None`` means send.

        Otherwise returns why the request must not be sent: a cool-down of
        ``host``, the daily budget, a slot later than ``max_wait_s`` from now,
        or a state file that cannot be used or is damaged.
        """
        name = self.service
        try:
            with self._locked():
                now = self.now_utc()
                state = self._read()
                cooling = state.cooldowns.get(host)
                if cooling is not None and cooling.until_utc > now:
                    until = cooling.until_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
                    return (
                        f"{name} ({host}) is cooling down until {until} "
                        f"({cooling.reason}); no request sent"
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
        except DamagedStateError as exc:
            logger.error("%s: %s", name, exc)
            return (
                f"the file that tracks {name} request limits is damaged, so "
                f"recent requests and rest periods are unknown: {exc}. Look at "
                "it, and delete it to start counting again; no request sent"
            )
        if wait_s > 0:
            logger.debug("%s: waiting %.1f s for the next request slot", name, wait_s)
            self._sleep(wait_s)
        return None

    def cool_down(self, host: str, seconds: float, reason: str) -> None:
        """Send ``host`` nothing for ``seconds`` (extends, never shortens)."""
        name = self.service
        try:
            with self._locked():
                now = self.now_utc()
                state = self._read()
                until = now + timedelta(seconds=seconds)
                current = state.cooldowns.get(host)
                if current is not None and current.until_utc >= until:
                    return
                since = now if current is None else current.failing_since_utc
                cooldowns = dict(state.cooldowns)
                cooldowns[host] = _CoolDown(until, reason, since)
                self._write(replace(state, cooldowns=cooldowns))
        except (OSError, DamagedStateError) as exc:
            logger.error("%s: could not record cool-down: %s", name, exc)
            return
        logger.warning(
            "%s: no requests to %s for %.0f s (%s)", name, host, seconds, reason
        )

    def record_success(self, host: str) -> None:
        """``host`` answered: forget its failures (no write if it had none)."""
        try:
            with self._locked():
                state = self._read()
                if host not in state.cooldowns:
                    return
                cooldowns = {h: c for h, c in state.cooldowns.items() if h != host}
                self._write(replace(state, cooldowns=cooldowns))
        except (OSError, DamagedStateError) as exc:
            logger.error("%s: could not record success: %s", self.service, exc)

    def failing_since(self, host: str) -> datetime | None:
        """When ``host`` started failing, if it has not answered since."""
        try:
            with self._locked():
                current = self._read().cooldowns.get(host)
        except (OSError, DamagedStateError):
            return None
        return None if current is None else current.failing_since_utc

    def now_utc(self) -> datetime:
        """The injected wall clock, as an aware UTC datetime."""
        now = self._now()
        if now.tzinfo is None:
            raise ValueError("now() must return an aware UTC datetime")
        return now.astimezone(UTC)

    def _read(self) -> _State:
        """The saved state; a fresh one only when there is no file yet."""
        try:
            return _State.from_json(self._state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return _State()
        # ValueError covers JSONDecodeError and UnicodeDecodeError.
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise DamagedStateError(f"{self._state_path} ({exc})") from exc

    def _write(self, state: _State) -> None:
        write_text_atomic(self._state_path, state.to_json())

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
