"""COMPLETENESS: are the fields a VSX submission needs present? (SPEC 3.2 #5).

Source: the VSX submission guidelines, https://vsx.aavso.org/index.php?view=about.notice
(checked 2026-12-19; sections cited below), the VSX FAQ and the VSX manual.
DATA_SOURCES.md records the pages.
"""

from __future__ import annotations

from varstar_preflight.config import Config
from varstar_preflight.models import (
    MEAN_FORM,
    RANGE_FORM,
    AuditInput,
    CheckId,
    Finding,
    Provenance,
    Severity,
    VariabilityKind,
)

# Identifies the requirement list below (SPEC 3.2 #5). VSX publishes no
# versioned submission schema, so varstar-preflight versions its own reading of the
# guidelines; any change to the list changes the ID. "draft" until the
# maintainer has reviewed the reading against the pages.
REQUIREMENTS_PROFILE = "vsx-guidelines-2026-12-19-draft"

# Reported when no magnitude field at all is given: either form would do.
MAGNITUDE_RANGE = "magnitude_range"

# Required by the guidelines but not checkable from the inputs (yet); listed in
# every finding so a PASS is never read as "everything checked".
UNCHECKED_REQUIREMENTS = (
    "light_curve_plot",  # IV.d: time plot always; FAQ: phase plot if periodic
    "literature_check",  # I, III.c: VizieR/SIMBAD, not only VSX (BACKLOG TP-45)
    "variability_type_in_vsx_list",  # VSX "Variability Types" page (TP-47)
)


def missing_fields(audit_input: AuditInput) -> tuple[str, ...]:
    """Required fields that are absent, sorted.

    - Always (guidelines V): variability type, and the magnitude range
      (IV.c) in one of its two forms; a partly given form lists its
      remaining fields.
    - ``variability_kind`` (varstar-preflight's own declaration): needed to know whether
      period and epoch are required; never inferred from ``variability_type``.
    - Periodic (V): period and epoch (``ephemeris_epoch_hjd_utc``).
    - Found in a survey (V.a, IX): the survey's object ID and at least one
      reference.
    """
    missing: list[str] = []
    for name in ("variability_type", "variability_kind"):
        if getattr(audit_input, name) is None:
            missing.append(name)

    range_given = any(getattr(audit_input, name) is not None for name in RANGE_FORM)
    mean_given = any(getattr(audit_input, name) is not None for name in MEAN_FORM)
    if range_given or mean_given:
        form = RANGE_FORM if range_given else MEAN_FORM
        missing.extend(name for name in form if getattr(audit_input, name) is None)
    else:
        missing.append(MAGNITUDE_RANGE)

    if audit_input.variability_kind is VariabilityKind.PERIODIC:
        for name in ("period_days", "ephemeris_epoch_hjd_utc"):
            if getattr(audit_input, name) is None:
                missing.append(name)

    if audit_input.survey is not None:
        for name in ("survey_id", "references"):
            if getattr(audit_input, name) is None:
                missing.append(name)
    return tuple(sorted(missing))


def check_completeness(
    audit_input: AuditInput, config: Config, lightcurve_rows: int | None
) -> Finding:
    """``lightcurve_rows`` is the row count of ``lightcurve_csv``, read by an
    adapter; it must be given exactly when a CSV was supplied.
    """
    if (audit_input.lightcurve_csv is None) != (lightcurve_rows is None):
        raise ValueError("lightcurve_rows must be given exactly when a CSV is")
    if lightcurve_rows is not None and lightcurve_rows < 0:
        raise ValueError("lightcurve_rows cannot be negative")

    missing = missing_fields(audit_input)
    too_few_rows = (
        lightcurve_rows is not None and lightcurve_rows < config.min_lightcurve_points
    )
    problems = []
    if missing:
        problems.append("missing " + ", ".join(missing))
    if MAGNITUDE_RANGE in missing:
        problems.append(
            "give the magnitude range as max_mag, min_mag and range_band, or as "
            "mean_mag, mean_band, amplitude_mag and amplitude_band"
        )
    if too_few_rows:
        problems.append(
            f"light curve has {lightcurve_rows} rows, fewer than "
            f"{config.min_lightcurve_points}"
        )
    if audit_input.variability_kind is None:
        problems.append(
            "without a declared variability_kind, period and epoch were not checked"
        )
    problems.append(
        "not checked by varstar-preflight: " + ", ".join(UNCHECKED_REQUIREMENTS)
    )

    severity = Severity.WARN if (missing or too_few_rows) else Severity.PASS
    return Finding(
        check_id=CheckId.COMPLETENESS,
        severity=severity,
        summary=(
            "submission fields incomplete"
            if severity is Severity.WARN
            else "required submission fields present"
        ),
        reason="; ".join(problems),
        reason_code=None,
        metrics={
            "missing_fields": missing,
            "unchecked_requirements": UNCHECKED_REQUIREMENTS,
            "variability_kind": (
                None
                if audit_input.variability_kind is None
                else audit_input.variability_kind.value
            ),
            "lightcurve_rows": lightcurve_rows,
        },
        provenance=Provenance(
            thresholds={
                **config.values_for(["min_lightcurve_points"]),
                "vsx_requirements_profile": REQUIREMENTS_PROFILE,
            },
            sources=(),
        ),
    )
