"""Input boundary: parsing and validation of ``AuditInput`` (SPEC 2.1, 2.2)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from varstar_preflight.models import (
    J2000_MJD_UTC,
    AuditInput,
    GaiaRelease,
    SkyPosition,
    Survey,
    VariabilityKind,
)

DEG_TOL = 1e-9


def make(**fields: Any) -> AuditInput:
    fields.setdefault("ra", 123.456)
    fields.setdefault("dec", -45.678)
    return AuditInput.from_user(**fields)


# --- positions -------------------------------------------------------------


@pytest.mark.parametrize(
    ("ra", "dec", "ra_deg", "dec_deg"),
    [
        (123.456, -45.678, 123.456, -45.678),
        (0, 0, 0.0, 0.0),
        ("123.456", "-45.678", 123.456, -45.678),
        ("08:13:49.44", "-45:40:40.8", 123.456, -45.678),
        ("08 13 49.44", "-45 40 40.8", 123.456, -45.678),
        ("08h13m49.44s", "-45d40m40.8s", 123.456, -45.678),
        ("123d27m21.6s", "+45:30:00", 123.456, 45.5),
        (" 08:13:49.44 ", " -45:40:40.8 ", 123.456, -45.678),
        # Negative zero degrees: the sign must survive the 0 in the degree field.
        ("00:00:00", "-00:30:00", 0.0, -0.5),
        ("00:00:00", "-00 30 00", 0.0, -0.5),
        (359.999999, 90.0, 359.999999, 90.0),
        (0.0, -90.0, 0.0, -90.0),
    ],
)
def test_position_parses(
    ra: float | str, dec: float | str, ra_deg: float, dec_deg: float
) -> None:
    position = SkyPosition.parse(ra, dec)
    assert position.ra_deg == pytest.approx(ra_deg, abs=DEG_TOL)
    assert position.dec_deg == pytest.approx(dec_deg, abs=DEG_TOL)


def test_position_keeps_raw_input() -> None:
    position = SkyPosition.parse("08:13:49.44", -45.678)
    assert position.ra_input == "08:13:49.44"
    assert position.dec_input == "-45.678"


@pytest.mark.parametrize(
    ("ra", "dec"),
    [
        (360.0, 0.0),
        (-0.001, 0.0),
        (0.0, 90.0001),
        (0.0, -90.0001),
        # astropy turns 24h into 359.99999999999994 deg with only a warning.
        ("24:00:00", "0:0:0"),
        ("12:60:00", "0:0:0"),
        ("12:00:60", "0:0:0"),
        # Degrees written as sexagesimal RA are read as hours: 123 h is illegal.
        ("123:27:21.6", "0:0:0"),
        ("12:00:00", "0:60:00"),
        ("12:xx:00", "0"),
        ("", "0"),
        ("0", "   "),
        (math.nan, 0.0),
        (0.0, math.inf),
        ("nan", "0"),
        ("0", "-inf"),
        (True, 0.0),
        (None, 0.0),
        ([1.0], 0.0),
    ],
)
def test_position_rejected(ra: Any, dec: Any) -> None:
    with pytest.raises(ValueError):
        SkyPosition.parse(ra, dec)


# --- the rest of the input -------------------------------------------------


def test_defaults() -> None:
    audit_input = make()
    assert audit_input.coord_epoch_mjd_utc == J2000_MJD_UTC
    assert audit_input.gaia_release is GaiaRelease.DR3
    assert audit_input.offline is True
    assert audit_input.survey is None
    assert audit_input.variability_kind is None


def test_all_fields_accepted() -> None:
    audit_input = make(
        coord_epoch_mjd_utc=60000.0,
        max_mag=12.1,
        min_mag=12.45,
        range_band="V",
        variability_type="EA",
        variability_kind="periodic",
        period_days=0.42,
        ephemeris_epoch_hjd_utc=2460000.5,
        peak_epoch_mjd_utc=60001.25,
        survey="ZTF",
        survey_id="TEST J000000.0+000000",
        references=["TEST-REF-1", "TEST-REF-2"],
        lightcurve_csv="lc.csv",
        gaia_release="DR3",
        offline=True,
    )
    assert audit_input.survey is Survey.ZTF
    assert audit_input.variability_kind is VariabilityKind.PERIODIC
    assert audit_input.lightcurve_csv == Path("lc.csv")
    assert audit_input.references == ("TEST-REF-1", "TEST-REF-2")
    assert audit_input.amplitude == (pytest.approx(0.35), "V")


def test_mean_form_gives_amplitude() -> None:
    audit_input = make(
        mean_mag=14.0, mean_band="V", amplitude_mag=0.2, amplitude_band="CV"
    )
    assert audit_input.amplitude == (0.2, "CV")


def test_incomplete_form_gives_no_amplitude() -> None:
    assert make(max_mag=12.0, min_mag=12.5).amplitude is None
    assert make(amplitude_mag=0.3).amplitude is None
    assert make().amplitude is None


def test_negative_magnitudes_accepted() -> None:
    # Bright stars have negative magnitudes; only the order is constrained.
    assert make(max_mag=-1.2, min_mag=-0.8, range_band="V").amplitude is not None


def test_full_hjd_boundary() -> None:
    assert make(ephemeris_epoch_hjd_utc=2400000.5).ephemeris_epoch_hjd_utc == 2400000.5
    with pytest.raises(ValueError, match="reduced"):
        make(ephemeris_epoch_hjd_utc=60000.5)


MJD_FIELDS = ["coord_epoch_mjd_utc", "peak_epoch_mjd_utc"]


@pytest.mark.parametrize("field", MJD_FIELDS)
@pytest.mark.parametrize("value", [10000.0, 51544.5, 2400000.4])
def test_observed_mjd_accepted(field: str, value: float) -> None:
    assert getattr(make(**{field: value}), field) == value


@pytest.mark.parametrize("field", MJD_FIELDS)
@pytest.mark.parametrize(
    ("value", "message"),
    [
        (2459464.385, "is a Julian Date, not an MJD.*did you mean 59463.885"),
        (2400000.5, "is a Julian Date"),
        (2016.0, "if it is a year, its MJD is 57388.0"),
        (2016.5, "if it is a year, its MJD is 57571.0"),
        (9999.9, "too small for an MJD"),
        (1325.3, r"TESS time \(BTJD\), MJD = BTJD \+ 56999.5, here 58324.8"),
        (900.0, "another shortened Julian Date"),
        (-5.0, "too small for an MJD"),
    ],
)
def test_impossible_mjd_rejected_with_a_hint(
    field: str, value: float, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        make(**{field: value})


def test_no_year_hint_for_numbers_that_are_no_year() -> None:
    with pytest.raises(ValueError) as error:
        make(peak_epoch_mjd_utc=9000.5)
    assert "if it is a year" not in str(error.value)


def test_integer_values_accepted_for_floats() -> None:
    assert make(period_days=2).period_days == 2.0


@pytest.mark.parametrize("field", ["period_days", "amplitude_mag", "radius_arcsec"])
@pytest.mark.parametrize("value", [0.0, -1.0, math.nan, math.inf])
def test_non_positive_or_non_finite_rejected(field: str, value: float) -> None:
    with pytest.raises(ValueError):
        make(**{field: value})


def test_blending_radius_is_bounded() -> None:
    """A huge radius would turn the neighbor query into a heavy request (TP-52)."""
    assert make(radius_arcsec=300.0).radius_arcsec == 300.0
    with pytest.raises(ValueError, match="300"):
        make(radius_arcsec=300.5)


@pytest.mark.parametrize(
    "field",
    ["coord_epoch_mjd_utc", "ephemeris_epoch_hjd_utc", "peak_epoch_mjd_utc"],
)
@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf])
def test_non_finite_epochs_rejected(field: str, value: float) -> None:
    with pytest.raises(ValueError):
        make(**{field: value})


@pytest.mark.parametrize(
    "fields",
    [
        {"survey": "ZTF", "radius_arcsec": 10.0},
        {"survey": "SDSS"},
        {"variability_kind": "eclipsing"},
        {"gaia_release": "DR2"},
        {"range_band": ""},
        {"mean_band": "  "},
        {"variability_type": " "},
        {"survey_id": ""},
        {"references": []},
        {"references": ["2019PASP..131a8003M", "2019PASP..131a8003M"]},
        {"references": [""]},
        {"max_mag": 12.5, "min_mag": 12.5},  # max is the brighter end
        {"max_mag": 13.0, "min_mag": 12.0},
        {"max_mag": 12.0, "mean_mag": 12.2},  # the two forms never mix
        {"min_mag": 12.0, "amplitude_mag": 0.2},
        {"range_band": "V", "amplitude_band": "V"},
        {"max_mag": math.nan},
        {"period_days": "0.42"},
        {"period_days": True},
        {"offline": "yes"},
        {"not_a_field": 1},
    ],
)
def test_invalid_input_rejected(fields: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        make(**fields)


def test_input_is_frozen() -> None:
    audit_input = make()
    with pytest.raises(ValueError):
        audit_input.period_days = 1.0  # type: ignore[misc]
