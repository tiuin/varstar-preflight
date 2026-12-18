"""Golden cases (TESTING 3, 4): each YAML case under ``cases/`` replayed offline.

A report case runs ``audit()`` with the case's ``now_utc`` and fixture bundle
and asserts every check's severity, plus any ``reason_code`` and metrics it
names; with ``expected_exit_code`` it also runs through the CLI. An error case
asserts the ``ValueError`` and CLI exit code 2. Prose (``reason``) is never
asserted.
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import pytest
import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    model_validator,
)

from varstar_preflight import audit, cli
from varstar_preflight.adapters.empty_cache import EmptyOfflineCache
from varstar_preflight.config import load_config
from varstar_preflight.models import (
    AuditInput,
    AuditReport,
    CheckId,
    DataServices,
    ReasonCode,
    Severity,
    require_utc,
)

ROOT = Path(__file__).resolve().parents[2]
CASES_DIR = Path(__file__).resolve().parent / "cases"
FIXTURES_DIR = ROOT / "tests" / "fixtures"
CASE_FILES = sorted(CASES_DIR.glob("*.yaml"))
INPUT_FIELDS = frozenset({"ra", "dec"} | (set(AuditInput.model_fields) - {"position"}))


class Strict(BaseModel):
    """Unknown keys rejected; enums read from YAML strings; scalars kept exact."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Approx(Strict):
    """A float metric, asserted within an explicit tolerance."""

    value: float
    abs_tol: Annotated[float, Field(ge=0.0)]


# Strict scalars: a bare float is rejected (it needs a tolerance, via Approx),
# and 1.0 is never read as 1.
ExactMetric = (
    StrictBool
    | StrictInt
    | StrictStr
    | None
    | list[StrictStr]
    | list[StrictInt]
    | list[StrictBool]
)


class Expectation(Strict):
    severity: Severity
    reason_code: ReasonCode | None = None
    metrics: dict[str, Approx | ExactMetric] = {}


class GoldenCase(Strict):
    id: Annotated[str, Field(pattern=r"^[a-z0-9_]+$")]
    tp_id: Annotated[str, Field(pattern=r"^TP-\d+$")]
    description: str
    now_utc: datetime | None = None
    input: dict[str, Any]
    fixture_bundle: str | None = None
    pinned_snapshots: dict[str, str] = {}
    expected: dict[CheckId, Severity | Expectation] | None = None
    expected_overall: Severity | None = None
    expected_error: Literal["ValueError"] | None = None
    expected_exit_code: Literal[0, 1, 2, 4] | None = None

    @model_validator(mode="after")
    def _one_kind(self) -> Self:
        unknown = set(self.input) - INPUT_FIELDS
        if unknown:
            raise ValueError(f"input keys are not audit() fields: {sorted(unknown)}")
        if "now" in self.input or "services" in self.input:
            raise ValueError("now and services come from now_utc and fixture_bundle")
        is_report = self.expected is not None or self.expected_overall is not None
        is_error = self.expected_error is not None
        if is_report == is_error:
            raise ValueError("a case is either a report case or an error case")
        if is_error:
            if self.expected_exit_code != 2:
                raise ValueError("an error case needs expected_exit_code: 2")
            return self
        if self.expected is None or set(self.expected) != set(CheckId):
            raise ValueError("expected must list all five check IDs")
        if self.expected_overall is None:
            raise ValueError("a report case needs expected_overall")
        if self.now_utc is None or self.fixture_bundle is None:
            raise ValueError("a report case needs now_utc and fixture_bundle")
        require_utc(self.now_utc)
        if self.expected_exit_code == 2:
            raise ValueError("exit code 2 means no report: use expected_error")
        return self


class Manifest(Strict):
    """``manifest.json`` of a fixture bundle (TESTING 5)."""

    synthetic: Literal[True]
    description: str
    files: dict[str, Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]]


def load_case(path: Path) -> GoldenCase:
    case = GoldenCase.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    assert case.id == path.stem, f"{path.name}: id must match the file name"
    return case


def load_bundle(relative: str) -> tuple[Path, Manifest]:
    bundle = ROOT / relative
    assert bundle.parent == FIXTURES_DIR, f"{relative}: bundles live in tests/fixtures"
    manifest = Manifest.model_validate_json(
        (bundle / "manifest.json").read_text(encoding="utf-8")
    )
    for name, digest in manifest.files.items():
        actual = hashlib.sha256((bundle / name).read_bytes()).hexdigest()
        assert actual == digest, f"{relative}/{name}: checksum differs from manifest"
    return bundle, manifest


def services_for(case: GoldenCase) -> DataServices:
    assert case.fixture_bundle is not None
    _, manifest = load_bundle(case.fixture_bundle)
    if manifest.files:
        raise NotImplementedError("fixture-backed services land with slice 2")
    return EmptyOfflineCache(load_config(case.input.get("config")))


