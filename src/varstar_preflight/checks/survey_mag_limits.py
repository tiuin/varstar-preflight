"""SURVEY_MAG_LIMITS: is the star within the survey's useful range? (SPEC 3.2 #6).

VSX guidelines V.e: "Always use data from surveys within their useful
magnitude limits: too bright data will be saturated and too faint data will
be too scattery." The limits per survey are config keys
(``survey_bands``, ``survey_bright_mag``, ``survey_faint_mag``), cited there.

Only magnitudes given in one of the survey's own bands are compared; a
magnitude in another band says nothing reliable about the survey data, so
the check is then NOT_CHECKED rather than guessed. Never FAIL: a star just
outside the range may still have usable data, but the moderators will ask.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from varstar_preflight.config import Config
from varstar_preflight.models import (
    AuditInput,
    CheckId,
    Finding,
    ParameterValue,
    Provenance,
    ReasonCode,
    Severity,
)

GUIDELINE = "VSX guidelines V.e"


@dataclass(frozen=True)
class MagnitudeSpan:
    """The brightest and faintest magnitude the candidate reaches, in one band."""

    brightest: float
    faintest: float
    band: str
    form: str  # "range" or "mean"


def magnitude_span(audit_input: AuditInput) -> MagnitudeSpan | None:
    """The span the input implies, or ``None`` if no form is complete.

    Range form: ``max_mag`` to ``min_mag``. Mean form: ``mean_mag`` plus and
    minus half of ``amplitude_mag`` when both are in the same band, else the
    mean alone (an amplitude in another band cannot be applied).
    """
    i = audit_input
    if i.max_mag is not None and i.min_mag is not None and i.range_band is not None:
        return MagnitudeSpan(i.max_mag, i.min_mag, i.range_band, "range")
    if i.mean_mag is not None and i.mean_band is not None:
        half = (
            i.amplitude_mag / 2.0
            if i.amplitude_mag is not None and i.amplitude_band == i.mean_band
            else 0.0
        )
        return MagnitudeSpan(i.mean_mag - half, i.mean_mag + half, i.mean_band, "mean")
    return None


def _mean_only_note(audit_input: AuditInput) -> str | None:
    """Why only the mean magnitude was compared, or ``None`` if the span is full."""
    i = audit_input
    if i.mean_mag is None:
        return None
    if i.amplitude_mag is None:
        why = "amplitude_mag was not given"
    elif i.amplitude_band is None:
        why = "amplitude_band was not given"
    elif i.amplitude_band != i.mean_band:
        why = f"the amplitude is in {i.amplitude_band}, not {i.mean_band}"
    else:
        return None
    return (
        f"only the mean magnitude was checked, because {why}: check yourself "
        "that the star stays within the range at its brightest and faintest"
    )


def check_survey_mag_limits(audit_input: AuditInput, config: Config) -> Finding:
    survey = audit_input.survey
    if survey is None:
        return _not_checked(
            "no survey given: the useful ranges in VSX guidelines V.e are for "
            "survey data, not the observer's own (radius_arcsec)",
            {},
        )
    name = survey.value
    keys = (
        f"survey_bands.{name}",
        f"survey_bright_mag.{name}",
        f"survey_faint_mag.{name}",
    )
    thresholds = config.values_for(keys)
    bands = config.survey_bands.get(name)
    bright = config.survey_bright_mag.get(name)
    faint = config.survey_faint_mag.get(name)
    span = magnitude_span(audit_input)
    if span is None:
        return _not_checked(
            "no complete magnitude range or mean magnitude was given", thresholds
        )
    if span.band not in bands:
        return _not_checked(
            f"the magnitudes are in {span.band}, but {name}'s useful range is "
            f"given for {'/'.join(bands)} ({GUIDELINE}); give them in the "
            "survey's band to check them",
            thresholds,
        )

    outside: list[str] = []
    if span.brightest < bright:
        outside.append(f"brighter than {bright:g} (survey data may be saturated)")
    if span.faintest > faint:
        outside.append(f"fainter than {faint:g} (survey data too scattery)")
    shown = (
        f"{span.brightest:g}"
        if span.brightest == span.faintest
        else f"{span.brightest:g}-{span.faintest:g}"
    )
    useful = f"{name} {'/'.join(bands)} {bright:g}-{faint:g} mag ({GUIDELINE})"
    if outside:
        severity = Severity.WARN
        summary = "outside the survey's useful magnitude range"
        reason = (
            f"{span.band} {shown} is {' and '.join(outside)}; useful range "
            f"{useful}; check the data quality, or use data within the limits"
        )
    else:
        severity = Severity.PASS
        summary = "within the survey's useful magnitude range"
        reason = f"{span.band} {shown} is within {useful}"
    note = _mean_only_note(audit_input)
    if note is not None:
        reason += f"; {note}"
    return Finding(
        check_id=CheckId.SURVEY_MAG_LIMITS,
        severity=severity,
        summary=summary,
        reason=reason,
        reason_code=None,
        metrics={
            "survey": name,
            "band": span.band,
            "magnitude_form": span.form,
            "brightest_mag": span.brightest,
            "faintest_mag": span.faintest,
            "too_bright": span.brightest < bright,
            "too_faint": span.faintest > faint,
        },
        provenance=Provenance(thresholds=thresholds, sources=()),
    )


def _not_checked(reason: str, thresholds: Mapping[str, ParameterValue]) -> Finding:
    return Finding.not_checked(
        CheckId.SURVEY_MAG_LIMITS,
        ReasonCode.INPUT_MISSING,
        summary="survey magnitude limits not checked",
        reason=reason,
        thresholds=thresholds,
    )
