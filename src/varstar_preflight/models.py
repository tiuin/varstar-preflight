"""Frozen boundary types: inputs, findings, the audit report.

Every caller (library, CLI, golden-test runner) builds an ``AuditInput``;
validation happens here once. Invalid input raises ``ValueError`` (pydantic's
``ValidationError`` is a subclass), which the CLI maps to exit code 2.

Leaf module: imports nothing else from ``varstar_preflight``.
"""

from __future__ import annotations

import json
import warnings
from collections.abc import Iterable, Mapping
from datetime import date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import (
    Annotated,
    Any,
    Final,
    Generic,
    Literal,
    Protocol,
    Self,
    TypeVar,
)

import astropy.units as u
from astropy.coordinates import Angle
from astropy.utils.exceptions import AstropyWarning
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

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


# Releases ESA is still updating after publication (known issues, a pending
# final update): used only when asked for (gaia_release, CLI --gaia-release)
# and flagged as experimental in every summary until confirmed stable
# (BACKLOG TP-09). The default stays the newest stable release.
EXPERIMENTAL_GAIA_RELEASES = frozenset({GaiaRelease.DR4})

PositiveFloat = Annotated[float, Field(gt=0.0)]


def _not_blank(text: str) -> str:
    if not text.strip():
        raise ValueError("must not be blank")
    return text


# Rules enforced by a validator with a friendlier message than pydantic's are
# also declared for the generated JSON Schema (``schemas/``, TP-50) through
# ``json_schema_extra``, from the same constants, so the two cannot drift.
NOT_BLANK_PATTERN = r"\S"

# Free text the user supplies (passbands, names, references): never blank.
Label = Annotated[
    str,
    AfterValidator(_not_blank),
    Field(json_schema_extra={"pattern": NOT_BLANK_PATTERN}),
]

# Earliest plausible full HJD: MJD 0 (1858-11-17). A smaller value is almost
# always a reduced date (HJD - 2400000), which VSX does not accept.
MIN_FULL_JD = 2400000.5
FullJd = Annotated[float, Field(json_schema_extra={"minimum": MIN_FULL_JD})]

# Earliest MJD accepted for an observation: 1886-04-04, before nearly all survey
# photometry. A smaller number is a year or a shortened Julian Date typed as an
# MJD; one from MIN_FULL_JD up is a full Julian Date (TP-75).
MIN_OBSERVED_MJD = 10000.0
# TESS times (BTJD) are BJD - 2457000. As an MJD this ignores the correction to the
# Solar System barycentre and TDB - UTC, together under 10 minutes.
TESS_TIME_TO_MJD = 56999.5
FIRST_TESS_TIME = 1300.0  # just before its first observations, July 2018
_MJD_OF_ORDINAL_0 = -678576  # datetime.date ordinals count from 0001-01-01 = 1


def observed_mjd(mjd: float) -> float:
    """``mjd``, or a ``ValueError`` saying what the number looks like instead."""
    if mjd >= MIN_FULL_JD:
        raise ValueError(
            f"{mjd} is a Julian Date, not an MJD (MJD = JD - 2400000.5); "
            f"did you mean {round(mjd - MIN_FULL_JD, 6)}?"
        )
    if mjd < MIN_OBSERVED_MJD:
        hints = []
        if 1800 <= mjd < 2200:
            year = int(mjd)
            new_year = date(year, 1, 1).toordinal() + _MJD_OF_ORDINAL_0
            days = date(year + 1, 1, 1).toordinal() - date(year, 1, 1).toordinal()
            hints.append(
                f"if it is a year, its MJD is "
                f"{round(new_year + (mjd - year) * days, 2)}"
            )
        if mjd >= FIRST_TESS_TIME:
            hints.append(
                f"if it is a TESS time (BTJD), MJD = BTJD + {TESS_TIME_TO_MJD}, "
                f"here {round(mjd + TESS_TIME_TO_MJD, 6)}"
            )
        hints.append(
            "if it is another shortened Julian Date, use MJD = JD - 2400000.5 "
            "with the full JD"
        )
        raise ValueError(
            f"{mjd} is too small for an MJD of an observation (at least "
            f"{MIN_OBSERVED_MJD:.0f}, in 1886); {'; '.join(hints)}"
        )
    return mjd