def cli_argv(inputs: dict[str, Any]) -> list[str]:
    argv: list[str] = []
    for name, value in inputs.items():
        flag = "--" + name.replace("_", "-")
        if value is None or value is False:
            continue
        if value is True:
            argv.append(flag)
        elif isinstance(value, list):
            argv += [flag, *(str(item) for item in value)]
        else:
            argv += [flag, str(value)]
    return argv


def assert_metric(name: str, actual: Any, expected: Approx | ExactMetric) -> None:
    if isinstance(expected, Approx):
        assert isinstance(actual, float), f"{name}: {actual!r} is not a float"
        assert math.isclose(
            actual, expected.value, rel_tol=0.0, abs_tol=expected.abs_tol
        )
    elif isinstance(expected, list):
        assert list(actual) == expected, name
    else:
        assert actual == expected and type(actual) is type(expected), name


def assert_report(case: GoldenCase, report: AuditReport) -> None:
    assert case.expected is not None
    for finding in report.findings:
        expected = case.expected[finding.check_id]
        if isinstance(expected, Severity):
            expected = Expectation(severity=expected)
        where = f"{case.id} {finding.check_id}"
        assert finding.severity is expected.severity, where
        if expected.reason_code is not None:
            assert finding.reason_code is expected.reason_code, where
        for name, value in expected.metrics.items():
            assert name in finding.metrics, f"{where}: no metric {name}"
            assert_metric(f"{where} {name}", finding.metrics[name], value)
    assert report.overall_severity is case.expected_overall, case.id


# --- The suite ----------------------------------------------------------------


@pytest.fixture(params=CASE_FILES, ids=[path.stem for path in CASE_FILES])
def case(request: pytest.FixtureRequest) -> GoldenCase:
    path: Path = request.param
    return load_case(path)


def test_suite_has_cases() -> None:
    assert CASE_FILES


def test_case(case: GoldenCase, monkeypatch: pytest.MonkeyPatch) -> None:
    if case.expected_error is not None:
        with pytest.raises(ValueError):
            audit(**case.input)
        try:
            code = cli.main(cli_argv(case.input))
        except SystemExit as exc:  # argparse rejects some inputs itself
            code = exc.code
        assert code == case.expected_exit_code
        return

    seam = {"now": case.now_utc, "services": services_for(case)}
    report = audit(**case.input, **seam)
    assert_report(case, report)
    assert audit(**case.input, **seam).to_json() == report.to_json(), "not reproducible"

    if case.expected_exit_code is not None:
        # The CLI has no now/services flags; inject them behind it.
        monkeypatch.setattr(cli, "audit", functools.partial(audit, **seam))
        assert cli.main(cli_argv(case.input)) == case.expected_exit_code


def test_every_bundle_is_synthetic() -> None:
    bundles = sorted(path.parent for path in FIXTURES_DIR.glob("*/manifest.json"))
    assert bundles
    for bundle in bundles:
        load_bundle(str(bundle.relative_to(ROOT)))
    unlisted = {
        path.parent
        for path in FIXTURES_DIR.rglob("*")
        if path.is_file() and path.parent not in bundles
    }
    assert not unlisted, f"fixture files outside a bundle: {sorted(unlisted)}"


def test_every_bundle_file_is_listed() -> None:
    for manifest_path in FIXTURES_DIR.glob("*/manifest.json"):
        listed = set(json.loads(manifest_path.read_text(encoding="utf-8"))["files"])
        present = {
            str(path.relative_to(manifest_path.parent))
            for path in manifest_path.parent.rglob("*")
            if path.is_file() and path != manifest_path
        }
        assert present == listed, f"{manifest_path.parent.name}: unlisted files"


# --- The runner's own rules -------------------------------------------------------

VALID_ERROR = {
    "id": "x",
    "tp_id": "TP-27",
    "description": "d",
    "input": {"ra": 1.0, "dec": 2.0},
    "expected_error": "ValueError",
    "expected_exit_code": 2,
}


@pytest.mark.parametrize(
    "change",
    [
        {"expected_exit_code": 0},
        {"expected": {check.value: "PASS" for check in CheckId}},
        {"expected_error": None, "expected_exit_code": None},
        {"input": {"ra": 1.0, "dec": 2.0, "colour": "red"}},
        {"tp_id": "27"},
        {"reason": "prose is never asserted"},
    ],
)
def test_runner_rejects_malformed_cases(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        GoldenCase.model_validate({**VALID_ERROR, **change})


def test_runner_rejects_incomplete_expectations() -> None:
    partial = {
        **VALID_ERROR,
        "expected_error": None,
        "expected_exit_code": None,
        "now_utc": "2026-12-01T00:00:00Z",
        "fixture_bundle": "tests/fixtures/empty",
        "expected_overall": "PASS",
        "expected": {"COMPLETENESS": "PASS"},
    }
    with pytest.raises(ValueError, match="all five"):
        GoldenCase.model_validate(partial)


def test_bare_float_metric_needs_a_tolerance() -> None:
    with pytest.raises(ValueError):
        Expectation.model_validate({"severity": "PASS", "metrics": {"p_days": 0.5}})
