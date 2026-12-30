"""PSF_CONTAMINATION (TP-15, SPEC 3.2 #2) on synthetic Gaia rows.

Positions are offsets in arcsec from a fixed input at J2000 (so a resolved
target with zero proper motion sits where its catalog position says);
identifiers are small invented source_ids.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any

import pytest

from tests.fakes import EmptyOfflineCache
from varstar_preflight import audit
from varstar_preflight.checks import target
from varstar_preflight.checks.psf_contamination import (
    check_psf_contamination,
    flux_ratio,
    plan_psf_query,
    required_fractional_variation,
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
    ReasonCode,
    Severity,
    Source,
    SourceRecord,
    Unavailable,
)

CONFIG = load_config(None)
NOW = datetime(2026, 12, 1, tzinfo=UTC)
RA, DEC = 150.0, 20.0
RADIUS = 10.0
TARGET_ID = 1
UNSET = object()
# J2016.0 (TCB ~ UTC here), Gaia DR3's ref_epoch: the target cone is then only
# target_match_radius_arcsec wide, so a PSF circle needs its own query.
MJD_2016 = 57388.5


def star(
    east: float,
    north: float,
    *,
    source_id: int,
    g: float | None,
    pm: bool = True,
) -> GaiaSource:
    return GaiaSource(
        source_id=source_id,
        ra_deg=RA + east / 3600.0 / math.cos(math.radians(DEC)),
        dec_deg=DEC + north / 3600.0,
        ref_epoch_jyear=2016.0,
        pmra_mas_yr=0.0 if pm else None,
        pmdec_mas_yr=0.0 if pm else None,
        parallax_mas=None,
        phot_g_mean_mag=g,
    )


def the_target(g: float | None = 14.0, *, pm: bool = True) -> GaiaSource:
    return star(0.3, 0.0, source_id=TARGET_ID, g=g, pm=pm)


def record(status: CacheStatus = CacheStatus.FETCHED) -> SourceRecord:
    return SourceRecord(
        source=Source.GAIA,
        release_or_snapshot="gaiadr3",
        query_timestamp_utc=NOW,
        cache_status=status,
        attempts=1,
        parameters={},
    )


def psf(
    rows: tuple[GaiaSource, ...],
    *,
    amplitude: tuple[float, str] | None = None,
    status: CacheStatus = CacheStatus.FETCHED,
    target_status: CacheStatus = CacheStatus.FETCHED,
    aperture: float = RADIUS,
) -> Finding:
    resolution = target.resolve_target(rows, RA, DEC, J2000_MJD_UTC, CONFIG)
    return check_psf_contamination(
        query=plan_psf_query(resolution, RA, DEC, RADIUS),
        aperture_arcsec=aperture,
        rows=rows,
        target_status=resolution.status,
        target_note=f"target {resolution.status}",
        amplitude=amplitude,
        record=record(status),
        target_record=record(target_status),
        thresholds={},
        config=CONFIG,
    )


def test_flux_ratio_of_equal_and_fainter_stars() -> None:
    assert flux_ratio(14.0, 14.0) == pytest.approx(1.0)
    assert flux_ratio(16.5, 14.0) == pytest.approx(0.1)


# --- Resolved target ---------------------------------------------------------


def test_no_neighbors_is_pass_with_zero_total() -> None:
    finding = psf((the_target(),))
    assert finding.severity is Severity.PASS
    assert finding.metrics == {
        "n_neighbors": 0,
        "flux_ratio_total": 0,
        "flux_ratio_aperture": 0,
        "flux_ratio_brightest": None,
        "delta_mag_brightest": None,
        "required_neighbor_fractional_variation": None,
    }


def test_faint_neighbor_is_pass() -> None:
    finding = psf((the_target(), star(5.0, 0.0, source_id=2, g=19.0)))
    assert finding.severity is Severity.PASS
    assert finding.metrics["n_neighbors"] == 1
    assert finding.metrics["delta_mag_brightest"] == pytest.approx(5.0)


def test_summed_ratio_at_warn_threshold_is_warn() -> None:
    finding = psf((the_target(), star(5.0, 0.0, source_id=2, g=16.5)))
    assert finding.severity is Severity.WARN
    assert finding.metrics["flux_ratio_total"] == pytest.approx(0.1)


def test_many_faint_neighbors_sum_to_fail() -> None:
    """Each neighbor alone is below WARN; together they match the target."""
    faint = tuple(
        star(8.0 * math.cos(k), 8.0 * math.sin(k), source_id=10 + k, g=17.5)
        for k in range(26)
    )
    finding = psf((the_target(), *faint))
    assert flux_ratio(17.5, 14.0) < CONFIG.flux_ratio_warn
    assert finding.severity is Severity.FAIL
    assert finding.metrics["n_neighbors"] == 26
    assert finding.metrics["flux_ratio_total"] >= 1.0
    assert finding.metrics["flux_ratio_brightest"] == pytest.approx(
        flux_ratio(17.5, 14.0)
    )


def test_radius_is_inclusive_and_centred_on_the_target() -> None:
    """The target sits 0.3" east of the input; the circle follows it."""
    inside = star(10.3, 0.0, source_id=2, g=14.0)
    outside = star(-9.8, 0.0, source_id=3, g=14.0)
    finding = psf((the_target(), inside, outside))
    assert finding.metrics["n_neighbors"] == 1
    assert finding.severity is Severity.FAIL


