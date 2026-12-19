"""Golden cases (TESTING 3, 4): each YAML case under ``cases/`` replayed offline.

A report case runs ``audit()`` with the case's ``now_utc`` and fixture bundle
and asserts every check's severity, plus any ``reason_code`` and metrics it
names; with ``expected_exit_code`` it also runs through the CLI. An error case
asserts the ``ValueError`` and CLI exit code 2. Prose (``reason``) is never
asserted.

Each report case also has a frozen report, ``reports/<id>.json`` (TP-29): the
whole canonical JSON, prose, metrics and provenance included, with
``tool_version`` and the light-curve path masked as they differ between
installs. Any change to a report fails until the files are rewritten with
``pytest --update-golden`` and the diff is reviewed.

A bundle's recorded responses are served through the real adapters, parsers
and cache policy (``CatalogServices``) by a read-only cache; there is no
network, so an online query a bundle does not answer fails as unreachable.
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol, Self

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

from tests.tools.make_fixtures import generated as generated_fixtures
from varstar_preflight import audit, cli
from varstar_preflight.adapters.cache import CacheEntry, CacheKey, DiskCache
from varstar_preflight.adapters.http_client import (
    HttpRequest,
    HttpResponse,
    TransportUnreachable,
)
from varstar_preflight.adapters.services import CatalogServices
from varstar_preflight.config import load_config
from varstar_preflight.models import (
    AuditInput,
    AuditReport,
    CacheStatus,
    CheckId,
    DataServices,
    ReasonCode,
    Severity,
    Source,
    require_utc,
)

ROOT = Path(__file__).resolve().parents[2]
CASES_DIR = Path(__file__).resolve().parent / "cases"
FIXTURES_DIR = ROOT / "tests" / "fixtures"
# Synthetic light-curve CSVs; a case names one by file name only.
LIGHTCURVES_DIR = Path(__file__).resolve().parent / "lightcurves"
REPORTS_DIR = Path(__file__).resolve().parent / "reports"
MASKED_TOOL_VERSION = "<masked>"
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
    # release_or_snapshot every record with data from that source must carry.
    pinned_snapshots: dict[Source, str] = {}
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
            raise ValueError("expected must list every check ID")
        if self.expected_overall is None:
            raise ValueError("a report case needs expected_overall")
        if self.now_utc is None or self.fixture_bundle is None:
            raise ValueError("a report case needs now_utc and fixture_bundle")
        require_utc(self.now_utc)
        if self.expected_exit_code == 2:
            raise ValueError("exit code 2 means no report: use expected_error")
        return self


class RecordedResponse(Strict):
    """A response body in the source's own format, as if fetched at a time."""

    file: str
    fetched_at_utc: datetime


class Manifest(Strict):
    """``manifest.json`` of a fixture bundle (TESTING 5)."""

    synthetic: Literal[True]
    description: str
    files: dict[str, Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]]
    responses: dict[Source, RecordedResponse] = {}

    @model_validator(mode="after")
    def _listed(self) -> Self:
        for source, response in self.responses.items():
            if response.file not in self.files:
                raise ValueError(f"{source} response {response.file} is not in files")
            require_utc(response.fetched_at_utc)
        return self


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


class BundleCache(DiskCache):
    """Read-only cache answering every query of a source with its recorded
    response; sources without one are absent. Nothing is ever written."""

    def __init__(self, entries: dict[Source, CacheEntry]) -> None:
        super().__init__(Path("unused"))
        self._entries = entries

    def read(self, key: CacheKey) -> CacheEntry | None:
        return self._entries.get(key.source)

    def write(self, key: CacheKey, entry: CacheEntry) -> None:
        raise AssertionError("golden fixtures are read-only")


def no_network(
    request: HttpRequest, headers: dict[str, str], timeout_s: float
) -> HttpResponse:
    raise TransportUnreachable("golden fixtures have no network")


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def services_for(case: GoldenCase) -> DataServices:
    assert case.fixture_bundle is not None
    bundle, manifest = load_bundle(case.fixture_bundle)
    entries = {
        source: CacheEntry(
            (bundle / response.file).read_text(encoding="utf-8"),
            response.fetched_at_utc,
        )
        for source, response in manifest.responses.items()
    }
    clock = FakeClock()
    return CatalogServices.build(
        load_config(case.input.get("config")),
        BundleCache(entries),
        no_network,
        clock=clock,
        sleep=clock.sleep,
        now=lambda: case.now_utc,
        guard_dir=None,  # the replay transport reaches no service
        version="0.0.0",
    )


def case_input(case: GoldenCase) -> dict[str, Any]:
    """``case.input`` with ``lightcurve_csv`` resolved in ``LIGHTCURVES_DIR``."""
    inputs = dict(case.input)
    name = inputs.get("lightcurve_csv")
    if name is not None:
        assert Path(name).name == name, f"{case.id}: give the CSV's file name only"
        inputs["lightcurve_csv"] = str(LIGHTCURVES_DIR / name)
    return inputs