ObservedMjd = Annotated[
    float,
    AfterValidator(observed_mjd),
    Field(
        json_schema_extra={
            "minimum": MIN_OBSERVED_MJD,
            "exclusiveMaximum": MIN_FULL_JD,
        }
    ),
]

# The two ways VSX accepts a magnitude range (VSX guidelines IV.c): maximum and
# minimum in one passband, or a catalogue (mean) magnitude plus the amplitude
# in another passband. One meaning per field: the forms never mix.
RANGE_FORM = ("max_mag", "min_mag", "range_band")
MEAN_FORM = ("mean_mag", "mean_band", "amplitude_mag", "amplitude_band")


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


# Largest user blending radius (SPEC 2.1, TP-52): above every survey's PSF
# radius (TESS 120"), and small enough that the Gaia neighbor query stays a
# light request for the service.
MAX_BLENDING_RADIUS_ARCSEC: Final = 300.0


class AuditInput(FrozenModel):
    """Everything one audit needs from the user (SPEC 2.1), validated.

    Field meanings follow the VSX submission guidelines (SPEC 3.2 #5): ``max_mag``
    is the magnitude at maximum light (brightest, smallest number).
    """

    position: SkyPosition
    coord_epoch_mjd_utc: ObservedMjd = J2000_MJD_UTC
    # Magnitude range: RANGE_FORM or MEAN_FORM, never both.
    max_mag: float | None = None
    min_mag: float | None = None
    range_band: Label | None = None
    mean_mag: float | None = None
    mean_band: Label | None = None
    amplitude_mag: PositiveFloat | None = None
    amplitude_band: Label | None = None
    # Classification and elements
    variability_type: Label | None = None
    variability_kind: Annotated[VariabilityKind | None, Field(strict=False)] = None
    period_days: PositiveFloat | None = None
    ephemeris_epoch_hjd_utc: FullJd | None = None
    peak_epoch_mjd_utc: ObservedMjd | None = None
    # Where the candidate was found
    survey: Annotated[Survey | None, Field(strict=False)] = None
    radius_arcsec: (
        Annotated[float, Field(gt=0.0, le=MAX_BLENDING_RADIUS_ARCSEC)] | None
    ) = None
    survey_id: Label | None = None
    references: (
        Annotated[
            tuple[Label, ...],
            Field(json_schema_extra={"minItems": 1, "uniqueItems": True}),
        ]
        | None
    ) = Field(default=None, strict=False)
    lightcurve_csv: Annotated[Path | None, Field(strict=False)] = None
    gaia_release: Annotated[GaiaRelease, Field(strict=False)] = GaiaRelease.DR3
    # Network access is opt-in (SPEC 2.1, TP-53): only offline=False queries services.
    offline: bool = True

    @classmethod
    def from_user(cls, ra: float | str, dec: float | str, **fields: Any) -> Self:
        """Build from the ``audit()`` keyword names (``ra``, ``dec``, ...)."""
        return cls.model_validate({"position": SkyPosition.parse(ra, dec), **fields})

    @field_validator("references")
    @classmethod
    def _references_listed(
        cls, references: tuple[str, ...] | None
    ) -> tuple[str, ...] | None:
        if references is not None:
            if not references:
                raise ValueError("references must not be empty; omit it instead")
            if len(set(references)) != len(references):
                raise ValueError("references must not repeat")
        return references

    @field_validator("ephemeris_epoch_hjd_utc")
    @classmethod
    def _full_hjd(cls, epoch: float | None) -> float | None:
        if epoch is not None and epoch < MIN_FULL_JD:
            raise ValueError(
                f"ephemeris_epoch_hjd_utc {epoch} looks reduced; VSX expects the "
                f"full HJD (e.g. 2460000.5), at least {MIN_FULL_JD}"
            )
        return epoch

    @model_validator(mode="after")
    def _check_combinations(self) -> Self:
        if self.survey is not None and self.radius_arcsec is not None:
            raise ValueError("give either survey or radius_arcsec, not both")
        range_given = [name for name in RANGE_FORM if getattr(self, name) is not None]
        mean_given = [name for name in MEAN_FORM if getattr(self, name) is not None]
        if range_given and mean_given:
            raise ValueError(
                f"give the magnitude range either as {', '.join(RANGE_FORM)} or as "
                f"{', '.join(MEAN_FORM)}, not both (got {range_given + mean_given})"
            )
        if (
            self.max_mag is not None
            and self.min_mag is not None
            and self.max_mag >= self.min_mag
        ):
            raise ValueError(
                "max_mag is the magnitude at maximum light (brightest), so it "
                f"must be smaller than min_mag; got {self.max_mag} >= {self.min_mag}"
            )
        return self

    @property
    def amplitude(self) -> tuple[float, str] | None:
        """Amplitude and its passband, from whichever form is complete, else None."""
        if (
            self.max_mag is not None
            and self.min_mag is not None
            and self.range_band is not None
        ):
            return self.min_mag - self.max_mag, self.range_band
        if self.amplitude_mag is not None and self.amplitude_band is not None:
            return self.amplitude_mag, self.amplitude_band
        return None


