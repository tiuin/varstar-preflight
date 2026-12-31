"""Declarative configuration: thresholds, radii, TTLs, timeouts, config hash.

Defaults ship as ``default_config.toml`` inside the package; a user override
file may set any subset of keys. Field names are the SPEC.md key names.
Invalid configuration raises ``ValueError`` (CLI exit code 2).

Leaf module: imports nothing else from ``varstar_preflight``.
"""

from __future__ import annotations

import hashlib
import json
import math
import tomllib
from collections.abc import Iterable
from importlib import resources
from pathlib import Path
from typing import Annotated, Any, Generic, Literal, Self, TypeGuard, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DEFAULT_CONFIG_RESOURCE = "default_config.toml"

Positive = Annotated[float, Field(gt=0.0)]
PositiveInt = Annotated[int, Field(gt=0)]
NonBlank = Annotated[str, Field(pattern=r"\S")]
T = TypeVar("T")

# A config value as recorded in a finding's provenance.thresholds. Mirrors
# models.ParameterValue, which this leaf module may not import.
ConfigScalar = float | int | str | bool | None
ThresholdValue = ConfigScalar | tuple[ConfigScalar, ...]
_SCALAR_TYPES = (float, int, str, bool)

# Service limits (SPEC 5, TP-52): bounds no configuration may pass, so that
# varstar-preflight stays a polite client of the services it queries however
# it is configured. A config outside them is rejected, never clamped.
MIN_REQUEST_INTERVAL_S = 5.0
MIN_BACKOFF_BASE_S = 5.0
MAX_ATTEMPTS = 5
MIN_COOLDOWN_AFTER_RATE_LIMIT_S = 600.0
MIN_COOLDOWN_AFTER_ERROR_S = 300.0
MAX_DAILY_REQUEST_BUDGET = 500
MAX_QUERY_RADIUS_ARCSEC = 600.0

# The service each known host belongs to (SPEC 5). A service's traffic
# limits (spacing, daily budget, cool-downs) cover all its hosts, whatever
# data is asked of them.
SERVICE_OF_HOST: dict[str, str] = {
    "vizier.cfa.harvard.edu": "vizier",
    "vizier.idia.ac.za": "vizier",
    "vizier.cds.unistra.fr": "vizier",
    "gea.esac.esa.int": "gaia",  # the ESA Gaia archive
    "irsa.ipac.caltech.edu": "irsa",  # NASA/IPAC Infrared Science Archive
    "ssp.imcce.fr": "skybot",
}

# Hosts each kind of data may be fetched from (TP-55, TP-56, TP-57), the
# ``mirrors`` keys: each verified to serve the same data in the same format
# (Gaia: the same values to well below what any check uses, SPEC 5). HTTPS
# only. ``mirrors.<key>`` orders a subset of these; nothing else is ever
# contacted. Adding a host is a SPEC change, after checking it answers like
# the others.
KNOWN_HOSTS: dict[str, tuple[str, ...]] = {
    # VizieR at CfA and at IDIA (each verified 2026-12-19 to serve B/vsx/vsx
    # alike, and 2026-12-23 the known-variable catalogs), then at CDS.
    "vizier": (
        "vizier.cfa.harvard.edu",
        "vizier.idia.ac.za",
        "vizier.cds.unistra.fr",
    ),
    # Gaia DR3: VizieR's copy (I/355/gaiadr3) at CfA and IDIA, the ESA
    # archive, then IRSA (each checked 2026-12-23, TP-57). Gaia DR4 is only
    # at the ESA archive.
    "gaia": (
        "vizier.cfa.harvard.edu",
        "vizier.idia.ac.za",
        "gea.esac.esa.int",
        "irsa.ipac.caltech.edu",
    ),
    "skybot": ("ssp.imcce.fr",),  # no SkyBoT mirror is known
}


class FrozenConfigModel(BaseModel):
    """Immutable, no type coercion, no unknown keys, no NaN or infinity."""

    model_config = ConfigDict(
        frozen=True, strict=True, extra="forbid", allow_inf_nan=False
    )


class PerSource(FrozenConfigModel, Generic[T]):
    """One value per external source; every source must be given.

    Field names are the source names (``varstar_preflight.models.Source`` values).
    """

    vsx: T
    known_variables: T
    gaia: T
    skybot: T

    def get(self, source: str) -> T:
        """Value for a source name such as ``"gaia"`` or ``Source.GAIA``."""
        if source not in type(self).model_fields:
            raise KeyError(source)
        value: T = getattr(self, source)
        return value


