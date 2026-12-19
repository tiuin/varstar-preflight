"""Shared retry/backoff client (TP-42, TESTING 3 cat. 9).

A fake monotonic clock advances only when the client sleeps or the scripted
transport "takes time", so every branch is deterministic and instant.
"""

from __future__ import annotations

import http.client
import io
import urllib.error
import urllib.request
import urllib.response
from collections.abc import Mapping
from dataclasses import dataclass, field

import pytest

from varstar_preflight.adapters.cache import Fetched, FetchFailed
from varstar_preflight.adapters.http_client import (
    HttpRequest,
    HttpResponse,
    PoliteClient,
    RetrySettings,
    TransportTimeout,
    TransportUnreachable,
    UrllibTransport,
    user_agent,
)
from varstar_preflight.config import load_config
from varstar_preflight.models import ReasonCode, Source
from varstar_preflight.provenance import tool_version

SETTINGS = RetrySettings(
    timeout_s=10.0,
    max_attempts=3,
    backoff_base_s=1.0,
    total_budget_s=100.0,
    min_request_interval_s=0.0,
)
REQUEST = HttpRequest("GET", "https://tap.example.invalid/sync", (("q", "1"),))
EXPECTED_UA = "varstar-preflight/9.9.9 (+https://github.com/tiuin/varstar-preflight)"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        assert seconds > 0
        self.sleeps.append(seconds)
        self.now += seconds


Step = HttpResponse | Exception


@dataclass
class Sent:
    request: HttpRequest
    at: float
    headers: Mapping[str, str]
    timeout_s: float


@dataclass
class ScriptedTransport:
    """Plays back responses/exceptions; each takes ``duration_s`` of fake time."""

    clock: FakeClock
    steps: list[Step]
    duration_s: float = 0.0
    sent: list[Sent] = field(default_factory=list)

    def __call__(
        self, request: HttpRequest, headers: Mapping[str, str], timeout_s: float
    ) -> HttpResponse:
        self.sent.append(Sent(request, self.clock.now, dict(headers), timeout_s))
        self.clock.now += self.duration_s
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def ok(text: str = "rows", headers: Mapping[str, str] | None = None) -> HttpResponse:
    return HttpResponse(200, headers or {}, text.encode("utf-8"))


def status(code: int, headers: Mapping[str, str] | None = None) -> HttpResponse:
    return HttpResponse(code, headers or {}, b"")


def run(
    steps: list[Step],
    settings: RetrySettings = SETTINGS,
    duration_s: float = 0.0,
) -> tuple[Fetched | FetchFailed, ScriptedTransport, FakeClock]:
    clock = FakeClock()
    transport = ScriptedTransport(clock, steps, duration_s)
    client = PoliteClient(
        Source.GAIA,
        settings,
        transport,
        clock=clock,
        sleep=clock.sleep,
        guard=None,
        version="9.9.9",
    )
    return client.fetch(REQUEST), transport, clock


def failure(outcome: Fetched | FetchFailed) -> FetchFailed:
    assert isinstance(outcome, FetchFailed), outcome
    return outcome


# --- Success and User-Agent --------------------------------------------------


def test_success_first_attempt() -> None:
    outcome, transport, clock = run([ok("hello")])
    assert outcome == Fetched("hello", attempts=1)
    assert clock.sleeps == []
    assert transport.sent[0].timeout_s == SETTINGS.timeout_s


def test_user_agent_is_generic() -> None:
    _, transport, _ = run([ok()])
    assert transport.sent[0].headers == {"User-Agent": EXPECTED_UA}


def test_default_user_agent_uses_installed_version() -> None:
    clock = FakeClock()
    transport = ScriptedTransport(clock, [ok()])
    PoliteClient(
        Source.VSX, SETTINGS, transport, clock=clock, sleep=clock.sleep, guard=None
    ).fetch(REQUEST)
    assert transport.sent[0].headers["User-Agent"] == user_agent(tool_version())


@pytest.mark.parametrize(
    "steps",
    [
        [TransportTimeout("slow"), ok()],
        [status(503), status(502), ok()],
        [TransportUnreachable("reset"), status(429), ok()],
    ],
)
def test_success_on_attempt_n(steps: list[Step]) -> None:
    n = len(steps)
    outcome, _, clock = run(steps)
    assert outcome == Fetched("rows", attempts=n)
    assert clock.sleeps == [1.0 * 2**i for i in range(n - 1)]


