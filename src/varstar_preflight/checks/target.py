"""Target resolution (SPEC 3.2): the Gaia query cone and the target choice.

The cone radius is computed before any rows exist; ``resolve_target`` then
compares every returned source with the input position at the input epoch
(sources with proper motion are propagated there; 2-parameter sources are
compared at their catalog position) and decides the target status.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from varstar_preflight.checks.astrometry import (
    has_proper_motion,
    input_epoch,
    propagate_all,
    separation_arcsec,
)
from varstar_preflight.config import Config
from varstar_preflight.models import (
    J2000_MJD_UTC,
    GaiaRelease,
    GaiaSource,
    TargetStatus,
    TargetSummary,
)

THRESHOLD_KEYS = (
    "max_pm_mas_yr",
    "target_ambiguity_arcsec",
    "target_match_radius_arcsec",
    "target_query_radius_cap_arcsec",
    "unknown_pm_note_mas_yr",
)

DAYS_PER_JULIAN_YEAR = 365.25


def mjd_to_jyear(mjd: float) -> float:
    """Julian epoch of an MJD, ignoring the time scale.

    Good to about a minute (TT-UTC and TCB-TT offsets are ignored), far below
    what the query radius needs: 10.5 arcsec/yr moves 0.00002 arcsec per minute.
    Propagation converts time scales properly (``checks.astrometry``).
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


@dataclass(frozen=True)
class Candidate:
    """A Gaia source compared with the input at the input epoch."""

    source: GaiaSource
    ra_deg: float
    dec_deg: float
    sep_arcsec: float
    propagated: bool


@dataclass(frozen=True)
class TargetResolution:
    """Outcome of target resolution (SPEC 3.2).

    ``target`` is the chosen candidate for ``RESOLVED`` and ``PM_UNKNOWN``
    and ``None`` otherwise. ``candidates`` are all sources within
    ``target_match_radius_arcsec``, nearest first. ``possible_drift`` is set
    only for ``NONE``: the nearest source without proper motion that could be
    the target, had it moved since the input epoch. It is named in the note
    and never changes the outcome.
    """

    status: TargetStatus
    target: Candidate | None
    candidates: tuple[Candidate, ...]
    possible_drift: Candidate | None = None

    @property
    def summary(self) -> TargetSummary:
        source_id = None if self.target is None else self.target.source.source_id
        return TargetSummary(status=self.status, source_id=source_id)

    def note(self, config: Config) -> str:
        """One clause for finding reasons."""
        match = config.target_match_radius_arcsec
        if self.status is TargetStatus.RESOLVED:
            assert self.target is not None
            return (
                f"target Gaia {self.target.source.source_id}, "
                f'{self.target.sep_arcsec:.2f}" from the input'
            )
        if self.status is TargetStatus.PM_UNKNOWN:
            assert self.target is not None
            return (
                f"target PM_UNKNOWN: nearest Gaia source "
                f"{self.target.source.source_id} has no proper motion"
            )
        if self.status is TargetStatus.AMBIGUOUS:
            ids = ", ".join(str(c.source.source_id) for c in self.candidates[:2])
            return (
                f"target AMBIGUOUS: Gaia {ids} both lie within "
                f'{config.target_ambiguity_arcsec}" of the input'
            )
        none = f'target NONE: no Gaia source within {match}" of the input'
        if self.possible_drift is None:
            return none
        return (
            f"{none}; Gaia {self.possible_drift.source.source_id}, "
            f'{self.possible_drift.sep_arcsec:.1f}" away, has no proper motion in '
            "Gaia, so it could not be moved to the input epoch: it may be this "
            "star if the star moves fast, so compare them yourself"
        )


def _nearest_first(candidate: Candidate) -> tuple[float, int]:
    return candidate.sep_arcsec, candidate.source.source_id


def _drift_limit_arcsec(
    source: GaiaSource, coord_epoch_mjd_utc: float, config: Config
) -> float:
    """How far from the input a source of unknown proper motion is worth naming."""
    years = abs(mjd_to_jyear(coord_epoch_mjd_utc) - source.ref_epoch_jyear)
    return (
        config.target_match_radius_arcsec
        + config.unknown_pm_note_mas_yr / 1000.0 * years
    )


def resolve_target(
    rows: Sequence[GaiaSource],
    ra_deg: float,
    dec_deg: float,
    coord_epoch_mjd_utc: float,
    config: Config,
) -> TargetResolution:
    """Choose the target among Gaia ``rows`` (SPEC 3.2).

    Ambiguity is judged after propagation: only sources whose position at
    the input epoch lies within ``target_ambiguity_arcsec`` of the input
    count, however wide the query cone was. Ties are broken by source_id so
    the result does not depend on row order.
    """
    moving = [source for source in rows if has_proper_motion(source)]
    moved = dict(
        zip(
            (source.source_id for source in moving),
            propagate_all(moving, input_epoch(coord_epoch_mjd_utc)),
            strict=True,
        )
    )
    candidates = []
    drifters = []
    for source in rows:
        ra, dec = moved.get(source.source_id, (source.ra_deg, source.dec_deg))
        sep = separation_arcsec(ra_deg, dec_deg, ra, dec)
        if sep <= config.target_match_radius_arcsec:
            propagated = source.source_id in moved
            candidates.append(Candidate(source, ra, dec, sep, propagated))
        elif source.source_id not in moved and sep <= _drift_limit_arcsec(
            source, coord_epoch_mjd_utc, config
        ):
            drifters.append(Candidate(source, ra, dec, sep, propagated=False))
    candidates.sort(key=_nearest_first)
    found = tuple(candidates)
    if not found:
        possible_drift = min(drifters, key=_nearest_first, default=None)
        return TargetResolution(TargetStatus.NONE, None, found, possible_drift)
    if len(found) > 1 and found[1].sep_arcsec <= config.target_ambiguity_arcsec:
        return TargetResolution(TargetStatus.AMBIGUOUS, None, found)
    nearest = found[0]
    if not nearest.propagated:
        return TargetResolution(TargetStatus.PM_UNKNOWN, nearest, found)
    return TargetResolution(TargetStatus.RESOLVED, nearest, found)