def describe_input_error(exc: ValueError) -> str:
    """A validation error as one line per problem, for people.

    Drops pydantic's type details and documentation links; other
    ``ValueError`` messages are returned unchanged.
    """
    if not isinstance(exc, ValidationError):
        return str(exc)
    problems = []
    for error in exc.errors(include_url=False):
        field = ".".join(str(part) for part in error["loc"] if part != "position")
        message = error["msg"].removeprefix("Value error, ")
        problems.append(f"{field}: {message}" if field else message)
    return "; ".join(problems)


# --- Report (SPEC 3.1, 4) -------------------------------------------------------

SCHEMA_VERSION: Final = "3.0.0"

DISCLAIMER = (
    "varstar-preflight assists with checking a candidate; it does not decide. A clean "
    "report is not a discovery claim and does not mean a VSX submission will be "
    "accepted. A report with failures is something to possibly check further. "
    "Verify findings independently. You and the VSX moderators have the final word "
    "on decisions, using your own judgement. varstar-preflight is a linter/checking "
    "assistant tool intended to be useful before actual submissions."
)


class Severity(StrEnum):
    PASS = "PASS"
    WARN = "WARN"
    FAIL = "FAIL"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    NOT_CHECKED = "NOT_CHECKED"

    @property
    def rank(self) -> int:
        """Position in the worst-to-best order of SPEC 3.1 (higher is worse)."""
        return _SEVERITY_RANK[self]


_SEVERITY_RANK = {
    Severity.PASS: 0,
    Severity.NOT_CHECKED: 1,
    Severity.WARN: 2,
    Severity.MANUAL_REVIEW: 3,
    Severity.FAIL: 4,
}


def worst(severities: Iterable[Severity]) -> Severity:
    """Worst severity by the SPEC 3.1 order; at least one is required."""
    ranked = list(severities)
    if not ranked:
        raise ValueError("worst() needs at least one severity")
    return max(ranked, key=lambda s: s.rank)


class CheckId(StrEnum):
    """Canonical check IDs, in report order (SPEC 3.2)."""

    VSX_CROSSMATCH = "VSX_CROSSMATCH"
    KNOWN_VARIABLES = "KNOWN_VARIABLES"
    PSF_CONTAMINATION = "PSF_CONTAMINATION"
    PERIOD_ALIAS = "PERIOD_ALIAS"
    SSO_SKYBOT = "SSO_SKYBOT"
    SURVEY_MAG_LIMITS = "SURVEY_MAG_LIMITS"
    COMPLETENESS = "COMPLETENESS"


class ReasonCode(StrEnum):
    """Why a check is NOT_CHECKED (SPEC 3.1). Tests assert these, never prose."""

    INPUT_MISSING = "INPUT_MISSING"
    TIMEOUT = "TIMEOUT"
    RATE_LIMITED = "RATE_LIMITED"
    SERVER_ERROR = "SERVER_ERROR"
    OFFLINE_MISS = "OFFLINE_MISS"
    STALE_DISALLOWED = "STALE_DISALLOWED"
    BAD_RESPONSE = "BAD_RESPONSE"