def test_brightest_neighbor_ties_break_by_source_id() -> None:
    rows = (
        the_target(),
        star(4.0, 0.0, source_id=7, g=15.0),
        star(-4.0, 0.0, source_id=5, g=15.0),
    )
    assert "Gaia 5 " in (psf(rows, amplitude=(0.5, "V")).reason or "")


# --- Survey aperture (TP-67) ---------------------------------------------------


def test_bright_neighbor_outside_the_aperture_only_warns() -> None:
    rows = (the_target(), star(8.0, 0.0, source_id=2, g=11.5))
    finding = psf(rows, aperture=6.0)
    assert finding.severity is Severity.WARN
    assert finding.metrics["flux_ratio_total"] == pytest.approx(10.0)
    assert finding.metrics["flux_ratio_aperture"] == 0
    assert "within 6.0\", the survey's aperture" in (finding.reason or "")


def test_aperture_is_inclusive() -> None:
    """The target sits 0.3" east, so the neighbor is just inside 6"."""
    rows = (the_target(), star(6.2999, 0.0, source_id=2, g=14.0))
    assert psf(rows, aperture=6.0).severity is Severity.FAIL


def test_only_the_flux_inside_the_aperture_counts_toward_fail() -> None:
    """Together the two outshine the target; the inner one alone does not."""
    rows = (
        the_target(),
        star(4.0, 0.0, source_id=2, g=14.5),
        star(8.0, 0.0, source_id=3, g=14.5),
    )
    assert psf(rows).severity is Severity.FAIL
    finding = psf(rows, aperture=6.0)
    assert finding.severity is Severity.WARN
    assert finding.metrics["flux_ratio_aperture"] == pytest.approx(
        flux_ratio(14.5, 14.0)
    )


def test_missing_g_makes_the_aperture_sum_unknown() -> None:
    rows = (the_target(), star(8.0, 0.0, source_id=2, g=None))
    finding = psf(rows, aperture=6.0)
    assert finding.severity is Severity.MANUAL_REVIEW
    assert finding.metrics["flux_ratio_aperture"] is None


# --- Could a neighbor be the variable? ---------------------------------------


def test_required_fractional_variation_formula() -> None:
    # A = 0.5 mag removes 1 - 10^-0.2 = 36.9% of the blend.
    value = required_fractional_variation(0.5, 0.25, 0.25)
    assert value == pytest.approx((1 - 10**-0.2) * 1.25 / 0.25)


def test_neighbor_that_could_be_the_variable_is_warn() -> None:
    """The ratio alone passes, but a 0.02 mag amplitude is easy for it."""
    rows = (the_target(), star(5.0, 0.0, source_id=2, g=17.25))
    finding = psf(rows, amplitude=(0.02, "V"))
    r = flux_ratio(17.25, 14.0)
    assert r < CONFIG.flux_ratio_warn
    assert finding.severity is Severity.WARN
    assert finding.metrics["required_neighbor_fractional_variation"] == (
        pytest.approx(required_fractional_variation(0.02, r, r))
    )
    assert "in V" in (finding.reason or "")


def test_large_amplitude_rules_out_a_faint_neighbor() -> None:
    rows = (the_target(), star(5.0, 0.0, source_id=2, g=19.0))
    finding = psf(rows, amplitude=(1.0, "V"))
    assert finding.severity is Severity.PASS
    assert finding.metrics["required_neighbor_fractional_variation"] > 1.0


# --- Missing G ---------------------------------------------------------------


def test_target_without_g_needs_manual_review() -> None:
    finding = psf((the_target(g=None), star(5.0, 0.0, source_id=2, g=15.0)))
    assert finding.severity is Severity.MANUAL_REVIEW
    assert finding.metrics["n_neighbors"] == 1
    assert finding.metrics["flux_ratio_total"] is None
    assert finding.metrics["delta_mag_brightest"] is None


def test_neighbor_without_g_needs_manual_review() -> None:
    rows = (the_target(), star(5.0, 0.0, source_id=2, g=None))
    finding = psf(rows, amplitude=(0.5, "V"))
    assert finding.severity is Severity.MANUAL_REVIEW
    assert finding.metrics["flux_ratio_total"] is None
    assert finding.metrics["required_neighbor_fractional_variation"] is None


