"""Proper-motion propagation and tracks (SPEC 3.2, TP-13).

All epochs are ``astropy.time.Time`` with an explicit scale: Gaia
``ref_epoch`` and track epochs are Julian years in TCB, the input epoch is
MJD in UTC. Propagation is ``SkyCoord.apply_space_motion`` with the row's
proper motion, its parallax when positive, and no radial velocity.

Without a usable parallax (missing or non-positive) astropy, through ERFA,
assumes a large distance and warns "distance overridden"; that is the
intended behaviour here, so only that warning is silenced (by message, to
avoid importing ``erfa`` directly).

Tracks are sampled positions; distances to a track are measured in the
gnomonic tangent plane at the track's catalog position, which is accurate for
tracks spanning arcminutes (SPEC 3.2).
"""

from __future__ import annotations

import math
import warnings
from collections.abc import Sequence
from dataclasses import dataclass

import astropy.units as u
from astropy.coordinates import Distance, SkyCoord
from astropy.time import Time

from varstar_preflight.models import GaiaSource

ARCSEC_PER_RAD = math.degrees(1.0) * 3600.0
# Track vertices. Gaia-era tracks are straight lines in the tangent plane to
# far better than a milliarcsecond, so a coarse polyline is exact enough.
TRACK_SAMPLES = 17


def input_epoch(mjd_utc: float) -> Time:
    return Time(mjd_utc, format="mjd", scale="utc")


def jyear_tcb(jyear: float) -> Time:
    """A Julian-year epoch on the TCB scale (Gaia ``ref_epoch``, track ends)."""
    return Time(jyear, format="jyear", scale="tcb")


def has_proper_motion(source: GaiaSource) -> bool:
    return source.pmra_mas_yr is not None and source.pmdec_mas_yr is not None


def total_pm_mas_yr(source: GaiaSource) -> float | None:
    if source.pmra_mas_yr is None or source.pmdec_mas_yr is None:
        return None
    return math.hypot(source.pmra_mas_yr, source.pmdec_mas_yr)


def _usable_parallax(source: GaiaSource) -> bool:
    return source.parallax_mas is not None and source.parallax_mas > 0.0


def _moving(sources: Sequence[GaiaSource]) -> SkyCoord:
    """One array ``SkyCoord``; all sources with or all without parallax."""
    for source in sources:
        if not has_proper_motion(source):
            raise ValueError(f"Gaia {source.source_id} has no proper motion")
    with_distance = {_usable_parallax(source) for source in sources}
    if len(with_distance) != 1:
        raise ValueError("sources must all have, or all lack, a usable parallax")
    distance = (
        Distance(parallax=[s.parallax_mas for s in sources] * u.mas)
        if with_distance == {True}
        else None
    )
    return SkyCoord(
        ra=[s.ra_deg for s in sources] * u.deg,
        dec=[s.dec_deg for s in sources] * u.deg,
        pm_ra_cosdec=[s.pmra_mas_yr for s in sources] * u.mas / u.yr,
        pm_dec=[s.pmdec_mas_yr for s in sources] * u.mas / u.yr,
        distance=distance,
        obstime=Time([s.ref_epoch_jyear for s in sources], format="jyear", scale="tcb"),
        frame="icrs",
    )


def _apply(coord: SkyCoord, epoch: Time) -> SkyCoord:
    if not isinstance(epoch, Time):
        raise TypeError("epoch must be an astropy Time")
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*distance overridden.*")
        moved: SkyCoord = coord.apply_space_motion(new_obstime=epoch)
    return moved


def propagate_all(
    sources: Sequence[GaiaSource], epoch: Time
) -> tuple[tuple[float, float], ...]:
    """``(ra_deg, dec_deg)`` of each source at ``epoch``, in input order.

    Batched: one astropy call for the sources with a usable parallax and one
    for the rest. Raises ``ValueError`` for a 2-parameter source.
    """
    positions: dict[int, tuple[float, float]] = {}
    for with_parallax in (True, False):
        group = [
            (i, s)
            for i, s in enumerate(sources)
            if _usable_parallax(s) is with_parallax
        ]
        if not group:
            continue
        moved = _apply(_moving([s for _, s in group]), epoch)
        ras, decs = moved.ra.deg.tolist(), moved.dec.deg.tolist()
        for (i, _), ra, dec in zip(group, ras, decs, strict=True):
            positions[i] = (float(ra), float(dec))
    return tuple(positions[i] for i in range(len(sources)))


def propagate(source: GaiaSource, epoch: Time) -> tuple[float, float]:
    """``(ra_deg, dec_deg)`` of one source with proper motion at ``epoch``."""
    return propagate_all((source,), epoch)[0]


