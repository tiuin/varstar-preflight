"""Target resolution (SPEC 3.2): the Gaia query cone.

Slice 1 computes only the query radius. Choosing the target from Gaia rows
(propagation, ambiguity) lands with TP-13.
"""

from __future__ import annotations

from dataclasses import dataclass

from varstar_preflight.config import Config
from varstar_preflight.models import J2000_MJD_UTC, GaiaRelease

THRESHOLD_KEYS = (
    "max_pm_mas_yr",
    "target_ambiguity_arcsec",
    "target_match_radius_arcsec",
    "target_query_radius_cap_arcsec",
)

DAYS_PER_JULIAN_YEAR = 365.25


def mjd_to_jyear(mjd: float) -> float:
    """Julian epoch of an MJD, ignoring the time scale.

    Good to about a minute (TT-UTC and TCB-TT offsets are ignored), far below
    what the query radius needs: 10.5 arcsec/yr moves 0.00002 arcsec per minute.
    TP-13 converts time scales properly for propagation.
    """
    return 2000.0 + (mjd - J2000_MJD_UTC) / DAYS_PER_JULIAN_YEAR


@dataclass(frozen=True)
class TargetCone:
    """Radius of the Gaia target query.

    ``missable_pm_mas_yr`` is set when the cap binds: a target moving faster
    than this could lie outside the cone.
    """

    radius_arcsec: float
    missable_pm_mas_yr: float | None


def target_cone(
    coord_epoch_mjd_utc: float, release: GaiaRelease, config: Config
) -> TargetCone:
    """``target_match_radius + max_pm * |coord_epoch - ref_epoch|``, capped."""
    years = abs(
        mjd_to_jyear(coord_epoch_mjd_utc)
        - config.gaia_ref_epoch_jyear.get(release.value)
    )
    match = config.target_match_radius_arcsec
    cap = config.target_query_radius_cap_arcsec
    radius = match + config.max_pm_mas_yr / 1000.0 * years
    if radius <= cap:
        return TargetCone(radius_arcsec=radius, missable_pm_mas_yr=None)
    # years > 0 here, because radius > cap >= match.
    return TargetCone(
        radius_arcsec=cap, missable_pm_mas_yr=(cap - match) / years * 1000.0
    )


def threshold_keys(release: GaiaRelease) -> tuple[str, ...]:
    return tuple(sorted((*THRESHOLD_KEYS, f"gaia_ref_epoch_jyear.{release.value}")))
