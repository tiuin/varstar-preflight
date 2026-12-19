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
- consecutive requests through one client are at least
  ``min_request_interval_s`` apart;
- with a ``ServiceGuard`` (TP-52), every request must also be admitted by the
  limits shared across processes (spacing, daily budget, cool-downs), and
  every query that fails for good starts a cool-down for its service: a 429
  ``cooldown_after_rate_limit_s`` (or ``Retry-After`` if longer), anything
  else (other 4xx, 5xx, timeouts, unreachable, undecodable or, through
  ``report_unusable``, unparseable answers) ``cooldown_after_error_s``;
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
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import IO, Literal, Protocol

from varstar_preflight.adapters.cache import Fetched, FetchFailed
from varstar_preflight.adapters.service_guard import ServiceGuard
from varstar_preflight.config import Config
from varstar_preflight.models import ReasonCode, Source
from varstar_preflight.provenance import tool_version

logger = logging.getLogger(__name__)

PROJECT_URL = "https://github.com/tiuin/varstar-preflight"

# The read-only query services, and nothing else (SPEC 1 "Read-only", SPEC 5
# Sources): Gaia TAP at ESA, VizieR at CDS (for VSX), SkyBoT at IMCCE/LTE.
# Adding a host here is a SPEC change; never add a submission service.
ALLOWED_HOSTS = frozenset({"gea.esac.esa.int", "vizier.cds.unistra.fr", "ssp.imcce.fr"})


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


@dataclass(frozen=True)
class RetrySettings:
    """Per-source limits from config (SPEC 5)."""

    timeout_s: float
    max_attempts: int
    backoff_base_s: float
    total_budget_s: float
    min_request_interval_s: float

    @classmethod
    def for_source(cls, config: Config, source: Source) -> RetrySettings:
        name = source.value
        return cls(
            timeout_s=config.timeout_s.get(name),
            max_attempts=config.max_attempts.get(name),
            backoff_base_s=config.backoff_base_s,
            total_budget_s=config.total_budget_s.get(name),
            min_request_interval_s=config.min_request_interval_s.get(name),
        )


class PoliteClient:
    """Sends one source's requests under the SPEC 5 retry and spacing rules.

    Keep one instance per source for the life of the process: the spacing
    between requests is tracked per instance. ``guard`` is required so no
    caller forgets it; ``None`` is only for transports that reach no real
    service (tests, recorded fixtures).
    """

    def __init__(
        self,
        source: Source,
        settings: RetrySettings,
        transport: Transport,
        *,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        guard: ServiceGuard | None,
        version: str | None = None,
    ) -> None:
        if guard is not None and guard.source is not source:
            raise ValueError("the guard belongs to another source")
        self.source = source
        self._guard = guard
        self.settings = settings
        self._transport = transport
        self._clock = clock
        self._sleep = sleep
        self._headers = {
            "User-Agent": user_agent(tool_version() if version is None else version)
        }
        self._last_request_at: float | None = None

    def fetch(self, request: HttpRequest) -> Fetched | FetchFailed:
        settings = self.settings
        name = self.source.value
        start = self._clock()
        attempts = 0
        last = FetchFailed(ReasonCode.TIMEOUT, "no attempt was made", 0)
        retry_after: float | None = None
        while True:
            self._space_requests()
            remaining = settings.total_budget_s - (self._clock() - start)
            if attempts > 0 and remaining <= 0:
                logger.warning("%s: retry budget used up after %d", name, attempts)
                break
            if self._guard is not None:
                refusal = self._guard.admit(max_wait_s=remaining)
                if refusal is not None:
                    logger.warning("%s: %s", name, refusal)
                    if attempts == 0:
                        return FetchFailed(ReasonCode.RATE_LIMITED, refusal, 0)
                    break
                remaining = settings.total_budget_s - (self._clock() - start)
                if attempts > 0 and remaining <= 0:
                    break
            timeout = (
                min(settings.timeout_s, remaining) if attempts else settings.timeout_s
            )
            attempts += 1
            self._last_request_at = self._clock()
            logger.debug(
                "%s: attempt %d %s %s", name, attempts, request.method, request.url
            )
            retry_after = None
            try:
                response = self._transport(request, self._headers, timeout)
            except TransportTimeout as exc:
                last = FetchFailed(
                    ReasonCode.TIMEOUT, f"{name} timed out: {exc}", attempts
                )
            except TransportUnreachable as exc:
                last = FetchFailed(
                    ReasonCode.SERVER_ERROR, f"{name} unreachable: {exc}", attempts
                )
            else:
                status = response.status
                if 200 <= status < 300:
                    return self._decoded(response, attempts)
                if status == 429:
                    last = FetchFailed(
                        ReasonCode.RATE_LIMITED,
                        f"{name} rate limit (HTTP 429)",
                        attempts,
                    )
                    retry_after = _retry_after_s(response.headers)
                elif 500 <= status < 600:
                    last = FetchFailed(
                        ReasonCode.SERVER_ERROR, f"{name} HTTP {status}", attempts
                    )
                else:
                    logger.error("%s: HTTP %d, not retried", name, status)
                    failed = FetchFailed(
                        ReasonCode.BAD_RESPONSE,
                        f"{name} answered HTTP {status}",
                        attempts,
                    )
                    self._cool_down(failed, None)
                    return failed
            logger.info("%s: attempt %d failed: %s", name, attempts, last.reason)
            if attempts >= settings.max_attempts:
                break
            delay = settings.backoff_base_s * 2 ** (attempts - 1)
            if retry_after is not None:
                delay = max(delay, retry_after)
            left = settings.total_budget_s - (self._clock() - start)
            if delay >= left:
                logger.warning(
                    "%s: next attempt in %.1f s would exceed the %.1f s budget",
                    name,
                    delay,
                    settings.total_budget_s,
                )
                break
            self._sleep(delay)
        self._cool_down(last, retry_after)
        return FetchFailed(last.reason_code, last.reason, attempts)

    def _cool_down(self, failure: FetchFailed, retry_after: float | None) -> None:
        """After a query that failed for good, rest the service (TP-52)."""
        guard = self._guard
        if guard is None:
            return
        limits = guard.limits
        if failure.reason_code is ReasonCode.RATE_LIMITED:
            seconds = max(limits.cooldown_after_rate_limit_s, retry_after or 0.0)
            guard.cool_down(seconds, "it answered HTTP 429, too many requests")
        else:
            guard.cool_down(limits.cooldown_after_error_s, failure.reason)

    def report_unusable(self, reason: str) -> None:
        """A fetched answer could not be used (unparseable): rest the service."""
        self._cool_down(FetchFailed(ReasonCode.BAD_RESPONSE, reason, 0), None)

    def _space_requests(self) -> None:
        if self._last_request_at is None:
            return
        wait = self.settings.min_request_interval_s - (
            self._clock() - self._last_request_at
        )
        if wait > 0:
            self._sleep(wait)

    def _decoded(self, response: HttpResponse, attempts: int) -> Fetched | FetchFailed:
        message = email.message.Message()
        message["content-type"] = response.headers.get("content-type", "")
        charset = message.get_content_charset() or "utf-8"
        try:
            return Fetched(response.body.decode(charset), attempts)
        except (LookupError, UnicodeDecodeError) as exc:
            name = self.source.value
            logger.error("%s: undecodable body (%s): %s", name, charset, exc)
            failed = FetchFailed(
                ReasonCode.BAD_RESPONSE,
                f"{name} response is not valid {charset} text",
                attempts,
            )
            self._cool_down(failed, None)
            return failed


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