def test_charset_from_content_type() -> None:
    response = HttpResponse(
        200, {"content-type": "text/plain; charset=iso-8859-1"}, "δ".encode()
    )
    outcome, _, _ = run([response])
    assert outcome == Fetched("Î´", attempts=1)


# --- Exhaustion --------------------------------------------------------------


@pytest.mark.parametrize(
    ("steps", "code"),
    [
        ([status(500)] * 3, ReasonCode.SERVER_ERROR),
        ([status(500), status(500), TransportTimeout("t")], ReasonCode.TIMEOUT),
        ([TransportTimeout("t"), status(429), status(429)], ReasonCode.RATE_LIMITED),
        ([TransportUnreachable("dns")] * 3, ReasonCode.SERVER_ERROR),
    ],
)
def test_exhaustion_reports_last_failure(steps: list[Step], code: ReasonCode) -> None:
    outcome = failure(run(steps)[0])
    assert outcome.reason_code is code
    assert outcome.attempts == 3


def test_backoff_stops_when_it_would_exceed_budget() -> None:
    settings = RetrySettings(
        timeout_s=10.0,
        max_attempts=5,
        backoff_base_s=4.0,
        total_budget_s=20.0,
        min_request_interval_s=0.0,
    )
    # attempt 1 ends at t=5, sleep 4 -> t=9; attempt 2 ends at t=14; the next
    # backoff (8 s) would end at 22 > 20, so the client stops after 2.
    outcome, transport, clock = run(
        [TransportTimeout("t")] * 5, settings, duration_s=5.0
    )
    assert failure(outcome).attempts == 2
    assert clock.sleeps == [4.0]
    assert len(transport.sent) == 2


def test_retry_timeout_shrinks_to_remaining_budget() -> None:
    settings = RetrySettings(
        timeout_s=10.0,
        max_attempts=3,
        backoff_base_s=1.0,
        total_budget_s=15.0,
        min_request_interval_s=0.0,
    )
    _, transport, _ = run([TransportTimeout("t"), ok()], settings, duration_s=10.0)
    assert [sent.timeout_s for sent in transport.sent] == [10.0, 4.0]


# --- 429 and Retry-After -----------------------------------------------------


def test_retry_after_seconds_is_honoured() -> None:
    outcome, _, clock = run([status(429, {"retry-after": "7"}), ok()])
    assert outcome == Fetched("rows", attempts=2)
    assert clock.sleeps == [7.0]


def test_retry_after_shorter_than_backoff_keeps_backoff() -> None:
    _, _, clock = run([status(503), status(429, {"retry-after": "0"}), ok()])
    assert clock.sleeps == [1.0, 2.0]


def test_retry_after_http_date_uses_response_date() -> None:
    headers = {
        "date": "Sat, 19 Dec 2026 12:00:00 GMT",
        "retry-after": "Sat, 19 Dec 2026 12:00:30 GMT",
    }
    _, _, clock = run([status(429, headers), ok()])
    assert clock.sleeps == [30.0]


@pytest.mark.parametrize(
    "headers",
    [
        {"retry-after": "Sat, 19 Dec 2026 12:00:30 GMT"},  # no Date header
        {"retry-after": "soon"},
        {"retry-after": "soon", "date": "Sat, 19 Dec 2026 12:00:00 GMT"},
    ],
)
def test_unusable_retry_after_falls_back_to_backoff(headers: dict[str, str]) -> None:
    _, _, clock = run([status(429, headers), ok()])
    assert clock.sleeps == [1.0]


def test_retry_after_beyond_budget_stops() -> None:
    outcome, transport, clock = run([status(429, {"retry-after": "3600"}), ok()])
    failed = failure(outcome)
    assert failed.reason_code is ReasonCode.RATE_LIMITED
    assert failed.attempts == 1
    assert clock.sleeps == []
    assert len(transport.sent) == 1


# --- Never retried -----------------------------------------------------------


@pytest.mark.parametrize("code", [400, 403, 404, 410, 302])
def test_non_retryable_status_is_one_attempt(code: int) -> None:
    outcome, transport, clock = run([status(code), ok()])
    failed = failure(outcome)
    assert failed.reason_code is ReasonCode.BAD_RESPONSE
    assert failed.attempts == 1
    assert clock.sleeps == []
    assert len(transport.sent) == 1


def test_undecodable_body_is_bad_response_after_one_attempt() -> None:
    outcome, transport, _ = run([HttpResponse(200, {}, b"\xff\xfe"), ok()])
    failed = failure(outcome)
    assert failed.reason_code is ReasonCode.BAD_RESPONSE
    assert failed.attempts == 1
    assert len(transport.sent) == 1


