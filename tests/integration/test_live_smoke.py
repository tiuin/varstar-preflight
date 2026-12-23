"""Opt-in live smoke tests (TP-28): ``pytest -m network``. Never run in CI.

They send real queries, through the same adapters, mirrors and service
limits as a user's audit, for one stable, well-known VSX star, so they show
whether each service still answers in the format varstar-preflight reads.
An outage is not a code fault, so a service that cannot be reached
(timeout, rate limit, server error) makes the test skip; an answer that
cannot be parsed (``BAD_RESPONSE``) or a wrong result fails it.

The target is the one in ``tests/real/cases/real_known_vsx_001.yaml``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from varstar_preflight import audit
from varstar_preflight.config import KNOWN_HOSTS
from varstar_preflight.models import (
    AuditReport,
    CacheStatus,
    CheckId,
    Finding,
    ReasonCode,
    Severity,
    Source,
)

pytestmark = pytest.mark.network

# NSVS 10078774, an EW binary listed in VSX with a 0.285216 d period.
KNOWN = {
    "ra": 120.0712,
    "dec": 17.38313,
    "variability_type": "EW",
    "variability_kind": "periodic",
    "period_days": 0.285216,
    "ephemeris_epoch_hjd_utc": 2460000.5,
    "peak_epoch_mjd_utc": 61000.25,
    "max_mag": 12.85,
    "min_mag": 13.35,
    "range_band": "V",
    "radius_arcsec": 15.0,
}
# Its Gaia DR3 source, as the ESA archive gave it on 2026-12-23.
KNOWN_GAIA_DR3_ID = 667368034388042368
OUTAGES = {ReasonCode.TIMEOUT, ReasonCode.RATE_LIMITED, ReasonCode.SERVER_ERROR}


def finding(report: AuditReport, check: CheckId) -> Finding:
    return next(f for f in report.findings if f.check_id is check)


def skip_if_unreachable(report: AuditReport, checks: tuple[CheckId, ...]) -> None:
    for check in checks:
        found = finding(report, check)
        if found.reason_code in OUTAGES:
            pytest.skip(f"{check} service unreachable ({found.reason_code})")


def fetched(found: Finding, source: Source) -> None:
    statuses = [r.cache_status for r in found.provenance.sources if r.source is source]
    assert CacheStatus.FETCHED in statuses, f"{found.check_id}: {statuses}"


def test_live_audit_of_a_known_star() -> None:
    report = audit(**KNOWN, offline=False)
    skip_if_unreachable(report, tuple(CheckId))
    assert not report.offline_mode
    for found in report.findings:
        assert found.reason_code is not ReasonCode.BAD_RESPONSE, (
            f"{found.check_id}: the service answered in a format we cannot read"
        )

    vsx = finding(report, CheckId.VSX_CROSSMATCH)
    assert vsx.severity is Severity.FAIL
    assert vsx.metrics["vsx_name"] == "NSVS 10078774"
    fetched(vsx, Source.VSX)
    fetched(vsx, Source.GAIA)

    alias = finding(report, CheckId.PERIOD_ALIAS)
    assert alias.metrics["catalog_test"] == "RUN"

    psf = finding(report, CheckId.PSF_CONTAMINATION)
    assert psf.severity is not Severity.NOT_CHECKED

    known = finding(report, CheckId.KNOWN_VARIABLES)
    assert known.severity in {Severity.PASS, Severity.WARN}
    fetched(known, Source.KNOWN_VARIABLES)

    sso = finding(report, CheckId.SSO_SKYBOT)
    assert sso.severity in {Severity.PASS, Severity.WARN}
    fetched(sso, Source.SKYBOT)


@pytest.mark.parametrize("host", KNOWN_HOSTS["vizier"])
def test_each_vizier_host_answers_alike(host: str, tmp_path: Path) -> None:
    """Every VizieR host varstar-preflight may use serves B/vsx/vsx and the
    known-variable catalogs readably."""
    config = tmp_path / "only-this-host.toml"
    config.write_text(f'[mirrors]\nvizier = ["{host}"]\n', encoding="utf-8")
    report = audit(
        KNOWN["ra"], KNOWN["dec"], radius_arcsec=15.0, offline=False, config=config
    )
    skip_if_unreachable(report, (CheckId.VSX_CROSSMATCH, CheckId.KNOWN_VARIABLES))
    known = finding(report, CheckId.KNOWN_VARIABLES)
    assert known.reason_code is not ReasonCode.BAD_RESPONSE, f"{host}: {known.reason}"
    vsx = finding(report, CheckId.VSX_CROSSMATCH)
    assert vsx.reason_code is not ReasonCode.BAD_RESPONSE, f"{host}: {vsx.reason}"
    assert vsx.metrics["vsx_name"] == "NSVS 10078774"
    releases = {
        r.release_or_snapshot for r in vsx.provenance.sources if r.source is Source.VSX
    }
    assert any(host in release for release in releases), releases


def test_live_audit_with_gaia_dr4() -> None:
    """Gaia DR4 is experimental (BACKLOG TP-09): this shows first if ESA
    changes the DR4 table while it is still being updated."""
    report = audit(**KNOWN, gaia_release="DR4", offline=False)
    skip_if_unreachable(report, (CheckId.VSX_CROSSMATCH,))
    vsx = finding(report, CheckId.VSX_CROSSMATCH)
    assert vsx.reason_code is not ReasonCode.BAD_RESPONSE, vsx.reason
    assert report.input_summary.target.status == "RESOLVED"
    assert vsx.metrics["vsx_name"] == "NSVS 10078774"
    releases = {
        r.release_or_snapshot for r in vsx.provenance.sources if r.source is Source.GAIA
    }
    assert releases == {"gaiadr4"}
    gaia = next(c for c in report.citations if c.source is Source.GAIA)
    assert any("Gaia Data Release 4" in ref for ref in gaia.references)


@pytest.mark.parametrize("host", KNOWN_HOSTS["gaia"])
def test_each_gaia_host_answers_alike(host: str, tmp_path: Path) -> None:
    """Every Gaia DR3 host (TP-57: VizieR's copy, the ESA archive, IRSA)
    finds the same target star with the same values, to the precision the
    checks need."""
    config = tmp_path / "only-this-host.toml"
    config.write_text(f'[mirrors]\ngaia = ["{host}"]\n', encoding="utf-8")
    report = audit(
        KNOWN["ra"], KNOWN["dec"], radius_arcsec=15.0, offline=False, config=config
    )
    skip_if_unreachable(report, (CheckId.VSX_CROSSMATCH,))
    vsx = finding(report, CheckId.VSX_CROSSMATCH)
    assert vsx.reason_code is not ReasonCode.BAD_RESPONSE, f"{host}: {vsx.reason}"
    assert report.input_summary.target.source_id == KNOWN_GAIA_DR3_ID, host
    assert vsx.metrics["vsx_name"] == "NSVS 10078774"
    releases = {
        r.release_or_snapshot for r in vsx.provenance.sources if r.source is Source.GAIA
    }
    expected = "gaiadr3" if host == "gea.esac.esa.int" else f"gaiadr3 ({host})"
    assert releases == {expected}
