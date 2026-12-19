"""Report contract and conservative severity rules (SPEC 3.1, 4; TP-19, TP-22)."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pytest

from varstar_preflight.models import (
    DISCLAIMER,
    SCHEMA_VERSION,
    AuditInput,
    AuditReport,
    CacheStatus,
    CheckId,
    Citation,
    Finding,
    InputSummary,
    Provenance,
    ReasonCode,
    Severity,
    Source,
    SourceRecord,
    TargetStatus,
    TargetSummary,
    stale_capped,
    worst,
)

NOW = datetime(2026, 12, 1, tzinfo=UTC)
HASH = "a" * 64
S = Severity


def record(
    source: Source = Source.VSX,
    cache_status: CacheStatus = CacheStatus.HIT,
    attempts: int = 0,
) -> SourceRecord:
    return SourceRecord(
        source=source,
        release_or_snapshot="synthetic-v1",
        query_timestamp_utc=NOW,
        cache_status=cache_status,
        attempts=attempts,
        parameters={"radius_arcsec": 30.0},
    )


def finding(
    check_id: CheckId,
    severity: Severity = S.PASS,
    *,
    reason: str | None = None,
    reason_code: ReasonCode | None = None,
    sources: tuple[SourceRecord, ...] = (),
    metrics: dict[str, Any] | None = None,
) -> Finding:
    return Finding(
        check_id=check_id,
        severity=severity,
        summary=f"{check_id} {severity}",
        reason=reason,
        reason_code=reason_code,
        metrics=metrics if metrics is not None else {},
        provenance=Provenance(thresholds={"x_arcsec": 1.0}, sources=sources),
    )


def default_findings() -> dict[CheckId, Finding]:
    return {
        CheckId.VSX_CROSSMATCH: finding(
            CheckId.VSX_CROSSMATCH,
            reason="no match in mirror release synthetic-v1",
            sources=(record(Source.GAIA), record(Source.VSX)),
            metrics={"sep_raw_arcsec": None, "high_pm": False},
        ),
        CheckId.PSF_CONTAMINATION: finding(
            CheckId.PSF_CONTAMINATION, sources=(record(Source.GAIA),)
        ),
        CheckId.PERIOD_ALIAS: finding(
            CheckId.PERIOD_ALIAS,
            S.NOT_CHECKED,
            reason="no period given",
            reason_code=ReasonCode.INPUT_MISSING,
        ),
        CheckId.SSO_SKYBOT: finding(
            CheckId.SSO_SKYBOT,
            S.NOT_CHECKED,
            reason="no peak epoch given",
            reason_code=ReasonCode.INPUT_MISSING,
        ),
        CheckId.SURVEY_MAG_LIMITS: finding(
            CheckId.SURVEY_MAG_LIMITS,
            reason="g 14-15 is within ZTF g/r 13-21 mag",
            metrics={"survey": "ZTF", "too_bright": False, "too_faint": False},
        ),
        CheckId.COMPLETENESS: finding(
            CheckId.COMPLETENESS,
            S.WARN,
            reason="missing fields",
            metrics={"missing_fields": ("magnitude_range", "variability_type")},
        ),
    }


def citations(*sources: Source) -> tuple[Citation, ...]:
    return tuple(
        Citation(source=s, acknowledgment=f"thanks {s}", terms=f"terms of {s}")
        for s in sources
    )


def report(**changes: Any) -> AuditReport:
    audit_input = AuditInput.from_user(ra=123.456, dec=-45.678, survey="ZTF")
    fields: dict[str, Any] = {
        "tool_version": "0.1.0.dev0",
        "config_hash": HASH,
        "generated_at_utc": NOW,
        "offline_mode": True,
        "overall_severity": S.WARN,
        "input_summary": InputSummary.of(
            audit_input, TargetSummary(status=TargetStatus.RESOLVED, source_id=42)
        ),
        "findings": tuple(default_findings().values()),
        "citations": citations(Source.GAIA, Source.VSX),
    }
    fields.update(changes)
    return AuditReport(**fields)


# --- severity order and helpers -------------------------------------------


@pytest.mark.parametrize(
    ("severities", "expected"),
    [
        ([S.PASS], S.PASS),
        ([S.PASS, S.NOT_CHECKED], S.NOT_CHECKED),
        ([S.NOT_CHECKED, S.WARN], S.WARN),
        ([S.WARN, S.MANUAL_REVIEW], S.MANUAL_REVIEW),
        ([S.MANUAL_REVIEW, S.FAIL, S.PASS], S.FAIL),
        (list(S), S.FAIL),
    ],
)
def test_worst_follows_spec_order(
    severities: list[Severity], expected: Severity
) -> None:
    assert worst(severities) is expected


def test_worst_needs_input() -> None:
    with pytest.raises(ValueError):
        worst([])


def test_stale_data_caps_pass_at_warn() -> None:
    stale = Provenance(
        thresholds={}, sources=(record(cache_status=CacheStatus.STALE_OFFLINE),)
    )
    fresh = Provenance(thresholds={}, sources=(record(),))
    assert stale_capped(S.PASS, stale) is S.WARN
    assert stale_capped(S.FAIL, stale) is S.FAIL
    assert stale_capped(S.PASS, fresh) is S.PASS


# --- findings ----------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs",
    [
        {"severity": S.WARN},  # non-PASS needs a reason
        {"severity": S.FAIL, "reason": ""},
        {"severity": S.NOT_CHECKED, "reason": "down"},  # needs reason_code
        {"severity": S.WARN, "reason": "x", "reason_code": ReasonCode.TIMEOUT},
        {
            "severity": S.NOT_CHECKED,
            "reason": "no input",
            "reason_code": ReasonCode.INPUT_MISSING,
            "sources": (record(),),  # INPUT_MISSING means no query
        },
        {"sources": (record(cache_status=CacheStatus.STALE_FALLBACK),)},
        {"metrics": {"flux_ratio": math.nan}},
        {"metrics": {"flux_ratio": math.inf}},
        {"metrics": {"nested": {"a_arcsec": 1.0}}},
        {"metrics": {"objects": ({"name": "x", "deeper": {"a": 1}},)}},
    ],
)
def test_finding_contract_rejects(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        finding(CheckId.SSO_SKYBOT, **kwargs)


def test_finding_accepts_structured_metrics_and_stale_warn() -> None:
    result = finding(
        CheckId.SSO_SKYBOT,
        S.WARN,
        reason="known object nearby",
        sources=(record(Source.SKYBOT, CacheStatus.STALE_OFFLINE),),
        metrics={
            "objects": (
                {"name": "MOCK_OBJ_001", "sep_arcsec": 4.2, "vmag": 17.1},
                {"name": "MOCK_OBJ_002", "sep_arcsec": 9.0, "vmag": None},
            ),
            "missing_fields": ("magnitude_range",),
            "n_neighbors": 0,
        },
    )
    assert result.metrics["n_neighbors"] == 0


@pytest.mark.parametrize(
    "sources",
    [
        (record(Source.VSX), record(Source.GAIA)),  # unsorted
        (record(Source.GAIA), record(Source.GAIA)),  # duplicate
    ],
)
def test_provenance_sources_unique_and_sorted(
    sources: tuple[SourceRecord, ...],
) -> None:
    with pytest.raises(ValueError):
        Provenance(thresholds={}, sources=sources)


def test_not_checked_sorts_sources_and_has_no_metrics() -> None:
    built = Finding.not_checked(
        CheckId.VSX_CROSSMATCH,
        ReasonCode.TIMEOUT,
        summary="VSX could not be checked",
        reason="timed out",
        thresholds={},
        sources=(record(Source.VSX), record(Source.GAIA)),
    )
    assert built.severity is Severity.NOT_CHECKED
    assert built.metrics == {}
    assert [r.source for r in built.provenance.sources] == [Source.GAIA, Source.VSX]


def test_not_checked_input_missing_rejects_sources() -> None:
    with pytest.raises(ValueError, match="INPUT_MISSING"):
        Finding.not_checked(
            CheckId.SSO_SKYBOT,
            ReasonCode.INPUT_MISSING,
            summary="input missing",
            reason="no epoch",
            thresholds={},
            sources=(record(Source.SKYBOT),),
        )


@pytest.mark.parametrize(
    "timestamp",
    [
        datetime(2026, 12, 1),  # naive
        datetime(2026, 12, 1, tzinfo=timezone(timedelta(hours=2))),
    ],
)
def test_timestamps_must_be_utc(timestamp: datetime) -> None:
    with pytest.raises(ValueError):
        SourceRecord(
            source=Source.VSX,
            release_or_snapshot="x",
            query_timestamp_utc=timestamp,
            cache_status=CacheStatus.HIT,
            attempts=0,
            parameters={},
        )
    with pytest.raises(ValueError):
        report(generated_at_utc=timestamp)


def test_negative_attempts_rejected() -> None:
    with pytest.raises(ValueError):
        record(attempts=-1)


# --- target and input summary ------------------------------------------------


@pytest.mark.parametrize(
    ("status", "source_id", "ok"),
    [
        (TargetStatus.RESOLVED, 42, True),
        (TargetStatus.RESOLVED, None, False),
        (TargetStatus.PM_UNKNOWN, None, False),
        (TargetStatus.AMBIGUOUS, None, True),
        (TargetStatus.AMBIGUOUS, 42, True),
        (TargetStatus.NONE, 42, False),
        (TargetStatus.UNAVAILABLE, None, True),
        (TargetStatus.UNAVAILABLE, 42, False),
        (TargetStatus.RESOLVED, 0, False),
    ],
)
def test_target_source_id_rules(
    status: TargetStatus, source_id: int | None, ok: bool
) -> None:
    if ok:
        TargetSummary(status=status, source_id=source_id)
    else:
        with pytest.raises(ValueError):
            TargetSummary(status=status, source_id=source_id)


def test_input_summary_lists_provided_fields() -> None:
    audit_input = AuditInput.from_user(
        ra="08:13:49.44", dec=-45.678, survey="ZTF", range_band="g"
    )
    summary = InputSummary.of(
        audit_input, TargetSummary(status=TargetStatus.UNAVAILABLE)
    )
    assert summary.provided_fields == ("range_band", "survey")
    assert summary.input.position.ra_input == "08:13:49.44"
    assert summary.frame == "ICRS"


def test_input_summary_rejects_unknown_fields() -> None:
    audit_input = AuditInput.from_user(ra=1.0, dec=1.0)
    target = TargetSummary(status=TargetStatus.UNAVAILABLE)
    for fields in [("position",), ("survey", "range_band"), ("nope",)]:
        with pytest.raises(ValueError):
            InputSummary(input=audit_input, provided_fields=fields, target=target)


# --- the report --------------------------------------------------------------


def test_valid_report() -> None:
    built = report()
    assert built.schema_version == SCHEMA_VERSION
    assert built.disclaimer == DISCLAIMER
    assert built.overall_severity is S.WARN


def test_findings_must_be_complete_and_ordered() -> None:
    findings = list(default_findings().values())
    for broken in (findings[:-1], findings[::-1], [*findings, findings[0]]):
        with pytest.raises(ValueError):
            report(findings=tuple(broken))


@pytest.mark.parametrize("overall", [S.PASS, S.FAIL, S.NOT_CHECKED])
def test_overall_must_be_worst(overall: Severity) -> None:
    with pytest.raises(ValueError):
        report(overall_severity=overall)


def test_offline_mode_must_match_input() -> None:
    with pytest.raises(ValueError):
        report(offline_mode=False)


@pytest.mark.parametrize(
    "status",
    [
        TargetStatus.NONE,
        TargetStatus.AMBIGUOUS,
        TargetStatus.PM_UNKNOWN,
        TargetStatus.UNAVAILABLE,
    ],
)
def test_unresolved_target_blocks_pass(status: TargetStatus) -> None:
    source_id = 42 if status is TargetStatus.PM_UNKNOWN else None
    audit_input = AuditInput.from_user(ra=123.456, dec=-45.678, survey="ZTF")
    summary = InputSummary.of(
        audit_input, TargetSummary(status=status, source_id=source_id)
    )
    with pytest.raises(ValueError):
        report(input_summary=summary)


@pytest.mark.parametrize(
    "cited",
    [
        (Source.VSX,),
        (Source.VSX, Source.GAIA),
        (Source.GAIA, Source.SKYBOT, Source.VSX),
        (),
    ],
)
def test_citations_match_sources_used(cited: tuple[Source, ...]) -> None:
    with pytest.raises(ValueError):
        report(citations=citations(*cited))


@pytest.mark.parametrize(
    "changes",
    [
        {"config_hash": "A" * 64},
        {"config_hash": "a" * 63},
        {"schema_version": "3.0.0"},
        {"tool_version": ""},
        {"disclaimer": ""},
    ],
)
def test_report_fields_validated(changes: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        report(**changes)


# --- JSON --------------------------------------------------------------------


def test_json_is_canonical_and_round_trips() -> None:
    built = report()
    text = built.to_json()
    assert text == report().to_json()  # byte-identical for identical input
    assert text.endswith("}\n")
    assert list(json.loads(text)) == sorted(json.loads(text))
    assert '"generated_at_utc": "2026-12-01T00:00:00Z"' in text
    restored = AuditReport.from_json(text)
    assert restored == built
    assert restored.to_json() == text


def test_json_with_unknown_key_rejected() -> None:
    data = json.loads(report().to_json())
    data["surprise"] = 1
    with pytest.raises(ValueError):
        AuditReport.from_json(json.dumps(data))