def test_unknown_charset_is_bad_response() -> None:
    response = HttpResponse(200, {"content-type": "text/plain; charset=nope"}, b"x")
    assert failure(run([response])[0]).reason_code is ReasonCode.BAD_RESPONSE


# --- Request spacing ---------------------------------------------------------


def spaced_client(
    interval_s: float,
) -> tuple[PoliteClient, ScriptedTransport, FakeClock]:
    clock = FakeClock()
    transport = ScriptedTransport(clock, [ok(), ok(), ok()])
    settings = RetrySettings(
        timeout_s=10.0,
        max_attempts=3,
        backoff_base_s=1.0,
        total_budget_s=100.0,
        min_request_interval_s=interval_s,
    )
    client = PoliteClient(
        Source.VSX,
        settings,
        transport,
        clock=clock,
        sleep=clock.sleep,
        guard=None,
        version="1",
    )
    return client, transport, clock


def test_consecutive_requests_are_spaced() -> None:
    client, transport, clock = spaced_client(2.5)
    client.fetch(REQUEST)
    clock.now += 1.0
    client.fetch(REQUEST)
    client.fetch(REQUEST)
    times = [sent.at for sent in transport.sent]
    assert [b - a for a, b in zip(times, times[1:], strict=False)] == [2.5, 2.5]
    assert clock.sleeps == [1.5, 2.5]


def test_no_wait_when_interval_already_passed() -> None:
    client, _, clock = spaced_client(2.5)
    client.fetch(REQUEST)
    clock.now += 10.0
    client.fetch(REQUEST)
    assert clock.sleeps == []


def test_spacing_applies_between_retries() -> None:
    settings = RetrySettings(
        timeout_s=10.0,
        max_attempts=3,
        backoff_base_s=1.0,
        total_budget_s=100.0,
        min_request_interval_s=3.0,
    )
    _, transport, clock = run([status(503), ok()], settings)
    assert clock.sleeps == [1.0, 2.0]  # backoff, then the rest of the interval
    assert transport.sent[1].at - transport.sent[0].at == 3.0


def test_settings_from_config() -> None:
    config = load_config(None)
    settings = RetrySettings.for_source(config, Source.SKYBOT)
    assert settings == RetrySettings(
        timeout_s=config.timeout_s.skybot,
        max_attempts=config.max_attempts.skybot,
        backoff_base_s=config.backoff_base_s,
        total_budget_s=config.total_budget_s.skybot,
        min_request_interval_s=config.min_request_interval_s.skybot,
    )


# --- UrllibTransport (no sockets: a fake handler answers) --------------------


class FakeHandler(urllib.request.BaseHandler):
    """Replaces urllib's HTTPS handler; records requests, plays back one step."""

    def __init__(self, step: tuple[int, bytes, dict[str, str]] | Exception) -> None:
        super().__init__()
        self.step = step
        self.requests: list[urllib.request.Request] = []

    handler_order = 100  # ahead of urllib's real HTTPS handler

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:
        self.requests.append(req)
        if isinstance(self.step, Exception):
            raise self.step
        code, body, headers = self.step
        message = http.client.HTTPMessage()
        for name, value in headers.items():
            message[name] = value
        response = urllib.response.addinfourl(
            io.BytesIO(body), message, req.full_url, code
        )
        response.msg = http.client.responses.get(code, "")
        return response


def transport_with(
    step: tuple[int, bytes, dict[str, str]] | Exception,
) -> tuple[UrllibTransport, FakeHandler]:
    handler = FakeHandler(step)
    return UrllibTransport(urllib.request.build_opener(handler)), handler


HEADERS = {"User-Agent": EXPECTED_UA}


def test_urllib_get_sends_query_and_user_agent() -> None:
    transport, handler = transport_with((200, b"body", {"Content-Type": "text/plain"}))
    request = HttpRequest("GET", "https://vizier.cds.unistra.fr/cone", (("RA", "1.5"),))
    response = transport(request, HEADERS, 5.0)
    assert response == HttpResponse(200, {"content-type": "text/plain"}, b"body")
    sent = handler.requests[0]
    assert sent.full_url == "https://vizier.cds.unistra.fr/cone?RA=1.5"
    assert sent.get_method() == "GET"
    assert sent.get_header("User-agent") == EXPECTED_UA
    assert sent.timeout == 5.0


