"""Propagation, tracks and target resolution (TP-13; TESTING 2).

Tolerances are explicit per test. Sources are synthetic (small source_ids).
"""

from __future__ import annotations

import math

import pytest
from astropy.time import Time

from varstar_preflight.checks import astrometry
from varstar_preflight.checks.astrometry import (
    distance_to_track,
    input_epoch,
    jyear_tcb,
    max_distance_to_track_arcsec,
    pm_track,
    propagate,
    separation_arcsec,
    tangent_offsets_arcsec,
)
from varstar_preflight.checks.target import resolve_target
from varstar_preflight.config import load_config
from varstar_preflight.models import J2000_MJD_UTC, GaiaSource, TargetStatus

CONFIG = load_config(None)
MAS = 1e-3  # arcsec


def star(
    ra: float = 150.0,
    dec: float = 20.0,
    pmra: float | None = 0.0,
    pmdec: float | None = 0.0,
    *,
    source_id: int = 1,
    parallax: float | None = None,
    ref_epoch: float = 2016.0,
) -> GaiaSource:
    return GaiaSource(
        source_id=source_id,
        ra_deg=ra,
        dec_deg=dec,
        ref_epoch_jyear=ref_epoch,
        pmra_mas_yr=pmra,
        pmdec_mas_yr=None if pmra is None else pmdec,
        parallax_mas=parallax,
        phot_g_mean_mag=12.0,
    )


def sep(a: tuple[float, float], b: tuple[float, float]) -> float:
    return separation_arcsec(a[0], a[1], b[0], b[1])


# --- Propagation -------------------------------------------------------------


def test_zero_pm_is_identity() -> None:
    source = star()
    moved = propagate(source, input_epoch(J2000_MJD_UTC))
    assert sep(moved, (source.ra_deg, source.dec_deg)) < 0.01 * MAS


def test_zero_dt_is_identity() -> None:
    source = star(pmra=800.0, pmdec=-600.0)
    moved = propagate(source, jyear_tcb(2016.0))
    assert sep(moved, (source.ra_deg, source.dec_deg)) < 0.01 * MAS


def test_motion_matches_pm_times_dt() -> None:
    # 1000 mas/yr north for 16 Julian years: 16" (to 1 mas; the input epoch
    # is UTC, the ~1 minute scale offset moves the star 2e-3 mas).
    source = star(pmra=0.0, pmdec=1000.0)
    ra, dec = propagate(source, input_epoch(J2000_MJD_UTC))
    assert (source.dec_deg - dec) * 3600.0 == pytest.approx(16.0, abs=1 * MAS)
    assert abs(ra - source.ra_deg) * 3600.0 < 1 * MAS


def test_forward_then_back() -> None:
    # A true round trip carries the propagated proper motion along (its
    # components rotate on the sphere), so it uses the same astropy path as
    # propagate(). Within 0.01 mas.
    source = star(pmra=1200.0, pmdec=-700.0, parallax=50.0)
    there = astrometry._apply(astrometry._moving([source]), jyear_tcb(1990.0))
    back = astrometry._apply(there, jyear_tcb(2016.0))
    assert sep((back.ra.deg[0], back.dec.deg[0]), (150.0, 20.0)) < 0.01 * MAS
    assert sep((there.ra.deg[0], there.dec.deg[0]), (150.0, 20.0)) > 30.0


def test_parallax_hardly_matters_and_negative_parallax_is_ignored() -> None:
    epoch = input_epoch(J2000_MJD_UTC)
    plain = propagate(star(pmra=500.0, pmdec=500.0), epoch)
    near = propagate(star(pmra=500.0, pmdec=500.0, parallax=200.0), epoch)
    negative = propagate(star(pmra=500.0, pmdec=500.0, parallax=-0.4), epoch)
    assert sep(plain, near) < 0.01 * MAS
    assert negative == plain


def test_ra_wraps_through_zero() -> None:
    # 0.36"/yr east for 16 yr from RA 359.9999 deg (dec 0) ends past 0 deg.
    source = star(ra=359.9999, dec=0.0, pmra=360.0, pmdec=0.0)
    ra, dec = propagate(source, jyear_tcb(2032.0))
    assert 0.0 <= ra < 0.01
    assert sep((ra, dec), (source.ra_deg, source.dec_deg)) == pytest.approx(
        5.76, abs=1 * MAS
    )