class PerService(FrozenConfigModel, Generic[T]):
    """One value per service; every service must be given.

    A service is what answers queries at a set of hosts (``SERVICE_OF_HOST``).
    One service may serve several sources (VizieR serves VSX, the
    known-variable catalogs and a copy of Gaia DR3), and one source may be
    read from several services (Gaia: VizieR, the ESA archive, IRSA).
    """

    vizier: T
    gaia: T
    irsa: T
    skybot: T

    def get(self, service: str) -> T:
        """Value for a service name such as ``"vizier"``."""
        if service not in type(self).model_fields:
            raise KeyError(service)
        value: T = getattr(self, service)
        return value


HostList = Annotated[tuple[str, ...], Field(min_length=1)]


class Mirrors(FrozenConfigModel):
    """The hosts to ask, in order, for each kind of data (``KNOWN_HOSTS``
    keys, ``Source.hosts``)."""

    vizier: HostList
    gaia: HostList
    skybot: HostList

    def get(self, name: str) -> tuple[str, ...]:
        if name not in type(self).model_fields:
            raise KeyError(name)
        hosts: tuple[str, ...] = getattr(self, name)
        return hosts


class PerSurvey(FrozenConfigModel, Generic[T]):
    """One value per named survey; keys are the survey names (SPEC 2.1)."""

    asas_sn: T = Field(alias="ASAS-SN")
    ztf: T = Field(alias="ZTF")
    atlas: T = Field(alias="ATLAS")
    tess: T = Field(alias="TESS")

    def get(self, survey: str) -> T:
        """Value for a survey name such as ``"ASAS-SN"`` or ``Survey.ZTF``."""
        for name, info in type(self).model_fields.items():
            if info.alias == survey:
                value: T = getattr(self, name)
                return value
        raise KeyError(survey)


class PerGaiaRelease(FrozenConfigModel):
    """Reference epoch (Julian year, TCB) per Gaia release."""

    dr3: Positive = Field(alias="DR3")
    dr4: Positive = Field(alias="DR4")

    def get(self, release: str) -> float:
        """Reference epoch for a release name such as ``"DR3"``."""
        for name, info in type(self).model_fields.items():
            if info.alias == release:
                value: float = getattr(self, name)
                return value
        raise KeyError(release)


class EpochRange(FrozenConfigModel):
    """Julian-year range; a missing ``end`` means "each Gaia row's ref_epoch"."""

    start: float
    end: float | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.end is not None and self.end <= self.start:
            raise ValueError("end must be later than start")
        return self