def cli_argv(inputs: dict[str, Any]) -> list[str]:
    argv: list[str] = []
    for name, value in inputs.items():
        if name == "offline":  # the CLI is offline unless --online is given
            if value is False:
                argv.append("--online")
            continue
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


class Expected(Protocol):
    """What ``assert_report`` reads: a golden case or a real-object note."""

    @property
    def id(self) -> str: ...
    @property
    def expected(self) -> Mapping[CheckId, Severity | Expectation] | None: ...
    @property
    def expected_overall(self) -> Severity | None: ...
    @property
    def pinned_snapshots(self) -> Mapping[Source, str]: ...


def assert_report(case: Expected, report: AuditReport) -> None:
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
    for finding in report.findings:
        for record in finding.provenance.sources:
            pinned = case.pinned_snapshots.get(record.source)
            if pinned is not None and record.cache_status is not CacheStatus.MISS:
                assert record.release_or_snapshot == pinned, (
                    f"{case.id} {finding.check_id} {record.source}"
                )


# --- The suite ----------------------------------------------------------------


@pytest.fixture(params=CASE_FILES, ids=[path.stem for path in CASE_FILES])
def case(request: pytest.FixtureRequest) -> GoldenCase:
    path: Path = request.param
    return load_case(path)


def test_suite_has_cases() -> None:
    assert CASE_FILES


def test_case(case: GoldenCase, monkeypatch: pytest.MonkeyPatch) -> None:
    inputs = case_input(case)
    if case.expected_error is not None:
        with pytest.raises(ValueError):
            audit(**inputs)
        try:
            code = cli.main(cli_argv(inputs))
        except SystemExit as exc:  # argparse rejects some inputs itself
            code = exc.code
        assert code == case.expected_exit_code
        return

    seam = {"now": case.now_utc, "services": services_for(case)}
    report = audit(**inputs, **seam)
    assert_report(case, report)
    assert audit(**inputs, **seam).to_json() == report.to_json(), "not reproducible"

    if case.expected_exit_code is not None:
        # The CLI has no now/services flags; inject them behind it.
        monkeypatch.setattr(cli, "audit", functools.partial(audit, **seam))
        assert cli.main(cli_argv(inputs)) == case.expected_exit_code


def frozen_json(report: AuditReport) -> str:
    """Canonical JSON with the values that differ between installs masked."""
    data = json.loads(report.to_json())
    data["tool_version"] = MASKED_TOOL_VERSION
    given = data["input_summary"]["input"]
    if given.get("lightcurve_csv") is not None:
        csv = Path(given["lightcurve_csv"])
        given["lightcurve_csv"] = csv.relative_to(ROOT).as_posix()
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def test_frozen_report(case: GoldenCase, request: pytest.FixtureRequest) -> None:
    if case.expected_error is not None:
        assert not (REPORTS_DIR / f"{case.id}.json").exists()
        return
    report = audit(**case_input(case), now=case.now_utc, services=services_for(case))
    text = frozen_json(report)
    path = REPORTS_DIR / f"{case.id}.json"
    if request.config.getoption("--update-golden"):
        REPORTS_DIR.mkdir(exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    assert path.exists(), f"no frozen report: run pytest --update-golden ({path})"
    frozen = path.read_text(encoding="utf-8")
    # A frozen report is itself a valid report (schema, SPEC 4 contract).
    AuditReport.model_validate_json(frozen)
    assert text == frozen, (
        f"{case.id}: the report changed; if intended, rerun with --update-golden "
        "and review the diff"
    )


def test_every_frozen_report_has_a_case() -> None:
    reports = {path.stem for path in REPORTS_DIR.glob("*.json")}
    cases = {
        case.id for case in map(load_case, CASE_FILES) if case.expected_error is None
    }
    assert reports == cases, "frozen reports without a case, or cases without one"


def test_every_lightcurve_is_used() -> None:
    used = {case.input.get("lightcurve_csv") for case in map(load_case, CASE_FILES)}
    present = {path.name for path in LIGHTCURVES_DIR.iterdir()}
    assert present == used - {None}, "unused or missing light-curve files"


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


def test_bundles_match_their_generator() -> None:
    """Bundles are generated from scene descriptions (tests/tools/make_fixtures.py)."""
    expected = generated_fixtures()
    committed = {
        str(path.relative_to(FIXTURES_DIR).as_posix()): path.read_text(encoding="utf-8")
        for path in FIXTURES_DIR.rglob("*")
        if path.is_file()
    }
    assert sorted(committed) == sorted(expected), (
        "run `.venv/bin/python -m tests.tools.make_fixtures`"
    )
    for relative, text in expected.items():
        assert committed[relative] == text, (
            f"{relative} differs from its scene: edit the scene in "
            "tests/tools/make_fixtures.py and regenerate, never the file"
        )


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
    with pytest.raises(ValueError, match="every check ID"):
        GoldenCase.model_validate(partial)


def test_bare_float_metric_needs_a_tolerance() -> None:
    with pytest.raises(ValueError):
        Expectation.model_validate({"severity": "PASS", "metrics": {"p_days": 0.5}})
