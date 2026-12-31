"""Orchestrator: the only module that calls adapters.

Resolves the target, passes typed adapter results into checks,
and maps adapter ``Unavailable`` results to ``NOT_CHECKED`` findings.
Must not import ``varstar_preflight.cli``. See AGENTS.md (Module Boundaries).

Without injected ``services`` the real ones are used
(``CatalogServices.for_user``: the user's cache, the service limits of SPEC 5);
they reach the network only for an audit with ``offline=False`` (TP-53).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from varstar_preflight.adapters.services import CatalogServices
from varstar_preflight.checks import (
    known_variables,
    psf_contamination,
    sso_skybot,
    target,
    vsx_crossmatch,
)
from varstar_preflight.checks.completeness import check_completeness
from varstar_preflight.checks.period_alias import check_period_alias
from varstar_preflight.checks.survey_mag_limits import check_survey_mag_limits
from varstar_preflight.config import Config, load_config, load_requirements_profile
from varstar_preflight.models import (
    AuditInput,
    AuditReport,
    CatalogResult,
    CheckId,
    DataServices,
    Finding,
    GaiaSource,
    InputSummary,
    QueryContext,
    ReasonCode,
    SourceRecord,
    TargetStatus,
    TargetSummary,
    Unavailable,
    worst,
)
from varstar_preflight.provenance import (
    citations_for,
    load_acknowledgments,
    resolve_now,
    tool_version,
)

logger = logging.getLogger(__name__)


def audit(
    ra: float | str,
    dec: float | str,
    *,
    coord_epoch_mjd_utc: float | None = None,
    max_mag: float | None = None,
    min_mag: float | None = None,
    range_band: str | None = None,
    mean_mag: float | None = None,
    mean_band: str | None = None,
    amplitude_mag: float | None = None,
    amplitude_band: str | None = None,
    variability_type: str | None = None,
    variability_kind: str | None = None,
    period_days: float | None = None,
    ephemeris_epoch_hjd_utc: float | None = None,
    peak_epoch_mjd_utc: float | None = None,
    survey: str | None = None,
    radius_arcsec: float | None = None,
    survey_id: str | None = None,
    references: Sequence[str] | None = None,
    lightcurve_csv: Path | str | None = None,
    gaia_release: str | None = None,
    offline: bool | None = None,
    config: Path | None = None,
    now: datetime | None = None,
    services: DataServices | None = None,
) -> AuditReport:
    """Audit one candidate and return the report (SPEC 1, 2.1).

    Input fields are those of SPEC 2.1; ``None`` means "not given" and the
    SPEC default applies. ``config`` is an override file layered on the
    packaged defaults. ``now`` (UTC) and ``services`` are library-only seams
    for reproducible runs and tests.

    Raises ``ValueError`` for invalid input or config (CLI exit 2).
    """
    fields = {
        "coord_epoch_mjd_utc": coord_epoch_mjd_utc,
        "max_mag": max_mag,
        "min_mag": min_mag,
        "range_band": range_band,
        "mean_mag": mean_mag,
        "mean_band": mean_band,
        "amplitude_mag": amplitude_mag,
        "amplitude_band": amplitude_band,
        "variability_type": variability_type,
        "variability_kind": variability_kind,
        "period_days": period_days,
        "ephemeris_epoch_hjd_utc": ephemeris_epoch_hjd_utc,
        "peak_epoch_mjd_utc": peak_epoch_mjd_utc,
        "survey": survey,
        "radius_arcsec": radius_arcsec,
        "survey_id": survey_id,
        "references": None if references is None else tuple(references),
        "lightcurve_csv": lightcurve_csv,
        "gaia_release": gaia_release,
        "offline": offline,
    }
    given = {name: value for name, value in fields.items() if value is not None}
    audit_input = AuditInput.from_user(ra, dec, **given)
    effective_config = load_config(config)
    generated_at = resolve_now(now)
    data = CatalogServices.for_user(effective_config) if services is None else services
    context = QueryContext(now=generated_at, offline=audit_input.offline)
    return _run(audit_input, effective_config, data, context)


def data_terms() -> dict[str, str]:
    """Each source's terms of use for its data, summarised, by source name.

    Shown by the CLI at the start of every ``--online`` run (SPEC 2.1, 4).
    """
    return {
        source.value: entry.terms
        for source, entry in sorted(load_acknowledgments().items())
    }


@dataclass(frozen=True)
class _GaiaAnswer:
    """The target query's rows and the target they resolve to."""

    result: CatalogResult[GaiaSource]
    resolution: target.TargetResolution


