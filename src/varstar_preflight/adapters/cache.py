"""Disk cache for catalog queries and the SPEC 5 cache/TTL/offline policy (TP-11).

``cached_query`` is the one place that decides between serving the cache,
fetching, and falling back to stale data; every adapter goes through it. It
never raises for expected failures: those come back as ``Unavailable``.

Entries are UTF-8 JSON files, one per query, at
``<root>/<source>/<sha256 of the key>.json``. Each holds its key, the time it
was fetched (from the injected clock) and the raw response text, which is
parsed again on every read. An entry that cannot be read, does not match its
key, or no longer parses is treated as absent and logged, never trusted.
Writes go to a temporary file that is then renamed, so a crash cannot leave a
half-written entry behind.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypeVar

from varstar_preflight.config import Config
from varstar_preflight.models import (
    CacheStatus,
    CatalogResult,
    ParameterValue,
    QueryContext,
    ReasonCode,
    Source,
    SourceRecord,
    Unavailable,
    require_utc,
)
from varstar_preflight.provenance import canonical_parameters

logger = logging.getLogger(__name__)

ENTRY_FORMAT = 1
RowT = TypeVar("RowT")


@dataclass(frozen=True)
class CacheKey:
    """Source, release and canonical query parameters (SPEC 5).

    Build it with ``CacheKey.of`` so the parameters are canonical: queries
    that differ only below ``cache_coord_precision_deg`` share one key.
    """

    source: Source
    release: str
    parameters: Mapping[str, ParameterValue]

    @classmethod
    def of(
        cls,
        source: Source,
        release: str,
        parameters: Mapping[str, ParameterValue],
        coord_decimals: int,
    ) -> CacheKey:
        return cls(source, release, canonical_parameters(parameters, coord_decimals))

    def number(self, name: str) -> float:
        """The canonical value of float parameter ``name``, for building a request.

        Requests are built from these values, not the caller's, so a cached
        answer always matches the query that was sent.
        """
        value = self.parameters[name]
        if not isinstance(value, float):
            raise TypeError(f"{name}: expected a float query parameter, got {value!r}")
        return value

    def as_json(self) -> dict[str, object]:
        return {
            "source": self.source.value,
            "release": self.release,
            "parameters": {
                name: list(value) if isinstance(value, tuple) else value
                for name, value in self.parameters.items()
            },
        }

    def digest(self) -> str:
        text = json.dumps(
            self.as_json(), sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class CacheEntry:
    payload: str
    fetched_at_utc: datetime
    # The host that answered, when known (TP-57: Gaia answers from different
    # hosts look alike). Entries written before it was recorded have none.
    host: str | None = None


class DiskCache:
    """Query responses stored under one root directory."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path_for(self, key: CacheKey) -> Path:
        return self.root / key.source.value / f"{key.digest()}.json"

    def read(self, key: CacheKey) -> CacheEntry | None:
        """The stored entry, or ``None`` if absent or unusable (logged)."""
        path = self.path_for(key)
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning("ignoring unreadable cache entry %s: %s", path, exc)
            return None
        try:
            data = json.loads(text)
            if data["format"] != ENTRY_FORMAT or data["key"] != key.as_json():
                raise ValueError("format or key mismatch")
            payload = data["payload"]
            if not isinstance(payload, str):
                raise TypeError("payload is not text")
            fetched_at = require_utc(datetime.fromisoformat(data["fetched_at_utc"]))
            host = data.get("host")
            if host is not None and not isinstance(host, str):
                raise TypeError("host is not text")
        except (ValueError, TypeError, KeyError) as exc:
            logger.warning("ignoring invalid cache entry %s: %s", path, exc)
            return None
        return CacheEntry(payload=payload, fetched_at_utc=fetched_at, host=host)

    def write(self, key: CacheKey, entry: CacheEntry) -> None:
        """Store ``entry`` atomically. Raises ``OSError`` on failure."""
        path = self.path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        data: dict[str, object] = {
            "format": ENTRY_FORMAT,
            "key": key.as_json(),
            "fetched_at_utc": require_utc(entry.fetched_at_utc).isoformat(),
            "payload": entry.payload,
        }
        if entry.host is not None:
            data["host"] = entry.host
        text = json.dumps(
            data,
            sort_keys=True,
            indent=2,
            ensure_ascii=False,
            allow_nan=False,
        )
        write_text_atomic(path, text)


def write_text_atomic(path: Path, text: str) -> None:
    """Write ``text`` plus a newline to ``path`` as UTF-8 with ``\\n`` endings.

    Readers see the old file or the new one, never a partial write: the text
    goes to a temporary file in the same directory, which then replaces
    ``path``. The directory must exist.
    """
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text + "\n")
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class CachePolicy:
    """Per-source cache settings from config (SPEC 5)."""

    ttl: timedelta
    allow_stale_offline: bool

    @classmethod
    def for_source(cls, config: Config, source: Source) -> CachePolicy:
        return cls(
            ttl=timedelta(days=config.ttl_days.get(source.value)),
            allow_stale_offline=config.allow_stale_offline,
        )


@dataclass(frozen=True)
class Fetched:
    """A response body obtained after ``attempts`` tries, and the host that
    sent it (``None`` where no real host answered, e.g. in tests)."""

    payload: str
    attempts: int
    host: str | None = None


