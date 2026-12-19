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
import json
from pathlib import Path
from typing import Any

import pytest

from tests.golden.runner import (
    CASE_FILES,
    FIXTURES_DIR,
    LIGHTCURVES_DIR,
    MASKED_TOOL_VERSION,
    REPORTS_DIR,
    ROOT,
    Expectation,
    GoldenCase,
    assert_report,
    case_input,
    cli_argv,
    load_bundle,
    load_case,
    services_for,
)
from tests.tools.make_fixtures import generated as generated_fixtures
from varstar_preflight import audit, cli
from varstar_preflight.models import (
    AuditReport,
    CheckId,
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