@dataclass(frozen=True)
class _Target:
    """Target resolution (SPEC 3.2), shared by the checks that need the target."""

    gaia: _GaiaAnswer | Unavailable
    summary: TargetSummary
    # How the target was (or was not) found, quoted in both checks' reasons.
    note: str
    cone_radius_arcsec: float
    threshold_keys: tuple[str, ...]

    @property
    def record(self) -> SourceRecord:
        """Provenance of the target query, answered or not."""
        if isinstance(self.gaia, Unavailable):
            return self.gaia.record
        return self.gaia.result.record


def _run(
    audit_input: AuditInput,
    config: Config,
    data: DataServices,
    context: QueryContext,
) -> AuditReport:
    # The user's light curve first: an invalid file is an input error
    # (ValueError), raised before any service is asked (TP-43).
    lightcurve_rows = (
        None
        if audit_input.lightcurve_csv is None
        else data.lightcurve_rows(audit_input.lightcurve_csv)
    )
    tgt = _resolve_target(audit_input, config, data, context)
    vsx_finding = _vsx_finding(audit_input, config, data, context, tgt)
    findings = (
        vsx_finding,
        _known_variables_finding(audit_input, config, data, context, tgt),
        _psf_finding(audit_input, config, data, context, tgt),
        check_period_alias(audit_input, config, vsx_finding),
        _sso_finding(audit_input, config, data, context),
        check_survey_mag_limits(audit_input, config),
        check_completeness(
            audit_input, config, lightcurve_rows, load_requirements_profile()
        ),
    )
    return AuditReport(
        tool_version=tool_version(),
        config_hash=config.config_hash(),
        generated_at_utc=context.now,
        offline_mode=audit_input.offline,
        overall_severity=worst(finding.severity for finding in findings),
        input_summary=InputSummary.of(audit_input, tgt.summary),
        findings=findings,
        citations=citations_for(
            findings, load_acknowledgments(), audit_input.gaia_release
        ),
    )


def _resolve_target(
    audit_input: AuditInput, config: Config, data: DataServices, context: QueryContext
) -> _Target:
    """Query Gaia around the input and identify the target star (SPEC 3.2)."""
    position = audit_input.position
    release = audit_input.gaia_release
    cone = target.target_cone(audit_input.coord_epoch_mjd_utc, release, config)
    result = data.gaia_cone(
        context,
        release=release,
        ra_deg=position.ra_deg,
        dec_deg=position.dec_deg,
        radius_arcsec=cone.radius_arcsec,
    )
    gaia: _GaiaAnswer | Unavailable
    if isinstance(result, CatalogResult):
        resolution = target.resolve_target(
            result.rows,
            position.ra_deg,
            position.dec_deg,
            audit_input.coord_epoch_mjd_utc,
            config,
        )
        gaia = _GaiaAnswer(result, resolution)
        summary = resolution.summary
        note = resolution.note(config)
    else:
        gaia = result
        summary = TargetSummary(status=TargetStatus.UNAVAILABLE)
        note = f"target {summary.status}: {result.reason}"
    if cone.missable_pm_mas_yr is not None:
        note += (
            f'; the Gaia query radius was capped at {cone.radius_arcsec}", so a '
            f"target moving faster than {cone.missable_pm_mas_yr:.0f} mas/yr "
            "could be missed"
        )
    return _Target(
        gaia=gaia,
        summary=summary,
        note=note,
        cone_radius_arcsec=cone.radius_arcsec,
        threshold_keys=target.threshold_keys(release),
    )


