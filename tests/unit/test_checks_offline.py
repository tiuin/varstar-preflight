"""Checks that need no network: COMPLETENESS (TP-18) and PERIOD_ALIAS (TP-16)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from tests.fakes import NOW
from varstar_preflight.checks.completeness import (
    check_completeness,
    missing_fields,
    missing_survey_references,
)
from varstar_preflight.checks.period_alias import check_period_alias, window_aliases
from varstar_preflight.config import (
    DEFAULT_REQUIREMENTS_PROFILE,
    load_config,
    load_requirements_profile,
)
from varstar_preflight.models import (
    AuditInput,
    CacheStatus,
    CheckId,
    Finding,
    Provenance,
    ReasonCode,
    Severity,
    Source,
    SourceRecord,
)

CONFIG = load_config()
PROFILE = load_requirements_profile()
# Written out, not read from the profile: these tests pin the profile's content.
UNCHECKED_REQUIREMENTS = (
    "light_curve_plot",
    "literature_check",
    "variability_type_in_vsx_list",
)
SIDEREAL_DAY = 0.99726957
SYNODIC_MONTH = 29.530589
PERIOD_TOL = 1e-6


def make(**fields: Any) -> AuditInput:
    return AuditInput.from_user(ra=123.456, dec=-45.678, **fields)


COMPLETE_PERIODIC = {
    "variability_type": "EW",
    "variability_kind": "periodic",
    "period_days": 0.42,
    "ephemeris_epoch_hjd_utc": 2460000.5,
    "max_mag": 12.1,
    "min_mag": 12.5,
    "range_band": "V",
    "radius_arcsec": 15.0,
}
FROM_SURVEY = {
    "survey": "ASAS-SN",
    "survey_id": "TEST J000000.0+000000",
    # What ASAS-SN's own page asks to cite (profile survey_references).
    "references": ("TEST-REF-1", "2014ApJ...788...48S", "2018MNRAS.477.3145J"),
}
MEAN_FORM_FIELDS = {
    "mean_mag": 14.0,
    "mean_band": "V",
    "amplitude_mag": 0.3,
    "amplitude_band": "CV",
}
NO_RANGE = {"max_mag": None, "min_mag": None, "range_band": None}


# --- COMPLETENESS ------------------------------------------------------------


@pytest.mark.parametrize(
    ("fields", "missing"),
    [
        (COMPLETE_PERIODIC, ()),
        ({**COMPLETE_PERIODIC, **NO_RANGE, **MEAN_FORM_FIELDS}, ()),
        (
            {**COMPLETE_PERIODIC, "radius_arcsec": None, **FROM_SURVEY},
            (),
        ),
        (
            {
                "variability_type": "UGSU",
                "variability_kind": "aperiodic",
                "max_mag": 13.0,
                "min_mag": 18.0,
                "range_band": "V",
            },
            (),  # aperiodic: no period, epoch, or peak epoch needed
        ),
        ({}, ("magnitude_range", "variability_kind", "variability_type")),
        # A partly given form lists its own remaining fields.
        (
            {**COMPLETE_PERIODIC, "min_mag": None, "range_band": None},
            ("min_mag", "range_band"),
        ),
        (
            {**COMPLETE_PERIODIC, **NO_RANGE, "amplitude_mag": 0.3},
            ("amplitude_band", "mean_band", "mean_mag"),
        ),
        (
            {**COMPLETE_PERIODIC, "period_days": None, "ephemeris_epoch_hjd_utc": None},
            ("ephemeris_epoch_hjd_utc", "period_days"),
        ),
        # Found in a survey: its ID and a reference are needed.
        (
            {**COMPLETE_PERIODIC, "radius_arcsec": None, "survey": "ZTF"},
            ("references", "survey_id"),
        ),
        # No kind declared: kind-specific fields are not guessed.
        (
            {**COMPLETE_PERIODIC, "variability_kind": None, "period_days": None},
            ("variability_kind",),
        ),
    ],
)
def test_missing_fields(fields: dict[str, Any], missing: tuple[str, ...]) -> None:
    audit_input = make(**{k: v for k, v in fields.items() if v is not None})
    finding = check_completeness(audit_input, CONFIG, None, PROFILE)
    assert missing_fields(audit_input, PROFILE) == missing
    assert finding.metrics["missing_fields"] == missing
    assert finding.metrics["unchecked_requirements"] == UNCHECKED_REQUIREMENTS
    assert finding.severity is (Severity.WARN if missing else Severity.PASS)
    assert finding.check_id is CheckId.COMPLETENESS
    assert finding.provenance.sources == ()
    assert finding.provenance.thresholds == {
        "min_lightcurve_points": 30,
        "requirements_profile": DEFAULT_REQUIREMENTS_PROFILE,
    }


def test_survey_and_radius_are_not_submission_fields() -> None:
    """Neither is a VSX field; they only set the blending radius (PSF check)."""
    fields = {k: v for k, v in COMPLETE_PERIODIC.items() if k != "radius_arcsec"}
    assert missing_fields(make(**fields), PROFILE) == ()


def test_pass_still_names_what_was_not_checked() -> None:
    finding = check_completeness(make(**COMPLETE_PERIODIC), CONFIG, None, PROFILE)
    assert finding.severity is Severity.PASS
    assert finding.reason is not None
    assert all(item in finding.reason for item in UNCHECKED_REQUIREMENTS)


@pytest.mark.parametrize(
    ("rows", "severity"), [(29, Severity.WARN), (30, Severity.PASS)]
)
def test_lightcurve_row_minimum(rows: int, severity: Severity) -> None:
    audit_input = make(**COMPLETE_PERIODIC, lightcurve_csv="lc.csv")
    finding = check_completeness(audit_input, CONFIG, rows, PROFILE)
    assert finding.severity is severity
    assert finding.metrics["lightcurve_rows"] == rows


@pytest.mark.parametrize(
    ("csv", "rows"), [(None, 50), ("lc.csv", None), ("lc.csv", -1)]
)
def test_lightcurve_rows_contract(csv: str | None, rows: int | None) -> None:
    fields = {**COMPLETE_PERIODIC, **({"lightcurve_csv": csv} if csv else {})}
    with pytest.raises(ValueError):
        check_completeness(make(**fields), CONFIG, rows, PROFILE)


# --- survey references (TP-48) ---------------------------------------------

FROM_ZTF = {
    **COMPLETE_PERIODIC,
    "radius_arcsec": None,
    "survey": "ZTF",
    "survey_id": "TEST ZTF",
}
# Written out, not read from the profile: these tests pin its labels.
ZTF_LABELS = (
    "Masci et al. 2019 (doi:10.1088/1538-3873/aae8ac) "
    "or Bellm et al. 2019 (doi:10.1088/1538-3873/aaecbe)",
)


@pytest.mark.parametrize(
    ("survey", "references", "lacking"),
    [
        # ZTF: any one of its papers will do; DOIs and ADS URLs count too.
        ("ZTF", ("2019PASP..131a8002B",), ()),
        ("ZTF", ("https://doi.org/10.1088/1538-3873/AAE8AC",), ()),
        ("ZTF", ("https://ui.adsabs.harvard.edu/abs/2019PASP..131a8003M",), ()),
        ("ZTF", ("TEST-REF-1",), ZTF_LABELS),
        # ATLAS asks for both papers.
        (
            "ATLAS",
            ("2018PASP..130f4505T",),
            ("Heinze et al. 2018 (2018AJ....156..241H)",),
        ),
        ("ATLAS", ("2018PASP..130f4505T", "2018AJ....156..241H"), ()),
        # ASAS-SN: Shappee 2014 plus one of the variable-star papers.
        (
            "ASAS-SN",
            ("2014ApJ...788...48S",),
            (
                "one ASAS-SN Catalog of Variable Stars paper, e.g. "
                "Jayasinghe et al. 2018 (2018MNRAS.477.3145J)",
            ),
        ),
        ("ASAS-SN", ("2014apj...788...48s", "2019MNRAS.485..961J"), ()),
        # Papers II and X: the page links arXiv; the journal DOI counts too.
        (
            "ASAS-SN",
            ("2014ApJ...788...48S", "https://doi.org/10.1093/mnras/stac3801"),
            (),
        ),
        ("ASAS-SN", ("2014ApJ...788...48S", "doi:10.1093/MNRAS/stz844"), ()),
        # TESS names no paper to cite, so nothing is asked.
        ("TESS", ("TEST-REF-1",), ()),
    ],
)
def test_missing_survey_references(
    survey: str, references: tuple[str, ...], lacking: tuple[str, ...]
) -> None:
    audit_input = make(**{**FROM_ZTF, "survey": survey, "references": references})
    assert missing_survey_references(audit_input, PROFILE) == lacking
    finding = check_completeness(audit_input, CONFIG, None, PROFILE)
    assert finding.metrics["missing_survey_references"] == lacking
    assert ("survey_reference" in finding.metrics["missing_fields"]) is bool(lacking)
    assert finding.severity is (Severity.WARN if lacking else Severity.PASS)


def test_survey_reference_reason_names_labels_and_source() -> None:
    finding = check_completeness(
        make(**FROM_ZTF, references=("TEST-REF-1",)), CONFIG, None, PROFILE
    )
    assert finding.reason is not None
    assert ZTF_LABELS[0] in finding.reason
    assert "https://irsa.ipac.caltech.edu/Missions/ztf.html" in finding.reason


def test_survey_references_are_suggested_when_references_are_missing() -> None:
    audit_input = make(**FROM_ZTF)
    assert missing_fields(audit_input, PROFILE) == ("references",)
    finding = check_completeness(audit_input, CONFIG, None, PROFILE)
    assert finding.metrics["missing_survey_references"] == ()
    assert finding.reason is not None
    assert f"for ZTF data, cite {ZTF_LABELS[0]}" in finding.reason


def test_requirements_profile_matches_spec() -> None:
    """The profile ID in code and SPEC must agree; changing the list changes it."""
    spec = (Path(__file__).resolve().parents[2] / "SPEC.md").read_text(encoding="utf-8")
    profiles = set(re.findall(r"requirements profile `([^`]+)`", spec))
    assert profiles == {DEFAULT_REQUIREMENTS_PROFILE}


# --- window aliases (shared helper) ----------------------------------------


def test_window_aliases_hand_computed() -> None:
    aliases = window_aliases(0.3, (SIDEREAL_DAY, SYNODIC_MONTH), (1,))
    assert [(a.window_period_days, a.k) for a in aliases] == [
        (SIDEREAL_DAY, -1),
        (SIDEREAL_DAY, 1),
        (SYNODIC_MONTH, -1),
        (SYNODIC_MONTH, 1),
    ]
    expected = [0.42907490, 0.23062352, 0.30307897, 0.29698296]
    for alias, period in zip(aliases, expected, strict=True):
        assert alias.period_days == pytest.approx(period, abs=PERIOD_TOL)


def test_window_aliases_fold_negative_frequency() -> None:
    # 1/5 d - 1/T = -0.80273793 per day, observed as +0.80273793.
    aliases = window_aliases(5.0, (SIDEREAL_DAY,), (1,))
    assert [a.k for a in aliases] == [-1, 1]
    expected = [1.24573661, 0.83143634]
    for alias, period in zip(aliases, expected, strict=True):
        assert alias.period_days == pytest.approx(period, abs=PERIOD_TOL)


def test_window_aliases_skip_zero_frequency() -> None:
    # 1/T - 1/T is zero, which has no period.
    aliases = window_aliases(SIDEREAL_DAY, (SIDEREAL_DAY,), (1,))
    assert [a.k for a in aliases] == [1]


def test_window_aliases_reject_non_positive_period() -> None:
    with pytest.raises(ValueError):
        window_aliases(0.0, (SIDEREAL_DAY,), (1,))


# --- PERIOD_ALIAS --------------------------------------------------------------


def vsx_record(cache_status: CacheStatus = CacheStatus.HIT) -> SourceRecord:
    return SourceRecord(
        source=Source.VSX,
        release_or_snapshot="synthetic-vsx-v1",
        query_timestamp_utc=None if cache_status is CacheStatus.MISS else NOW,
        cache_status=cache_status,
        attempts=0,
        parameters={},
    )


def gaia_record() -> SourceRecord:
    return vsx_record().model_copy(update={"source": Source.GAIA})


def vsx_finding(
    severity: Severity = Severity.PASS,
    vsx_period: float | None = None,
    cache_status: CacheStatus = CacheStatus.HIT,
) -> Finding:
    not_checked = severity is Severity.NOT_CHECKED
    return Finding(
        check_id=CheckId.VSX_CROSSMATCH,
        severity=severity,
        summary="synthetic",
        reason=None if severity is Severity.PASS else "synthetic reason",
        reason_code=ReasonCode.OFFLINE_MISS if not_checked else None,
        metrics={"vsx_name": "TEST J081349.4-454040", "vsx_period_days": vsx_period},
        provenance=Provenance(
            thresholds={}, sources=(gaia_record(), vsx_record(cache_status))
        ),
    )


OFFLINE = vsx_finding(Severity.NOT_CHECKED, cache_status=CacheStatus.MISS)
NO_MATCH = vsx_finding()


def alias(period: float | None, vsx: Finding) -> Finding:
    fields = {} if period is None else {"period_days": period}
    return check_period_alias(make(**fields), CONFIG, vsx)


def test_no_period_is_input_missing() -> None:
    finding = alias(None, NO_MATCH)
    assert finding.severity is Severity.NOT_CHECKED
    assert finding.reason_code is ReasonCode.INPUT_MISSING
    assert finding.provenance.sources == ()


@pytest.mark.parametrize(
    "period",
    [
        0.5,  # 0.5 x sidereal day, off by 0.27%
        SIDEREAL_DAY,
        2 * SIDEREAL_DAY,
        14.77,  # half the synodic month
        SYNODIC_MONTH,
        59.06,
    ],
)
def test_trap_values_warn(period: float) -> None:
    finding = alias(period, NO_MATCH)
    assert finding.severity is Severity.WARN
    assert finding.metrics["trap_hits"]


def test_ordinary_period_without_catalog_period_passes() -> None:
    finding = alias(0.42, NO_MATCH)
    assert finding.severity is Severity.PASS
    assert finding.metrics["catalog_test"] == "NO_CATALOG_PERIOD"
    assert [r.source for r in finding.provenance.sources] == [Source.VSX]
    assert finding.reason is not None and "could not be checked" in finding.reason


def test_unavailable_catalog_is_not_checked_with_its_reason_code() -> None:
    finding = alias(0.42, OFFLINE)
    assert finding.severity is Severity.NOT_CHECKED
    assert finding.reason_code is ReasonCode.OFFLINE_MISS
    assert finding.metrics["catalog_test"] == "NOT_CHECKED"
    assert [r.source for r in finding.provenance.sources] == [Source.VSX]


def test_trap_value_outranks_unavailable_catalog() -> None:
    finding = alias(SIDEREAL_DAY, OFFLINE)
    assert finding.severity is Severity.WARN
    assert finding.reason_code is None


@pytest.mark.parametrize(
    ("period", "vsx_period", "relation"),
    [
        (0.42, 0.84, "HALF"),
        (1.68, 0.84, "DOUBLE"),
        (0.42907490, 0.3, "WINDOW_ALIAS"),  # sidereal alias of 0.3 d
        (0.30307897, 0.3, "WINDOW_ALIAS"),  # lunar alias of 0.3 d
        (1.24573661, 5.0, "WINDOW_ALIAS"),  # sidereal alias, negative frequency
        (5.0, 1.24573661, "WINDOW_ALIAS"),  # and the other way round
        (0.42 * 1.004, 0.84, "HALF"),  # inside the 0.5% tolerance
        (0.42 * 1.006, 0.84, None),  # outside it
        (0.42, 0.42, None),  # same period
    ],
)
def test_relation_to_catalog_period(
    period: float, vsx_period: float, relation: str | None
) -> None:
    finding = alias(period, vsx_finding(Severity.WARN, vsx_period=vsx_period))
    assert finding.metrics["vsx_relation"] == relation
    assert finding.metrics["catalog_test"] == "RUN"
    expected = Severity.MANUAL_REVIEW if relation else Severity.PASS
    assert finding.severity is expected


@pytest.mark.parametrize(
    ("period", "vsx_period"),
    [
        (0.1, 0.1),  # its lunar aliases are 0.34% away
        (0.05496, 0.0549644),  # a few digits short, still far nearer than an alias
        (0.02, 0.02),
    ],
)
def test_short_period_agreeing_with_vsx_passes(
    period: float, vsx_period: float
) -> None:
    finding = alias(period, vsx_finding(Severity.WARN, vsx_period=vsx_period))
    assert finding.severity is Severity.PASS
    assert finding.metrics["vsx_relation"] is None
    assert finding.metrics["catalog_test"] == "RUN"


@pytest.mark.parametrize(
    ("period", "vsx_period"),
    [
        (0.055, 0.0549644),  # rounded: only ~2 times nearer than the alias
        (0.10017, 0.1),  # halfway to the lunar alias
    ],
)
def test_short_period_too_coarse_to_tell_from_an_alias(
    period: float, vsx_period: float
) -> None:
    finding = alias(period, vsx_finding(Severity.WARN, vsx_period=vsx_period))
    assert finding.severity is Severity.MANUAL_REVIEW
    assert finding.metrics["vsx_relation"] == "WINDOW_ALIAS"
    assert finding.reason is not None
    assert "agrees with the VSX period" in finding.reason
    assert "more digits" in finding.reason
    assert "may be an alias of the other" not in finding.reason


def test_lunar_alias_of_a_short_period_is_still_flagged() -> None:
    lunar_alias = 1.0 / (1.0 / 0.1 - 1.0 / 29.530589)
    finding = alias(lunar_alias, vsx_finding(Severity.WARN, vsx_period=0.1))
    assert finding.severity is Severity.MANUAL_REVIEW
    assert finding.metrics["vsx_relation"] == "WINDOW_ALIAS"


@pytest.mark.parametrize(
    ("factor", "unit"), [(24.0, "HOURS"), (24.0 * 1.004, "HOURS"), (1440.0, "MINUTES")]
)
def test_period_in_the_wrong_unit_warns(factor: float, unit: str) -> None:
    finding = alias(0.34 * factor, vsx_finding(Severity.FAIL, vsx_period=0.34))
    assert finding.severity is Severity.WARN
    assert finding.metrics["vsx_relation"] == unit
    assert finding.summary == "period may be in the wrong unit"
    assert finding.reason is not None
    assert f"was it given in {unit.lower()}?" in finding.reason


@pytest.mark.parametrize(
    ("period", "text"),
    [
        (0.84, "P agrees with the VSX period 0.84 d"),
        (3.1, "P = 3.1 d differs from the VSX period 0.84 d"),
    ],
)
def test_pass_says_how_the_period_compares_with_vsx(period: float, text: str) -> None:
    finding = alias(period, vsx_finding(Severity.FAIL, vsx_period=0.84))
    assert finding.severity is Severity.PASS
    assert finding.reason is not None and text in finding.reason


@pytest.mark.parametrize("period", [1.9945, 59.06])
def test_same_period_at_twice_a_window_is_only_a_trap_value(period: float) -> None:
    # There a period is its own alias, so agreeing with VSX is no alias
    # relation; test (a) still warns about the trap value.
    finding = alias(period, vsx_finding(Severity.WARN, vsx_period=period))
    assert finding.severity is Severity.WARN
    assert finding.metrics["vsx_relation"] is None


def test_agreement_factor_is_read_from_config(tmp_path: Path) -> None:
    override = tmp_path / "strict.toml"
    override.write_text("alias_agreement_factor = 1.0\n", encoding="utf-8")
    finding = check_period_alias(
        make(period_days=0.055),
        load_config(override),
        vsx_finding(Severity.WARN, vsx_period=0.0549644),
    )
    assert finding.severity is Severity.PASS


def test_stale_catalog_data_caps_pass_at_warn() -> None:
    stale = vsx_finding(Severity.WARN, cache_status=CacheStatus.STALE_OFFLINE)
    finding = alias(0.42, stale)
    assert finding.severity is Severity.WARN
    assert finding.reason is not None and "expired cache" in finding.reason


def test_alias_candidates_are_reported() -> None:
    candidates = alias(0.3, NO_MATCH).metrics["alias_candidates"]
    assert isinstance(candidates, tuple)
    assert len(candidates) == 4
    first = candidates[0]
    assert isinstance(first, dict)
    assert first["k"] == -1
    assert first["period_days"] == pytest.approx(0.42907490, abs=PERIOD_TOL)


def test_thresholds_recorded() -> None:
    assert set(alias(0.42, NO_MATCH).provenance.thresholds) == {
        "alias_agreement_factor",
        "alias_multiples",
        "alias_orders_k",
        "alias_rel_tol",
        "alias_window_periods_days",
    }


def test_caller_contract() -> None:
    wrong_check = NO_MATCH.model_copy(update={"check_id": CheckId.PSF_CONTAMINATION})
    with pytest.raises(ValueError):
        alias(0.42, wrong_check)
    bad_metric = vsx_finding(Severity.WARN).model_copy(
        update={"metrics": {"vsx_period_days": "0.84"}}
    )
    with pytest.raises(ValueError):
        alias(0.42, bad_metric)