def test_known_neighbors_already_failing_stay_fail() -> None:
    """Unknown flux only adds to a total that is already too high."""
    rows = (
        the_target(),
        star(5.0, 0.0, source_id=2, g=13.0),
        star(-5.0, 0.0, source_id=3, g=None),
    )
    finding = psf(rows)
    assert finding.severity is Severity.FAIL
    assert "lower bound" in (finding.reason or "")


# --- Target not resolved -----------------------------------------------------


def test_pm_unknown_target_is_never_pass() -> None:
    finding = psf((the_target(pm=False),))
    assert finding.severity is Severity.MANUAL_REVIEW
    assert finding.metrics["n_neighbors"] == 0


def test_no_target_counts_every_source_around_the_input() -> None:
    rows = (star(5.0, 0.0, source_id=2, g=14.0),)
    finding = psf(rows)
    assert finding.severity is Severity.MANUAL_REVIEW
    assert finding.metrics["n_neighbors"] == 1
    assert finding.metrics["flux_ratio_total"] is None


# --- Stale data --------------------------------------------------------------


@pytest.mark.parametrize("which", ["record", "target_record"])
def test_stale_gaia_caps_pass_at_warn(which: str) -> None:
    stale = {
        "status" if which == "record" else "target_status": CacheStatus.STALE_OFFLINE
    }
    finding = psf((the_target(),), **stale)
    assert finding.severity is Severity.WARN
    assert "expired cache" in (finding.reason or "")


# --- Wiring in audit() -------------------------------------------------------


class GaiaField(EmptyOfflineCache):
    """Serves ``rows`` to every Gaia cone and remembers each query, or
    answers the second query with ``second``."""

    def __init__(self, rows: tuple[GaiaSource, ...], second: Any = UNSET) -> None:
        super().__init__(CONFIG)
        self.rows = rows
        self.second = second
        self.queries: list[dict[str, Any]] = []

    def gaia_cone(self, context: QueryContext, **kwargs: Any) -> Any:
        self.queries.append(kwargs)
        if len(self.queries) > 1 and self.second is not UNSET:
            return self.second
        return CatalogResult[GaiaSource](rows=self.rows, record=record())


def audit_psf(services: GaiaField, **kwargs: Any) -> Finding:
    report = audit(
        RA,
        DEC,
        coord_epoch_mjd_utc=MJD_2016,
        offline=True,
        now=NOW,
        services=services,
        **kwargs,
    )
    return next(f for f in report.findings if f.check_id is CheckId.PSF_CONTAMINATION)


def test_neighbor_query_is_centred_on_the_target() -> None:
    services = GaiaField((the_target(), star(5.0, 0.0, source_id=2, g=16.5)))
    finding = audit_psf(services, survey="ATLAS")
    assert finding.severity is Severity.WARN
    assert len(services.queries) == 2
    second = services.queries[1]
    assert second["radius_arcsec"] == CONFIG.psf_radius_arcsec.get("ATLAS")
    assert (second["ra_deg"], second["dec_deg"]) == (
        the_target().ra_deg,
        the_target().dec_deg,
    )


def test_survey_aperture_comes_from_config_and_is_recorded() -> None:
    """An equal star 7.5" away is inside ATLAS's 8" but not its 7"."""
    services = GaiaField((the_target(), star(7.8, 0.0, source_id=2, g=14.0)))
    finding = audit_psf(services, survey="ATLAS")
    assert finding.severity is Severity.WARN
    assert finding.provenance.thresholds["aperture_radius_arcsec.ATLAS"] == 7.0


def test_own_radius_is_the_aperture() -> None:
    services = GaiaField((the_target(), star(7.8, 0.0, source_id=2, g=14.0)))
    assert audit_psf(services, radius_arcsec=8.0).severity is Severity.FAIL


def test_target_cone_rows_are_reused_when_they_cover_the_circle() -> None:
    """0.3" target offset + 0.5" radius fits in the 2" target cone."""
    services = GaiaField((the_target(),))
    finding = audit_psf(services, radius_arcsec=0.5)
    assert finding.severity is Severity.PASS
    assert len(services.queries) == 1
    assert services.queries[0]["radius_arcsec"] == pytest.approx(
        CONFIG.target_match_radius_arcsec, abs=0.01
    )


def test_failed_neighbor_query_is_not_checked_with_its_reason() -> None:
    failed = Unavailable(
        reason_code=ReasonCode.TIMEOUT,
        reason="Gaia timed out",
        record=record(CacheStatus.MISS),
    )
    finding = audit_psf(GaiaField((the_target(),), second=failed), survey="TESS")
    assert finding.severity is Severity.NOT_CHECKED
    assert finding.reason_code is ReasonCode.TIMEOUT