def _vsx_finding(
    audit_input: AuditInput,
    config: Config,
    data: DataServices,
    context: QueryContext,
    tgt: _Target,
) -> Finding:
    """VSX_CROSSMATCH: one cone at the raw input, widened to cover the track."""
    position = audit_input.position
    resolution = None if isinstance(tgt.gaia, Unavailable) else tgt.gaia.resolution
    query = vsx_crossmatch.plan_vsx_query(
        resolution, position.ra_deg, position.dec_deg, config
    )
    vsx = data.vsx_cone(
        context,
        ra_deg=position.ra_deg,
        dec_deg=position.dec_deg,
        radius_arcsec=query.radius_arcsec,
    )
    thresholds = config.values_for(
        (*tgt.threshold_keys, *vsx_crossmatch.THRESHOLD_KEYS)
    )
    if isinstance(vsx, Unavailable):
        return Finding.not_checked(
            CheckId.VSX_CROSSMATCH,
            vsx.reason_code,
            sources=(tgt.record, vsx.record),
            thresholds=thresholds,
            summary="VSX could not be checked",
            reason=f"{vsx.reason}; {tgt.note}",
        )
    return vsx_crossmatch.check_vsx_crossmatch(
        ra_deg=position.ra_deg,
        dec_deg=position.dec_deg,
        target_status=tgt.summary.status,
        target_note=tgt.note,
        query=query,
        vsx=vsx,
        records=(tgt.record, vsx.record),
        thresholds=thresholds,
        config=config,
    )


def _known_variables_finding(
    audit_input: AuditInput,
    config: Config,
    data: DataServices,
    context: QueryContext,
    tgt: _Target,
) -> Finding:
    """KNOWN_VARIABLES: one cone at the target's Gaia position, else the input."""
    if not isinstance(tgt.gaia, Unavailable) and tgt.gaia.resolution.target:
        star = tgt.gaia.resolution.target.source
        ra_deg, dec_deg = star.ra_deg, star.dec_deg
        centre = f"the target's Gaia position (Gaia {star.source_id})"
    else:
        ra_deg, dec_deg = audit_input.position.ra_deg, audit_input.position.dec_deg
        centre = f"the input position ({tgt.note})"
    radius = config.known_variables_radius_arcsec
    thresholds = config.values_for(
        (*tgt.threshold_keys, *known_variables.THRESHOLD_KEYS)
    )
    result = data.known_variables_cone(
        context, ra_deg=ra_deg, dec_deg=dec_deg, radius_arcsec=radius
    )
    if isinstance(result, Unavailable):
        return Finding.not_checked(
            CheckId.KNOWN_VARIABLES,
            result.reason_code,
            sources=(tgt.record, result.record),
            thresholds=thresholds,
            summary="known-variable catalogs could not be checked",
            reason=f"{result.reason}; {known_variables.NOT_SEARCHED}",
        )
    return known_variables.check_known_variables(
        ra_deg=ra_deg,
        dec_deg=dec_deg,
        centre=centre,
        radius_arcsec=radius,
        catalogs=result,
        records=(tgt.record, result.record),
        thresholds=thresholds,
    )


