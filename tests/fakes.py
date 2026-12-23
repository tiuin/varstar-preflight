"""Shared test fakes and factories (BACKLOG TP-59).

Test modules import shared helpers from here (or from the golden and real
runners), never from each other. Sections:

- ``EmptyOfflineCache``: ``DataServices`` with nothing cached and no network.
  Every catalog query returns ``Unavailable(OFFLINE_MISS)``, as the real
  cache does offline for a position it has never fetched; tests subclass it
  to serve the one source they need.
- Time and HTTP: a fake monotonic clock and a scripted transport, so retry
  and spacing tests are deterministic and instant.
- Catalog adapters: the default config, query contexts at ``NOW``, a polite
  client over a scripted transport, and result unwrappers.
- Report models: factories for valid findings and reports.
- Recorder: a transport serving the synthetic ``clean_all`` bundle, and a note
  for it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from varstar_preflight.adapters.gaia import gaia_release_id
from varstar_preflight.adapters.http_client import (
    HttpRequest,
    HttpResponse,
    PoliteClient,
    RetrySettings,
)
from varstar_preflight.adapters.known_variables import (
    CATALOG as KNOWN_VARIABLES_CATALOG,
)
from varstar_preflight.adapters.lightcurve import read_lightcurve_csv
from varstar_preflight.adapters.skybot import SKYBOT_SERVICE
from varstar_preflight.adapters.vsx import VSX_CATALOG
from varstar_preflight.config import Config, PerService, load_config
from varstar_preflight.models import (
    AuditInput,
    AuditReport,
    CacheStatus,
    CatalogResult,
    CheckId,
    Citation,
    Finding,
    GaiaRelease,
    GaiaSource,
    InputSummary,
    KnownVariable,
    ParameterValue,
    Provenance,
    QueryContext,
    ReasonCode,
    Severity,
    Source,
    SourceRecord,
    SsoObject,
    TargetStatus,
    TargetSummary,
    Unavailable,
    VsxEntry,
)
from varstar_preflight.provenance import canonical_parameters


class EmptyOfflineCache:
    """``DataServices`` with nothing cached and no network."""

    def __init__(self, config: Config) -> None:
        self._coord_decimals = config.cache_coord_decimals

    def _miss(
        self,
        context: QueryContext,
        source: Source,
        release: str,
        parameters: dict[str, ParameterValue],
    ) -> Unavailable:
        assert context.offline, "EmptyOfflineCache serves offline audits only"
        return Unavailable(
            reason_code=ReasonCode.OFFLINE_MISS,
            reason=f"offline, and this {source.value} query is not in the cache",
            record=SourceRecord(
                source=source,
                release_or_snapshot=release,
                query_timestamp_utc=None,
                cache_status=CacheStatus.MISS,
                attempts=0,
                parameters=canonical_parameters(parameters, self._coord_decimals),
            ),
        )

    def gaia_cone(
        self,
        context: QueryContext,
        *,
        release: GaiaRelease,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[GaiaSource] | Unavailable:
        return self._miss(
            context,
            Source.GAIA,
            gaia_release_id(release),
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
        )

    def vsx_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[VsxEntry] | Unavailable:
        return self._miss(
            context,
            Source.VSX,
            VSX_CATALOG,
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
        )

    def known_variables_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[KnownVariable] | Unavailable:
        return self._miss(
            context,
            Source.KNOWN_VARIABLES,
            KNOWN_VARIABLES_CATALOG,
            {"ra_deg": ra_deg, "dec_deg": dec_deg, "radius_arcsec": radius_arcsec},
        )

    def skybot_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
        epoch_mjd_utc: float,
    ) -> CatalogResult[SsoObject] | Unavailable:
        return self._miss(
            context,
            Source.SKYBOT,
            SKYBOT_SERVICE,
            {
                "ra_deg": ra_deg,
                "dec_deg": dec_deg,
                "radius_arcsec": radius_arcsec,
                "epoch_mjd_utc": epoch_mjd_utc,
            },
        )

    def lightcurve_rows(self, path: Path) -> int:
        return len(read_lightcurve_csv(path))


# --- Time and HTTP -------------------------------------------------------------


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


REQUEST = HttpRequest(
    "GET", "https://vizier.cfa.harvard.edu/viz-bin/asu-tsv", (("q", "1"),)
)


def every_service(seconds: float) -> dict[str, float]:
    """``RetrySettings.min_request_interval_s`` for every service."""
    return dict.fromkeys(PerService.model_fields, seconds)


# --- Catalog adapters ----------------------------------------------------------


CONFIG = load_config(None)


NOW = datetime(2026, 12, 1, tzinfo=UTC)


RowT = TypeVar("RowT")


ONLINE = QueryContext(now=NOW, offline=False)


OFFLINE = QueryContext(now=NOW, offline=True)


def client(source: Source, steps: list[Step]) -> tuple[PoliteClient, ScriptedTransport]:
    clock = FakeClock()
    transport = ScriptedTransport(clock, steps)
    polite = PoliteClient(
        source,
        RetrySettings.for_source(CONFIG, source),
        transport,
        clock=clock,
        sleep=clock.sleep,
        guards=None,
        version="0.0.0",
    )
    return polite, transport


def rows(outcome: CatalogResult[RowT] | Unavailable) -> CatalogResult[RowT]:
    assert isinstance(outcome, CatalogResult), outcome
    return outcome


def unavailable(outcome: object) -> Unavailable:
    assert isinstance(outcome, Unavailable), outcome
    return outcome


# --- Report models -------------------------------------------------------------


HASH = "a" * 64


def record(
    source: Source = Source.VSX,
    cache_status: CacheStatus = CacheStatus.HIT,
    attempts: int = 0,
) -> SourceRecord:
    return SourceRecord(
        source=source,
        release_or_snapshot="synthetic-v1",
        query_timestamp_utc=NOW,
        cache_status=cache_status,
        attempts=attempts,
        parameters={"radius_arcsec": 30.0},
    )


def finding(
    check_id: CheckId,
    severity: Severity = Severity.PASS,
    *,
    reason: str | None = None,
    reason_code: ReasonCode | None = None,
    sources: tuple[SourceRecord, ...] = (),
    metrics: dict[str, Any] | None = None,
) -> Finding:
    return Finding(
        check_id=check_id,
        severity=severity,
        summary=f"{check_id} {severity}",
        reason=reason,
        reason_code=reason_code,
        metrics=metrics if metrics is not None else {},
        provenance=Provenance(thresholds={"x_arcsec": 1.0}, sources=sources),
    )


def default_findings() -> dict[CheckId, Finding]:
    return {
        CheckId.VSX_CROSSMATCH: finding(
            CheckId.VSX_CROSSMATCH,
            reason="no match in mirror release synthetic-v1",
            sources=(record(Source.GAIA), record(Source.VSX)),
            metrics={"sep_raw_arcsec": None, "high_pm": False},
        ),
        CheckId.KNOWN_VARIABLES: finding(
            CheckId.KNOWN_VARIABLES,
            reason="no entry in the known-variable catalogs",
            sources=(record(Source.GAIA), record(Source.KNOWN_VARIABLES)),
            metrics={"n_entries": 0, "entries": ()},
        ),
        CheckId.PSF_CONTAMINATION: finding(
            CheckId.PSF_CONTAMINATION, sources=(record(Source.GAIA),)
        ),
        CheckId.PERIOD_ALIAS: finding(
            CheckId.PERIOD_ALIAS,
            Severity.NOT_CHECKED,
            reason="no period given",
            reason_code=ReasonCode.INPUT_MISSING,
        ),
        CheckId.SSO_SKYBOT: finding(
            CheckId.SSO_SKYBOT,
            Severity.NOT_CHECKED,
            reason="no peak epoch given",
            reason_code=ReasonCode.INPUT_MISSING,
        ),
        CheckId.SURVEY_MAG_LIMITS: finding(
            CheckId.SURVEY_MAG_LIMITS,
            reason="g 14-15 is within ZTF g/r 13-21 mag",
            metrics={"survey": "ZTF", "too_bright": False, "too_faint": False},
        ),
        CheckId.COMPLETENESS: finding(
            CheckId.COMPLETENESS,
            Severity.WARN,
            reason="missing fields",
            metrics={"missing_fields": ("magnitude_range", "variability_type")},
        ),
    }


def citations(*sources: Source) -> tuple[Citation, ...]:
    return tuple(
        Citation(
            source=s,
            acknowledgment=f"thanks {s}",
            terms=f"terms of {s}",
            retrieved="2026-12-01",
            retrieved_from=(f"https://example.org/{s}",),
        )
        for s in sources
    )


def report(**changes: Any) -> AuditReport:
    audit_input = AuditInput.from_user(ra=123.456, dec=-45.678, survey="ZTF")
    fields: dict[str, Any] = {
        "tool_version": "0.1.0.dev0",
        "config_hash": HASH,
        "generated_at_utc": NOW,
        "offline_mode": True,
        "overall_severity": Severity.WARN,
        "input_summary": InputSummary.of(
            audit_input, TargetSummary(status=TargetStatus.RESOLVED, source_id=42)
        ),
        "findings": tuple(default_findings().values()),
        "citations": citations(Source.GAIA, Source.KNOWN_VARIABLES, Source.VSX),
    }
    fields.update(changes)
    return AuditReport(**fields)


# --- Recorder ------------------------------------------------------------------


BUNDLE = Path(__file__).resolve().parent / "fixtures" / "clean_all"


FILES = {
    "gaia": "gaia.csv",
    "vsx": "vsx.tsv",
    "known_variables": "known_variables.tsv",
    "skybot": "skybot.txt",
}


NOTE: dict[str, Any] = {
    "id": "real_clean_001",
    "description": "Clean negative (recorder test)",
    "object": "TEST J220300.00-623000.0",
    "input": {
        "ra": 330.75,
        "dec": -62.5,
        "peak_epoch_mjd_utc": 61000.25,
        "radius_arcsec": 30.0,
    },
    "expected_overall": "PASS",
}


class BundleTransport:
    """Answers each service with the bundle's recorded body."""

    def __init__(self) -> None:
        self.requests: list[HttpRequest] = []

    def __call__(
        self, request: HttpRequest, headers: Mapping[str, str], timeout_s: float
    ) -> HttpResponse:
        self.requests.append(request)
        host = request.url.split("/")[2]
        tables = dict(request.params).get("-source")
        if host == "ssp.imcce.fr":
            source = "skybot"
        elif tables is None or tables.startswith("I/355/"):
            source = "gaia"  # the ESA archive or IRSA, or VizieR's Gaia copy
        else:  # VSX or the known-variable catalogs, on VizieR
            source = "vsx" if tables == "B/vsx/vsx" else "known_variables"
        body = (BUNDLE / FILES[source]).read_bytes()
        return HttpResponse(200 if body else 204, {}, body)
