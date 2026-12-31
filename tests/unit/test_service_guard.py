"""Service limits shared across processes (TP-52, SPEC 5 "Service limits").

Two ``ServiceGuard`` instances on one directory stand for two
varstar-preflight processes. Wall time is a fake that advances only when
something sleeps; the monotonic ``FakeClock`` of the client tests is tied to
it, so the client and the guard agree on elapsed time.
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest

from tests.fakes import (
    CONFIG,
    ONLINE,
    REQUEST,
    FakeClock,
    ScriptedTransport,
    Step,
    every_service,
    ok,
    status,
)
from varstar_preflight.adapters.cache import (
    DiskCache,
    Fetched,
    FetchFailed,
    ResponseError,
)
from varstar_preflight.adapters.http_client import (
    HttpRequest,
    HttpResponse,
    PoliteClient,
    RetrySettings,
    TransportTimeout,
)
from varstar_preflight.adapters.service_guard import (
    STATE_FORMAT,
    GuardLimits,
    ServiceGuard,
)
from varstar_preflight.adapters.vsx import VsxAdapter
from varstar_preflight.models import CatalogResult, ReasonCode, Source, Unavailable

START = datetime(2026, 12, 19, 23, 50, tzinfo=UTC)
HOST = "vizier.cfa.harvard.edu"  # the host of REQUEST
LIMITS = GuardLimits(
    min_request_interval_s=15.0,
    daily_request_budget=3,
    cooldown_after_rate_limit_s=1800.0,
    cooldown_after_error_s=600.0,
)
SETTINGS = RetrySettings(
    timeout_s=10.0,
    slow_retry_timeout_s=10.0,
    max_attempts=3,
    backoff_base_s=5.0,
    total_budget_s=120.0,
    min_request_interval_s=every_service(15.0),
)


class Wall:
    """UTC wall clock driven by a monotonic ``FakeClock``."""

    def __init__(self, clock: FakeClock) -> None:
        self.clock = clock
        self.origin = clock.now

    def __call__(self) -> datetime:
        return START + timedelta(seconds=self.clock.now - self.origin)


def guard(
    root: Path,
    clock: FakeClock,
    service: str = "vizier",
    limits: GuardLimits = LIMITS,
) -> ServiceGuard:
    return ServiceGuard(root, service, limits, now=Wall(clock), sleep=clock.sleep)


def state(root: Path, source: str = "vizier") -> dict[str, Any]:
    loaded: dict[str, Any] = json.loads(
        (root / "services" / f"{source}.json").read_text(encoding="utf-8")
    )
    return loaded


def cooldown(root: Path, host: str = HOST) -> dict[str, str]:
    entry: dict[str, str] = state(root)["cooldowns"][host]
    return entry


# --- Spacing -----------------------------------------------------------------


def test_requests_from_two_processes_are_spaced(tmp_path: Path) -> None:
    clock = FakeClock()
    first, second = guard(tmp_path, clock), guard(tmp_path, clock)
    assert first.admit(HOST, max_wait_s=100.0) is None
    assert clock.sleeps == []
    assert second.admit(HOST, max_wait_s=100.0) is None
    assert clock.sleeps == [15.0]


def test_a_slot_beyond_the_budget_is_refused_and_not_reserved(tmp_path: Path) -> None:
    clock = FakeClock()
    first, second = guard(tmp_path, clock), guard(tmp_path, clock)
    first.admit(HOST, max_wait_s=100.0)
    refusal = second.admit(HOST, max_wait_s=10.0)
    assert refusal is not None and "slot is 15 s away" in refusal
    assert clock.sleeps == []
    assert state(tmp_path)["requests"] == 1


def test_sources_are_independent(tmp_path: Path) -> None:
    clock = FakeClock()
    guard(tmp_path, clock, "vizier").admit(HOST, max_wait_s=100.0)
    assert guard(tmp_path, clock, "gaia").admit(HOST, max_wait_s=100.0) is None
    assert clock.sleeps == []


def test_concurrent_callers_never_lose_an_update(tmp_path: Path) -> None:
    """The file lock serialises read-modify-write: every caller gets its own slot."""
    limits = GuardLimits(1.0, 500, 600.0, 300.0)
    slept: list[float] = []
    lock = threading.Lock()

    def record(seconds: float) -> None:
        with lock:
            slept.append(seconds)

    def worker() -> None:
        ServiceGuard(tmp_path, "gaia", limits, now=lambda: START, sleep=record).admit(
            HOST, max_wait_s=1000.0
        )

    threads = [threading.Thread(target=worker) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert state(tmp_path, "gaia")["requests"] == 12
    assert sorted(slept) == [float(n) for n in range(1, 12)]


# --- Daily budget ------------------------------------------------------------


def test_daily_budget_refuses_then_resets_at_utc_midnight(tmp_path: Path) -> None:
    clock = FakeClock()
    limits = GuardLimits(15.0, 2, 1800.0, 600.0)
    vsx = guard(tmp_path, clock, limits=limits)
    assert vsx.admit(HOST, max_wait_s=100.0) is None
    assert vsx.admit(HOST, max_wait_s=100.0) is None
    refusal = vsx.admit(HOST, max_wait_s=100.0)
    assert refusal is not None and "daily budget of 2" in refusal
    clock.sleep(600.0)  # 23:50 + 10 min -> next UTC day
    assert vsx.admit(HOST, max_wait_s=100.0) is None
    assert state(tmp_path)["day"] == "2026-12-20"


# --- Cool-downs --------------------------------------------------------------


def test_cool_down_refuses_until_it_ends(tmp_path: Path) -> None:
    clock = FakeClock()
    vsx = guard(tmp_path, clock)
    vsx.cool_down(HOST, 600.0, "it answered HTTP 503")
    refusal = guard(tmp_path, clock).admit(HOST, max_wait_s=100.0)
    assert refusal is not None
    assert "cooling down until 2026-12-20T00:00:00Z (it answered HTTP 503)" in refusal
    clock.sleep(600.0)
    assert vsx.admit(HOST, max_wait_s=100.0) is None


def test_cool_down_is_extended_never_shortened(tmp_path: Path) -> None:
    clock = FakeClock()
    vsx = guard(tmp_path, clock)
    vsx.cool_down(HOST, 1800.0, "long")
    vsx.cool_down(HOST, 300.0, "short")
    assert cooldown(tmp_path)["reason"] == "long"
    vsx.cool_down(HOST, 3600.0, "longer")
    assert cooldown(tmp_path)["reason"] == "longer"


# --- Robustness --------------------------------------------------------------


@pytest.mark.parametrize(
    "damaged",
    [
        b"",
        b"{not json",
        b"\xff\xfe",
        b"[]",
        b'{"format": 1}',
        b'{"format": 2, "cooldowns": {"vizier.cfa.harvard.edu": 5}}',
        b'{"format": 2, "requests": -1}',
    ],
)
def test_damaged_state_refuses_and_is_kept(tmp_path: Path, damaged: bytes) -> None:
    path = tmp_path / "services" / "vizier.json"
    path.parent.mkdir()
    path.write_bytes(damaged)
    damaged_guard = guard(tmp_path, FakeClock())
    refusal = damaged_guard.admit(HOST, max_wait_s=100.0)
    assert refusal is not None
    assert "damaged" in refusal and str(path) in refusal and "delete it" in refusal
    # Nothing else overwrites the file either: the user decides.
    damaged_guard.cool_down(HOST, 600.0, "HTTP 500")
    damaged_guard.record_success(HOST)
    assert damaged_guard.failing_since(HOST) is None
    assert path.read_bytes() == damaged
    path.unlink()
    assert damaged_guard.admit(HOST, max_wait_s=100.0) is None
    assert state(tmp_path)["requests"] == 1


def test_damaged_state_sends_nothing(tmp_path: Path) -> None:
    path = tmp_path / "services" / "vizier.json"
    path.parent.mkdir()
    path.write_text("{not json", encoding="utf-8")
    client, transport, _ = guarded(tmp_path, [])
    outcome = failed(client.fetch(REQUEST))
    assert outcome.reason_code is ReasonCode.RATE_LIMITED
    assert outcome.attempts == 0 and transport.sent == []


def test_state_format_change_needs_an_upgrade_step() -> None:
    """TP-60: before changing this number, upgrade files in the older format;
    otherwise every existing user's file is refused as damaged."""
    assert STATE_FORMAT == 2


