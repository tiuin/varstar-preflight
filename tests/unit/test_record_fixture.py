"""The real-object recorder (TP-41), run against a fake transport: no network.

The fake serves the synthetic ``clean_all`` bundle, so these tests check the
recorder's bookkeeping (files, manifest, note), never real data.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
import yaml

from tests.tools import record_fixture
from varstar_preflight.adapters.http_client import HttpRequest, HttpResponse
from varstar_preflight.models import Severity

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "tests" / "fixtures" / "clean_all"
FILES = {"gaia": "gaia.csv", "vsx": "vsx.tsv", "skybot": "skybot.txt"}

NOTE: dict[str, Any] = {
    "id": "real_clean_001",
    "description": "Clean negative (recorder test)",
    "object": "TEST J220300.00-623000.0",
    "input": {
        "ra": 330.75,
        "dec": -62.5,
        "peak_epoch_mjd_utc": 61000.25,
        "radius_arcsec": 30.0,
    },
    "expected_overall": "PASS",
}


class BundleTransport:
    """Answers each service with the bundle's recorded body."""

    def __init__(self) -> None:
        self.requests: list[HttpRequest] = []

    def __call__(
        self, request: HttpRequest, headers: Mapping[str, str], timeout_s: float
    ) -> HttpResponse:
        self.requests.append(request)
        host = request.url.split("/")[2]
        source = record_fixture.HOST_SOURCE[host].value
        body = (BUNDLE / FILES[source]).read_bytes()
        return HttpResponse(200 if body else 204, {}, body)


def write_note(directory: Path, **changes: Any) -> Path:
    path = directory / f"{NOTE['id']}.yaml"
    path.write_text(yaml.safe_dump({**NOTE, **changes}), encoding="utf-8")
    return path


def run(tmp_path: Path, note: Path) -> tuple[Path, BundleTransport]:
    data = tmp_path / "real-data"
    transport = BundleTransport()
    record_fixture.record(
        note,
        {record_fixture.DATA_DIR_ENV: str(data)},
        transport,
        guard_dir=None,
    )
    return data / NOTE["id"], transport


def test_records_responses_manifest_and_note(tmp_path: Path) -> None:
    note_path = write_note(tmp_path)
    out, transport = run(tmp_path, note_path)

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["synthetic"] is False
    sources = [response["source"] for response in manifest["responses"]]
    assert sorted(sources) == ["gaia", "skybot", "vsx"]
    for response in manifest["responses"]:
        body = (out / response["file"]).read_bytes()
        assert hashlib.sha256(body).hexdigest() == response["sha256"]
        assert response["query_url"].startswith("https://")
        assert response["key"]["source"] == response["source"]
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["offline_mode"] is False
    # Every service answered: the checks they serve pass.
    severity = {f["check_id"]: f["severity"] for f in report["findings"]}
    for check in ("VSX_CROSSMATCH", "PSF_CONTAMINATION", "SSO_SKYBOT"):
        assert severity[check] == Severity.PASS.value

    note = yaml.safe_load(note_path.read_text(encoding="utf-8"))
    assert list(note)[:5] == ["id", "description", "object", "sources", "input"]
    assert note["expected_overall"] == "PASS"  # the maintainer's part is kept
    assert note["input"] == NOTE["input"]
    by_file = {response["file"]: response for response in manifest["responses"]}
    for source in note["sources"]:
        assert set(source) == {
            "source",
            "release_or_snapshot",
            "query_url",
            "retrieved_at_utc",
            "sha256",
            "file",
        }
        assert source["sha256"] == by_file[source["file"]]["sha256"]
    # The note holds references only, never response content.
    assert all(
        (out / source["file"]).read_text(encoding="utf-8") not in json.dumps(note)
        for source in note["sources"]
        if (out / source["file"]).stat().st_size
    )
    assert len(transport.requests) == len(manifest["responses"])


def test_stored_data_has_no_headers(tmp_path: Path) -> None:
    out, _ = run(tmp_path, write_note(tmp_path))
    for response in json.loads((out / "manifest.json").read_text(encoding="utf-8"))[
        "responses"
    ]:
        assert (out / response["file"]).read_bytes() == (
            BUNDLE / FILES[response["source"]]
        ).read_bytes()


def test_refuses_a_data_directory_inside_the_repository(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside the repository"):
        record_fixture.record(
            write_note(tmp_path),
            {record_fixture.DATA_DIR_ENV: str(ROOT / "real-data")},
            BundleTransport(),
            guard_dir=None,
        )


def test_needs_the_data_directory(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=record_fixture.DATA_DIR_ENV):
        record_fixture.record(
            write_note(tmp_path), {}, BundleTransport(), guard_dir=None
        )


@pytest.mark.parametrize(
    "changes",
    [
        {"id": "other_name"},
        {"input": {**NOTE["input"], "lightcurve_csv": "lc.csv"}},
    ],
)
def test_rejects_bad_notes(tmp_path: Path, changes: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        record_fixture.record(
            write_note(tmp_path, **changes),
            {record_fixture.DATA_DIR_ENV: str(tmp_path / "d")},
            BundleTransport(),
            guard_dir=None,
        )


def test_rejects_a_note_without_its_keys(tmp_path: Path) -> None:
    path = tmp_path / f"{NOTE['id']}.yaml"
    path.write_text(yaml.safe_dump({"id": NOTE["id"]}), encoding="utf-8")
    with pytest.raises(ValueError, match="missing"):
        record_fixture.record(
            path,
            {record_fixture.DATA_DIR_ENV: str(tmp_path / "d")},
            BundleTransport(),
            guard_dir=None,
        )
