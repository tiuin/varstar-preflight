"""Input boundary: parsing and validation of ``AuditInput`` (SPEC 2.1, 2.2)."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

from vsxlint.models import (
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
    assert audit_input.offline is False
    assert audit_input.survey is None
    assert audit_input.variability_kind is None


def test_all_fields_accepted() -> None:
    audit_input = make(
        coord_epoch_mjd_utc=60000.0,
        period_days=0.42,
        amplitude_mag=0.35,
        band="V",
        survey="ZTF",
        variability_kind="periodic",
        ephemeris_epoch_bjd_tdb=2460000.5,
        peak_epoch_mjd_utc=60001.25,
        lightcurve_csv="lc.csv",
        gaia_release="DR3",
        offline=True,
    )
    assert audit_input.survey is Survey.ZTF
    assert audit_input.variability_kind is VariabilityKind.PERIODIC
    assert audit_input.lightcurve_csv == Path("lc.csv")


def test_integer_values_accepted_for_floats() -> None:
    assert make(period_days=2).period_days == 2.0


@pytest.mark.parametrize("field", ["period_days", "amplitude_mag", "radius_arcsec"])
@pytest.mark.parametrize("value", [0.0, -1.0, math.nan, math.inf])
def test_non_positive_or_non_finite_rejected(field: str, value: float) -> None:
    with pytest.raises(ValueError):
        make(**{field: value})


@pytest.mark.parametrize(
    "field",
    ["coord_epoch_mjd_utc", "ephemeris_epoch_bjd_tdb", "peak_epoch_mjd_utc"],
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
        {"gaia_release": "DR4"},
        {"gaia_release": "DR2"},
        {"band": ""},
        {"band": "  "},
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
