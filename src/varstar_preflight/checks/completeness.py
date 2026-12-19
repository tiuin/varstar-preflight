"""COMPLETENESS: are the fields a VSX submission needs present? (SPEC 3.2 #5).

Which fields are required, and when, comes from a versioned VSX requirements
profile, a packaged TOML file (``varstar_preflight/profiles/<id>.toml``,
loaded by ``config.load_requirements_profile``). This module only applies it; change
the rules there, never here.
"""

from __future__ import annotations

from varstar_preflight.config import Config, RequirementsProfile
from varstar_preflight.models import (
    MEAN_FORM,
    RANGE_FORM,
    AuditInput,
    CheckId,
    Finding,
    Provenance,
    Severity,
    Survey,
)

# Profile pseudo-field: one complete magnitude-range form (SPEC 2.1). Also
# reported when no magnitude field at all is given: either form would do.
MAGNITUDE_RANGE = "magnitude_range"
# Profile pseudo-field (TP-48): the references include what the declared
# survey's own pages ask to cite (profile ``survey_references``).
SURVEY_REFERENCE = "survey_reference"
PSEUDO_FIELDS = {MAGNITUDE_RANGE, SURVEY_REFERENCE}


def validate_profile(profile: RequirementsProfile) -> None:
    """Raise ``ValueError`` if the profile names a field ``AuditInput`` lacks."""
    known = set(AuditInput.model_fields) - {"position"}
    for rule in profile.requires:
        unknown = set(rule.fields) - known - PSEUDO_FIELDS
        if rule.when_given is not None and rule.when_given not in known:
            unknown.add(rule.when_given)
        if unknown:
            raise ValueError(
                f"profile {profile.id} names unknown fields: {sorted(unknown)}"
            )
    surveys = {survey.value for survey in Survey}
    for entry in profile.survey_references:
        if entry.survey not in surveys:
            raise ValueError(
                f"profile {profile.id} names unknown survey {entry.survey!r}"
            )


def missing_survey_references(
    audit_input: AuditInput, profile: RequirementsProfile
) -> tuple[str, ...]:
    """Labels of what the survey asks to cite that no reference matches.

    Empty without a survey, without rules for it, or without ``references``
    (then ``references`` itself is what is missing). A reference matches when
    it contains one of a group's bibcodes or DOIs, ignoring case, so an ADS or
    doi.org URL counts too.
    """
    if audit_input.survey is None or audit_input.references is None:
        return ()
    entry = profile.references_for(audit_input.survey.value)
    if entry is None:
        return ()
    given = [reference.casefold() for reference in audit_input.references]
    return tuple(
        group.label
        for group in entry.cite
        if not any(
            identifier.casefold() in reference
            for identifier in group.any_of
            for reference in given
        )
    )


def missing_fields(
    audit_input: AuditInput, profile: RequirementsProfile
) -> tuple[str, ...]:
    """Required fields that are absent, sorted, under ``profile``'s rules.

    ``magnitude_range`` is reported when no magnitude field is given; when a
    form was begun, its missing fields are listed instead.
    """
    validate_profile(profile)
    kind = audit_input.variability_kind
    missing: list[str] = []
    for rule in profile.requires:
        if rule.when_variability_kind is not None and (
            kind is None or kind.value != rule.when_variability_kind
        ):
            continue
        if (
            rule.when_given is not None
            and getattr(audit_input, rule.when_given) is None
        ):
            continue
        for name in rule.fields:
            if name == MAGNITUDE_RANGE:
                missing.extend(_missing_magnitude_fields(audit_input))
            elif name == SURVEY_REFERENCE:
                if missing_survey_references(audit_input, profile):
                    missing.append(SURVEY_REFERENCE)
            elif getattr(audit_input, name) is None:
                missing.append(name)
    return tuple(sorted(set(missing)))


def _missing_magnitude_fields(audit_input: AuditInput) -> list[str]:
    range_given = any(getattr(audit_input, name) is not None for name in RANGE_FORM)
    mean_given = any(getattr(audit_input, name) is not None for name in MEAN_FORM)
    if not (range_given or mean_given):
        return [MAGNITUDE_RANGE]
    form = RANGE_FORM if range_given else MEAN_FORM
    return [name for name in form if getattr(audit_input, name) is None]


def check_completeness(
    audit_input: AuditInput,
    config: Config,
    lightcurve_rows: int | None,
    profile: RequirementsProfile,
) -> Finding:
    """``lightcurve_rows`` is the row count of ``lightcurve_csv``, read by an
    adapter; it must be given exactly when a CSV was supplied.
    """
    if (audit_input.lightcurve_csv is None) != (lightcurve_rows is None):
        raise ValueError("lightcurve_rows must be given exactly when a CSV is")
    if lightcurve_rows is not None and lightcurve_rows < 0:
        raise ValueError("lightcurve_rows cannot be negative")

    missing = missing_fields(audit_input, profile)
    unchecked = tuple(item.id for item in profile.unchecked)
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
    survey_entry = (
        None
        if audit_input.survey is None
        else profile.references_for(audit_input.survey.value)
    )
    lacking = missing_survey_references(audit_input, profile)
    if SURVEY_REFERENCE in missing:
        assert survey_entry is not None
        problems.append(
            f"the references lack what {survey_entry.survey} asks publications "
            f"using its data to cite: {'; '.join(lacking)} ({survey_entry.source})"
        )
    elif "references" in missing and survey_entry is not None:
        problems.append(
            f"for {survey_entry.survey} data, cite "
            f"{'; '.join(group.label for group in survey_entry.cite)} "
            f"({survey_entry.source})"
        )
    if too_few_rows:
        problems.append(
            f"light curve has {lightcurve_rows} rows, fewer than "
            f"{config.min_lightcurve_points}"
        )
    kind_rules = [
        name
        for rule in profile.requires
        if rule.when_variability_kind is not None
        for name in rule.fields
    ]
    if audit_input.variability_kind is None and kind_rules:
        problems.append(
            "without a declared variability_kind, "
            + ", ".join(sorted(set(kind_rules)))
            + " were not checked"
        )
    if unchecked:
        problems.append("not checked by varstar-preflight: " + ", ".join(unchecked))

    severity = Severity.WARN if (missing or too_few_rows) else Severity.PASS
    return Finding(
        check_id=CheckId.COMPLETENESS,
        severity=severity,
        summary=(
            "submission fields incomplete"
            if severity is Severity.WARN
            else "required submission fields present"
        ),
        reason="; ".join(problems) or None,
        reason_code=None,
        metrics={
            "missing_fields": missing,
            "unchecked_requirements": unchecked,
            "variability_kind": (
                None
                if audit_input.variability_kind is None
                else audit_input.variability_kind.value
            ),
            "lightcurve_rows": lightcurve_rows,
            "missing_survey_references": lacking,
        },
        provenance=Provenance(
            thresholds={
                **config.values_for(["min_lightcurve_points"]),
                "requirements_profile": profile.id,
            },
            sources=(),
        ),
    )
