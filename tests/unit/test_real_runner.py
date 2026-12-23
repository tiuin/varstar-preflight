"""The real-object runner (TP-44), exercised offline on synthetic data.

The recorder writes a recording of the synthetic ``clean_all`` bundle through
a fake transport (as in ``test_record_fixture``); the runner must then replay
it to the same report, and must fail, not skip, when a file changes.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.fakes import NOTE, BundleTransport
from tests.golden.runner import assert_report
from tests.real.runner import load_note, replay
from tests.tools import record_fixture

EXPECTED: dict[str, Any] = {
    "VSX_CROSSMATCH": {"severity": "PASS", "metrics": {"n_vsx_entries": 0}},
    "KNOWN_VARIABLES": {"severity": "PASS", "metrics": {"n_entries": 0}},
    "PSF_CONTAMINATION": {"severity": "PASS", "metrics": {"n_neighbors": 0}},
    "PERIOD_ALIAS": {"severity": "NOT_CHECKED", "reason_code": "INPUT_MISSING"},
    "SSO_SKYBOT": "PASS",
    "SURVEY_MAG_LIMITS": {"severity": "NOT_CHECKED", "reason_code": "INPUT_MISSING"},
    "COMPLETENESS": "WARN",
}


def recorded(tmp_path: Path) -> tuple[Path, Path]:
    """A recorded note with expectations filled in, and its data root."""
    note = tmp_path / f"{NOTE['id']}.yaml"
    note.write_text(yaml.safe_dump(NOTE), encoding="utf-8")
    data = tmp_path / "real-data"
    record_fixture.record(
        note,
        {record_fixture.DATA_DIR_ENV: str(data)},
        BundleTransport(),
        guard_dir=None,
    )
    content = yaml.safe_load(note.read_text(encoding="utf-8"))
    content["expected"] = EXPECTED
    content["expected_overall"] = "WARN"
    note.write_text(yaml.safe_dump(content, sort_keys=False), encoding="utf-8")
    return note, data


def test_replay_matches_the_recorded_audit(tmp_path: Path) -> None:
    note, data = recorded(tmp_path)
    case = load_note(note)
    report = replay(case, data / case.id)
    assert report.offline_mode is True
    live = (data / case.id / "report.json").read_text(encoding="utf-8")
    severities = {f["check_id"]: f["severity"] for f in json.loads(live)["findings"]}
    assert {f.check_id.value: f.severity.value for f in report.findings} == severities
    assert_report(case, report)


def test_changed_response_fails(tmp_path: Path) -> None:
    note, data = recorded(tmp_path)
    case = load_note(note)
    stored = data / case.id / case.sources[0].file
    stored.write_bytes(stored.read_bytes() + b"\n")
    with pytest.raises(pytest.fail.Exception, match="re-record"):
        replay(case, data / case.id)


def test_missing_recording_fails(tmp_path: Path) -> None:
    note, data = recorded(tmp_path)
    case = load_note(note)
    with pytest.raises(pytest.fail.Exception, match="no recording"):
        replay(case, data / "elsewhere")


@pytest.mark.parametrize(
    "change",
    [
        {"input": {**NOTE["input"], "offline": True}},
        {"expected": {"VSX_CROSSMATCH": "PASS"}},
        {"sources": []},
    ],
)
def test_invalid_notes_are_rejected(tmp_path: Path, change: dict[str, Any]) -> None:
    note, _ = recorded(tmp_path)
    content = yaml.safe_load(note.read_text(encoding="utf-8"))
    note.write_text(yaml.safe_dump({**content, **change}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_note(note)