def test_near_the_pole() -> None:
    source = star(ra=10.0, dec=89.9999, pmra=5000.0, pmdec=0.0)
    ra, dec = propagate(source, jyear_tcb(2000.0))
    assert -90.0 <= dec <= 90.0
    assert 0.0 <= ra < 360.0
    assert sep((ra, dec), (source.ra_deg, source.dec_deg)) == pytest.approx(
        80.0, abs=1 * MAS
    )


def test_batch_matches_one_at_a_time() -> None:
    sources = (
        star(pmra=300.0, pmdec=-50.0, parallax=20.0, source_id=1),
        star(151.0, 21.0, -80.0, 900.0, source_id=2),
        star(152.0, -5.0, 10.0, 10.0, parallax=-1.0, ref_epoch=2017.5, source_id=3),
        star(153.0, 60.0, 2000.0, 0.0, parallax=5.0, source_id=4),
    )
    epoch = input_epoch(J2000_MJD_UTC)
    batch = astrometry.propagate_all(sources, epoch)
    for source, position in zip(sources, batch, strict=True):
        assert sep(position, propagate(source, epoch)) < 1e-6 * MAS
    assert astrometry.propagate_all((), epoch) == ()


def test_vincenty_separation() -> None:
    assert separation_arcsec(10.0, 20.0, 10.0, 20.0) == 0.0
    assert separation_arcsec(0.0, 0.0, 180.0, 0.0) == pytest.approx(180 * 3600)
    assert separation_arcsec(359.9999, 0.0, 0.0001, 0.0) == pytest.approx(0.72)
    assert separation_arcsec(0.0, 90.0, 123.0, 90.0) == pytest.approx(0.0, abs=1e-9)


def test_two_parameter_source_cannot_be_propagated() -> None:
    with pytest.raises(ValueError, match="no proper motion"):
        propagate(star(pmra=None), jyear_tcb(2000.0))


def test_epoch_must_be_a_time() -> None:
    with pytest.raises(TypeError):
        propagate(star(pmra=1.0, pmdec=1.0), 2000.0)  # type: ignore[arg-type]


def test_epochs_carry_explicit_scales() -> None:
    assert input_epoch(51544.5).scale == "utc"
    assert jyear_tcb(2016.0).scale == "tcb"


# --- Tangent plane -----------------------------------------------------------


def test_tangent_offsets() -> None:
    assert tangent_offsets_arcsec(10.0, 20.0, 10.0, 20.0) == (0.0, 0.0)
    xi, eta = tangent_offsets_arcsec(10.0, 20.0, 10.0, 20.0 + 1 / 3600)
    assert (xi, eta) == pytest.approx((0.0, 1.0), abs=1e-6)
    xi, eta = tangent_offsets_arcsec(359.9999, 0.0, 0.0001, 0.0)
    assert xi == pytest.approx(0.72, abs=1e-6)
    with pytest.raises(ValueError):
        tangent_offsets_arcsec(0.0, 0.0, 180.0, 0.0)


# --- Tracks ------------------------------------------------------------------


def test_zero_pm_track_is_a_single_point() -> None:
    track = pm_track(star(), 1990.0, 2016.0)
    assert len(track.epochs_jyear) == 1
    assert 1990.0 <= track.epochs_jyear[0] <= 2016.0


def test_track_spans_the_range() -> None:
    track = pm_track(star(pmra=1000.0, pmdec=0.0), 1990.0, 2016.0)
    assert track.epochs_jyear[0] == 1990.0
    assert track.epochs_jyear[-1] == 2016.0
    end = (track.ra_deg[-1], track.dec_deg[-1])
    assert sep(end, (150.0, 20.0)) < 0.01 * MAS


def test_empty_track_range_is_rejected() -> None:
    with pytest.raises(ValueError, match="empty"):
        pm_track(star(pmra=1.0, pmdec=1.0), 2020.0, 2016.0)