class Source(StrEnum):
    """External data sources; values are the per-source config keys (SPEC 5).

    ``hosts`` names the list of hosts a source is read from (the
    ``mirrors`` and ``config.KNOWN_HOSTS`` key): VSX and the known-variable
    catalogs are both read from VizieR. Each host's service, with its own
    traffic limits, is ``config.SERVICE_OF_HOST``.
    """

    VSX = "vsx"
    KNOWN_VARIABLES = "known_variables"
    GAIA = "gaia"
    SKYBOT = "skybot"

    @property
    def hosts(self) -> str:
        """The ``mirrors`` key of the hosts this source is read from."""
        return _HOSTS.get(self, self.value)


_HOSTS = {Source.VSX: "vizier", Source.KNOWN_VARIABLES: "vizier"}


class CacheStatus(StrEnum):
    """How a source's data was obtained (SPEC 5).

    ``MISS`` means no usable data: not cached, and either offline or the fetch
    failed (``attempts`` tells which).
    """

    FETCHED = "FETCHED"
    HIT = "HIT"
    STALE_FALLBACK = "STALE_FALLBACK"
    STALE_OFFLINE = "STALE_OFFLINE"
    MISS = "MISS"

    @property
    def is_stale(self) -> bool:
        return self in (CacheStatus.STALE_FALLBACK, CacheStatus.STALE_OFFLINE)


class TargetStatus(StrEnum):
    """Outcome of Gaia target resolution (SPEC 3.2)."""

    RESOLVED = "RESOLVED"
    NONE = "NONE"
    AMBIGUOUS = "AMBIGUOUS"
    PM_UNKNOWN = "PM_UNKNOWN"
    UNAVAILABLE = "UNAVAILABLE"


def require_utc(value: datetime) -> datetime:
    """Return ``value`` if it is timezone-aware UTC, else raise ``ValueError``."""
    if value.utcoffset() != timedelta(0):
        raise ValueError("timestamps must be timezone-aware UTC")
    return value


UtcDatetime = Annotated[datetime, AfterValidator(require_utc)]
NonEmptyStr = Annotated[str, Field(min_length=1)]

# Metric and parameter values (AGENTS.md): scalars, lists of scalars, or lists
# of flat records of scalars. NaN and infinity are rejected; missing is None.
Scalar = float | int | str | bool | None
Record = Mapping[str, Scalar]
MetricValue = Scalar | tuple[Scalar, ...] | tuple[Record, ...]
ParameterValue = Scalar | tuple[Scalar, ...]


class SourceRecord(FrozenModel):
    """Provenance of one external source used by a finding (SPEC 4)."""

    source: Source
    release_or_snapshot: NonEmptyStr
    # The host that sent the data (a service's server or one of its mirrors,
    # config.KNOWN_HOSTS), when known; None when no data was obtained.
    host: NonEmptyStr | None = None
    query_timestamp_utc: UtcDatetime | None
    cache_status: CacheStatus
    attempts: Annotated[int, Field(ge=0)]
    parameters: Mapping[str, ParameterValue]


class Provenance(FrozenModel):
    """Config values a finding used, and every source its data came from."""

    thresholds: Mapping[str, ParameterValue]
    sources: tuple[SourceRecord, ...] = ()

    @model_validator(mode="after")
    def _one_record_per_source_sorted(self) -> Self:
        names = [record.source for record in self.sources]
        if names != sorted(set(names)):
            raise ValueError("provenance sources must be unique and sorted by name")
        return self

    @property
    def is_stale(self) -> bool:
        return any(record.cache_status.is_stale for record in self.sources)


def stale_capped(severity: Severity, provenance: Provenance) -> Severity:
    """Promote PASS to WARN when any source data is stale (SPEC 3.1)."""
    if severity is Severity.PASS and provenance.is_stale:
        return Severity.WARN
    return severity


