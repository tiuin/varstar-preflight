"""The shared polite HTTP client: retries, backoff, rate spacing (TP-42, SPEC 5).

Every adapter sends its requests through ``PoliteClient.fetch``, which returns
``Fetched`` or ``FetchFailed`` (the inputs of ``cache.cached_query``) and never
raises for network trouble. Policy:

- timeouts, connection failures, 429 and 5xx are retried, up to
  ``max_attempts`` and within ``total_budget_s``, with exponential backoff
  ``backoff_base_s * 2**(n-1)`` after attempt ``n``;
- a 429 ``Retry-After`` is honoured when it fits the remaining budget, and
  ends the retries when it does not;
- any other status (non-429 4xx, unfollowed 3xx) and an undecodable body are
  ``BAD_RESPONSE`` after one attempt;
- consecutive requests through one client to one service are at least that
  service's ``min_request_interval_s`` apart;
- with ``ServiceGuard``s (TP-52), one per service the client's hosts belong
  to (``config.SERVICE_OF_HOST``), every request must also be admitted by
  its host's service limits shared across processes (spacing, daily budget,
  cool-downs), and every query that fails for good starts a cool-down: a 429
  ``cooldown_after_rate_limit_s`` (or ``Retry-After`` if longer), anything
  else (other 4xx, 5xx, timeouts, unreachable, undecodable or, through
  ``fetch_first``, unparseable answers) ``cooldown_after_error_s``; cool-downs
  are per host, so a service's other mirrors are still tried (TP-56);
- every request carries the generic ``USER_AGENT`` and nothing about the
  user or machine.

There is no ``CONNECTION`` reason code in SPEC 3.1: a service that cannot be
reached is reported as ``SERVER_ERROR``.

Time is injected: ``clock`` (monotonic seconds) and ``sleep``.
``system_monotonic`` and ``system_sleep`` are the real ones, the only places
this package reads a monotonic clock or sleeps. Durations go to the logs only.

``UrllibTransport`` is the stdlib implementation of ``Transport``; tests
inject fakes instead. It is the only code that reaches the network, and it
talks only to ``ALLOWED_HOSTS`` over HTTPS, redirects included (TP-55,
SPEC 1 "Read-only"): varstar-preflight reads catalogs and never submits
anything anywhere. Its timeout applies to each blocking socket operation
(connect, each read), as urllib does, not to the whole response.
"""

from __future__ import annotations

import email.message
import email.utils
import http.client
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import IO, Literal, Protocol

from varstar_preflight.adapters.cache import Fetched, FetchFailed, ResponseError
from varstar_preflight.adapters.service_guard import ServiceGuard
from varstar_preflight.config import KNOWN_HOSTS, SERVICE_OF_HOST, Config
from varstar_preflight.models import ReasonCode, Source
from varstar_preflight.provenance import tool_version

logger = logging.getLogger(__name__)

PROJECT_URL = "https://github.com/tiuin/varstar-preflight"

# The read-only query services and their known mirrors, and nothing else
# (SPEC 1 "Read-only", SPEC 5 Sources): ``config.KNOWN_HOSTS``. Adding a host
# is a SPEC change; never add a submission service.
ALLOWED_HOSTS = frozenset(host for hosts in KNOWN_HOSTS.values() for host in hosts)
ISSUES_URL = f"{PROJECT_URL}/issues"
# Every host of a query failed, and one has failed for at least this long
# without answering: ask the user to report it (a mirror may have moved).
REPORT_FAILING_HOST_AFTER = timedelta(days=1)