def test_unusable_state_directory_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "services").write_text("a file, not a directory", encoding="utf-8")
    refusal = guard(tmp_path, FakeClock()).admit(HOST, max_wait_s=100.0)
    assert refusal is not None and "could not be read or updated" in refusal


def test_naive_wall_clock_is_rejected(tmp_path: Path) -> None:
    naive = ServiceGuard(
        tmp_path, "vizier", LIMITS, now=lambda: datetime(2026, 1, 1), sleep=print
    )
    with pytest.raises(ValueError, match="aware"):
        naive.admit(HOST, max_wait_s=1.0)


def test_limits_come_from_config() -> None:
    limits = GuardLimits.for_service(CONFIG, "skybot")
    assert limits.min_request_interval_s == CONFIG.min_request_interval_s.skybot
    assert limits.daily_request_budget == CONFIG.daily_request_budget.skybot


# --- In the polite client ----------------------------------------------------


def guarded(
    root: Path, steps: list[Step], settings: RetrySettings = SETTINGS
) -> tuple[PoliteClient, ScriptedTransport, FakeClock]:
    clock = FakeClock()
    transport = ScriptedTransport(clock, steps)
    client = PoliteClient(
        Source.VSX,
        settings,
        transport,
        clock=clock,
        sleep=clock.sleep,
        guards={"vizier": guard(root, clock)},
        version="9.9.9",
    )
    return client, transport, clock