def separation_arcsec(
    ra1_deg: float, dec1_deg: float, ra2_deg: float, dec2_deg: float
) -> float:
    """Great-circle separation (Vincenty formula, stable at all distances)."""
    a1, d1 = math.radians(ra1_deg), math.radians(dec1_deg)
    a2, d2 = math.radians(ra2_deg), math.radians(dec2_deg)
    da = a2 - a1
    x = math.cos(d1) * math.sin(d2) - math.sin(d1) * math.cos(d2) * math.cos(da)
    y = math.cos(d2) * math.sin(da)
    z = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(da)
    return math.degrees(math.atan2(math.hypot(x, y), z)) * 3600.0


def tangent_offsets_arcsec(
    center_ra_deg: float, center_dec_deg: float, ra_deg: float, dec_deg: float
) -> tuple[float, float]:
    """Gnomonic ``(xi, eta)`` of a position about ``center``, in arcsec.

    Raises ``ValueError`` for a position 90 degrees or more from the center.
    """
    a0, d0 = math.radians(center_ra_deg), math.radians(center_dec_deg)
    a, d = math.radians(ra_deg), math.radians(dec_deg)
    cos_c = math.sin(d0) * math.sin(d) + math.cos(d0) * math.cos(d) * math.cos(a - a0)
    if cos_c <= 0.0:
        raise ValueError("position is not on the tangent plane's hemisphere")
    xi = math.cos(d) * math.sin(a - a0) / cos_c
    eta = (
        math.cos(d0) * math.sin(d) - math.sin(d0) * math.cos(d) * math.cos(a - a0)
    ) / cos_c
    return xi * ARCSEC_PER_RAD, eta * ARCSEC_PER_RAD


@dataclass(frozen=True)
class Track:
    """Positions of one source over a range of epochs (Julian years, TCB).

    ``center_*`` is the source's catalog position, the tangent point. A
    source without motion has a single vertex.
    """

    center_ra_deg: float
    center_dec_deg: float
    epochs_jyear: tuple[float, ...]
    ra_deg: tuple[float, ...]
    dec_deg: tuple[float, ...]


def pm_track(source: GaiaSource, start_jyear: float, end_jyear: float) -> Track:
    """Proper-motion track from ``start`` to ``end`` (Julian years, TCB).

    Raises ``ValueError`` if ``start > end`` or the source has no proper motion.
    """
    if start_jyear > end_jyear:
        raise ValueError(f"track range is empty: start {start_jyear} > end {end_jyear}")
    coord = _moving([source])
    epochs: tuple[float, ...]
    if source.pmra_mas_yr == 0.0 and source.pmdec_mas_yr == 0.0:
        epochs = (end_jyear,)
    elif start_jyear == end_jyear:
        epochs = (start_jyear,)
    else:
        step = (end_jyear - start_jyear) / (TRACK_SAMPLES - 1)
        epochs = tuple(start_jyear + i * step for i in range(TRACK_SAMPLES - 1))
        epochs = (*epochs, end_jyear)
    moved = _apply(coord, Time(list(epochs), format="jyear", scale="tcb"))
    return Track(
        center_ra_deg=source.ra_deg,
        center_dec_deg=source.dec_deg,
        epochs_jyear=epochs,
        ra_deg=tuple(float(v) for v in moved.ra.deg.ravel().tolist()),
        dec_deg=tuple(float(v) for v in moved.dec.deg.ravel().tolist()),
    )


@dataclass(frozen=True)
class TrackDistance:
    sep_arcsec: float
    epoch_jyear: float


def distance_to_track(track: Track, ra_deg: float, dec_deg: float) -> TrackDistance:
    """Minimum tangent-plane distance from a position to the track polyline."""
    px, py = tangent_offsets_arcsec(
        track.center_ra_deg, track.center_dec_deg, ra_deg, dec_deg
    )
    vertices = [
        tangent_offsets_arcsec(track.center_ra_deg, track.center_dec_deg, ra, dec)
        for ra, dec in zip(track.ra_deg, track.dec_deg, strict=True)
    ]
    if len(vertices) == 1:
        (vx, vy) = vertices[0]
        return TrackDistance(math.hypot(px - vx, py - vy), track.epochs_jyear[0])
    best: TrackDistance | None = None
    for i in range(len(vertices) - 1):
        (ax, ay), (bx, by) = vertices[i], vertices[i + 1]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0.0 else ((px - ax) * dx + (py - ay) * dy) / length2
        t = min(1.0, max(0.0, t))
        sep = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
        e0, e1 = track.epochs_jyear[i], track.epochs_jyear[i + 1]
        if best is None or sep < best.sep_arcsec:
            best = TrackDistance(sep, e0 + t * (e1 - e0))
    assert best is not None  # at least one segment
    return best


def max_distance_to_track_arcsec(track: Track, ra_deg: float, dec_deg: float) -> float:
    """Largest distance from a position to the track (attained at a vertex)."""
    return max(
        separation_arcsec(ra_deg, dec_deg, ra, dec)
        for ra, dec in zip(track.ra_deg, track.dec_deg, strict=True)
    )