def test_urllib_post_sends_form_body() -> None:
    transport, handler = transport_with((200, b"", {}))
    request = HttpRequest(
        "POST", "https://vizier.cds.unistra.fr/sync", (("QUERY", "SELECT 1"),)
    )
    transport(request, HEADERS, 5.0)
    sent = handler.requests[0]
    assert sent.get_method() == "POST"
    assert sent.data == b"QUERY=SELECT+1"


def test_urllib_error_status_is_a_response() -> None:
    transport, _ = transport_with((503, b"busy", {"Retry-After": "9"}))
    response = transport(
        HttpRequest("GET", "https://vizier.cds.unistra.fr/"), HEADERS, 5
    )
    assert response.status == 503
    assert response.headers["retry-after"] == "9"
    assert response.body == b"busy"


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (TimeoutError("read timed out"), TransportTimeout),
        (urllib.error.URLError(TimeoutError("connect")), TransportTimeout),
        (urllib.error.URLError("name resolution failed"), TransportUnreachable),
        (ConnectionResetError("reset"), TransportUnreachable),
        (http.client.RemoteDisconnected("closed"), TransportUnreachable),
        (http.client.IncompleteRead(b"par"), TransportUnreachable),
    ],
)
def test_urllib_failures_map_to_transport_errors(
    error: Exception, expected: type[Exception]
) -> None:
    transport, _ = transport_with(error)
    with pytest.raises(expected):
        transport(HttpRequest("GET", "https://vizier.cds.unistra.fr/"), HEADERS, 5.0)


# --- Read-only: allowed hosts only (TP-55, SPEC 1) ----------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://vsx.aavso.org/index.php?view=submit",
        "https://www.aavso.org/",
        "http://vizier.cds.unistra.fr/viz-bin/asu-tsv",
        "https://vizier.cds.unistra.fr.example.invalid/",
        "ftp://ssp.imcce.fr/",
    ],
)
def test_transport_refuses_anything_but_the_query_services(url: str) -> None:
    transport, handler = transport_with((200, b"", {}))
    with pytest.raises(ValueError, match="only queries"):
        transport(HttpRequest("POST", url, (("x", "1"),)), HEADERS, 5.0)
    assert handler.requests == []


def test_every_adapter_endpoint_is_allowed() -> None:
    from varstar_preflight.adapters import gaia, skybot, vsx
    from varstar_preflight.adapters.http_client import ALLOWED_HOSTS, check_allowed_url
    from varstar_preflight.config import KNOWN_HOSTS

    endpoints = {"vsx": vsx.endpoint, "gaia": gaia.endpoint, "skybot": skybot.endpoint}
    assert set(endpoints) == set(KNOWN_HOSTS)
    for source, hosts in KNOWN_HOSTS.items():
        for host in hosts:
            check_allowed_url(endpoints[source](host))
    # no allowed host without a use
    assert ALLOWED_HOSTS == {h for hosts in KNOWN_HOSTS.values() for h in hosts}


class Redirecting(urllib.request.BaseHandler):
    """Answers the first request with a redirect to ``target``, then 200."""

    handler_order = 100

    def __init__(self, target: str) -> None:
        self.target = target
        self.urls: list[str] = []

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:
        self.urls.append(req.full_url)
        message = http.client.HTTPMessage()
        code = 302 if len(self.urls) == 1 else 200
        if code == 302:
            message["Location"] = self.target
        response = urllib.response.addinfourl(
            io.BytesIO(b"ok"), message, req.full_url, code
        )
        response.msg = http.client.responses[code]
        return response


def redirected(target: str) -> tuple[HttpResponse, Redirecting]:
    from varstar_preflight.adapters.http_client import _AllowedRedirects

    handler = Redirecting(target)
    transport = UrllibTransport(
        urllib.request.build_opener(handler, _AllowedRedirects())
    )
    request = HttpRequest("GET", "https://vizier.cds.unistra.fr/viz-bin/asu-tsv")
    return transport(request, HEADERS, 5.0), handler


def test_redirect_within_the_services_is_followed() -> None:
    response, handler = redirected("https://vizier.cds.unistra.fr/other")
    assert response.status == 200
    assert handler.urls[-1] == "https://vizier.cds.unistra.fr/other"


@pytest.mark.parametrize(
    "target", ["https://vsx.aavso.org/submit", "http://vizier.cds.unistra.fr/x"]
)
def test_redirect_elsewhere_is_not_followed(target: str) -> None:
    response, handler = redirected(target)
    assert response.status == 302
    assert len(handler.urls) == 1
