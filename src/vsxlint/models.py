"""Frozen boundary types: inputs, findings, the audit report.

Every caller (library, CLI, golden-test runner) builds an ``AuditInput``;
validation happens here once. Invalid input raises ``ValueError`` (pydantic's
``ValidationError`` is a subclass), which the CLI maps to exit code 2.

Leaf module: imports nothing else from ``vsxlint``.
"""

from __future__ import annotations

import warnings
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Self

import astropy.units as u
from astropy.coordinates import Angle
from astropy.utils.exceptions import AstropyWarning
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# J2000.0 is JD 2451545.0 TT; the ~64 s TT-UTC offset is ignored (SPEC 2.1).
J2000_MJD_UTC = 51544.5


class Survey(StrEnum):
    ASAS_SN = "ASAS-SN"
    ZTF = "ZTF"
    ATLAS = "ATLAS"
    TESS = "TESS"


class VariabilityKind(StrEnum):
    PERIODIC = "periodic"
    APERIODIC = "aperiodic"


class GaiaRelease(StrEnum):
    DR3 = "DR3"
    DR4 = "DR4"


# DR4 is enabled only after its tables are verified and a DR4 fixture passes (TP-09).
ENABLED_GAIA_RELEASES = frozenset({GaiaRelease.DR3})

PositiveFloat = Annotated[float, Field(gt=0.0)]


class FrozenModel(BaseModel):
    """Base for boundary types: immutable, no type coercion, no unknown fields.

    NaN and infinity are rejected for every float field.
    """

    model_config = ConfigDict(
        frozen=True, strict=True, extra="forbid", allow_inf_nan=False
    )


def _parse_angle_deg(value: object, axis: str) -> float:
    """Degrees from a number (degrees) or a sexagesimal string.

    Sexagesimal RA is read as hours and Dec as degrees; explicit unit markers
    (``h``, ``d``, ``m``, ``s``) override that. Range checks happen in
    ``SkyPosition``; this function only parses.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(
            f"{axis} must be decimal degrees or a sexagesimal string, "
            f"not {type(value).__name__}"
        )
    if not isinstance(value, str):
        return float(value)
    text = value.strip()
    try:
        return float(text)
    except ValueError:
        pass
    default_unit = u.hourangle if axis == "ra" else u.deg
    # astropy only warns on out-of-range fields (e.g. 24h becomes 359.99... deg);
    # for user input any astropy warning means the value is invalid.
    with warnings.catch_warnings():
        warnings.simplefilter("error", AstropyWarning)
        try:
            angle = Angle(text, unit=default_unit)
        except (ValueError, TypeError, u.UnitsError, AstropyWarning) as exc:
            hint = (
                " (sexagesimal RA is read as hours; write degrees as e.g. '123d27m00s')"
                if axis == "ra"
                else ""
            )
            raise ValueError(f"cannot parse {axis} {value!r}{hint}") from exc
    return float(angle.deg)


class SkyPosition(FrozenModel):
    """An ICRS position as the user gave it and as parsed to degrees.

    Raw and parsed values are separate fields and neither is ever overwritten.
    """

    ra_input: str
    dec_input: str
    ra_deg: Annotated[float, Field(ge=0.0, lt=360.0)]
    dec_deg: Annotated[float, Field(ge=-90.0, le=90.0)]

    @classmethod
    def parse(cls, ra: float | str, dec: float | str) -> Self:
        return cls(
            ra_input=str(ra),
            dec_input=str(dec),
            ra_deg=_parse_angle_deg(ra, "ra"),
            dec_deg=_parse_angle_deg(dec, "dec"),
        )


class AuditInput(FrozenModel):
    """Everything one audit needs from the user (SPEC 2.1), validated."""

    position: SkyPosition
    coord_epoch_mjd_utc: float = J2000_MJD_UTC
    period_days: PositiveFloat | None = None
    amplitude_mag: PositiveFloat | None = None
    band: str | None = None
    survey: Annotated[Survey | None, Field(strict=False)] = None
    radius_arcsec: PositiveFloat | None = None
    variability_kind: Annotated[VariabilityKind | None, Field(strict=False)] = None
    ephemeris_epoch_bjd_tdb: float | None = None
    peak_epoch_mjd_utc: float | None = None
    lightcurve_csv: Annotated[Path | None, Field(strict=False)] = None
    gaia_release: Annotated[GaiaRelease, Field(strict=False)] = GaiaRelease.DR3
    offline: bool = False

    @classmethod
    def from_user(cls, ra: float | str, dec: float | str, **fields: Any) -> Self:
        """Build from the ``audit()`` keyword names (``ra``, ``dec``, ...)."""
        return cls.model_validate({"position": SkyPosition.parse(ra, dec), **fields})

    @field_validator("band")
    @classmethod
    def _band_not_blank(cls, band: str | None) -> str | None:
        if band is not None and not band.strip():
            raise ValueError("band must not be blank")
        return band

    @model_validator(mode="after")
    def _check_combinations(self) -> Self:
        if self.survey is not None and self.radius_arcsec is not None:
            raise ValueError("give either survey or radius_arcsec, not both")
        if self.gaia_release not in ENABLED_GAIA_RELEASES:
            raise ValueError(f"Gaia {self.gaia_release} is not enabled yet")
        return self
