"""PSF_CONTAMINATION: could neighbors blend into the photometry? (SPEC 3.2 #2, TP-15).

Neighbors are Gaia sources (other than the target) within a top-hat radius:
the survey's ``psf_radius_arcsec`` or the user's ``radius_arcsec``. The circle
is centred on a ``RESOLVED`` target's Gaia catalog position, otherwise on the
raw input. Target and neighbors are compared at the same Gaia ``ref_epoch``,
so nothing is propagated. Only neighbors inside the survey's own aperture
(``aperture_radius_arcsec``) can make it FAIL (TP-67). ``plan_psf_query``
places the circle; ``check_psf_contamination`` turns the Gaia rows inside it
into the finding.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from varstar_preflight.checks.astrometry import separation_arcsec
from varstar_preflight.checks.target import TargetResolution
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CheckId,
    Finding,
    GaiaSource,
    ParameterValue,
    Provenance,
    Severity,
    SourceRecord,
    TargetStatus,
    stale_capped,
    worst,
)

THRESHOLD_KEYS = (
    "flux_ratio_fail",
    "flux_ratio_warn",
    "max_plausible_fractional_variation",
)


@dataclass(frozen=True)
class PsfQuery:
    """The neighbor circle, and the Gaia source that is the target.

    ``target`` is set for ``RESOLVED`` and ``PM_UNKNOWN``; only a ``RESOLVED``
    target moves the centre to its catalog position (SPEC 3.2 #2).
    """

    ra_deg: float
    dec_deg: float
    radius_arcsec: float
    target: GaiaSource | None

    def within(self, ra_deg: float, dec_deg: float, radius_arcsec: float) -> bool:
        """Whether this circle lies inside a cone, so its rows can be reused."""
        offset = separation_arcsec(ra_deg, dec_deg, self.ra_deg, self.dec_deg)
        return offset + self.radius_arcsec <= radius_arcsec


def plan_psf_query(
    resolution: TargetResolution, ra_deg: float, dec_deg: float, radius_arcsec: float
) -> PsfQuery:
    candidate = resolution.target
    source = None if candidate is None else candidate.source
    if resolution.status is TargetStatus.RESOLVED and source is not None:
        return PsfQuery(source.ra_deg, source.dec_deg, radius_arcsec, source)
    return PsfQuery(ra_deg, dec_deg, radius_arcsec, source)


@dataclass(frozen=True)
class Neighbor:
    source: GaiaSource
    sep_arcsec: float


def neighbors(rows: Iterable[GaiaSource], query: PsfQuery) -> tuple[Neighbor, ...]:
    """Sources other than the target inside the circle, nearest first."""
    target_id = None if query.target is None else query.target.source_id
    found = []
    for row in rows:
        if row.source_id == target_id:
            continue
        sep = separation_arcsec(query.ra_deg, query.dec_deg, row.ra_deg, row.dec_deg)
        if sep <= query.radius_arcsec:
            found.append(Neighbor(row, sep))
    return tuple(sorted(found, key=lambda n: (n.sep_arcsec, n.source.source_id)))


def flux_ratio(neighbor_g: float, target_g: float) -> float:
    """``F_neighbor / F_target = 10^(-0.4 (G_neighbor - G_target))``."""
    return float(10.0 ** (-0.4 * (neighbor_g - target_g)))


def required_fractional_variation(
    amplitude_mag: float, ratio_total: float, ratio: float
) -> float:
    """How much of its own flux a neighbor would have to vary by to produce
    ``amplitude_mag`` in the blended light: ``(1 - 10^(-0.4 A)) (1 + r_tot) / r``.

    The blend at maximum holds ``F_t (1 + r_tot)``; dimming by ``A`` removes
    ``(1 - 10^(-0.4 A))`` of that, all of which must come from a neighbor
    holding ``F_t r``.
    """
    return float((1.0 - 10.0 ** (-0.4 * amplitude_mag)) * (1.0 + ratio_total) / ratio)


def check_psf_contamination(
    *,
    query: PsfQuery,
    aperture_arcsec: float,
    rows: Sequence[GaiaSource],
    target_status: TargetStatus,
    target_note: str,
    amplitude: tuple[float, str] | None,
    record: SourceRecord,
    target_record: SourceRecord,
    thresholds: Mapping[str, ParameterValue],
    config: Config,
) -> Finding:
    """The finding for the Gaia ``rows`` of a query covering ``query``'s circle.

    ``record`` is the query whose rows are measured; ``target_record`` the one
    that resolved the target and gave its G (often the same query; provenance
    holds one record per source, so it lists ``record``). Either being stale
    caps PASS. Neighbors beyond ``aperture_arcsec`` can WARN but not FAIL.
    """
    radius = query.radius_arcsec
    found = neighbors(rows, query)
    target_g = None if query.target is None else query.target.phot_g_mean_mag
    no_g = [n for n in found if n.source.phot_g_mean_mag is None]
    reasons: list[str] = []
    severities = [Severity.PASS]

    ratios: list[tuple[float, Neighbor]] = []
    if target_g is not None:
        for n in found:
            if n.source.phot_g_mean_mag is not None:
                ratios.append((flux_ratio(n.source.phot_g_mean_mag, target_g), n))
    ratios.sort(key=lambda item: (-item[0], item[1].source.source_id))
    known_total = sum(r for r, _ in ratios)
    complete = target_g is not None and not no_g
    known_aperture = sum(r for r, n in ratios if n.sep_arcsec <= aperture_arcsec)
    total = known_total if complete else None
    brightest = ratios[0] if complete and ratios else None

    other = "" if query.target is None else " other than the target"
    count = "no" if not found else str(len(found))
    reasons.append(f'{count} Gaia source(s){other} within {radius}"')
    if query.target is not None and target_g is None:
        severities.append(Severity.MANUAL_REVIEW)
        reasons.append(
            "the target has no Gaia G magnitude, so neighbor flux ratios are unknown"
        )
    if target_g is not None and no_g:
        severities.append(Severity.MANUAL_REVIEW)
        ids = ", ".join(str(n.source.source_id) for n in no_g)
        reasons.append(
            f"neighbor(s) {ids} have no Gaia G magnitude, so their flux is "
            "unknown (not zero)"
        )
    if ratios:
        lower = "" if complete else " (a lower bound)"
        severities.append(_ratio_severity(known_total, known_aperture, config))
        inside, fail_where = "", ""
        if aperture_arcsec < radius:
            inside = f' ({known_aperture:.3g} within {aperture_arcsec}")'
            fail_where = f" within {aperture_arcsec}\", the survey's aperture"
        reasons.append(
            f"summed neighbor-to-target flux ratio {known_total:.3g}{lower}{inside} "
            f"(FAIL at >= {config.flux_ratio_fail}{fail_where}; WARN at >= "
            f"{config.flux_ratio_warn}); blending also dilutes the measured "
            "amplitude"
        )

    required = None
    if brightest is not None and total is not None and amplitude is not None:
        ratio, neighbor = brightest
        required = required_fractional_variation(amplitude[0], total, ratio)
        could = required <= config.max_plausible_fractional_variation
        if could:
            severities.append(Severity.WARN)
        reasons.append(
            f'Gaia {neighbor.source.source_id} ({neighbor.sep_arcsec:.1f}" away) '
            f"would have to vary by {required:.0%} of its own flux to produce "
            f"the {amplitude[0]:.3g} mag amplitude"
            + (", so it could be the variable" if could else "")
        )
    if found and target_g is not None:
        band = "" if amplitude is None else f"; the amplitude is in {amplitude[1]}"
        reasons.append(
            "ratios use Gaia G mean magnitudes counted inside a top-hat radius, "
            f"not a PSF profile{band}"
        )

    if target_status is not TargetStatus.RESOLVED:
        severities.append(Severity.MANUAL_REVIEW)
        if query.target is None:
            reasons.append(
                "the target star could not be identified in Gaia, so "
                "neighbors were counted around the input position"
            )
    reasons.append(target_note)
    severity = worst(severities)
    provenance = Provenance(thresholds=thresholds, sources=(record,))
    capped = stale_capped(severity, provenance)
    if severity is Severity.PASS and target_record.cache_status.is_stale:
        capped = Severity.WARN
    if capped is not severity:
        reasons.append("Gaia data came from an expired cache entry")

    return Finding(
        check_id=CheckId.PSF_CONTAMINATION,
        severity=capped,
        summary=_summary(severity, total, found),
        reason="; ".join(reasons),
        metrics={
            "n_neighbors": len(found),
            "flux_ratio_total": total,
            "flux_ratio_aperture": known_aperture if complete else None,
            "flux_ratio_brightest": None if brightest is None else brightest[0],
            "delta_mag_brightest": (
                None
                if brightest is None or target_g is None
                else _delta_mag(brightest[1], target_g)
            ),
            "required_neighbor_fractional_variation": required,
        },
        provenance=provenance,
    )


def _ratio_severity(total: float, aperture: float, config: Config) -> Severity:
    if aperture >= config.flux_ratio_fail:
        return Severity.FAIL
    if total >= config.flux_ratio_warn:
        return Severity.WARN
    return Severity.PASS


def _delta_mag(neighbor: Neighbor, target_g: float) -> float:
    g = neighbor.source.phot_g_mean_mag
    assert g is not None
    return g - target_g


def _summary(severity: Severity, total: float | None, found: Sequence[Neighbor]) -> str:
    if not found:
        return "no Gaia neighbors"
    if severity is Severity.FAIL:
        return "heavily blended"
    if total is None:
        return "neighbor fluxes unknown"
    if severity is Severity.PASS:
        return "neighbors too faint to matter"
    return "possibly blended"
