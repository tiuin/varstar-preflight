"""The golden-case runner (TESTING 3, 4), used by tests and tools.

Case and bundle models, loading, the read-only bundle cache and services,
and the expectation checks. ``tests/golden/test_golden.py`` runs the suite;
``tests/real`` and ``tests/tools/write_examples.py`` reuse these pieces. See
that module's docstring for what a case asserts.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol, Self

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

from tests.fakes import FakeClock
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
    # host every record with data from that source must name (TP-57).
    pinned_hosts: dict[Source, str] = {}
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
            host = getattr(case, "pinned_hosts", {}).get(record.source)
            if host is not None and record.cache_status is not CacheStatus.MISS:
                assert record.host == host, (
                    f"{case.id} {finding.check_id} {record.source} host"
                )
