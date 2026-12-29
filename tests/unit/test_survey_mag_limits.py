"""SURVEY_MAG_LIMITS (TP-46, SPEC 3.2 #6): survey useful ranges, VSX guidelines V.e."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from varstar_preflight.checks.survey_mag_limits import (
    check_survey_mag_limits,
    magnitude_span,
)
from varstar_preflight.config import load_config
from varstar_preflight.models import AuditInput, CheckId, ReasonCode, Severity

CONFIG = load_config()


def check(**fields: Any) -> Any:
    return check_survey_mag_limits(
        AuditInput.from_user(ra=10.0, dec=20.0, **fields), CONFIG
    )


def ranged(survey: str, band: str, bright: float, faint: float) -> Any:
    return check(survey=survey, max_mag=bright, min_mag=faint, range_band=band)


def test_defaults_are_the_vsx_guideline_table() -> None:
    """VSX guidelines V.e, checked 2026-12-19 (cited in default_config.toml)."""
    table = {
        survey: (
            CONFIG.survey_bands.get(survey),
            CONFIG.survey_bright_mag.get(survey),
            CONFIG.survey_faint_mag.get(survey),
        )
        for survey in ("ASAS-SN", "ZTF", "ATLAS", "TESS")
    }
    assert table == {
        "ASAS-SN": (("V",), 10.0, 16.5),
        "ZTF": (("g", "r"), 13.0, 21.0),
        "ATLAS": (("c", "o"), 11.0, 18.0),
        "TESS": (("TESS",), 2.0, 15.0),
    }


@pytest.mark.parametrize(
    ("survey", "band", "bright", "faint", "severity", "too_bright", "too_faint"),
    [
        ("ASAS-SN", "V", 10.0, 16.5, Severity.PASS, False, False),  # inclusive
        ("ASAS-SN", "V", 9.99, 12.0, Severity.WARN, True, False),
        ("ASAS-SN", "V", 12.0, 16.51, Severity.WARN, False, True),
        ("ASAS-SN", "V", 9.0, 17.0, Severity.WARN, True, True),
        ("ZTF", "r", 13.0, 21.0, Severity.PASS, False, False),
        ("ZTF", "g", 12.5, 13.5, Severity.WARN, True, False),
        ("ATLAS", "c", 17.5, 18.2, Severity.WARN, False, True),
        ("TESS", "TESS", 8.0, 9.0, Severity.PASS, False, False),
        ("TESS", "TESS", 14.0, 16.0, Severity.WARN, False, True),
    ],
)
def test_range_against_the_useful_limits(
    survey: str,
    band: str,
    bright: float,
    faint: float,
    severity: Severity,
    too_bright: bool,
    too_faint: bool,
) -> None:
    finding = ranged(survey, band, bright, faint)
    assert finding.check_id is CheckId.SURVEY_MAG_LIMITS
    assert finding.severity is severity
    assert finding.metrics["too_bright"] is too_bright
    assert finding.metrics["too_faint"] is too_faint
    assert finding.reason_code is None


def test_warning_names_the_problem_and_the_guideline() -> None:
    reason = ranged("ASAS-SN", "V", 9.0, 17.0).reason
    assert "saturated" in reason and "scattery" in reason
    assert "ASAS-SN V 10-16.5 mag (VSX guidelines V.e)" in reason


def test_never_fails() -> None:
    assert ranged("ZTF", "g", 1.0, 25.0).severity is Severity.WARN


def test_mean_form_spans_half_the_amplitude_each_way() -> None:
    finding = check(
        survey="ATLAS", mean_mag=17.6, mean_band="o", amplitude_mag=1.0,
        amplitude_band="o",
    )  # fmt: skip
    assert (finding.metrics["brightest_mag"], finding.metrics["faintest_mag"]) == (
        pytest.approx(17.1),
        pytest.approx(18.1),
    )
    assert finding.severity is Severity.WARN


def test_amplitude_in_another_band_is_not_applied() -> None:
    audit_input = AuditInput.from_user(
        ra=10.0, dec=20.0, mean_mag=17.6, mean_band="o", amplitude_mag=1.0,
        amplitude_band="V",
    )  # fmt: skip
    span = magnitude_span(audit_input)
    assert span is not None
    assert (span.brightest, span.faintest, span.form) == (17.6, 17.6, "mean")


@pytest.mark.parametrize(
    "fields",
    [
        {"max_mag": 12.0, "min_mag": 13.0, "range_band": "V"},  # no survey
        {"survey": "ZTF"},  # no magnitudes
        {"survey": "ZTF", "max_mag": 14.0},  # range form begun, not complete
        {"survey": "ZTF", "max_mag": 14.0, "min_mag": 14.5, "range_band": "V"},
        {"survey": "ASAS-SN", "mean_mag": 12.0, "mean_band": "g"},  # ASAS-SN g
    ],
    ids=["no_survey", "no_magnitudes", "partial_range", "ztf_in_v", "asassn_g"],
)
def test_not_checked_without_comparable_input(fields: dict[str, Any]) -> None:
    finding = check(**fields)
    assert finding.severity is Severity.NOT_CHECKED
    assert finding.reason_code is ReasonCode.INPUT_MISSING
    assert finding.provenance.sources == ()


@pytest.mark.parametrize(
    ("amplitude", "why"),
    [
        ({}, "amplitude_mag was not given"),
        ({"amplitude_mag": 1.0}, "amplitude_band was not given"),
        (
            {"amplitude_mag": 1.0, "amplitude_band": "V"},
            "the amplitude is in V, not o",
        ),
    ],
)
@pytest.mark.parametrize(
    ("mean", "severity"), [(17.6, Severity.PASS), (18.5, Severity.WARN)]
)
def test_mean_alone_is_checked_and_said_so(
    amplitude: dict[str, Any], why: str, mean: float, severity: Severity
) -> None:
    finding = check(survey="ATLAS", mean_mag=mean, mean_band="o", **amplitude)
    assert finding.severity is severity
    assert "only the mean magnitude was checked" in finding.reason
    assert why in finding.reason


def test_full_span_has_no_mean_only_note() -> None:
    full = check(
        survey="ATLAS",
        mean_mag=16.0,
        mean_band="o",
        amplitude_mag=1.0,
        amplitude_band="o",
    )
    for finding in (full, ranged("ATLAS", "o", 15.5, 16.5)):
        assert "only the mean" not in finding.reason


def test_provenance_records_the_limits_used() -> None:
    finding = ranged("ZTF", "g", 14.0, 15.0)
    assert finding.provenance.thresholds == {
        "survey_bands.ZTF": ("g", "r"),
        "survey_bright_mag.ZTF": 13.0,
        "survey_faint_mag.ZTF": 21.0,
    }


def test_limits_can_be_configured(tmp_path: Path) -> None:
    override = tmp_path / "limits.toml"
    override.write_text(
        '[survey_bands]\nZTF = ["g", "r", "i"]\n[survey_faint_mag]\nZTF = 20.0\n',
        encoding="utf-8",
    )
    config = load_config(override)
    finding = check_survey_mag_limits(
        AuditInput.from_user(
            ra=10.0,
            dec=20.0,
            survey="ZTF",
            max_mag=19.0,
            min_mag=20.5,
            range_band="i",
        ),  # fmt: skip
        config,
    )
    assert finding.severity is Severity.WARN
    assert finding.metrics["too_faint"] is True


@pytest.mark.parametrize(
    "text",
    [
        "[survey_bright_mag]\nZTF = 21.0",  # not brighter than the faint limit
        "[survey_faint_mag]\nATLAS = 10.0",
        "[survey_bands]\nTESS = []",
        '[survey_bands]\nZTF = ["g", " "]',
    ],
)
def test_invalid_limits_are_rejected(tmp_path: Path, text: str) -> None:
    override = tmp_path / "bad.toml"
    override.write_text(text, encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(override)