def failed(outcome: Fetched | FetchFailed) -> FetchFailed:
    assert isinstance(outcome, FetchFailed), outcome
    return outcome


def cooldown_s(root: Path) -> float:
    until = datetime.fromisoformat(cooldown(root)["until_utc"])
    return (until - START).total_seconds()


def test_refused_request_is_rate_limited_and_not_sent(tmp_path: Path) -> None:
    client, transport, _ = guarded(tmp_path, [ok()])
    guard(tmp_path, FakeClock()).cool_down(HOST, 600.0, "earlier failures")
    outcome = failed(client.fetch(REQUEST))
    assert outcome.reason_code is ReasonCode.RATE_LIMITED
    assert outcome.attempts == 0
    assert "cooling down" in outcome.reason
    assert transport.sent == []


def test_retries_wait_for_shared_slots(tmp_path: Path) -> None:
    client, transport, clock = guarded(tmp_path, [status(503), ok()])
    assert isinstance(client.fetch(REQUEST), Fetched)
    assert [sent.at - transport.sent[0].at for sent in transport.sent] == [0.0, 15.0]


def test_rate_limit_starts_the_longer_cool_down(tmp_path: Path) -> None:
    client, _, clock = guarded(tmp_path, [status(429, {"retry-after": "3600"})])
    outcome = failed(client.fetch(REQUEST))
    assert outcome.reason_code is ReasonCode.RATE_LIMITED
    assert cooldown_s(tmp_path) == pytest.approx(3600.0 + clock.now - 1000.0)


@pytest.mark.parametrize(
    ("steps", "code"),
    [
        ([status(503)] * 3, ReasonCode.SERVER_ERROR),
        ([TransportTimeout("slow")] * 3, ReasonCode.TIMEOUT),
        ([status(404)], ReasonCode.BAD_RESPONSE),
        ([status(400)], ReasonCode.BAD_RESPONSE),
        (
            [HttpResponse(200, {"content-type": "text/plain; charset=ascii"}, b"\xff")],
            ReasonCode.BAD_RESPONSE,
        ),
    ],
)
def test_any_other_failure_starts_the_error_cool_down(
    tmp_path: Path, steps: list[Step], code: ReasonCode
) -> None:
    client, transport, clock = guarded(tmp_path, steps)
    assert failed(client.fetch(REQUEST)).reason_code is code
    assert cooldown_s(tmp_path) == pytest.approx(600.0 + clock.now - 1000.0)
    sent = len(transport.sent)
    again = failed(client.fetch(REQUEST))
    assert again.reason_code is ReasonCode.RATE_LIMITED
    assert len(transport.sent) == sent


def test_unparseable_answer_starts_the_error_cool_down(tmp_path: Path) -> None:
    page = ok("<html>maintenance</html>")
    client, transport, _ = guarded(tmp_path, [page] * len(CONFIG.mirrors.vizier))
    adapter = VsxAdapter(DiskCache(tmp_path / "cache"), client, CONFIG)
    outcome = adapter.cone(ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0)
    assert isinstance(outcome, Unavailable)
    assert outcome.reason_code is ReasonCode.BAD_RESPONSE
    assert set(state(tmp_path)["cooldowns"]) == set(CONFIG.mirrors.vizier)
    again = adapter.cone(ONLINE, ra_deg=10.0, dec_deg=10.0, radius_arcsec=30.0)
    assert not isinstance(again, CatalogResult)
    assert again.reason_code is ReasonCode.RATE_LIMITED
    assert len(transport.sent) == len(CONFIG.mirrors.vizier)


# --- Mirrors (TP-56) ---------------------------------------------------------

MIRROR_HOST = "vizier.idia.ac.za"
MIRROR = HttpRequest("GET", f"https://{MIRROR_HOST}/viz-bin/asu-tsv", (("q", "1"),))


def accept(text: str) -> None:
    """A validator that accepts any answer."""


