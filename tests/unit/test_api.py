"""``audit()`` orchestrator on the slice-1 empty offline cache (TP-39)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from tests.fakes import NOW, EmptyOfflineCache
from varstar_preflight import audit
from varstar_preflight.checks.target import mjd_to_jyear, target_cone
from varstar_preflight.config import load_config
from varstar_preflight.models import (
    J2000_MJD_UTC,
    AuditReport,
    CacheStatus,
    CatalogResult,
    CheckId,
    GaiaRelease,
    GaiaSource,
    QueryContext,
    ReasonCode,
    Severity,
    Source,
    SourceRecord,
    TargetStatus,
    Unavailable,
    VsxEntry,
)

CONFIG = load_config()
RA, DEC = 123.456, -45.678


def run(**fields: Any) -> AuditReport:
    fields.setdefault("offline", True)
    fields.setdefault("now", NOW)
    return audit(RA, DEC, **fields)


def by_id(report: AuditReport) -> dict[CheckId, Any]:
    return {finding.check_id: finding for finding in report.findings}


class SpyServices(EmptyOfflineCache):
    """Empty offline cache that records which queries were made."""

    def __init__(self) -> None:
        super().__init__(CONFIG)
        self.calls: list[str] = []

    def gaia_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        self.calls.append("gaia")
        return super().gaia_cone(context, **kwargs)

    def vsx_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        self.calls.append("vsx")
        return super().vsx_cone(context, **kwargs)

    def skybot_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        self.calls.append("skybot")
        return super().skybot_cone(context, **kwargs)

    def lightcurve_rows(self, path: Path) -> int:
        self.calls.append("lightcurve")
        return 50


# --- Target query cone -------------------------------------------------------


def test_mjd_to_jyear() -> None:
    assert mjd_to_jyear(J2000_MJD_UTC) == 2000.0
    assert mjd_to_jyear(J2000_MJD_UTC + 16 * 365.25) == 2016.0


@pytest.mark.parametrize(
    ("years_from_j2000", "radius", "missable"),
    [
        (0.0, 2.0 + 10.5 * 16, None),  # J2000 vs DR3 ref_epoch 2016.0
        (16.0, 2.0, None),  # at the reference epoch: match radius only
        (-50.0, 300.0, (300.0 - 2.0) / 66.0 * 1000.0),  # 1950: cap binds
    ],
)
def test_target_cone(
    years_from_j2000: float, radius: float, missable: float | None
) -> None:
    mjd = J2000_MJD_UTC + years_from_j2000 * 365.25
    cone = target_cone(mjd, GaiaRelease.DR3, CONFIG)
    assert cone.radius_arcsec == pytest.approx(radius)
    if missable is None:
        assert cone.missable_pm_mas_yr is None
    else:
        assert cone.missable_pm_mas_yr == pytest.approx(missable)


# --- Offline report ------------------------------------------------------------


def test_offline_report_is_valid_and_not_checked() -> None:
    report = run(survey="ZTF", peak_epoch_mjd_utc=60000.0)
    findings = by_id(report)
    for check in (
        CheckId.VSX_CROSSMATCH,
        CheckId.PSF_CONTAMINATION,
        CheckId.SSO_SKYBOT,
    ):
        assert findings[check].severity is Severity.NOT_CHECKED
        assert findings[check].reason_code is ReasonCode.OFFLINE_MISS
    assert findings[CheckId.PERIOD_ALIAS].reason_code is ReasonCode.INPUT_MISSING
    assert findings[CheckId.COMPLETENESS].severity is Severity.WARN
    assert report.overall_severity is Severity.WARN
    assert report.input_summary.target.status is TargetStatus.UNAVAILABLE
    assert report.offline_mode is True
    assert report.generated_at_utc == NOW
    assert report.citations == ()  # no source gave any data


def test_vsx_finding_lists_gaia_and_vsx_records() -> None:
    vsx = by_id(run())[CheckId.VSX_CROSSMATCH]
    records = vsx.provenance.sources
    assert [record.source for record in records] == [Source.GAIA, Source.VSX]
    assert all(record.cache_status is CacheStatus.MISS for record in records)
    assert all(record.attempts == 0 for record in records)
    gaia, vsx_record = records
    assert gaia.release_or_snapshot == "gaiadr3"
    assert gaia.parameters["radius_arcsec"] == pytest.approx(170.0)
    assert vsx_record.parameters["radius_arcsec"] == CONFIG.vsx_search_radius_arcsec


def test_period_alias_takes_the_vsx_reason_code() -> None:
    report = run(period_days=0.42)
    alias = by_id(report)[CheckId.PERIOD_ALIAS]
    assert alias.severity is Severity.NOT_CHECKED
    assert alias.reason_code is ReasonCode.OFFLINE_MISS
    assert alias.metrics["catalog_test"] == "NOT_CHECKED"


def test_input_missing_skips_queries() -> None:
    spy = SpyServices()
    report = run(services=spy)
    findings = by_id(report)
    for check in (CheckId.PSF_CONTAMINATION, CheckId.SSO_SKYBOT):
        assert findings[check].reason_code is ReasonCode.INPUT_MISSING
        assert findings[check].provenance.sources == ()
    assert spy.calls == ["gaia", "vsx"]


def test_radius_arcsec_enables_psf_without_survey() -> None:
    psf = by_id(run(radius_arcsec=10.0))[CheckId.PSF_CONTAMINATION]
    assert psf.reason_code is ReasonCode.OFFLINE_MISS
    assert not any(key.startswith("psf_radius") for key in psf.provenance.thresholds)


def test_reruns_are_byte_identical() -> None:
    fields = {"survey": "ASAS-SN", "period_days": 0.5, "peak_epoch_mjd_utc": 6e4}
    first = run(**fields).to_json()
    assert run(**fields).to_json() == first
    assert AuditReport.from_json(first).to_json() == first


# --- Inputs -------------------------------------------------------------------


def test_provided_fields_lists_only_given_fields() -> None:
    report = audit(RA, DEC, period_days=0.42, offline=True, now=NOW)
    assert report.input_summary.provided_fields == ("offline", "period_days")


def test_explicit_default_counts_as_provided() -> None:
    report = run(gaia_release="DR3", coord_epoch_mjd_utc=J2000_MJD_UTC)
    assert "gaia_release" in report.input_summary.provided_fields
    assert "coord_epoch_mjd_utc" in report.input_summary.provided_fields


@pytest.mark.parametrize(
    "fields",
    [
        {"survey": "ZTF", "radius_arcsec": 5.0},
        {"period_days": -1.0},
        {"survey": "Kepler"},
        {"gaia_release": "DR2"},
        {"now": datetime(2026, 12, 19)},  # naive: not UTC
    ],
)
def test_invalid_input_raises_value_error(fields: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        run(**fields)


def test_invalid_position_raises_value_error() -> None:
    with pytest.raises(ValueError):
        audit("25:00:00", DEC, offline=True, now=NOW)


def test_config_override_changes_hash_and_thresholds(tmp_path: Path) -> None:
    override = tmp_path / "varstar_preflight.toml"
    override.write_text("vsx_search_radius_arcsec = 20.0\n", encoding="utf-8")
    default = run()
    custom = run(config=override)
    assert custom.config_hash != default.config_hash
    vsx = by_id(custom)[CheckId.VSX_CROSSMATCH]
    assert vsx.provenance.thresholds["vsx_search_radius_arcsec"] == 20.0


# --- Not yet implemented paths ------------------------------------------------


def test_default_is_offline_with_the_real_services(isolated_cache_dir: Path) -> None:
    """No services injected: the real ones, offline, and nothing is written."""
    report = audit(RA, DEC, now=NOW, survey="ZTF")
    assert report.offline_mode is True
    vsx = by_id(report)[CheckId.VSX_CROSSMATCH]
    assert vsx.reason_code is ReasonCode.OFFLINE_MISS
    assert not isolated_cache_dir.exists()


def test_online_goes_through_cache_and_service_limits(
    isolated_cache_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``offline=False`` sends real requests (here to a stub transport) under
    the shared service limits, and caches the answers."""
    from varstar_preflight.adapters import http_client

    sent: list[str] = []

    def answer(self: object, request: Any, headers: Any, timeout_s: float) -> Any:
        sent.append(request.url)
        return http_client.HttpResponse(503, {}, b"")

    monkeypatch.setattr(http_client.UrllibTransport, "__call__", answer)
    monkeypatch.setattr(http_client, "system_sleep", lambda seconds: None)
    from varstar_preflight.adapters import services

    monkeypatch.setattr(services, "system_sleep", lambda seconds: None)

    def requests_to(host: str) -> int:
        return len([url for url in sent if f"//{host}/" in url])

    first = by_id(audit(RA, DEC, now=NOW, offline=False))[CheckId.VSX_CROSSMATCH]
    assert first.reason_code is ReasonCode.SERVER_ERROR
    # Gaia's hosts in order (TP-57): one attempt each while others remain,
    # max_attempts on the last, then each cools down.
    assert requests_to("gea.esac.esa.int") == 1
    assert requests_to("irsa.ipac.caltech.edu") == 3
    for service in ("vizier", "gaia", "irsa"):
        assert (isolated_cache_dir / "services" / f"{service}.json").exists()
    count = len(sent)
    again = by_id(audit(RA, DEC, now=NOW, offline=False))[CheckId.VSX_CROSSMATCH]
    assert again.reason_code is ReasonCode.RATE_LIMITED  # cooling down: not sent
    assert len(sent) == count


