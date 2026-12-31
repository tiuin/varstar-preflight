"""KNOWN_VARIABLES: is the star already in a published variable-star catalog?
(SPEC 3.2 #7, TP-45)

VSX is not complete (VSX guidelines I, III.c), so besides VSX the candidate
is looked up in four large catalogs of variable stars on VizieR. One cone of
``known_variables_radius_arcsec`` around the target's Gaia position (the
catalogs' epochs, 2015-2019, are close to Gaia's 2016), or around the input
position when Gaia gave no target. Any entry is a ``WARN``, except one the
catalog itself doubts (ATLAS class ``dubious``), which is named but does not
warn (TP-69). None is a ``PASS`` that says what was not searched: SIMBAD and
the wider literature.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from varstar_preflight.checks.astrometry import separation_arcsec
from varstar_preflight.models import (
    CatalogResult,
    CheckId,
    Finding,
    KnownVariable,
    ParameterValue,
    Provenance,
    Severity,
    SourceRecord,
    stale_capped,
)

THRESHOLD_KEYS = ("known_variables_radius_arcsec",)

# Short labels for reasons; reports keep the VizieR table names.
LABELS = {
    "I/358/vclassre": "Gaia DR3 variability",
    "J/ApJS/249/18/table2": "ZTF periodic variables",
    "J/AJ/156/241/table4": "ATLAS variables",
    "II/366/catv2021": "ASAS-SN variables",
}
NOT_SEARCHED = (
    "SIMBAD and the wider literature were not searched; check them yourself "
    "(VSX guidelines I, III.c: VSX is not complete)"
)
LISTED_IN_REASON = 5
# (catalog, class) of entries that "might not be a real variable" (ATLAS, Heinze
# et al. 2018, table 2): over 90% of that catalog, of which its authors estimate
# 2-10% vary.
DOUBTED = frozenset({("J/AJ/156/241/table4", "dubious")})


def check_known_variables(
    *,
    ra_deg: float,
    dec_deg: float,
    centre: str,
    radius_arcsec: float,
    catalogs: CatalogResult[KnownVariable],
    records: Sequence[SourceRecord],
    thresholds: Mapping[str, ParameterValue],
) -> Finding:
    """``centre`` names the position searched, e.g. "the target's Gaia position"."""
    entries = _merged(ra_deg, dec_deg, catalogs.rows)
    provenance = Provenance(
        thresholds=thresholds,
        sources=tuple(sorted(records, key=lambda r: r.source.value)),
    )
    where = f'within {radius_arcsec}" of {centre}'
    counted = [item for item in entries if not _doubted(item[1])]
    doubted = [item for item in entries if _doubted(item[1])]
    if counted:
        severity = Severity.WARN
        reason = (
            f"{len(counted)} known-variable catalog entr"
            f"{'y' if len(counted) == 1 else 'ies'} {where}: {_listed(counted)}. "
            "If one is this star, it is already published: cite that catalog, compare "
            "its type and period with yours, and check that VSX does not list "
            f"it under another name; {NOT_SEARCHED}"
        )
        summary = "listed in a known-variable catalog"
    else:
        severity = Severity.PASS
        searched = ", ".join(LABELS.values())
        reason = f"no entry {where} in {searched}; {NOT_SEARCHED}"
        summary = "not in the known-variable catalogs searched"
        if doubted:
            reason = (
                f"no entry {where} in {searched}, apart from doubtful ones; "
                f"{NOT_SEARCHED}"
            )
            summary = "only doubtful entries in the catalogs searched"
    if doubted:
        reason += (
            f"; {len(doubted)} that ATLAS itself calls dubious (may not be a real "
            f"variable) did not count: {_listed(doubted)}"
        )
    capped = stale_capped(severity, provenance)
    if capped is not severity:
        reason += "; the catalog data came from an expired cache entry"
    return Finding(
        check_id=CheckId.KNOWN_VARIABLES,
        severity=capped,
        summary=summary,
        reason=reason,
        metrics={
            "n_entries": len(entries),
            "entries": tuple(
                {
                    "catalog": entry.catalog,
                    "name": entry.name,
                    "sep_arcsec": sep,
                    "variability_type": entry.variability_type,
                    "period_days": entry.period_days,
                }
                for sep, entry in entries
            ),
        },
        provenance=provenance,
    )


def _merged(
    ra_deg: float, dec_deg: float, rows: Sequence[KnownVariable]
) -> list[tuple[float, KnownVariable]]:
    """Entries nearest first (ties by catalog, then name), one per catalog
    identifier: Gaia lists a source once per classifier, so the classes of
    repeated rows are joined with "/"."""
    by_id: dict[tuple[str, str], KnownVariable] = {}
    for row in rows:
        key = (row.catalog, row.name)
        seen = by_id.get(key)
        if seen is None:
            by_id[key] = row
            continue
        types = [t for t in (seen.variability_type, row.variability_type) if t]
        joined = "/".join(dict.fromkeys(types)) or None
        by_id[key] = seen.model_copy(update={"variability_type": joined})
    return sorted(
        (
            (separation_arcsec(ra_deg, dec_deg, entry.ra_deg, entry.dec_deg), entry)
            for entry in by_id.values()
        ),
        key=lambda item: (item[0], item[1].catalog, item[1].name),
    )


def _doubted(entry: KnownVariable) -> bool:
    return (entry.catalog, entry.variability_type) in DOUBTED


def _listed(entries: Sequence[tuple[float, KnownVariable]]) -> str:
    listed = "; ".join(_describe(sep, e) for sep, e in entries[:LISTED_IN_REASON])
    more = len(entries) - LISTED_IN_REASON
    return f"{listed}; and {more} more" if more > 0 else listed


def _describe(sep: float, entry: KnownVariable) -> str:
    label = LABELS.get(entry.catalog, entry.catalog)
    details = [entry.variability_type or "no type"]
    if entry.period_days is not None:
        details.append(f"P = {entry.period_days:g} d")
    return f'{label} {entry.name} ({", ".join(details)}), {sep:.1f}"'