@pytest.mark.parametrize(
    ("point", "pm"),
    [
        ((150.0 + 10 / 3600, 20.0 + 3 / 3600), (1000.0, -400.0)),
        ((150.0 - 2 / 3600, 20.0 + 9 / 3600), (-300.0, -350.0)),
        ((150.002, 19.999), (2500.0, 1500.0)),
        ((359.9995, 0.0005), (-120.0, 30.0)),
    ],
)
def test_min_distance_matches_brute_force(
    point: tuple[float, float],
    pm: tuple[float, float],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    base = (359.9999, 0.0) if point[0] > 359 else (150.0, 20.0)
    source = star(base[0], base[1], pm[0], pm[1])
    found = distance_to_track(pm_track(source, 1990.0, 2016.0), *point)
    # Brute force: exact great-circle distance to 2001 sampled positions.
    monkeypatch.setattr(astrometry, "TRACK_SAMPLES", 2001)
    dense = pm_track(source, 1990.0, 2016.0)
    brute = min(
        separation_arcsec(point[0], point[1], ra, dec)
        for ra, dec in zip(dense.ra_deg, dense.dec_deg, strict=True)
    )
    # Sampling 26 yr in 2000 steps can miss the minimum by up to
    # 0.5 * step * |pm| = 0.5 * 0.013 yr * 2.9"/yr ~ 19 mas; plane vs sphere
    # adds far less over arcseconds.
    assert found.sep_arcsec == pytest.approx(brute, abs=20 * MAS)
    assert found.sep_arcsec <= brute + 1 * MAS
    assert 1990.0 <= found.epoch_jyear <= 2016.0


def test_best_epoch_is_where_the_track_passes() -> None:
    # Star moving 1"/yr north, at the tangent point in 2016: it passed 10"
    # south... i.e. it was 10" south in 2006.
    source = star(pmra=0.0, pmdec=1000.0)
    found = distance_to_track(pm_track(source, 1990.0, 2016.0), 150.0, 20.0 - 10 / 3600)
    assert found.sep_arcsec == pytest.approx(0.0, abs=1 * MAS)
    assert found.epoch_jyear == pytest.approx(2006.0, abs=0.01)


def test_max_distance_to_track() -> None:
    source = star(pmra=0.0, pmdec=1000.0)
    track = pm_track(source, 1990.0, 2016.0)
    assert max_distance_to_track_arcsec(track, 150.0, 20.0) == pytest.approx(
        26.0, abs=1 * MAS
    )


# --- Target resolution -------------------------------------------------------

J2000 = J2000_MJD_UTC


def offset(
    ra: float, dec: float, east_arcsec: float, north_arcsec: float
) -> tuple[float, float]:
    return (
        ra + east_arcsec / 3600.0 / math.cos(math.radians(dec)),
        dec + north_arcsec / 3600.0,
    )


def test_no_rows_is_none() -> None:
    result = resolve_target((), 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.NONE
    assert result.summary.source_id is None


def test_source_outside_match_radius_is_none() -> None:
    ra, dec = offset(150.0, 20.0, 0.0, 3.0)
    result = resolve_target((star(ra, dec),), 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.NONE


def test_none_names_a_source_without_pm_that_may_have_drifted() -> None:
    # Limit at J2000: 2" + 0.5"/yr * 16 yr = 10".
    near, far = offset(150.0, 20.0, 0.0, -4.0), offset(150.0, 20.0, 6.0, 0.0)
    rows = (star(*far, pmra=None, source_id=12), star(*near, pmra=None, source_id=11))
    for ordered in (rows, rows[::-1]):
        result = resolve_target(ordered, 150.0, 20.0, J2000, CONFIG)
        assert result.status is TargetStatus.NONE
        assert result.summary.source_id is None
        assert result.candidates == ()
        assert 'Gaia 11, 4.0" away, has no proper motion' in result.note(CONFIG)


@pytest.mark.parametrize(
    ("north_arcsec", "pmra", "named"),
    [
        (9.9, None, True),
        (10.1, None, False),  # beyond the limit
        (4.0, 0.0, False),  # known not to move
    ],
)
def test_possible_drift_limit(
    north_arcsec: float, pmra: float | None, named: bool
) -> None:
    row = star(*offset(150.0, 20.0, 0.0, north_arcsec), pmra=pmra, source_id=11)
    result = resolve_target((row,), 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.NONE
    assert (result.possible_drift is not None) is named
    assert ("Gaia 11" in result.note(CONFIG)) is named


def test_no_drift_when_the_input_is_at_the_catalog_epoch() -> None:
    row = star(*offset(150.0, 20.0, 0.0, 3.0), pmra=None)
    epoch_2016 = Time(2016.0, format="jyear", scale="tcb").utc.mjd
    result = resolve_target((row,), 150.0, 20.0, epoch_2016, CONFIG)
    assert result.status is TargetStatus.NONE
    assert result.possible_drift is None


def test_possible_drift_is_not_named_when_a_target_is_found() -> None:
    drifter = star(*offset(150.0, 20.0, 0.0, 4.0), pmra=None, source_id=11)
    rows = (star(source_id=1), drifter)
    result = resolve_target(rows, 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.RESOLVED
    assert result.possible_drift is None


def test_high_pm_star_resolves_only_after_propagation() -> None:
    # Catalog position (2016) is 16" north of the J2000 input; 1"/yr north.
    ra, dec = offset(150.0, 20.0, 0.0, 16.0)
    neighbor_ra, neighbor_dec = offset(150.0, 20.0, 0.0, 15.5)
    rows = (
        star(ra, dec, 0.0, 1000.0, source_id=7),
        star(neighbor_ra, neighbor_dec, source_id=8),  # static, 15.5" away
    )
    result = resolve_target(rows, 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.RESOLVED
    assert result.summary.source_id == 7
    assert result.target is not None
    assert result.target.sep_arcsec < 0.01
    assert [c.source.source_id for c in result.candidates] == [7]


def test_two_sources_within_ambiguity_radius() -> None:
    a = offset(150.0, 20.0, 0.3, 0.0)
    b = offset(150.0, 20.0, -0.6, 0.0)
    rows = (star(*a, source_id=2), star(*b, source_id=3))
    result = resolve_target(rows, 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.AMBIGUOUS
    assert result.summary.source_id is None
    assert [c.source.source_id for c in result.candidates] == [2, 3]


def test_second_source_beyond_ambiguity_radius_is_resolved() -> None:
    a = offset(150.0, 20.0, 0.3, 0.0)
    b = offset(150.0, 20.0, -1.5, 0.0)
    rows = (star(*b, source_id=3), star(*a, source_id=2))
    result = resolve_target(rows, 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.RESOLVED
    assert result.summary.source_id == 2


def test_nearest_without_pm_is_pm_unknown() -> None:
    a = offset(150.0, 20.0, 0.2, 0.0)
    b = offset(150.0, 20.0, 1.5, 0.0)
    rows = (star(*a, pmra=None, source_id=4), star(*b, source_id=5))
    result = resolve_target(rows, 150.0, 20.0, J2000, CONFIG)
    assert result.status is TargetStatus.PM_UNKNOWN
    assert result.summary.source_id == 4


def test_ties_do_not_depend_on_row_order() -> None:
    a = offset(150.0, 20.0, 0.0, 1.5)
    b = offset(150.0, 20.0, 0.0, -1.5)
    first = resolve_target(
        (star(*a, source_id=9), star(*b, source_id=6)), 150.0, 20.0, J2000, CONFIG
    )
    second = resolve_target(
        (star(*b, source_id=6), star(*a, source_id=9)), 150.0, 20.0, J2000, CONFIG
    )
    assert first.summary == second.summary
    assert first.summary.source_id == 6


def test_input_epoch_is_used() -> None:
    # Same star; input given at its 2016 catalog epoch matches without motion.
    ra, dec = offset(150.0, 20.0, 0.0, 16.0)
    row = star(ra, dec, 0.0, 1000.0)
    epoch_2016 = Time(2016.0, format="jyear", scale="tcb").utc.mjd
    assert resolve_target((row,), ra, dec, epoch_2016, CONFIG).status is (
        TargetStatus.RESOLVED
    )
    assert resolve_target((row,), ra, dec, J2000, CONFIG).status is TargetStatus.NONE