class ReadingSpy(SpyServices):
    """Reads the light curve for real, still recording the call order."""

    def lightcurve_rows(self, path: Path) -> int:
        self.calls.append("lightcurve")
        return EmptyOfflineCache.lightcurve_rows(self, path)


def test_lightcurve_rows_reach_completeness(tmp_path: Path) -> None:
    path = tmp_path / "lc.csv"
    rows = "".join(f"{61000 + n / 10},12.{n % 10}\n" for n in range(31))
    path.write_text("time_mjd_utc,mag\n" + rows, encoding="utf-8")
    spy = ReadingSpy()
    report = run(lightcurve_csv=path, services=spy)
    assert by_id(report)[CheckId.COMPLETENESS].metrics["lightcurve_rows"] == 31
    assert spy.calls[0] == "lightcurve"  # read before any query


def test_invalid_lightcurve_raises_before_any_query(tmp_path: Path) -> None:
    path = tmp_path / "lc.csv"
    path.write_text("time_bjd_tdb,mag\n2461000.5,12.3\n", encoding="utf-8")
    spy = ReadingSpy()
    with pytest.raises(ValueError, match="time_bjd_tdb"):
        run(lightcurve_csv=path, services=spy)
    assert spy.calls == ["lightcurve"]


def test_injected_lightcurve_rows_reach_completeness(tmp_path: Path) -> None:
    report = run(lightcurve_csv=tmp_path / "lc.csv", services=SpyServices())
    assert by_id(report)[CheckId.COMPLETENESS].metrics["lightcurve_rows"] == 50