@dataclass(frozen=True)
class FetchFailed:
    """No response after ``attempts`` tries; ``reason_code`` is the last failure."""

    reason_code: ReasonCode
    reason: str
    attempts: int


class ResponseError(Exception):
    """A response body that does not parse into rows (``BAD_RESPONSE``)."""


def cached_query(
    cache: DiskCache,
    context: QueryContext,
    key: CacheKey,
    policy: CachePolicy,
    fetch: Callable[[], Fetched | FetchFailed],
    parse: Callable[[str], tuple[RowT, ...]],
    release_of: Callable[[str], str] | None = None,
    host_of: Callable[[str], str | None] | None = None,
) -> CatalogResult[RowT] | Unavailable:
    """Serve ``key`` from the cache or by fetching, per SPEC 5.

    - fresh entry (age <= TTL): ``HIT``, no fetch;
    - offline: stale entry -> ``STALE_OFFLINE`` (or ``STALE_DISALLOWED``),
      no entry -> ``OFFLINE_MISS``; ``fetch`` is never called;
    - online, no fresh entry: fetch; success -> stored, ``FETCHED``; failure ->
      stale entry as ``STALE_FALLBACK``, else ``Unavailable`` with the
      failure's reason code.

    ``parse`` raises ``ResponseError`` for a body it cannot read; a fetched
    body that fails is ``BAD_RESPONSE`` and is not stored. A record's
    ``query_timestamp_utc`` is when its data was fetched.

    ``release_of`` reads the release a payload came from (e.g. a mirror's
    table version) for ``release_or_snapshot``; without it, or for records
    with no data, the key's release is used. A record's ``host`` is the host
    that sent the data: as fetched or stored with the cache entry, else as
    ``host_of`` reads it from the payload (VizieR names itself).
    """
    entry = cache.read(key)
    cached_rows: tuple[RowT, ...] = ()
    if entry is not None:
        try:
            cached_rows = parse(entry.payload)
        except ResponseError as exc:
            logger.warning("ignoring cache entry that no longer parses: %s", exc)
            entry = None

    def result(
        rows: tuple[RowT, ...],
        status: CacheStatus,
        at: datetime,
        attempts: int,
        payload: str,
        host: str | None,
    ) -> CatalogResult[RowT]:
        release = key.release if release_of is None else release_of(payload)
        if host is None and host_of is not None:
            host = host_of(payload)
        return CatalogResult(
            rows=rows, record=_record(key, status, at, attempts, release, host)
        )

    def unavailable(code: ReasonCode, reason: str, attempts: int) -> Unavailable:
        return Unavailable(
            reason_code=code,
            reason=reason,
            record=_record(key, CacheStatus.MISS, None, attempts, key.release, None),
        )

    if entry is not None and context.now - entry.fetched_at_utc <= policy.ttl:
        return result(
            cached_rows,
            CacheStatus.HIT,
            entry.fetched_at_utc,
            0,
            entry.payload,
            entry.host,
        )

    if context.offline:
        if entry is None:
            return unavailable(
                ReasonCode.OFFLINE_MISS,
                f"offline, and this {key.source.value} query is not in the cache",
                0,
            )
        if not policy.allow_stale_offline:
            return unavailable(
                ReasonCode.STALE_DISALLOWED,
                f"offline, and the cached {key.source.value} data is past its "
                "TTL (allow_stale_offline is false)",
                0,
            )
        return result(
            cached_rows,
            CacheStatus.STALE_OFFLINE,
            entry.fetched_at_utc,
            0,
            entry.payload,
            entry.host,
        )

    outcome = fetch()
    if isinstance(outcome, Fetched):
        try:
            rows = parse(outcome.payload)
        except ResponseError as exc:
            logger.error("unparseable %s response: %s", key.source.value, exc)
            outcome = FetchFailed(
                ReasonCode.BAD_RESPONSE,
                f"the {key.source.value} response could not be read: {exc}",
                outcome.attempts,
            )

        else:
            try:
                cache.write(key, CacheEntry(outcome.payload, context.now, outcome.host))
            except OSError as exc:
                logger.warning("could not write cache entry: %s", exc)
            return result(
                rows,
                CacheStatus.FETCHED,
                context.now,
                outcome.attempts,
                outcome.payload,
                outcome.host,
            )

    if entry is not None:
        logger.warning(
            "%s query failed (%s); serving stale cached data",
            key.source.value,
            outcome.reason_code.value,
        )
        return result(
            cached_rows,
            CacheStatus.STALE_FALLBACK,
            entry.fetched_at_utc,
            outcome.attempts,
            entry.payload,
            entry.host,
        )
    return unavailable(outcome.reason_code, outcome.reason, outcome.attempts)


def _record(
    key: CacheKey,
    status: CacheStatus,
    at: datetime | None,
    attempts: int,
    release: str,
    host: str | None,
) -> SourceRecord:
    return SourceRecord(
        source=key.source,
        release_or_snapshot=release,
        host=host,
        query_timestamp_utc=at,
        cache_status=status,
        attempts=attempts,
        parameters=key.parameters,
    )