def hosts_sent(transport: ScriptedTransport) -> list[str | None]:
    return [urlsplit(sent.request.url).hostname for sent in transport.sent]


def test_a_cooling_host_is_skipped_without_a_request(tmp_path: Path) -> None:
    client, transport, clock = guarded(tmp_path, [ok()])
    guard(tmp_path, clock).cool_down(HOST, 600.0, "it answered HTTP 503")
    outcome = client.fetch_first([REQUEST, MIRROR], accept)
    assert isinstance(outcome, Fetched)
    assert hosts_sent(transport) == [MIRROR_HOST]


def test_a_failed_host_hands_over_to_the_next(tmp_path: Path) -> None:
    client, transport, _ = guarded(tmp_path, [status(503), ok()])
    outcome = client.fetch_first([REQUEST, MIRROR], accept)
    assert isinstance(outcome, Fetched) and outcome.attempts == 2
    assert hosts_sent(transport) == [HOST, MIRROR_HOST]
    assert set(state(tmp_path)["cooldowns"]) == {HOST}  # only the failed host


def test_an_answer_clears_the_hosts_failures(tmp_path: Path) -> None:
    client, _, clock = guarded(tmp_path, [ok()])
    guard(tmp_path, clock).cool_down(HOST, 600.0, "it answered HTTP 503")
    clock.sleep(600.0)
    assert isinstance(client.fetch_first([REQUEST], accept), Fetched)
    assert state(tmp_path)["cooldowns"] == {}


def test_a_host_failing_for_a_day_is_reported(tmp_path: Path) -> None:
    client, _, clock = guarded(tmp_path, [status(404), status(404), status(404)])
    first = failed(client.fetch_first([REQUEST], accept))
    assert "report" not in first.reason
    clock.sleep(12 * 3600.0)
    assert "report" not in failed(client.fetch_first([REQUEST], accept)).reason
    clock.sleep(12 * 3600.0)
    reason = failed(client.fetch_first([REQUEST], accept)).reason
    assert f"{HOST} has failed since 2026-12-19 23:50 UTC" in reason
    assert "https://github.com/tiuin/varstar-preflight/issues" in reason


def test_every_host_failing_names_each_one(tmp_path: Path) -> None:
    client, _, _ = guarded(tmp_path, [status(404), status(404)])
    reason = failed(client.fetch_first([REQUEST, MIRROR], accept)).reason
    assert f"{HOST}: vsx answered HTTP 404" in reason
    assert f"{MIRROR_HOST}: vsx answered HTTP 404" in reason


SLOW = replace(SETTINGS, slow_retry_timeout_s=40.0)
TIMED_OUT = TransportTimeout("slow")


def test_a_slow_host_is_asked_again_when_no_other_answers(tmp_path: Path) -> None:
    client, transport, _ = guarded(tmp_path, [TIMED_OUT, status(404), ok()], SLOW)
    outcome = client.fetch_first([REQUEST, MIRROR], accept)
    assert isinstance(outcome, Fetched)
    assert (outcome.attempts, outcome.host) == (3, HOST)
    assert hosts_sent(transport) == [HOST, MIRROR_HOST, HOST]
    assert [sent.timeout_s for sent in transport.sent] == [10.0, 10.0, 40.0]
    gaps = [b.at - a.at for a, b in pairwise(transport.sent)]
    assert all(gap >= LIMITS.min_request_interval_s for gap in gaps)
    assert set(state(tmp_path)["cooldowns"]) == {MIRROR_HOST}


def test_a_slow_host_that_times_out_twice_is_rested(tmp_path: Path) -> None:
    steps: list[Step] = [TIMED_OUT, status(404), TIMED_OUT]
    client, transport, _ = guarded(tmp_path, steps, SLOW)
    outcome = failed(client.fetch_first([REQUEST, MIRROR], accept))
    assert outcome.reason_code is ReasonCode.TIMEOUT
    assert outcome.attempts == 3
    assert outcome.reason.count(HOST) == 1
    assert set(state(tmp_path)["cooldowns"]) == {HOST, MIRROR_HOST}
    failed(client.fetch_first([REQUEST, MIRROR], accept))
    assert len(transport.sent) == 3  # both hosts rest: nothing more is sent


def test_a_slow_host_is_rested_when_another_answers(tmp_path: Path) -> None:
    client, transport, _ = guarded(tmp_path, [TIMED_OUT, ok()], SLOW)
    assert isinstance(client.fetch_first([REQUEST, MIRROR], accept), Fetched)
    assert hosts_sent(transport) == [HOST, MIRROR_HOST]
    assert set(state(tmp_path)["cooldowns"]) == {HOST}