class Finding(FrozenModel):
    """The result of one check (SPEC 4)."""

    check_id: CheckId
    severity: Severity
    summary: NonEmptyStr
    reason: NonEmptyStr | None = None
    reason_code: ReasonCode | None = None
    metrics: Mapping[str, MetricValue]
    provenance: Provenance

    @classmethod
    def not_checked(
        cls,
        check_id: CheckId,
        reason_code: ReasonCode,
        *,
        summary: str,
        reason: str,
        thresholds: Mapping[str, ParameterValue],
        sources: Iterable[SourceRecord] = (),
    ) -> Finding:
        """A ``NOT_CHECKED`` finding (SPEC 3.1): no metrics, ``sources`` in any order.

        ``sources`` are every source the check depends on, including ones that
        answered; none for ``INPUT_MISSING``, which means no query was sent.
        """
        return cls(
            check_id=check_id,
            severity=Severity.NOT_CHECKED,
            summary=summary,
            reason=reason,
            reason_code=reason_code,
            metrics={},
            provenance=Provenance(
                thresholds=thresholds,
                sources=tuple(sorted(sources, key=lambda record: record.source.value)),
            ),
        )

    @model_validator(mode="after")
    def _severity_contract(self) -> Self:
        if self.severity is not Severity.PASS and self.reason is None:
            raise ValueError(
                f"{self.check_id}: a {self.severity} finding needs a reason"
            )
        if (self.severity is Severity.NOT_CHECKED) != (self.reason_code is not None):
            raise ValueError(
                f"{self.check_id}: reason_code is required for NOT_CHECKED "
                "and must be absent otherwise"
            )
        if self.reason_code is ReasonCode.INPUT_MISSING and self.provenance.sources:
            raise ValueError(
                f"{self.check_id}: INPUT_MISSING means no query, so no sources"
            )
        if self.severity is Severity.PASS and self.provenance.is_stale:
            raise ValueError(
                f"{self.check_id}: a finding from stale data cannot be PASS"
            )
        return self


class TargetSummary(FrozenModel):
    """Which Gaia source, if any, was taken as the target (SPEC 3.2)."""

    status: TargetStatus
    source_id: Annotated[int, Field(gt=0)] | None = None

    @model_validator(mode="after")
    def _source_id_matches_status(self) -> Self:
        needs_id = self.status in (TargetStatus.RESOLVED, TargetStatus.PM_UNKNOWN)
        forbids_id = self.status in (TargetStatus.NONE, TargetStatus.UNAVAILABLE)
        if needs_id and self.source_id is None:
            raise ValueError(f"target {self.status} needs a Gaia source_id")
        if forbids_id and self.source_id is not None:
            raise ValueError(f"target {self.status} cannot have a source_id")
        return self


class InputSummary(FrozenModel):
    """What the audit was asked, as given and as parsed (SPEC 4)."""

    frame: Literal["ICRS"] = "ICRS"
    input: AuditInput
    provided_fields: tuple[str, ...]
    target: TargetSummary

    @classmethod
    def of(cls, audit_input: AuditInput, target: TargetSummary) -> Self:
        provided = tuple(sorted(audit_input.model_fields_set - {"position"}))
        return cls(input=audit_input, provided_fields=provided, target=target)

    @field_validator("provided_fields")
    @classmethod
    def _known_sorted_fields(cls, fields: tuple[str, ...]) -> tuple[str, ...]:
        known = set(AuditInput.model_fields) - {"position"}
        if not set(fields) <= known or list(fields) != sorted(set(fields)):
            raise ValueError("provided_fields must be sorted, unique AuditInput fields")
        return fields


def sources_used(findings: Iterable[Finding]) -> list[Source]:
    """Sources whose data some finding actually used, sorted.

    A ``MISS`` record means no data was obtained, so it needs no citation.
    """
    return sorted(
        {
            record.source
            for finding in findings
            for record in finding.provenance.sources
            if record.cache_status is not CacheStatus.MISS
        }
    )