class Config(FrozenConfigModel):
    """The effective configuration of one audit (SPEC 3.2 and 5)."""

    # Target resolution
    target_match_radius_arcsec: Positive
    target_ambiguity_arcsec: Positive
    max_pm_mas_yr: Positive
    target_query_radius_cap_arcsec: Positive
    unknown_pm_note_mas_yr: Positive
    gaia_ref_epoch_jyear: PerGaiaRelease
    high_pm_mas_yr: Positive
    # VSX_CROSSMATCH
    vsx_search_radius_arcsec: Positive
    vsx_track_epoch_range_jyear: EpochRange
    vsx_warn_arcsec: Positive
    vsx_fail_arcsec: Positive
    # KNOWN_VARIABLES
    known_variables_radius_arcsec: Positive
    # PSF_CONTAMINATION
    psf_radius_arcsec: PerSurvey[Positive]
    aperture_radius_arcsec: PerSurvey[Positive]
    # Survey magnitude limits (VSX guidelines V.e)
    survey_bands: PerSurvey[Annotated[tuple[NonBlank, ...], Field(min_length=1)]]
    survey_bright_mag: PerSurvey[float]
    survey_faint_mag: PerSurvey[float]
    flux_ratio_warn: Positive
    flux_ratio_fail: Positive
    max_plausible_fractional_variation: Annotated[float, Field(gt=0.0, le=1.0)]
    # PERIOD_ALIAS
    alias_rel_tol: Annotated[float, Field(gt=0.0, lt=1.0)]
    alias_agreement_factor: Annotated[float, Field(ge=1.0)]
    alias_multiples: Annotated[tuple[Positive, ...], Field(min_length=1)]
    alias_window_periods_days: Annotated[tuple[Positive, ...], Field(min_length=1)]
    alias_orders_k: Annotated[tuple[PositiveInt, ...], Field(min_length=1)]
    # SSO_SKYBOT
    sso_radius_arcsec: Positive
    sso_comet_radius_arcsec: Positive
    # COMPLETENESS
    min_lightcurve_points: PositiveInt
    # Data access
    ttl_days: PerSource[Positive]
    timeout_s: PerSource[Positive]
    slow_retry_timeout_s: PerSource[Positive]
    max_attempts: PerSource[PositiveInt]
    backoff_base_s: Positive
    total_budget_s: PerSource[Positive]
    min_request_interval_s: PerService[Positive]
    cooldown_after_rate_limit_s: PerService[Positive]
    cooldown_after_error_s: PerService[Positive]
    daily_request_budget: PerService[PositiveInt]
    mirrors: Mirrors
    allow_stale_offline: bool
    cache_coord_precision_deg: Positive

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        problems = []
        if self.target_ambiguity_arcsec > self.target_match_radius_arcsec:
            problems.append("target_ambiguity_arcsec > target_match_radius_arcsec")
        if self.target_query_radius_cap_arcsec < self.target_match_radius_arcsec:
            problems.append(
                "target_query_radius_cap_arcsec < target_match_radius_arcsec"
            )
        if not (
            self.vsx_fail_arcsec
            <= self.vsx_warn_arcsec
            <= self.vsx_search_radius_arcsec
        ):
            problems.append(
                "need vsx_fail_arcsec <= vsx_warn_arcsec <= vsx_search_radius_arcsec"
            )
        if self.flux_ratio_warn > self.flux_ratio_fail:
            problems.append("flux_ratio_warn > flux_ratio_fail")
        for source in PerSource.model_fields:
            if self.total_budget_s.get(source) < self.timeout_s.get(source):
                problems.append(f"total_budget_s.{source} < timeout_s.{source}")
        if problems:
            raise ValueError("inconsistent configuration: " + "; ".join(problems))
        return self

    @model_validator(mode="after")
    def _within_service_limits(self) -> Self:
        """Reject settings that would make varstar-preflight a rude client."""
        problems = []

        def at_least(key: str, value: float, limit: float, unit: str) -> None:
            if value < limit:
                problems.append(f"{key} = {value} is below the minimum {limit}{unit}")

        def at_most(key: str, value: float, limit: float, unit: str) -> None:
            if value > limit:
                problems.append(f"{key} = {value} is above the maximum {limit}{unit}")

        at_least("backoff_base_s", self.backoff_base_s, MIN_BACKOFF_BASE_S, " s")
        for source in PerSource.model_fields:
            at_most(
                f"max_attempts.{source}",
                self.max_attempts.get(source),
                MAX_ATTEMPTS,
                "",
            )
        for service in PerService.model_fields:
            at_least(
                f"min_request_interval_s.{service}",
                self.min_request_interval_s.get(service),
                MIN_REQUEST_INTERVAL_S,
                " s",
            )
            at_least(
                f"cooldown_after_rate_limit_s.{service}",
                self.cooldown_after_rate_limit_s.get(service),
                MIN_COOLDOWN_AFTER_RATE_LIMIT_S,
                " s",
            )
            at_least(
                f"cooldown_after_error_s.{service}",
                self.cooldown_after_error_s.get(service),
                MIN_COOLDOWN_AFTER_ERROR_S,
                " s",
            )
            at_most(
                f"daily_request_budget.{service}",
                self.daily_request_budget.get(service),
                MAX_DAILY_REQUEST_BUDGET,
                "",
            )
        radii = {
            "target_query_radius_cap_arcsec": self.target_query_radius_cap_arcsec,
            "vsx_search_radius_arcsec": self.vsx_search_radius_arcsec,
            "known_variables_radius_arcsec": self.known_variables_radius_arcsec,
            "sso_radius_arcsec": self.sso_radius_arcsec,
            "sso_comet_radius_arcsec": self.sso_comet_radius_arcsec,
        }
        for survey, info in PerSurvey.model_fields.items():
            radii[f"psf_radius_arcsec.{info.alias or survey}"] = getattr(
                self.psf_radius_arcsec, survey
            )
        for key, radius in radii.items():
            at_most(key, radius, MAX_QUERY_RADIUS_ARCSEC, '"')
        for name in Mirrors.model_fields:
            hosts = self.mirrors.get(name)
            unknown = [host for host in hosts if host not in KNOWN_HOSTS[name]]
            if unknown:
                problems.append(
                    f"mirrors.{name} has unknown host(s) {', '.join(unknown)}; "
                    f"known: {', '.join(KNOWN_HOSTS[name])}"
                )
            if len(set(hosts)) != len(hosts):
                problems.append(f"mirrors.{name} lists a host twice")
        if problems:
            raise ValueError(
                "configuration outside the service limits varstar-preflight "
                "enforces to protect the services it queries: " + "; ".join(problems)
            )
        return self

    @model_validator(mode="after")
    def _survey_ranges_ordered(self) -> Self:
        for survey, info in PerSurvey.model_fields.items():
            name = info.alias or survey
            bright = self.survey_bright_mag.get(name)
            faint = self.survey_faint_mag.get(name)
            if not bright < faint:
                raise ValueError(
                    f"survey_bright_mag.{name} ({bright}) must be brighter, i.e. "
                    f"smaller, than survey_faint_mag.{name} ({faint})"
                )
        return self

    @field_validator("cache_coord_precision_deg")
    @classmethod
    def _power_of_ten(cls, precision: float) -> float:
        decimals = round(-math.log10(precision))
        if not (0 <= decimals <= 12 and math.isclose(precision, 10.0**-decimals)):
            raise ValueError("cache_coord_precision_deg must be 1, 0.1, ..., 1e-12")
        return precision

    @property
    def cache_coord_decimals(self) -> int:
        """Decimal places that coordinates in cache keys are rounded to."""
        return round(-math.log10(self.cache_coord_precision_deg))

    def values_for(self, keys: Iterable[str]) -> dict[str, ThresholdValue]:
        """Snapshot of config values for a finding's ``provenance.thresholds``.

        Keys are SPEC names; per-source and per-survey values use a dotted
        suffix (``psf_radius_arcsec.ZTF``, ``timeout_s.gaia``). Values are
        scalars or tuples of scalars, as provenance requires.
        """
        data = self.model_dump(mode="python", by_alias=True)
        snapshot: dict[str, ThresholdValue] = {}
        for key in keys:
            name, _, member = key.partition(".")
            if name not in data:
                raise KeyError(key)
            value = data[name]
            if member:
                if not isinstance(value, dict) or member not in value:
                    raise KeyError(key)
                value = value[member]
            elif isinstance(value, dict):
                raise KeyError(f"{key} needs a member, e.g. {key}.{next(iter(value))}")
            if not _is_threshold_value(value):
                raise TypeError(f"{key} is not a scalar or a tuple of scalars")
            snapshot[key] = value
        return dict(sorted(snapshot.items()))

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> Self:
        """Validate parsed TOML.

        JSON mode keeps strict typing but reads TOML arrays as tuples.
        """
        try:
            text = json.dumps(data, allow_nan=True)
        except TypeError as exc:  # e.g. TOML dates, which no key accepts
            raise ValueError(f"unsupported value in configuration: {exc}") from exc
        return cls.model_validate_json(text)

    def config_hash(self) -> str:
        """SHA-256 of the canonical JSON form; independent of key order."""
        canonical = json.dumps(
            self.model_dump(mode="json", by_alias=True),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _is_threshold_value(value: object) -> TypeGuard[ThresholdValue]:
    if isinstance(value, tuple):
        return all(isinstance(item, _SCALAR_TYPES) for item in value)
    return value is None or isinstance(value, _SCALAR_TYPES)


def _parse_toml(text: str, origin: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"invalid TOML in {origin}: {exc}") from exc


def _layer(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """``override`` on top of ``base``; tables merge key by key."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _layer(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(override: Path | None = None) -> Config:
    """Packaged defaults, optionally with a user override file layered on top."""
    defaults = resources.files("varstar_preflight").joinpath(DEFAULT_CONFIG_RESOURCE)
    data = _parse_toml(defaults.read_text(encoding="utf-8"), "packaged defaults")
    if override is not None:
        try:
            text = override.read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot read config file {override}: {exc}") from exc
        data = _layer(data, _parse_toml(text, str(override)))
    return Config.from_mapping(data)


# --- Requirements profiles (SPEC 3.2 #5, TP-50) ----------------------------

PROFILES_PACKAGE_DIR = "profiles"
DEFAULT_REQUIREMENTS_PROFILE = "requirements-2026-12-19"
# Version of the profile file *format* (semver; SPEC 4 rules). Its JSON Schema
# is schemas/varstar-preflight-profile/<version>.schema.json (TP-50).
# 1.1.0 (TP-48): optional `survey_references`.
PROFILE_FORMAT_VERSION = "1.1.0"
DateText = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]


class ProfileSource(FrozenConfigModel):
    name: NonBlank
    url: Annotated[str, Field(pattern=r"^https://")]
    checked: DateText


class Requirement(FrozenConfigModel):
    """Fields required together, optionally only under one condition."""

    fields: Annotated[tuple[NonBlank, ...], Field(min_length=1)]
    ref: NonBlank
    when_variability_kind: Literal["periodic", "aperiodic"] | None = None
    when_given: NonBlank | None = None

    @model_validator(mode="after")
    def _one_condition(self) -> Self:
        if self.when_variability_kind is not None and self.when_given is not None:
            raise ValueError("a requirement has at most one condition")
        return self


class UncheckedRequirement(FrozenConfigModel):
    id: NonBlank
    ref: NonBlank
    note: NonBlank


class CiteGroup(FrozenConfigModel):
    """One reference a survey asks for; any identifier in ``any_of`` counts."""

    label: NonBlank  # shown when it is missing, e.g. "Tonry et al. 2018 (...)"
    any_of: Annotated[tuple[NonBlank, ...], Field(min_length=1)]


class SurveyReferences(FrozenConfigModel):
    """What a survey's own pages ask publications using its data to cite.

    Every group in ``cite`` must be matched by one of the submission's
    references (a bibcode or DOI found in it, case-blind).
    """

    survey: NonBlank
    source: Annotated[str, Field(pattern=r"^https://")]
    checked: DateText
    cite: Annotated[tuple[CiteGroup, ...], Field(min_length=1)]


class RequirementsProfile(FrozenConfigModel):
    """varstar-preflight's versioned reading of what a VSX submission needs.

    ``format_version`` versions this file format; ``id`` (dated) versions the
    content. Field names are checked against the audit inputs where they are used
    (``checks.completeness``); this leaf module does not know them.
    """

    format_version: Literal["1.1.0"]
    id: Annotated[str, Field(pattern=r"^[a-z0-9.-]+$")]
    status: Literal["draft", "reviewed"]
    sources: Annotated[tuple[ProfileSource, ...], Field(min_length=1)]
    requires: Annotated[tuple[Requirement, ...], Field(min_length=1)]
    unchecked: tuple[UncheckedRequirement, ...]
    survey_references: tuple[SurveyReferences, ...] = ()

    @model_validator(mode="after")
    def _one_entry_per_survey(self) -> Self:
        surveys = [entry.survey for entry in self.survey_references]
        if len(set(surveys)) != len(surveys):
            raise ValueError("survey_references lists a survey twice")
        return self

    def references_for(self, survey: str) -> SurveyReferences | None:
        """The citation rules for ``survey``, if the profile has any."""
        for entry in self.survey_references:
            if entry.survey == survey:
                return entry
        return None

    @model_validator(mode="after")
    def _draft_ids(self) -> Self:
        if self.id.endswith("-draft") != (self.status == "draft"):
            raise ValueError("a profile id ends in -draft exactly when it is a draft")
        return self


def load_requirements_profile(
    profile_id: str = DEFAULT_REQUIREMENTS_PROFILE,
) -> RequirementsProfile:
    """The packaged profile ``<profile_id>.toml``; its ``id`` must match."""
    resource = (
        resources.files("varstar_preflight")
        .joinpath(PROFILES_PACKAGE_DIR)
        .joinpath(f"{profile_id}.toml")
    )
    try:
        text = resource.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ValueError(f"no packaged requirements profile {profile_id}") from exc
    data = _parse_toml(text, f"VSX profile {profile_id}")
    profile = RequirementsProfile.model_validate_json(json.dumps(data))
    if profile.id != profile_id:
        raise ValueError(f"profile file {profile_id}.toml declares id {profile.id}")
    return profile
