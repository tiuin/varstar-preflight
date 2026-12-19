"""Orchestrator: the only module that calls adapters.

Resolves the target, passes typed adapter results into checks and plotting,
and maps adapter ``Unavailable`` results to ``NOT_CHECKED`` findings.
Must not import ``varstar_preflight.cli``. See AGENTS.md (Module Boundaries).

Slice 1 (BACKLOG): the default data services are an empty offline cache, so
every catalog check is ``NOT_CHECKED``. The target is resolved from Gaia rows
(TP-13); checks that need catalog rows not yet handled raise
``NotImplementedError`` naming the task that implements them.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from varstar_preflight.adapters.empty_cache import EmptyOfflineCache
from varstar_preflight.checks import target, vsx_crossmatch
from varstar_preflight.checks.completeness import check_completeness
from varstar_preflight.checks.period_alias import check_period_alias
from varstar_preflight.config import Config, load_config, load_requirements_profile
from varstar_preflight.models import (
    AuditInput,
    AuditReport,
    CatalogResult,
    CheckId,
    DataServices,
    Finding,
    InputSummary,
    Provenance,
    QueryContext,
    ReasonCode,
    Severity,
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

PSF_THRESHOLD_KEYS = (
    "flux_ratio_fail",
    "flux_ratio_warn",
    "max_plausible_fractional_variation",
)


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
    data = EmptyOfflineCache(effective_config) if services is None else services
    context = QueryContext(now=generated_at, offline=audit_input.offline)
    return _run(audit_input, effective_config, data, context)


def _run(
    audit_input: AuditInput,
    config: Config,
    data: DataServices,
    context: QueryContext,
) -> AuditReport:
    position = audit_input.position

    # Target resolution (SPEC 3.2), shared by VSX_CROSSMATCH and PSF_CONTAMINATION.
    release = audit_input.gaia_release
    cone = target.target_cone(audit_input.coord_epoch_mjd_utc, release, config)
    gaia = data.gaia_cone(
        context,
        release=release,
        ra_deg=position.ra_deg,
        dec_deg=position.dec_deg,
        radius_arcsec=cone.radius_arcsec,
    )
    resolution: target.TargetResolution | None = None
    if isinstance(gaia, CatalogResult):
        resolution = target.resolve_target(
            gaia.rows,
            position.ra_deg,
            position.dec_deg,
            audit_input.coord_epoch_mjd_utc,
            config,
        )
        target_summary = resolution.summary
        target_note = resolution.note(config)
    else:
        target_summary = TargetSummary(status=TargetStatus.UNAVAILABLE)
        target_note = f"target {target_summary.status}: {gaia.reason}"
    if cone.missable_pm_mas_yr is not None:
        target_note += (
            f'; the Gaia query radius was capped at {cone.radius_arcsec}", so a '
            f"target moving faster than {cone.missable_pm_mas_yr:.0f} mas/yr "
            "could be missed"
        )
    target_keys = target.threshold_keys(release)

    # VSX_CROSSMATCH: one cone at the raw input, widened to cover the track.
    vsx_query = vsx_crossmatch.plan_vsx_query(
        resolution, position.ra_deg, position.dec_deg, config
    )
    vsx = data.vsx_cone(
        context,
        ra_deg=position.ra_deg,
        dec_deg=position.dec_deg,
        radius_arcsec=vsx_query.radius_arcsec,
    )
    vsx_thresholds = config.values_for((*target_keys, *vsx_crossmatch.THRESHOLD_KEYS))
    if isinstance(vsx, CatalogResult):
        vsx_finding = vsx_crossmatch.check_vsx_crossmatch(
            ra_deg=position.ra_deg,
            dec_deg=position.dec_deg,
            target_status=target_summary.status,
            target_note=target_note,
            query=vsx_query,
            vsx=vsx,
            records=(gaia.record, vsx.record),
            thresholds=vsx_thresholds,
            config=config,
        )
    else:
        vsx_finding = _not_checked(
            CheckId.VSX_CROSSMATCH,
            vsx,
            records=(gaia.record, vsx.record),
            thresholds=vsx_thresholds,
            summary="VSX could not be checked",
            reason=f"{vsx.reason}; {target_note}",
        )

    # PSF_CONTAMINATION: needs a radius, then the target's Gaia G.
    psf_keys = (*target_keys, *PSF_THRESHOLD_KEYS)
    if audit_input.survey is not None:
        psf_keys = (*psf_keys, f"psf_radius_arcsec.{audit_input.survey.value}")
    psf_thresholds = config.values_for(psf_keys)
    if audit_input.survey is None and audit_input.radius_arcsec is None:
        psf_finding = _input_missing(
            CheckId.PSF_CONTAMINATION,
            "neither survey nor radius_arcsec was given, so there is no PSF radius",
            psf_thresholds,
        )
    elif isinstance(gaia, CatalogResult):
        raise NotImplementedError("PSF_CONTAMINATION on Gaia rows lands with TP-15")
    else:
        psf_finding = _not_checked(
            CheckId.PSF_CONTAMINATION,
            gaia,
            records=(gaia.record,),
            thresholds=psf_thresholds,
            summary="blending could not be checked",
            reason=f"{target_note}; neighbor fluxes need the target's Gaia G",
        )

    # SSO_SKYBOT: needs the peak epoch.
    sso_thresholds = config.values_for(("sso_radius_arcsec", "timeout_s.skybot"))
    if audit_input.peak_epoch_mjd_utc is None:
        sso_finding = _input_missing(
            CheckId.SSO_SKYBOT,
            "peak_epoch_mjd_utc was not given, so there is no epoch to query",
            sso_thresholds,
        )
    else:
        skybot = data.skybot_cone(
            context,
            ra_deg=position.ra_deg,
            dec_deg=position.dec_deg,
            radius_arcsec=config.sso_radius_arcsec,
            epoch_mjd_utc=audit_input.peak_epoch_mjd_utc,
        )
        if isinstance(skybot, CatalogResult):
            raise NotImplementedError("SSO_SKYBOT on SkyBoT rows lands with TP-17")
        sso_finding = _not_checked(
            CheckId.SSO_SKYBOT,
            skybot,
            records=(skybot.record,),
            thresholds=sso_thresholds,
            summary="solar-system objects could not be checked",
            reason=skybot.reason,
        )

    lightcurve_rows = (
        None
        if audit_input.lightcurve_csv is None
        else data.lightcurve_rows(audit_input.lightcurve_csv)
    )
    findings = (
        vsx_finding,
        psf_finding,
        check_period_alias(audit_input, config, vsx_finding),
        sso_finding,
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
        input_summary=InputSummary.of(audit_input, target_summary),
        findings=findings,
        citations=citations_for(findings, load_acknowledgments()),
    )


def _not_checked(
    check_id: CheckId,
    unavailable: Unavailable,
    *,
    records: Iterable[SourceRecord],
    thresholds: dict[str, Any],
    summary: str,
    reason: str,
) -> Finding:
    """``NOT_CHECKED`` from an adapter ``Unavailable`` (SPEC 5 failure model).

    ``records`` are every source the check depends on, including ones that
    answered; the reason code is that of ``unavailable``.
    """
    return Finding(
        check_id=check_id,
        severity=Severity.NOT_CHECKED,
        summary=summary,
        reason=reason,
        reason_code=unavailable.reason_code,
        metrics={},
        provenance=Provenance(thresholds=thresholds, sources=_sorted_records(records)),
    )


def _input_missing(
    check_id: CheckId, reason: str, thresholds: dict[str, Any]
) -> Finding:
    """``NOT_CHECKED`` before any query: the check's input is absent (SPEC 3.1)."""
    return Finding(
        check_id=check_id,
        severity=Severity.NOT_CHECKED,
        summary="input missing",
        reason=reason,
        reason_code=ReasonCode.INPUT_MISSING,
        metrics={},
        provenance=Provenance(thresholds=thresholds, sources=()),
    )


def _sorted_records(records: Iterable[SourceRecord]) -> tuple[SourceRecord, ...]:
    return tuple(sorted(records, key=lambda record: record.source.value))