def _psf_finding(
    audit_input: AuditInput,
    config: Config,
    data: DataServices,
    context: QueryContext,
    tgt: _Target,
) -> Finding:
    """PSF_CONTAMINATION: needs a radius, then the target's Gaia G (SPEC 3.2 #2).

    The target query's rows are reused when its cone covers the neighbor
    circle; otherwise one more Gaia cone is queried around the circle.
    """
    position = audit_input.position
    survey = audit_input.survey
    keys = (*tgt.threshold_keys, *psf_contamination.THRESHOLD_KEYS)
    if survey is not None:
        keys = (
            *keys,
            f"psf_radius_arcsec.{survey.value}",
            f"aperture_radius_arcsec.{survey.value}",
        )
    thresholds = config.values_for(keys)
    if survey is not None:
        radius = config.psf_radius_arcsec.get(survey.value)
        aperture = config.aperture_radius_arcsec.get(survey.value)
    elif audit_input.radius_arcsec is not None:
        radius = aperture = audit_input.radius_arcsec
    else:
        return Finding.not_checked(
            CheckId.PSF_CONTAMINATION,
            ReasonCode.INPUT_MISSING,
            summary="input missing",
            reason=(
                "neither survey nor radius_arcsec was given, so there is no PSF radius"
            ),
            thresholds=thresholds,
        )
    if isinstance(tgt.gaia, Unavailable):
        return Finding.not_checked(
            CheckId.PSF_CONTAMINATION,
            tgt.gaia.reason_code,
            sources=(tgt.gaia.record,),
            thresholds=thresholds,
            summary="blending could not be checked",
            reason=f"{tgt.note}; neighbor fluxes need the target's Gaia G",
        )
    answer = tgt.gaia
    query = psf_contamination.plan_psf_query(
        answer.resolution, position.ra_deg, position.dec_deg, radius
    )
    measured: CatalogResult[GaiaSource] | Unavailable = answer.result
    if not query.within(position.ra_deg, position.dec_deg, tgt.cone_radius_arcsec):
        measured = data.gaia_cone(
            context,
            release=audit_input.gaia_release,
            ra_deg=query.ra_deg,
            dec_deg=query.dec_deg,
            radius_arcsec=query.radius_arcsec,
        )
    if isinstance(measured, Unavailable):
        return Finding.not_checked(
            CheckId.PSF_CONTAMINATION,
            measured.reason_code,
            sources=(measured.record,),
            thresholds=thresholds,
            summary="blending could not be checked",
            reason=f"Gaia neighbor query: {measured.reason}; {tgt.note}",
        )
    return psf_contamination.check_psf_contamination(
        query=query,
        aperture_arcsec=aperture,
        rows=measured.rows,
        target_status=answer.resolution.status,
        target_note=tgt.note,
        amplitude=audit_input.amplitude,
        record=measured.record,
        target_record=answer.result.record,
        thresholds=thresholds,
        config=config,
    )


def _sso_finding(
    audit_input: AuditInput, config: Config, data: DataServices, context: QueryContext
) -> Finding:
    """SSO_SKYBOT: needs the peak epoch."""
    position = audit_input.position
    thresholds = config.values_for(sso_skybot.THRESHOLD_KEYS)
    epoch = audit_input.peak_epoch_mjd_utc
    if epoch is None:
        return Finding.not_checked(
            CheckId.SSO_SKYBOT,
            ReasonCode.INPUT_MISSING,
            summary="input missing",
            reason="peak_epoch_mjd_utc was not given, so there is no epoch to query",
            thresholds=thresholds,
        )
    comet_radius = max(config.sso_radius_arcsec, config.sso_comet_radius_arcsec)
    skybot = data.skybot_cone(
        context,
        ra_deg=position.ra_deg,
        dec_deg=position.dec_deg,
        radius_arcsec=comet_radius,
        epoch_mjd_utc=epoch,
    )
    if isinstance(skybot, Unavailable):
        return Finding.not_checked(
            CheckId.SSO_SKYBOT,
            skybot.reason_code,
            sources=(skybot.record,),
            thresholds=thresholds,
            summary="solar-system objects could not be checked",
            reason=skybot.reason,
        )
    survey = audit_input.survey
    faint_limit = None
    if survey is not None:
        faint_limit = sso_skybot.faint_limit_mag(survey, config)
        thresholds = config.values_for(
            (*sso_skybot.THRESHOLD_KEYS, *sso_skybot.faint_limit_keys(survey))
        )
    return sso_skybot.check_sso_skybot(
        ra_deg=position.ra_deg,
        dec_deg=position.dec_deg,
        epoch_mjd_utc=epoch,
        radius_arcsec=config.sso_radius_arcsec,
        comet_radius_arcsec=comet_radius,
        skybot=skybot,
        faint_limit=faint_limit,
        thresholds=thresholds,
    )