def hosts_used(findings: Iterable[Finding], source: Source) -> list[str]:
    """Hosts that sent ``source`` data used by any finding, sorted."""
    return sorted(
        {
            record.host
            for finding in findings
            for record in finding.provenance.sources
            if record.source is source and record.host is not None
        }
    )


class ServiceCredit(FrozenModel):
    """Credit asked by a service that served a source's data on another
    provider's behalf (TP-57: IRSA, or CDS/VizieR, for Gaia), SPEC 4."""

    service: NonEmptyStr
    acknowledgment: NonEmptyStr | None = None
    references: tuple[NonEmptyStr, ...] = ()
    retrieved: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    retrieved_from: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]


class Citation(FrozenModel):
    """What a user publishing results must credit for one source (SPEC 4)."""

    source: Source
    acknowledgment: NonEmptyStr
    # Papers and data-service credits the provider asks to be cited.
    references: tuple[NonEmptyStr, ...] = ()
    # The provider's terms of use for its data, summarised (DATA_SOURCES.md).
    terms: NonEmptyStr
    # When this text was read from the provider (YYYY-MM-DD), and where: the
    # pages or catalog records it was copied from.
    retrieved: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    retrieved_from: Annotated[tuple[NonEmptyStr, ...], Field(min_length=1)]
    # Credit for the services that served this source's data, when they ask
    # for their own (sorted by service).
    via: tuple[ServiceCredit, ...] = ()


# A check that cannot trust its target position can never PASS (SPEC 3.2).
_NEEDS_RESOLVED_TARGET = (CheckId.VSX_CROSSMATCH, CheckId.PSF_CONTAMINATION)


class AuditReport(FrozenModel):
    """The versioned report contract (SPEC 4).

    ``citations`` has one entry per source in ``sources_used(findings)``.

    Construction enforces the SPEC rules, so an invalid report cannot exist.
    """

    schema_version: Literal["3.0.0"] = SCHEMA_VERSION
    tool_version: NonEmptyStr
    config_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    generated_at_utc: UtcDatetime
    offline_mode: bool
    overall_severity: Severity
    input_summary: InputSummary
    findings: tuple[Finding, ...]
    citations: tuple[Citation, ...]
    disclaimer: NonEmptyStr = DISCLAIMER

    @model_validator(mode="after")
    def _report_contract(self) -> Self:
        ids = tuple(finding.check_id for finding in self.findings)
        if ids != tuple(CheckId):
            raise ValueError(f"findings must be exactly {list(CheckId)} in order")
        expected = worst(finding.severity for finding in self.findings)
        if self.overall_severity is not expected:
            raise ValueError(f"overall_severity must be {expected}")
        if self.offline_mode != self.input_summary.input.offline:
            raise ValueError("offline_mode must match the input")
        if self.input_summary.target.status is not TargetStatus.RESOLVED:
            for finding in self.findings:
                if (
                    finding.check_id in _NEEDS_RESOLVED_TARGET
                    and finding.severity is Severity.PASS
                ):
                    raise ValueError(
                        f"{finding.check_id} cannot PASS with target "
                        f"{self.input_summary.target.status}"
                    )
        used = sources_used(self.findings)
        cited = [citation.source for citation in self.citations]
        if cited != used:
            raise ValueError(
                f"citations must be one per source used, sorted: expected {used}"
            )
        return self

    def to_json(self) -> str:
        """Canonical JSON: sorted keys, 2-space indent, UTF-8, trailing newline.

        Identical reports give identical bytes (TESTING 7).
        """
        return (
            json.dumps(
                self.model_dump(mode="json"),
                sort_keys=True,
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )
            + "\n"
        )

    @classmethod
    def from_json(cls, text: str) -> Self:
        return cls.model_validate_json(text)


# --- Data access (SPEC 5) ---------------------------------------------------------
# Typed results that adapters return and ``varstar_preflight.api`` consumes. Expected
# failures are values (``Unavailable``), never exceptions.

RowT = TypeVar("RowT")


class QueryContext(FrozenModel):
    """Per-audit settings every query needs: the injected clock and offline mode."""

    now: UtcDatetime
    offline: bool