def record(source: Source, attempts: int = 3) -> SourceRecord:
    return SourceRecord(
        source=source,
        release_or_snapshot="test",
        query_timestamp_utc=NOW,
        cache_status=CacheStatus.MISS,
        attempts=attempts,
        parameters={},
    )


class TimeoutVsx(EmptyOfflineCache):
    def __init__(self) -> None:
        super().__init__(CONFIG)

    def vsx_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        return Unavailable(
            reason_code=ReasonCode.TIMEOUT,
            reason="VizieR timed out",
            record=record(Source.VSX),
        )


def test_adapter_reason_code_reaches_the_finding() -> None:
    findings = by_id(run(period_days=0.42, services=TimeoutVsx()))
    assert findings[CheckId.VSX_CROSSMATCH].reason_code is ReasonCode.TIMEOUT
    assert findings[CheckId.PERIOD_ALIAS].reason_code is ReasonCode.TIMEOUT
    assert findings[CheckId.PSF_CONTAMINATION].reason_code is ReasonCode.INPUT_MISSING


class GaiaRows(EmptyOfflineCache):
    def __init__(self) -> None:
        super().__init__(CONFIG)

    def gaia_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        row = GaiaSource(
            source_id=1,
            ra_deg=RA,
            dec_deg=DEC,
            ref_epoch_jyear=2016.0,
            pmra_mas_yr=None,
            pmdec_mas_yr=None,
            parallax_mas=None,
            phot_g_mean_mag=12.0,
        )
        return CatalogResult[GaiaSource](rows=(row,), record=record(Source.GAIA))


class VsxRows(EmptyOfflineCache):
    def __init__(self) -> None:
        super().__init__(CONFIG)

    def vsx_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        return CatalogResult[VsxEntry](rows=(), record=record(Source.VSX))


def test_psf_on_gaia_rows_runs_the_check() -> None:
    """The only row is a PM_UNKNOWN target: no neighbors, but never PASS."""
    psf = by_id(run(services=GaiaRows(), survey="ZTF"))[CheckId.PSF_CONTAMINATION]
    assert psf.severity is Severity.MANUAL_REVIEW
    assert psf.metrics["n_neighbors"] == 0
    assert psf.provenance.thresholds["psf_radius_arcsec.ZTF"] == 4.0


def test_vsx_answer_without_gaia_target_needs_manual_review() -> None:
    """VSX answered (no entries) but Gaia did not: never PASS (SPEC 3.2)."""
    findings = by_id(run(services=VsxRows()))
    vsx = findings[CheckId.VSX_CROSSMATCH]
    assert vsx.severity is Severity.MANUAL_REVIEW
    assert vsx.metrics["n_vsx_entries"] == 0
    assert vsx.metrics["vsx_period_days"] is None
    assert findings[CheckId.PERIOD_ALIAS].reason_code is ReasonCode.INPUT_MISSING


def test_target_is_resolved_from_gaia_rows() -> None:
    report = run(services=GaiaRows())
    target = report.input_summary.target
    assert target.status is TargetStatus.PM_UNKNOWN  # the row has no proper motion
    assert target.source_id == 1
    vsx = by_id(report)[CheckId.VSX_CROSSMATCH]
    assert vsx.reason_code is ReasonCode.OFFLINE_MISS
    assert [r.source for r in vsx.provenance.sources] == [Source.GAIA, Source.VSX]


def test_capped_query_radius_is_explained() -> None:
    report = run(coord_epoch_mjd_utc=20000.0)  # 1913: the cap binds
    vsx = by_id(report)[CheckId.VSX_CROSSMATCH]
    assert "could be missed" in vsx.reason


def test_unavailable_rejects_input_missing() -> None:
    with pytest.raises(ValueError):
        Unavailable(
            reason_code=ReasonCode.INPUT_MISSING,
            reason="no query",
            record=record(Source.VSX, attempts=0),
        )


def test_audit_signature_matches_input_fields() -> None:
    """audit() lists each AuditInput field by name, so they must not drift."""
    import inspect

    from varstar_preflight.models import AuditInput

    params = set(inspect.signature(audit).parameters) - {
        "ra",
        "dec",
        "config",
        "now",
        "services",
    }
    assert params == set(AuditInput.model_fields) - {"position"}