def check_allowed_url(url: str) -> None:
    """``ValueError`` unless ``url`` is HTTPS to one of ``ALLOWED_HOSTS``."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise ValueError(
            f"refusing {url!r}: varstar-preflight only queries "
            f"{', '.join(sorted(ALLOWED_HOSTS))} over HTTPS"
        )


def user_agent(version: str) -> str:
    """The SPEC 5 ``User-Agent``: tool, version and project URL, nothing else."""
    return f"varstar-preflight/{version} (+{PROJECT_URL})"


def system_monotonic() -> float:
    """Real monotonic clock (seconds): the seam behind ``PoliteClient.clock``."""
    return time.monotonic()


def system_sleep(seconds: float) -> None:
    """Real sleep: the seam behind ``PoliteClient.sleep``."""
    time.sleep(seconds)


# --- Transport ---------------------------------------------------------------


@dataclass(frozen=True)
class HttpRequest:
    """One request. ``params`` is the query string (GET) or form body (POST)."""

    method: Literal["GET", "POST"]
    url: str
    params: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class HttpResponse:
    """Any status, including errors. Header names are lower case."""

    status: int
    headers: Mapping[str, str]
    body: bytes


class TransportTimeout(Exception):
    """The request timed out."""


class TransportUnreachable(Exception):
    """No HTTP response: DNS, refused or reset connection, truncated reply."""


class Transport(Protocol):
    def __call__(
        self, request: HttpRequest, headers: Mapping[str, str], timeout_s: float
    ) -> HttpResponse:
        """Send ``request``; raise ``TransportTimeout``/``TransportUnreachable``."""
        ...


class _AllowedRedirects(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to ``ALLOWED_HOSTS`` over HTTPS.

    Any other target is not followed: the 3xx comes back as the response,
    which the client reports as ``BAD_RESPONSE``.
    """

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: http.client.HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        try:
            check_allowed_url(newurl)
        except ValueError as exc:
            logger.error("not following redirect: %s", exc)
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UrllibTransport:
    """``Transport`` over ``urllib.request``; redirects within ``ALLOWED_HOSTS``
    are followed. A request to any other URL raises ``ValueError``."""

    def __init__(self, opener: urllib.request.OpenerDirector | None = None) -> None:
        self._opener = (
            urllib.request.build_opener(_AllowedRedirects())
            if opener is None
            else opener
        )

    def __call__(
        self, request: HttpRequest, headers: Mapping[str, str], timeout_s: float
    ) -> HttpResponse:
        check_allowed_url(request.url)
        encoded = urllib.parse.urlencode(request.params)
        if request.method == "GET":
            url = f"{request.url}?{encoded}" if encoded else request.url
            data = None
        else:
            url, data = request.url, encoded.encode("ascii")
        outgoing = urllib.request.Request(
            url, data=data, headers=dict(headers), method=request.method
        )
        try:
            with self._opener.open(outgoing, timeout=timeout_s) as response:
                return HttpResponse(
                    status=response.status,
                    headers=_lower_headers(response.headers.items()),
                    body=response.read(),
                )
        except urllib.error.HTTPError as exc:
            with exc:
                return HttpResponse(
                    status=exc.code,
                    headers=_lower_headers(exc.headers.items()),
                    body=exc.read(),
                )
        except TimeoutError as exc:
            raise TransportTimeout(str(exc) or "timed out") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise TransportTimeout(str(exc.reason) or "timed out") from exc
            raise TransportUnreachable(str(exc.reason)) from exc
        except (OSError, http.client.HTTPException) as exc:
            raise TransportUnreachable(f"{type(exc).__name__}: {exc}") from exc


def _lower_headers(items: Iterable[tuple[str, str]]) -> dict[str, str]:
    return {name.lower(): value for name, value in items}


# --- Retry policy ------------------------------------------------------------


def services_of(source: Source) -> frozenset[str]:
    """The services a source's known hosts belong to (SPEC 5)."""
    return frozenset(SERVICE_OF_HOST[host] for host in KNOWN_HOSTS[source.hosts])


@dataclass(frozen=True)
class RetrySettings:
    """Per-source limits from config, and the spacing of the services it may
    reach, by service name (SPEC 5)."""

    timeout_s: float
    slow_retry_timeout_s: float
    max_attempts: int
    backoff_base_s: float
    total_budget_s: float
    min_request_interval_s: Mapping[str, float]

    @classmethod
    def for_source(cls, config: Config, source: Source) -> RetrySettings:
        name = source.value
        return cls(
            timeout_s=config.timeout_s.get(name),
            slow_retry_timeout_s=config.slow_retry_timeout_s.get(name),
            max_attempts=config.max_attempts.get(name),
            backoff_base_s=config.backoff_base_s,
            total_budget_s=config.total_budget_s.get(name),
            min_request_interval_s={
                service: config.min_request_interval_s.get(service)
                for service in sorted(services_of(source))
            },
        )


_NO_TIME_LEFT = "no time left in the query budget"


