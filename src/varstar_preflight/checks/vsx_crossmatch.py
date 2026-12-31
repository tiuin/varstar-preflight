"""VSX_CROSSMATCH: is the candidate already in VSX? (SPEC 3.2 #1, TP-14).

VSX positions have no recorded epoch, so a resolved target is compared with
every VSX entry both at the raw input position and along its proper-motion
track over ``vsx_track_epoch_range_jyear``. ``plan_vsx_query`` sizes the one
VSX cone (centred on the raw input) so it covers the track; ``check_vsx_crossmatch``
turns the returned entries into the finding.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from varstar_preflight.checks.astrometry import (
    Track,
    distance_to_track,
    max_distance_to_track_arcsec,
    pm_track,
    separation_arcsec,
    total_pm_mas_yr,
)
from varstar_preflight.checks.target import TargetResolution
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CatalogResult,
    CheckId,
    Finding,
    GaiaSource,
    ParameterValue,
    Provenance,
    Severity,
    SourceRecord,
    TargetStatus,
    VsxEntry,
    stale_capped,
)

THRESHOLD_KEYS = (
    "high_pm_mas_yr",
    "vsx_fail_arcsec",
    "vsx_search_radius_arcsec",
    "vsx_track_epoch_range_jyear.end",
    "vsx_track_epoch_range_jyear.start",
    "vsx_warn_arcsec",
)

# VSX period limit flags (catalog ReadMe note 3): a lower or upper limit, or
# the mean cycle of a U Gem star or recurrent nova. Such a value is not a
# period that aliases can be tested against.
PERIOD_LIMIT_FLAGS = frozenset({"<", ">", "("})
VARIABILITY_FLAG_NOTES = {
    1: "suspected variable",
    2: "flagged in VSX as constant or non-existing",
    3: "flagged in VSX as a possible duplicate",
}


@dataclass(frozen=True)
class VsxQuery:
    """The VSX cone and what entries are compared with besides the input.

    ``track`` exists for a ``RESOLVED`` target; ``gaia_position`` is the
    catalog position of a ``PM_UNKNOWN`` target (no motion to propagate).
    """

    radius_arcsec: float
    target: GaiaSource | None
    track: Track | None
    gaia_position: tuple[float, float] | None


def plan_vsx_query(
    resolution: TargetResolution | None, ra_deg: float, dec_deg: float, config: Config
) -> VsxQuery:
    """``vsx_search_radius_arcsec`` plus the largest distance from the input to
    whatever the entries are compared with (SPEC 3.2 #1)."""
    base = config.vsx_search_radius_arcsec
    candidate = None if resolution is None else resolution.target
    if candidate is None or resolution is None:
        return VsxQuery(base, None, None, None)
    source = candidate.source
    if resolution.status is TargetStatus.RESOLVED:
        epochs = config.vsx_track_epoch_range_jyear
        end = source.ref_epoch_jyear if epochs.end is None else epochs.end
        track = pm_track(source, epochs.start, end)
        extra = max_distance_to_track_arcsec(track, ra_deg, dec_deg)
        return VsxQuery(base + extra, source, track, None)
    position = (source.ra_deg, source.dec_deg)
    extra = separation_arcsec(ra_deg, dec_deg, *position)
    return VsxQuery(base + extra, source, None, position)


@dataclass(frozen=True)
class EntryDistance:
    entry: VsxEntry
    sep_raw_arcsec: float
    sep_track_arcsec: float | None
    best_match_epoch_jyear: float | None
    sep_gaia_arcsec: float | None

    @property
    def nearest_arcsec(self) -> float:
        """``s`` of SPEC 3.2 #1: the smallest of the available separations."""
        return min(
            value
            for value in (
                self.sep_raw_arcsec,
                self.sep_track_arcsec,
                self.sep_gaia_arcsec,
            )
            if value is not None
        )


def entry_distances(
    entries: Iterable[VsxEntry], ra_deg: float, dec_deg: float, query: VsxQuery
) -> tuple[EntryDistance, ...]:
    """Every entry's separations, nearest first (ties by OID)."""
    found = []
    for entry in entries:
        sep_track = best_epoch = sep_gaia = None
        if query.track is not None:
            along = distance_to_track(query.track, entry.ra_deg, entry.dec_deg)
            sep_track, best_epoch = along.sep_arcsec, along.epoch_jyear
        if query.gaia_position is not None:
            sep_gaia = separation_arcsec(
                entry.ra_deg, entry.dec_deg, *query.gaia_position
            )
        found.append(
            EntryDistance(
                entry=entry,
                sep_raw_arcsec=separation_arcsec(
                    ra_deg, dec_deg, entry.ra_deg, entry.dec_deg
                ),
                sep_track_arcsec=sep_track,
                best_match_epoch_jyear=best_epoch,
                sep_gaia_arcsec=sep_gaia,
            )
        )
    return tuple(sorted(found, key=lambda d: (d.nearest_arcsec, d.entry.oid)))


def usable_period(entry: VsxEntry) -> float | None:
    """The catalog period, unless it is a limit or a mean cycle."""
    if entry.period_limit_flag in PERIOD_LIMIT_FLAGS:
        return None
    return entry.period_days


def check_vsx_crossmatch(
    *,
    ra_deg: float,
    dec_deg: float,
    target_status: TargetStatus,
    target_note: str,
    query: VsxQuery,
    vsx: CatalogResult[VsxEntry],
    records: Iterable[SourceRecord],
    thresholds: Mapping[str, ParameterValue],
    config: Config,
) -> Finding:
    """The finding for VSX entries returned by the planned query."""
    warn_r, fail_r = config.vsx_warn_arcsec, config.vsx_fail_arcsec
    distances = entry_distances(vsx.rows, ra_deg, dec_deg, query)
    nearest = distances[0] if distances else None
    matched = nearest if nearest and nearest.nearest_arcsec <= warn_r else None
    provenance = Provenance(
        thresholds=thresholds,
        sources=tuple(sorted(records, key=lambda r: r.source.value)),
    )
    release = vsx.record.release_or_snapshot
    if vsx.record.host is not None:
        release += f" at {vsx.record.host}"

    reasons: list[str] = []
    if matched is not None:
        s = matched.nearest_arcsec
        if s <= fail_r:
            severity, summary = Severity.FAIL, "likely already in VSX"
        else:
            severity, summary = Severity.WARN, "possibly already in VSX"
        entry = matched.entry
        reasons.append(
            f'VSX entry {entry.name} (OID {entry.oid}) lies {s:.2f}" from the '
            f'{_where(matched)} (FAIL at <= {fail_r}", WARN at <= {warn_r}"); '
            "a match is strong evidence of a duplicate, not proof: compare "
            "with the VSX entry before submitting"
        )
        flag_note = VARIABILITY_FLAG_NOTES.get(entry.variability_flag)
        if flag_note:
            reasons.append(f"the entry is {flag_note}")
        if entry.period_days is not None and usable_period(entry) is None:
            reasons.append(
                f"its period is flagged {entry.period_limit_flag!r} (a limit or "
                "mean cycle), so it is not used as a catalog period"
            )
        others = [d for d in distances[1:] if d.nearest_arcsec <= fail_r]
        if others:
            reasons.append(_also_matching(others, fail_r))
    elif target_status is TargetStatus.RESOLVED:
        severity, summary = Severity.PASS, "no VSX match"
        reasons.append(f'no VSX entry within {warn_r}" in mirror release {release}')
    elif target_status is TargetStatus.PM_UNKNOWN:
        severity, summary = Severity.WARN, "no VSX match, target motion unknown"
        reasons.append(
            f'no VSX entry within {warn_r}" of the input or the Gaia position, '
            "but without a proper motion older VSX positions may lie elsewhere"
        )
    else:
        severity = Severity.MANUAL_REVIEW
        summary = "no VSX match, target not identified"
        reasons.append(
            f'no VSX entry within {warn_r}" of the input, but the target star '
            "could not be identified in Gaia, so its motion was not followed"
        )
    if nearest is not None and matched is None:
        reasons.append(
            f'nearest entry {nearest.entry.name} at {nearest.nearest_arcsec:.1f}"'
        )
    reasons.append(target_note)
    if matched is None and target_status is TargetStatus.NONE:
        reasons.append(
            "if there should be a star here, check the position you gave: RA in "
            "degrees or in hours, the sign of Dec, and coord_epoch_mjd_utc if "
            "the star moves fast"
        )
    capped = stale_capped(severity, provenance)
    if capped is not severity:
        reasons.append("VSX or Gaia data came from an expired cache entry")

    # Proper motion is reported only for a RESOLVED target (it has a track).
    pm = (
        total_pm_mas_yr(query.target)
        if query.target is not None and query.track is not None
        else None
    )
    return Finding(
        check_id=CheckId.VSX_CROSSMATCH,
        severity=capped,
        summary=summary,
        reason="; ".join(reasons),
        metrics={
            "sep_raw_arcsec": None if nearest is None else nearest.sep_raw_arcsec,
            "sep_track_arcsec": None if nearest is None else nearest.sep_track_arcsec,
            "best_match_epoch_jyear": (
                None if nearest is None else nearest.best_match_epoch_jyear
            ),
            "sep_gaia_arcsec": None if nearest is None else nearest.sep_gaia_arcsec,
            "matched_only_after_propagation": bool(
                matched is not None
                and matched.sep_track_arcsec is not None
                and matched.sep_track_arcsec <= warn_r
                and matched.sep_raw_arcsec > warn_r
            ),
            "pm_mas_yr": pm,
            "high_pm": None if pm is None else pm >= config.high_pm_mas_yr,
            "n_vsx_entries": len(vsx.rows),
            "vsx_name": None if matched is None else matched.entry.name,
            "vsx_period_days": None
            if matched is None
            else usable_period(matched.entry),
        },
        provenance=provenance,
    )


def _also_matching(others: list[EntryDistance], fail_r: float) -> str:
    """Names every further entry within ``vsx_fail_arcsec``, e.g. a close pair."""
    named = []
    for other in others:
        entry = other.entry
        note = VARIABILITY_FLAG_NOTES.get(entry.variability_flag)
        named.append(
            f'{entry.name} (OID {entry.oid}, {other.nearest_arcsec:.2f}"'
            + (f", {note})" if note else ")")
        )
    return (
        f'also within {fail_r}": {", ".join(named)}; your star may be any of '
        "these, so compare with each"
    )


def _where(distance: EntryDistance) -> str:
    s = distance.nearest_arcsec
    if distance.sep_track_arcsec == s and distance.sep_raw_arcsec != s:
        return (
            "target's proper-motion track (closest near epoch "
            f"{distance.best_match_epoch_jyear:.1f})"
        )
    if distance.sep_gaia_arcsec == s and distance.sep_raw_arcsec != s:
        return "target's Gaia position"
    return "input position"
