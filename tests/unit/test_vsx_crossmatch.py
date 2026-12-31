"""VSX_CROSSMATCH (TP-14, SPEC 3.2 #1) on synthetic Gaia and VSX rows.

Positions are built as offsets in arcsec from a fixed input; identifiers are
invented (``TEST J...``, small OIDs and source_ids).
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

import pytest

from tests.fakes import EmptyOfflineCache
from varstar_preflight import audit
from varstar_preflight.checks import target
from varstar_preflight.checks.vsx_crossmatch import (
    check_vsx_crossmatch,
    plan_vsx_query,
)
from varstar_preflight.config import load_config
from varstar_preflight.models import (
    J2000_MJD_UTC,
    CacheStatus,
    CatalogResult,
    CheckId,
    Finding,
    GaiaSource,
    QueryContext,
    Severity,
    Source,
    SourceRecord,
    TargetStatus,
    VsxEntry,
)

CONFIG = load_config(None)
NOW = datetime(2026, 12, 1, tzinfo=UTC)
RA, DEC = 150.0, 20.0
RELEASE = "vizier:B/vsx/vsx@2099-01-01"


def at(east_arcsec: float, north_arcsec: float) -> tuple[float, float]:
    return (
        RA + east_arcsec / 3600.0 / math.cos(math.radians(DEC)),
        DEC + north_arcsec / 3600.0,
    )


def gaia(
    east: float = 0.0,
    north: float = 0.0,
    pmra: float | None = 0.0,
    pmdec: float = 0.0,
    source_id: int = 1,
) -> GaiaSource:
    ra, dec = at(east, north)
    return GaiaSource(
        source_id=source_id,
        ra_deg=ra,
        dec_deg=dec,
        ref_epoch_jyear=2016.0,
        pmra_mas_yr=pmra,
        pmdec_mas_yr=None if pmra is None else pmdec,
        parallax_mas=None,
        phot_g_mean_mag=14.0,
    )


def vsx_entry(
    east: float,
    north: float,
    *,
    oid: int = 11,
    period: float | None = 0.5,
    limit_flag: str | None = None,
    variability_flag: int = 0,
) -> VsxEntry:
    ra, dec = at(east, north)
    return VsxEntry(
        oid=oid,
        name=f"TEST J{oid:06d}",
        variability_flag=variability_flag,
        ra_deg=ra,
        dec_deg=dec,
        variability_type="EW",
        period_days=period,
        period_limit_flag=limit_flag,
    )


def record(source: Source, status: CacheStatus = CacheStatus.FETCHED) -> SourceRecord:
    return SourceRecord(
        source=source,
        release_or_snapshot=RELEASE if source is Source.VSX else "gaiadr3",
        query_timestamp_utc=NOW,
        cache_status=status,
        attempts=1,
        parameters={},
    )


def crossmatch(
    gaia_rows: tuple[GaiaSource, ...] | None,
    entries: tuple[VsxEntry, ...],
    vsx_status: CacheStatus = CacheStatus.FETCHED,
) -> Finding:
    """``gaia_rows=None`` means Gaia was unavailable."""
    resolution = (
        None
        if gaia_rows is None
        else target.resolve_target(gaia_rows, RA, DEC, J2000_MJD_UTC, CONFIG)
    )
    status = TargetStatus.UNAVAILABLE if resolution is None else resolution.status
    query = plan_vsx_query(resolution, RA, DEC, CONFIG)
    return check_vsx_crossmatch(
        ra_deg=RA,
        dec_deg=DEC,
        target_status=status,
        target_note=f"target {status}",
        query=query,
        vsx=CatalogResult[VsxEntry](
            rows=entries, record=record(Source.VSX, vsx_status)
        ),
        records=(record(Source.GAIA), record(Source.VSX, vsx_status)),
        thresholds={},
        config=CONFIG,
    )


# --- Resolved target ---------------------------------------------------------


def test_entry_at_the_input_is_fail() -> None:
    finding = crossmatch((gaia(),), (vsx_entry(0.5, 0.0),))
    assert finding.severity is Severity.FAIL
    assert finding.metrics["vsx_name"] == "TEST J000011"
    assert finding.metrics["vsx_period_days"] == 0.5
    assert finding.metrics["matched_only_after_propagation"] is False
    assert finding.metrics["sep_raw_arcsec"] == pytest.approx(0.5, abs=1e-6)


def test_entry_within_warn_radius_is_warn() -> None:
    finding = crossmatch((gaia(),), (vsx_entry(10.0, 0.0),))
    assert finding.severity is Severity.WARN
    assert finding.metrics["vsx_name"] == "TEST J000011"


def test_no_entry_within_warn_radius_is_pass_naming_the_mirror_release() -> None:
    finding = crossmatch((gaia(),), (vsx_entry(0.0, 25.0),))
    assert finding.severity is Severity.PASS
    assert RELEASE in (finding.reason or "")
    assert finding.metrics["vsx_name"] is None
    assert finding.metrics["vsx_period_days"] is None
    assert finding.metrics["sep_raw_arcsec"] == pytest.approx(25.0, abs=1e-6)
    assert finding.metrics["n_vsx_entries"] == 1


def test_empty_cone_is_pass() -> None:
    finding = crossmatch((gaia(),), ())
    assert finding.severity is Severity.PASS
    assert finding.metrics["sep_raw_arcsec"] is None


def test_high_pm_star_matches_only_after_propagation() -> None:
    # 2"/yr north: at J2000 the star is at the input; its 2016 Gaia position,
    # where a Gaia-era VSX entry would sit, is 32" north (beyond WARN).
    star = gaia(0.0, 32.0, pmra=0.0, pmdec=2000.0)
    finding = crossmatch((star,), (vsx_entry(0.0, 32.0),))
    assert finding.severity is Severity.FAIL
    metrics = finding.metrics
    assert metrics["matched_only_after_propagation"] is True
    assert metrics["sep_raw_arcsec"] == pytest.approx(32.0, abs=1e-3)
    assert metrics["sep_track_arcsec"] == pytest.approx(0.0, abs=1e-3)
    assert metrics["best_match_epoch_jyear"] == pytest.approx(2016.0, abs=0.01)
    assert metrics["pm_mas_yr"] == pytest.approx(2000.0)
    assert metrics["high_pm"] is True


def test_query_radius_covers_the_track() -> None:
    star = gaia(0.0, 32.0, pmra=0.0, pmdec=2000.0)
    resolution = target.resolve_target((star,), RA, DEC, J2000_MJD_UTC, CONFIG)
    query = plan_vsx_query(resolution, RA, DEC, CONFIG)
    # Track 1990-2016: from 20" south to 32" north of the input.
    assert query.radius_arcsec == pytest.approx(
        CONFIG.vsx_search_radius_arcsec + 32.0, abs=1e-3
    )
    assert plan_vsx_query(None, RA, DEC, CONFIG).radius_arcsec == (
        CONFIG.vsx_search_radius_arcsec
    )


def test_slow_star_is_not_high_pm() -> None:
    finding = crossmatch((gaia(pmra=5.0, pmdec=-3.0),), ())
    assert finding.metrics["high_pm"] is False


def test_nearest_entry_wins_and_ties_go_to_lower_oid() -> None:
    entries = (
        vsx_entry(0.0, 5.0, oid=30),
        vsx_entry(5.0, 0.0, oid=20),
        vsx_entry(0.0, 12.0, oid=10),
    )
    assert crossmatch((gaia(),), entries).metrics["vsx_name"] == "TEST J000020"


# --- Catalog flags -----------------------------------------------------------


def test_every_entry_within_fail_radius_is_named() -> None:
    entries = (
        vsx_entry(1.9, 0.0, oid=13, variability_flag=3),
        vsx_entry(0.3, 0.0, oid=11, period=0.5),
        vsx_entry(0.0, 1.2, oid=12, period=0.7),
        vsx_entry(2.5, 0.0, oid=14),  # beyond the FAIL radius: not named
    )
    finding = crossmatch((gaia(),), entries)
    assert finding.severity is Severity.FAIL
    assert finding.metrics["vsx_name"] == "TEST J000011"
    assert finding.metrics["vsx_period_days"] == 0.5
    reason = finding.reason
    assert reason is not None
    order = [reason.index(f"TEST J{oid:06d}") for oid in (11, 12, 13)]
    assert order == sorted(order)
    assert "possible duplicate)" in reason
    assert "TEST J000014" not in reason


@pytest.mark.parametrize("nearest_arcsec", [0.3, 5.0])
def test_a_single_close_entry_is_named_alone(nearest_arcsec: float) -> None:
    entries = (vsx_entry(nearest_arcsec, 0.0, oid=11), vsx_entry(9.0, 0.0, oid=12))
    finding = crossmatch((gaia(),), entries)
    assert finding.reason is not None
    assert "also within" not in finding.reason
    assert "TEST J000012" not in finding.reason


@pytest.mark.parametrize("flag", ["<", ">", "("])
def test_limit_flagged_period_is_not_a_catalog_period(flag: str) -> None:
    finding = crossmatch((gaia(),), (vsx_entry(0.5, 0.0, limit_flag=flag),))
    assert finding.severity is Severity.FAIL
    assert finding.metrics["vsx_period_days"] is None
    assert "not used as a catalog period" in (finding.reason or "")


def test_variability_flag_is_explained() -> None:
    entry = vsx_entry(0.5, 0.0, variability_flag=2)
    assert "constant or non-existing" in (crossmatch((gaia(),), (entry,)).reason or "")


# --- Target not resolved: never PASS -----------------------------------------


@pytest.mark.parametrize(
    "rows",
    [(), (gaia(0.3, 0.0, source_id=2), gaia(-0.4, 0.0, source_id=3)), None],
    ids=["none", "ambiguous", "unavailable"],
)
def test_unresolved_target_without_match_needs_manual_review(
    rows: tuple[GaiaSource, ...] | None,
) -> None:
    finding = crossmatch(rows, (vsx_entry(0.0, 25.0),))
    assert finding.severity is Severity.MANUAL_REVIEW
    # Only an empty position suggests a typing mistake.
    assert ("check the position you gave" in (finding.reason or "")) is (rows == ())


def test_star_in_vsx_but_not_in_gaia_gets_no_typing_hint() -> None:
    finding = crossmatch((), (vsx_entry(0.5, 0.0),))
    assert finding.severity is Severity.FAIL
    assert "check the position you gave" not in (finding.reason or "")
    assert finding.metrics["sep_track_arcsec"] is None


def test_unresolved_target_with_match_still_fails() -> None:
    assert crossmatch((), (vsx_entry(0.5, 0.0),)).severity is Severity.FAIL


def test_pm_unknown_compares_with_the_gaia_position() -> None:
    two_parameter = gaia(1.5, 0.0, pmra=None)
    finding = crossmatch((two_parameter,), (vsx_entry(1.5, 15.5),))
    # 15.5" from the Gaia position, ~15.6" from the input: a WARN match.
    assert finding.severity is Severity.WARN
    assert finding.metrics["sep_gaia_arcsec"] == pytest.approx(15.5, abs=1e-3)
    assert finding.metrics["sep_track_arcsec"] is None
    assert finding.metrics["pm_mas_yr"] is None


def test_pm_unknown_without_match_is_warn() -> None:
    finding = crossmatch((gaia(1.0, 0.0, pmra=None),), ())
    assert finding.severity is Severity.WARN
    assert finding.summary == "no VSX match, target motion unknown"


# --- Stale data --------------------------------------------------------------


def test_stale_vsx_data_caps_pass_at_warn() -> None:
    finding = crossmatch((gaia(),), (), vsx_status=CacheStatus.STALE_OFFLINE)
    assert finding.severity is Severity.WARN
    assert "expired cache" in (finding.reason or "")


# --- Through audit(): the matched period reaches PERIOD_ALIAS ---------------


class Catalogs(EmptyOfflineCache):
    def __init__(self, entries: tuple[VsxEntry, ...]) -> None:
        super().__init__(CONFIG)
        self.entries = entries

    def gaia_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        return CatalogResult[GaiaSource](
            rows=(gaia(pmra=4.0, pmdec=-2.0),), record=record(Source.GAIA)
        )

    def vsx_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        return CatalogResult[VsxEntry](rows=self.entries, record=record(Source.VSX))


def test_audit_feeds_the_matched_period_to_period_alias() -> None:
    report = audit(
        RA,
        DEC,
        period_days=0.25,
        offline=True,
        now=NOW,
        services=Catalogs((vsx_entry(0.5, 0.0, period=0.5),)),
    )
    findings = {f.check_id: f for f in report.findings}
    assert report.input_summary.target.status is TargetStatus.RESOLVED
    assert findings[CheckId.VSX_CROSSMATCH].severity is Severity.FAIL
    alias = findings[CheckId.PERIOD_ALIAS]
    assert alias.severity is Severity.MANUAL_REVIEW
    assert alias.metrics["vsx_relation"] == "HALF"
    assert [c.source for c in report.citations] == [Source.GAIA, Source.VSX]
    assert (
        report.to_json()
        == audit(
            RA,
            DEC,
            period_days=0.25,
            offline=True,
            now=NOW,
            services=Catalogs((vsx_entry(0.5, 0.0, period=0.5),)),
        ).to_json()
    )