@dataclass(frozen=True)
class _Failure:
    """One failed attempt: worth retrying or not, and any ``Retry-After`` (s)."""

    failed: FetchFailed
    retryable: bool
    retry_after: float | None = None

    @classmethod
    def retry(
        cls,
        code: ReasonCode,
        reason: str,
        attempts: int,
        *,
        retry_after: float | None = None,
    ) -> _Failure:
        """Timeouts, unreachable hosts, 429 and 5xx: try again if time allows."""
        return cls(FetchFailed(code, reason, attempts), True, retry_after)

    @classmethod
    def final(cls, code: ReasonCode, reason: str, attempts: int) -> _Failure:
        """Any other answer: retrying would get the same, so stop now."""
        return cls(FetchFailed(code, reason, attempts), False)


class PoliteClient:
    """Sends one source's requests under the SPEC 5 retry and spacing rules.

    Keep one instance per source for the life of the process: the spacing
    between requests is tracked per instance and service. ``guards`` (one
    per service in ``services_of(source)``) is required so no caller forgets
    it; ``None`` is only for transports that reach no real service (tests,
    recorded fixtures).
    """

    def __init__(
        self,
        source: Source,
        settings: RetrySettings,
        transport: Transport,
        *,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        guards: Mapping[str, ServiceGuard] | None,
        version: str | None = None,
    ) -> None:
        if guards is not None:
            if set(guards) != services_of(source):
                raise ValueError(
                    f"{source.value} needs guards for {sorted(services_of(source))}"
                )
            if any(guard.service != name for name, guard in guards.items()):
                raise ValueError("a guard belongs to another service")
        self.source = source
        self._guards = guards
        self.settings = settings
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._headers = {
            "User-Agent": user_agent(tool_version() if version is None else version)
        }
        self._last_request_at: dict[str, float] = {}

    def _guard(self, host: str) -> ServiceGuard | None:
        return None if self._guards is None else self._guards[SERVICE_OF_HOST[host]]

    def fetch_first(
        self, requests: Sequence[HttpRequest], validate: Callable[[str], object]
    ) -> Fetched | FetchFailed:
        """The first usable answer from ``requests``, one per host (TP-56).

        Hosts are tried in order, within one ``total_budget_s``. While others
        remain a host gets one attempt; the last gets the full retry policy.
        A host that fails, or whose answer ``validate`` rejects with
        ``ResponseError``, is rested for its cool-down. If every host fails,
        the first that timed out on its one attempt is asked again with a
        longer timeout (TP-70); its rest waits for that outcome. If that fails
        too, the reason lists each one, and asks the user to report a host that
        has failed for over a day.
        """
        start = self._clock()
        attempts = 0
        failures: list[tuple[str, FetchFailed]] = []
        slow: list[tuple[HttpRequest, FetchFailed]] = []

        def remaining_s() -> float:
            return self.settings.total_budget_s - (self._clock() - start)

        for index, request in enumerate(requests):
            host = _host(request.url)
            remaining = remaining_s()
            if remaining <= 0:
                break
            last_host = index == len(requests) - 1
            outcome = self._validated(
                self.fetch(
                    request,
                    max_attempts=None if last_host else 1,
                    budget_s=remaining,
                    rest_after_timeout=last_host,
                ),
                host,
                validate,
            )
            attempts += outcome.attempts
            if isinstance(outcome, Fetched):
                self._rest_slow(slow)
                return Fetched(outcome.payload, attempts, host)
            failures.append((host, outcome))
            sent = outcome.attempts > 0
            if not last_host and sent and outcome.reason_code is ReasonCode.TIMEOUT:
                slow.append((request, outcome))
        if slow and remaining_s() > self.settings.timeout_s:
            request, first_failure = slow.pop(0)
            host = _host(request.url)
            logger.info("%s: no host answered; asking %s again", self.source, host)
            outcome = self._validated(
                self.fetch(
                    request,
                    max_attempts=1,
                    budget_s=remaining_s(),
                    timeout_s=max(
                        self.settings.timeout_s, self.settings.slow_retry_timeout_s
                    ),
                ),
                host,
                validate,
            )
            attempts += outcome.attempts
            if isinstance(outcome, Fetched):
                self._rest_slow(slow)
                return Fetched(outcome.payload, attempts, host)
            if outcome.attempts == 0:  # refused by a limit: the timeout stands
                slow.insert(0, (request, first_failure))
            else:
                failures.remove((host, first_failure))
                failures.append((host, outcome))
        self._rest_slow(slow)
        if not failures:
            return FetchFailed(ReasonCode.TIMEOUT, _NO_TIME_LEFT, attempts)
        reason = (
            failures[0][1].reason
            if len(failures) == 1
            else "; ".join(f"{host}: {failure.reason}" for host, failure in failures)
        )
        return FetchFailed(
            failures[-1][1].reason_code,
            reason + self._report_hint([host for host, _ in failures]),
            attempts,
        )

    def _validated(
        self,
        outcome: Fetched | FetchFailed,
        host: str,
        validate: Callable[[str], object],
    ) -> Fetched | FetchFailed:
        """``outcome``, or a failure (and a rest for ``host``) if unreadable."""
        if isinstance(outcome, FetchFailed):
            return outcome
        try:
            validate(outcome.payload)
        except ResponseError as exc:
            reason = f"{self.source.value} answer could not be read: {exc}"
            logger.error("%s: %s", host, reason)
            failure = FetchFailed(ReasonCode.BAD_RESPONSE, reason, outcome.attempts)
            self._cool_down(host, failure, None)
            return failure
        return outcome

    def _rest_slow(self, slow: Sequence[tuple[HttpRequest, FetchFailed]]) -> None:
        """Start the cool-downs that waited for the slow retry."""
        for request, failure in slow:
            self._cool_down(_host(request.url), failure, None)

    def _report_hint(self, hosts: Sequence[str]) -> str:
        for host in hosts:
            guard = self._guard(host)
            if guard is None:
                continue
            now = guard.now_utc()
            since = guard.failing_since(host)
            if since is not None and now - since >= REPORT_FAILING_HOST_AFTER:
                return (
                    f"; {host} has failed since {since:%Y-%m-%d %H:%M} UTC: if "
                    "this persists it may have moved or closed; please report "
                    f"it at {ISSUES_URL}"
                )
        return ""

    def fetch(
        self,
        request: HttpRequest,
        *,
        max_attempts: int | None = None,
        budget_s: float | None = None,
        timeout_s: float | None = None,
        rest_after_timeout: bool = True,
    ) -> Fetched | FetchFailed:
        """One host's answer under the retry policy; ``max_attempts`` and
        ``budget_s`` can only tighten the configured limits. ``timeout_s``
        replaces the configured one. Without ``rest_after_timeout`` the caller
        starts the cool-down after a timeout."""
        settings = self.settings
        limit = (
            settings.max_attempts
            if max_attempts is None
            else min(max_attempts, settings.max_attempts)
        )
        budget = (
            settings.total_budget_s
            if budget_s is None
            else min(budget_s, settings.total_budget_s)
        )
        timeout = settings.timeout_s if timeout_s is None else timeout_s
        name = self.source.value
        host = _host(request.url)
        start = self._clock()
        attempts = 0
        last: _Failure | None = None
        guard = self._guard(host)
        service = SERVICE_OF_HOST[host]
        while True:
            self._space_requests(service)
            remaining = budget - (self._clock() - start)
            if remaining <= 0:
                logger.warning("%s: retry budget used up after %d", name, attempts)
                break
            if guard is not None:
                refusal = guard.admit(host, max_wait_s=remaining)
                if refusal is not None:
                    logger.warning("%s: %s", name, refusal)
                    if last is None:
                        return FetchFailed(ReasonCode.RATE_LIMITED, refusal, 0)
                    break
                remaining = budget - (self._clock() - start)
                if remaining <= 0:
                    break
            attempts += 1
            self._last_request_at[service] = self._clock()
            logger.debug(
                "%s: attempt %d %s %s", name, attempts, request.method, request.url
            )
            sent = self._send_once(request, min(timeout, remaining), attempts)
            if isinstance(sent, Fetched):
                if guard is not None:
                    guard.record_success(host)
                return Fetched(sent.payload, sent.attempts, host)
            last = sent
            if not last.retryable:
                break
            logger.info("%s: attempt %d failed: %s", name, attempts, last.failed.reason)
            if attempts >= limit:
                break
            delay = settings.backoff_base_s * 2 ** (attempts - 1)
            if last.retry_after is not None:
                delay = max(delay, last.retry_after)
            left = budget - (self._clock() - start)
            if delay >= left:
                logger.warning(
                    "%s: next attempt in %.1f s would exceed the %.1f s budget",
                    name,
                    delay,
                    budget,
                )
                break
            self._sleep(delay)
        if last is None:
            return FetchFailed(ReasonCode.TIMEOUT, _NO_TIME_LEFT, 0)
        # The one place a failed fetch rests its host (fetch_first also rests
        # a host whose answer arrived but could not be parsed).
        if rest_after_timeout or last.failed.reason_code is not ReasonCode.TIMEOUT:
            self._cool_down(host, last.failed, last.retry_after)
        return last.failed

    def _send_once(
        self, request: HttpRequest, timeout_s: float, attempts: int
    ) -> Fetched | _Failure:
        """Send ``request`` once and classify the answer (module docstring).

        ``attempts`` counts this one; it is recorded in the result.
        """
        name = self.source.value
        try:
            response = self._transport(request, self._headers, timeout_s)
        except TransportTimeout as exc:
            return _Failure.retry(
                ReasonCode.TIMEOUT, f"{name} timed out: {exc}", attempts
            )
        except TransportUnreachable as exc:
            return _Failure.retry(
                ReasonCode.SERVER_ERROR, f"{name} unreachable: {exc}", attempts
            )
        status = response.status
        if 200 <= status < 300:
            return self._decoded(response, attempts)
        if status == 429:
            return _Failure.retry(
                ReasonCode.RATE_LIMITED,
                f"{name} rate limit (HTTP 429)",
                attempts,
                retry_after=_retry_after_s(response.headers),
            )
        if 500 <= status < 600:
            return _Failure.retry(
                ReasonCode.SERVER_ERROR, f"{name} HTTP {status}", attempts
            )
        logger.error("%s: HTTP %d, not retried", name, status)
        return _Failure.final(
            ReasonCode.BAD_RESPONSE, f"{name} answered HTTP {status}", attempts
        )

    def _cool_down(
        self, host: str, failure: FetchFailed, retry_after: float | None
    ) -> None:
        """After a query that failed for good, rest that host (TP-52, TP-56)."""
        guard = self._guard(host)
        if guard is None:
            return
        limits = guard.limits
        if failure.reason_code is ReasonCode.RATE_LIMITED:
            seconds = max(limits.cooldown_after_rate_limit_s, retry_after or 0.0)
            guard.cool_down(host, seconds, "it answered HTTP 429, too many requests")
        else:
            guard.cool_down(host, limits.cooldown_after_error_s, failure.reason)

    def _space_requests(self, service: str) -> None:
        last = self._last_request_at.get(service)
        if last is None:
            return
        wait = self.settings.min_request_interval_s[service] - (self._clock() - last)
        if wait > 0:
            self._sleep(wait)

    def _decoded(self, response: HttpResponse, attempts: int) -> Fetched | _Failure:
        message = email.message.Message()
        message["content-type"] = response.headers.get("content-type", "")
        charset = message.get_content_charset() or "utf-8"
        try:
            return Fetched(response.body.decode(charset), attempts)
        except (LookupError, UnicodeDecodeError) as exc:
            name = self.source.value
            logger.error("%s: undecodable body (%s): %s", name, charset, exc)
            return _Failure.final(
                ReasonCode.BAD_RESPONSE,
                f"{name} response is not valid {charset} text",
                attempts,
            )


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or ""


def _retry_after_s(headers: Mapping[str, str]) -> float | None:
    """Seconds asked for by ``Retry-After``, or ``None`` if absent or unusable.

    An HTTP-date is measured against the response's own ``Date`` header, so no
    wall clock is read; without ``Date`` it is ignored.
    """
    value = headers.get("retry-after", "").strip()
    if not value:
        return None
    if value.isdigit():
        return float(value)
    sent = headers.get("date")
    if sent is None:
        return None
    try:
        until: datetime = email.utils.parsedate_to_datetime(value)
        now: datetime = email.utils.parsedate_to_datetime(sent)
    except (TypeError, ValueError):
        return None
    if until.tzinfo is None or now.tzinfo is None:
        return None
    return max(0.0, (until - now).total_seconds())
