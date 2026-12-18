"""COMPLETENESS: are the fields a VSX submission needs present? (SPEC 3.2 #5)."""

from __future__ import annotations

from vsxlint.config import Config
from vsxlint.models import (
    AuditInput,
    CheckId,
    Finding,
    Provenance,
    Severity,
    VariabilityKind,
)

# Identifies the field list below (SPEC 3.2 #5). VSX publishes no versioned
# submission schema, so VSXlint versions its own reading of what a submission
# needs. "draft": not yet checked against AAVSO's VSX submission guidance;
# when it is, the ID changes and SPEC records the source page and date.
REQUIREMENTS_PROFILE = "vsx-requirements-2026.12-draft"

# A position is never missing (it is required input); survey and radius_arcsec
# are alternatives and are reported under one name.
SURVEY_OR_RADIUS = "survey_or_radius_arcsec"

_KIND_REQUIRED = {
    VariabilityKind.PERIODIC: ("period_days", "ephemeris_epoch_bjd_tdb"),
    VariabilityKind.APERIODIC: ("peak_epoch_mjd_utc",),
}


def missing_fields(audit_input: AuditInput) -> tuple[str, ...]:
    """Required fields that are absent, sorted.

    Always required: amplitude, band, survey or radius, variability kind. The
    declared kind adds its own fields; an undeclared kind adds nothing (no
    kind is guessed).
    """
    missing = [
        name
        for name in ("amplitude_mag", "band", "variability_kind")
        if getattr(audit_input, name) is None
    ]
    if audit_input.survey is None and audit_input.radius_arcsec is None:
        missing.append(SURVEY_OR_RADIUS)
    if audit_input.variability_kind is not None:
        missing.extend(
            name
            for name in _KIND_REQUIRED[audit_input.variability_kind]
            if getattr(audit_input, name) is None
        )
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
    if too_few_rows:
        problems.append(
            f"light curve has {lightcurve_rows} rows, fewer than "
            f"{config.min_lightcurve_points}"
        )
    if audit_input.variability_kind is None:
        problems.append(
            "without a declared variability_kind, kind-specific "
            "fields (period and ephemeris, or peak epoch) were not checked"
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
        reason="; ".join(problems) if problems else None,
        reason_code=None,
        metrics={
            "missing_fields": missing,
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