def test_only_a_timeout_earns_the_slow_retry(tmp_path: Path) -> None:
    client, transport, _ = guarded(tmp_path, [status(503), status(404)], SLOW)
    failed(client.fetch_first([REQUEST, MIRROR], accept))
    assert hosts_sent(transport) == [HOST, MIRROR_HOST]


def test_the_slow_retry_obeys_the_daily_budget(tmp_path: Path) -> None:
    """The limit is 3: one earlier request leaves two for this query."""
    steps: list[Step] = [ok(), TIMED_OUT, status(404)]
    client, transport, _ = guarded(tmp_path, steps, SLOW)
    assert isinstance(client.fetch(REQUEST), Fetched)
    outcome = failed(client.fetch_first([REQUEST, MIRROR], accept))
    assert outcome.attempts == 2
    assert len(transport.sent) == 3
    assert set(state(tmp_path)["cooldowns"]) == {HOST, MIRROR_HOST}


def test_no_slow_retry_without_time_for_it(tmp_path: Path) -> None:
    settings = replace(SLOW, total_budget_s=24.0)
    client, transport, _ = guarded(tmp_path, [TIMED_OUT, status(404)], settings)
    failed(client.fetch_first([REQUEST, MIRROR], accept))
    assert hosts_sent(transport) == [HOST, MIRROR_HOST]
    assert set(state(tmp_path)["cooldowns"]) == {HOST, MIRROR_HOST}


def test_an_unreadable_slow_answer_is_a_bad_response(tmp_path: Path) -> None:
    steps: list[Step] = [TIMED_OUT, status(404), ok("<html>")]
    client, _, _ = guarded(tmp_path, steps, SLOW)

    def reject(text: str) -> None:
        raise ResponseError("not a table")

    outcome = failed(client.fetch_first([REQUEST, MIRROR], reject))
    assert outcome.reason_code is ReasonCode.BAD_RESPONSE
    assert set(state(tmp_path)["cooldowns"]) == {HOST, MIRROR_HOST}


def test_guards_must_match_the_services(tmp_path: Path) -> None:
    clock = FakeClock()
    with pytest.raises(ValueError, match="needs guards for"):
        PoliteClient(
            Source.GAIA,
            SETTINGS,
            ScriptedTransport(clock, []),
            clock=clock,
            sleep=clock.sleep,
            guards={"vizier": guard(tmp_path, clock)},
        )
    with pytest.raises(ValueError, match="another service"):
        PoliteClient(
            Source.VSX,
            SETTINGS,
            ScriptedTransport(clock, []),
            clock=clock,
            sleep=clock.sleep,
            guards={"vizier": guard(tmp_path, clock, "gaia")},
        )


def test_each_host_counts_against_its_own_service(tmp_path: Path) -> None:
    """Gaia is read from VizieR, the ESA archive and IRSA (TP-57): a request
    to each host uses that host's service limits (SPEC 5)."""
    clock = FakeClock()
    transport = ScriptedTransport(clock, [status(503), ok()])
    client = PoliteClient(
        Source.GAIA,
        SETTINGS,
        transport,
        clock=clock,
        sleep=clock.sleep,
        guards={
            name: guard(tmp_path, clock, name) for name in ("vizier", "gaia", "irsa")
        },
        version="9.9.9",
    )
    esa = HttpRequest("POST", "https://gea.esac.esa.int/tap-server/tap/sync", ())
    outcome = client.fetch_first([REQUEST, esa], accept)
    assert isinstance(outcome, Fetched)
    assert outcome.host == "gea.esac.esa.int"
    assert state(tmp_path, "vizier")["requests"] == 1
    assert state(tmp_path, "gaia")["requests"] == 1
    assert HOST in state(tmp_path, "vizier")["cooldowns"]


def test_sources_on_one_service_share_its_slot(tmp_path: Path) -> None:
    """VSX and the known-variable catalogs are both VizieR: one request slot,
    one daily count (SPEC 5)."""
    clock = FakeClock()
    transport = ScriptedTransport(clock, [ok(), ok()])
    clients = [
        PoliteClient(
            source,
            SETTINGS,
            transport,
            clock=clock,
            sleep=clock.sleep,
            guards={"vizier": guard(tmp_path, clock)},
            version="9.9.9",
        )
        for source in (Source.VSX, Source.KNOWN_VARIABLES)
    ]
    for client in clients:
        assert isinstance(client.fetch_first([REQUEST], accept), Fetched)
    assert state(tmp_path)["requests"] == 2
    gap = transport.sent[1].at - transport.sent[0].at
    assert gap >= LIMITS.min_request_interval_s
