"""Disk cache and the SPEC 5 cache/TTL/offline policy (TP-11, TESTING 3 cat. 9).

Every cache state is driven by an injected ``now``; no wall clock is read.
Payloads are tiny synthetic JSON documents, not any provider's format.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from varstar_preflight.adapters.cache import (
    CacheEntry,
    CacheKey,
    CachePolicy,
    DiskCache,
    Fetched,
    FetchFailed,
    ResponseError,
    cached_query,
)
from varstar_preflight.config import load_config
from varstar_preflight.models import (
    CacheStatus,
    CatalogResult,
    QueryContext,
    ReasonCode,
    Source,
    Unavailable,
)

T0 = datetime(2026, 12, 1, tzinfo=UTC)
TTL = timedelta(days=7)
POLICY = CachePolicy(ttl=TTL, allow_stale_offline=True)
KEY = CacheKey.of(
    Source.VSX,
    "vizier:B/vsx/vsx",
    {"ra_deg": 123.4567891, "dec_deg": -45.0, "radius_arcsec": 30.0},
    coord_decimals=6,
)


def parse(text: str) -> tuple[str, ...]:
    try:
        rows = json.loads(text)["rows"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ResponseError(str(exc)) from exc
    return tuple(rows)


def body(*rows: str) -> str:
    return json.dumps({"rows": list(rows)})


class FakeFetch:
    def __init__(self, outcome: Fetched | FetchFailed) -> None:
        self.outcome = outcome
        self.calls = 0

    def __call__(self) -> Fetched | FetchFailed:
        self.calls += 1
        return self.outcome


def never_fetch() -> Fetched | FetchFailed:
    raise AssertionError("fetch must not be called")


def ctx(now: datetime, *, offline: bool = False) -> QueryContext:
    return QueryContext(now=now, offline=offline)


def seed(cache: DiskCache, fetched_at: datetime, *rows: str) -> None:
    cache.write(KEY, CacheEntry(body(*rows), fetched_at))


def ok(outcome: CatalogResult[str] | Unavailable) -> CatalogResult[str]:
    assert isinstance(outcome, CatalogResult), outcome
    return outcome


def failed(outcome: CatalogResult[str] | Unavailable) -> Unavailable:
    assert isinstance(outcome, Unavailable), outcome
    return outcome


# --- Keys --------------------------------------------------------------------


def test_key_parameters_are_canonical() -> None:
    assert list(KEY.parameters) == ["dec_deg", "ra_deg", "radius_arcsec"]
    assert KEY.parameters["ra_deg"] == 123.456789


def test_number_returns_the_canonical_value() -> None:
    assert KEY.number("ra_deg") == 123.456789  # rounded, not the caller's value
    text = CacheKey.of(Source.VSX, "vizier:B/vsx/vsx", {"band": "V"}, 6)
    with pytest.raises(TypeError, match="band"):
        text.number("band")
    with pytest.raises(KeyError):
        KEY.number("epoch_mjd_utc")


def test_positions_below_precision_share_a_key() -> None:
    near = CacheKey.of(
        Source.VSX,
        "vizier:B/vsx/vsx",
        {"radius_arcsec": 30.0, "dec_deg": -45.0, "ra_deg": 123.45678912},
        coord_decimals=6,
    )
    assert near.digest() == KEY.digest()


def test_ra_wraps_into_one_key() -> None:
    def key(ra: float) -> CacheKey:
        return CacheKey.of(Source.GAIA, "gaiadr3", {"ra_deg": ra}, 6)

    assert key(360.0).digest() == key(0.0).digest()


@pytest.mark.parametrize(
    "other",
    [
        CacheKey(Source.GAIA, KEY.release, KEY.parameters),
        CacheKey(KEY.source, "vizier:other", KEY.parameters),
        CacheKey.of(
            KEY.source, KEY.release, {**KEY.parameters, "radius_arcsec": 31.0}, 6
        ),
    ],
)
def test_source_release_and_parameters_are_in_the_key(other: CacheKey) -> None:
    assert other.digest() != KEY.digest()


def test_policy_from_config() -> None:
    config = load_config(None)
    policy = CachePolicy.for_source(config, Source.GAIA)
    assert policy.ttl == timedelta(days=config.ttl_days.gaia)
    assert policy.allow_stale_offline is config.allow_stale_offline


# --- DiskCache ---------------------------------------------------------------


def test_round_trip_keeps_non_ascii_text(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / "nested" / "root")
    entry = CacheEntry('{"rows": ["TEST J123456.7+123456 – δ Sct"]}', T0)
    cache.write(KEY, entry)
    assert cache.read(KEY) == entry
    path = cache.path_for(KEY)
    assert path.parent == tmp_path / "nested" / "root" / "vsx"
    assert "δ Sct" in path.read_text(encoding="utf-8")
    assert list(path.parent.iterdir()) == [path]  # no temporary file left


def test_missing_entry_reads_as_none(tmp_path: Path) -> None:
    assert DiskCache(tmp_path).read(KEY) is None


@pytest.mark.parametrize(
    "content",
    [
        b"\xff\xfe not utf-8",
        b"{ not json",
        b'{"format": 99}',
        b"[]",
    ],
)
def test_corrupt_entry_reads_as_none(
    tmp_path: Path, content: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    cache = DiskCache(tmp_path)
    path = cache.path_for(KEY)
    path.parent.mkdir(parents=True)
    path.write_bytes(content)
    with caplog.at_level(logging.WARNING):
        assert cache.read(KEY) is None
    assert "cache entry" in caplog.text


def test_entry_under_another_key_is_ignored(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    other = CacheKey(Source.VSX, "vizier:other", KEY.parameters)
    cache.write(other, CacheEntry(body("x"), T0))
    cache.path_for(other).replace(cache.path_for(KEY))
    assert cache.read(KEY) is None


def test_naive_timestamp_is_rejected(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "x")
    path = cache.path_for(KEY)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["fetched_at_utc"] = "2026-12-01T00:00:00"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert cache.read(KEY) is None


# --- Policy: one test per SPEC 5 state ---------------------------------------


def test_miss_online_fetches_and_stores(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    fetch = FakeFetch(Fetched(body("a", "b"), attempts=2))
    result = ok(cached_query(cache, ctx(T0), KEY, POLICY, fetch, parse))
    assert result.rows == ("a", "b")
    assert result.record.cache_status is CacheStatus.FETCHED
    assert result.record.query_timestamp_utc == T0
    assert result.record.attempts == 2
    assert result.record.parameters == KEY.parameters
    assert cache.read(KEY) == CacheEntry(body("a", "b"), T0)


def test_hit_within_ttl_does_not_fetch(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "a")
    result = ok(cached_query(cache, ctx(T0 + TTL), KEY, POLICY, never_fetch, parse))
    assert result.rows == ("a",)
    assert result.record.cache_status is CacheStatus.HIT
    assert result.record.query_timestamp_utc == T0
    assert result.record.attempts == 0


def test_hit_offline_within_ttl(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "a")
    context = ctx(T0 + timedelta(days=1), offline=True)
    result = ok(cached_query(cache, context, KEY, POLICY, never_fetch, parse))
    assert result.record.cache_status is CacheStatus.HIT


def test_expired_online_refreshes(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "old")
    later = T0 + TTL + timedelta(seconds=1)
    fetch = FakeFetch(Fetched(body("new"), attempts=1))
    result = ok(cached_query(cache, ctx(later), KEY, POLICY, fetch, parse))
    assert result.rows == ("new",)
    assert result.record.cache_status is CacheStatus.FETCHED
    assert result.record.query_timestamp_utc == later
    assert cache.read(KEY) == CacheEntry(body("new"), later)


def test_expired_online_failure_serves_stale(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "old")
    later = T0 + TTL * 2
    fetch = FakeFetch(FetchFailed(ReasonCode.TIMEOUT, "timed out", attempts=3))
    result = ok(cached_query(cache, ctx(later), KEY, POLICY, fetch, parse))
    assert result.rows == ("old",)
    assert result.record.cache_status is CacheStatus.STALE_FALLBACK
    assert result.record.query_timestamp_utc == T0
    assert result.record.attempts == 3
    assert cache.read(KEY) == CacheEntry(body("old"), T0)


def test_expired_offline_serves_stale(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "old")
    context = ctx(T0 + TTL * 2, offline=True)
    result = ok(cached_query(cache, context, KEY, POLICY, never_fetch, parse))
    assert result.rows == ("old",)
    assert result.record.cache_status is CacheStatus.STALE_OFFLINE
    assert result.record.query_timestamp_utc == T0
    assert result.record.attempts == 0


def test_expired_offline_stale_disallowed(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "old")
    policy = CachePolicy(ttl=TTL, allow_stale_offline=False)
    context = ctx(T0 + TTL * 2, offline=True)
    outcome = failed(cached_query(cache, context, KEY, policy, never_fetch, parse))
    assert outcome.reason_code is ReasonCode.STALE_DISALLOWED
    assert outcome.record.cache_status is CacheStatus.MISS
    assert outcome.record.query_timestamp_utc is None
    assert outcome.record.attempts == 0


def test_miss_offline(tmp_path: Path) -> None:
    outcome = failed(
        cached_query(
            DiskCache(tmp_path), ctx(T0, offline=True), KEY, POLICY, never_fetch, parse
        )
    )
    assert outcome.reason_code is ReasonCode.OFFLINE_MISS
    assert outcome.record.cache_status is CacheStatus.MISS
    assert outcome.record.attempts == 0
    assert outcome.record.parameters == KEY.parameters


@pytest.mark.parametrize(
    "code",
    [ReasonCode.TIMEOUT, ReasonCode.RATE_LIMITED, ReasonCode.SERVER_ERROR],
)
def test_miss_online_failure_keeps_reason_code(
    tmp_path: Path, code: ReasonCode
) -> None:
    fetch = FakeFetch(FetchFailed(code, "failed", attempts=3))
    outcome = failed(
        cached_query(DiskCache(tmp_path), ctx(T0), KEY, POLICY, fetch, parse)
    )
    assert outcome.reason_code is code
    assert outcome.record.cache_status is CacheStatus.MISS
    assert outcome.record.query_timestamp_utc is None
    assert outcome.record.attempts == 3


# --- Bad responses and unusable entries --------------------------------------


def test_unparseable_fetch_is_bad_response_and_not_stored(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    cache = DiskCache(tmp_path)
    fetch = FakeFetch(Fetched("<html>maintenance</html>", attempts=1))
    with caplog.at_level(logging.ERROR):
        outcome = failed(cached_query(cache, ctx(T0), KEY, POLICY, fetch, parse))
    assert outcome.reason_code is ReasonCode.BAD_RESPONSE
    assert outcome.record.attempts == 1
    assert cache.read(KEY) is None
    assert "unparseable vsx response" in caplog.text


def test_unparseable_refresh_falls_back_to_stale(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    seed(cache, T0, "old")
    fetch = FakeFetch(Fetched("garbage", attempts=1))
    result = ok(cached_query(cache, ctx(T0 + TTL * 2), KEY, POLICY, fetch, parse))
    assert result.record.cache_status is CacheStatus.STALE_FALLBACK
    assert cache.read(KEY) == CacheEntry(body("old"), T0)


def test_cached_entry_that_no_longer_parses_is_refetched(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.write(KEY, CacheEntry("old format", T0))
    fetch = FakeFetch(Fetched(body("new"), attempts=1))
    result = ok(cached_query(cache, ctx(T0), KEY, POLICY, fetch, parse))
    assert fetch.calls == 1
    assert result.record.cache_status is CacheStatus.FETCHED


def test_cached_entry_that_no_longer_parses_is_a_miss_offline(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path)
    cache.write(KEY, CacheEntry("old format", T0))
    outcome = failed(
        cached_query(cache, ctx(T0, offline=True), KEY, POLICY, never_fetch, parse)
    )
    assert outcome.reason_code is ReasonCode.OFFLINE_MISS


def test_write_failure_still_returns_fetched_data(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    blocker = tmp_path / "root"
    blocker.write_text("a file where the cache directory should be", encoding="utf-8")
    cache = DiskCache(blocker)
    fetch = FakeFetch(Fetched(body("a"), attempts=1))
    with caplog.at_level(logging.WARNING):
        result = ok(cached_query(cache, ctx(T0), KEY, POLICY, fetch, parse))
    assert result.record.cache_status is CacheStatus.FETCHED
    assert "could not write cache entry" in caplog.text