class Unavailable(FrozenModel):
    """A query that produced no usable data (SPEC 5 failure model)."""

    reason_code: ReasonCode
    reason: NonEmptyStr
    record: SourceRecord

    @field_validator("reason_code")
    @classmethod
    def _not_input_missing(cls, code: ReasonCode) -> ReasonCode:
        if code is ReasonCode.INPUT_MISSING:
            raise ValueError("INPUT_MISSING means no query was made")
        return code


class CatalogResult(FrozenModel, Generic[RowT]):
    """Rows a query returned, and where they came from."""

    rows: tuple[RowT, ...]
    record: SourceRecord


class GaiaSource(FrozenModel):
    """One Gaia source. Missing catalog values are None, never 0 (AGENTS.md)."""

    source_id: Annotated[int, Field(gt=0)]
    ra_deg: Annotated[float, Field(ge=0.0, lt=360.0)]
    dec_deg: Annotated[float, Field(ge=-90.0, le=90.0)]
    ref_epoch_jyear: float
    pmra_mas_yr: float | None
    pmdec_mas_yr: float | None
    parallax_mas: float | None
    phot_g_mean_mag: float | None


class VsxEntry(FrozenModel):
    """One VSX entry as catalogued (VizieR ``B/vsx/vsx``); values are raw.

    ``variability_flag``: 0 variable, 1 suspected, 2 constant or non-existing,
    3 possible duplicate. ``period_limit_flag`` (``<``, ``>``, ``(``) and
    ``period_uncertainty_flag`` (``:``, ``)``, ``*``, ``/``) qualify
    ``period_days``, which is kept as given: checks decide how far to trust
    a flagged period.
    """

    oid: Annotated[int, Field(gt=0)]
    name: NonEmptyStr
    variability_flag: Annotated[int, Field(ge=0, le=3)]
    ra_deg: Annotated[float, Field(ge=0.0, lt=360.0)]
    dec_deg: Annotated[float, Field(ge=-90.0, le=90.0)]
    variability_type: NonEmptyStr | None
    period_days: PositiveFloat | None
    period_limit_flag: NonEmptyStr | None = None
    period_uncertainty_flag: NonEmptyStr | None = None


class KnownVariable(FrozenModel):
    """One entry of a known-variable catalog on VizieR (SPEC 3.2 #7); raw values.

    ``catalog`` is the VizieR table, ``name`` its identifier there,
    ``variability_type`` the class it gives and ``period_days`` its period
    (None where the table gives none). The position is VizieR's J2000-equinox
    one at the catalog's own epoch.
    """

    catalog: NonEmptyStr
    name: NonEmptyStr
    ra_deg: Annotated[float, Field(ge=0.0, lt=360.0)]
    dec_deg: Annotated[float, Field(ge=-90.0, le=90.0)]
    variability_type: NonEmptyStr | None
    period_days: PositiveFloat | None


class SsoObject(FrozenModel):
    """One solar-system object near the position. ``vmag`` is predicted."""

    name: NonEmptyStr
    ra_deg: Annotated[float, Field(ge=0.0, lt=360.0)]
    dec_deg: Annotated[float, Field(ge=-90.0, le=90.0)]
    vmag: float | None
    is_comet: bool = False


class DataServices(Protocol):
    """External data access, injected into ``audit()``.

    Implemented by ``varstar_preflight.adapters``; tests inject fixtures. Network and
    cache failures come back as ``Unavailable``; invalid user files raise
    ``ValueError``.
    """

    def gaia_cone(
        self,
        context: QueryContext,
        *,
        release: GaiaRelease,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[GaiaSource] | Unavailable: ...

    def vsx_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[VsxEntry] | Unavailable: ...

    def known_variables_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
    ) -> CatalogResult[KnownVariable] | Unavailable: ...

    def skybot_cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
        epoch_mjd_utc: float,
    ) -> CatalogResult[SsoObject] | Unavailable: ...

    def lightcurve_rows(self, path: Path) -> int:
        """Data rows in a light-curve CSV (SPEC 2.1 format); invalid -> ValueError."""
        ...
