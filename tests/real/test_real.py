"""Real-object reference cases (TP-44, TESTING 5): replayed, never queried.

Each note ``cases/<id>.yaml`` names the responses recorded for one real star
by ``tests/tools/record_fixture.py``; they live outside the repository in
``$VARSTAR_PREFLIGHT_REAL_DATA_DIR/<id>/``. Without that variable every test
here skips; with it, a missing recording or a checksum that differs from the
note fails, so a changed response is never compared silently.

Replay serves each response under its exact cache key through the real
adapters, offline, at the time it was recorded, so the audit sees what the
live services returned. Expectations follow the golden rules (TESTING 4).
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import pytest
import yaml
from pydantic import Field, HttpUrl, model_validator

from tests.golden.test_golden import (
    INPUT_FIELDS,
    Expectation,
    FakeClock,
    Strict,
    assert_report,
    no_network,
)
from tests.tools.record_fixture import DATA_DIR_ENV
from varstar_preflight import audit
from varstar_preflight.adapters.cache import CacheEntry, CacheKey, DiskCache
from varstar_preflight.adapters.services import CatalogServices
from varstar_preflight.config import load_config
from varstar_preflight.models import (
    AuditReport,
    CheckId,
    Severity,
    Source,
    require_utc,
)

CASES_DIR = Path(__file__).resolve().parent / "cases"
NOTE_FILES = sorted(CASES_DIR.glob("*.yaml"))
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]

pytestmark = pytest.mark.real_data


class NoteSource(Strict):
    source: Source
    release_or_snapshot: str
    query_url: HttpUrl
    retrieved_at_utc: datetime
    sha256: Sha256
    file: str


class RealCase(Strict):
    """A reference note (TESTING 5)."""

    id: Annotated[str, Field(pattern=r"^[a-z0-9_]+$")]
    description: str
    object: str
    sources: Annotated[list[NoteSource], Field(min_length=1)]
    input: dict[str, Any]
    expected: dict[CheckId, Severity | Expectation]
    expected_overall: Severity

    @model_validator(mode="after")
    def _valid(self) -> Self:
        unknown = set(self.input) - INPUT_FIELDS
        if unknown:
            raise ValueError(f"input keys are not audit() fields: {sorted(unknown)}")
        for name in ("now", "services", "offline", "lightcurve_csv"):
            if name in self.input:
                raise ValueError(f"{name} is not a note input")
        if set(self.expected) != set(CheckId):
            raise ValueError("expected must list every check ID")
        for source in self.sources:
            require_utc(source.retrieved_at_utc)
        return self

    @property
    def pinned_snapshots(self) -> dict[Source, str]:
        return {source.source: source.release_or_snapshot for source in self.sources}


class ManifestResponse(Strict):
    source: Source
    release_or_snapshot: str
    query_url: str
    retrieved_at_utc: datetime
    sha256: Sha256
    file: str
    key: dict[str, Any]


class RealManifest(Strict):
    synthetic: Literal[False]
    id: str
    responses: list[ManifestResponse]


class KeyedCache(DiskCache):
    """Read-only: answers a query only with the response recorded for its key."""

    def __init__(self, entries: dict[str, CacheEntry]) -> None:
        super().__init__(Path("unused"))
        self._entries = entries

    def read(self, key: CacheKey) -> CacheEntry | None:
        return self._entries.get(key.digest())

    def write(self, key: CacheKey, entry: CacheEntry) -> None:
        raise AssertionError("recorded responses are read-only")


def load_note(path: Path) -> RealCase:
    case = RealCase.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    assert case.id == path.stem, f"{path.name}: id must match the file name"
    return case


def key_digest(key: dict[str, Any]) -> str:
    return CacheKey(Source(key["source"]), key["release"], key["parameters"]).digest()


def replay(case: RealCase, data_dir: Path) -> AuditReport:
    """Check the recording against the note, then audit it offline."""
    if not data_dir.is_dir():
        pytest.fail(f"{case.id}: no recording in {data_dir}; run record_fixture")
    manifest = RealManifest.model_validate_json(
        (data_dir / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest.id == case.id, f"{data_dir}: manifest is for {manifest.id}"
    by_file = {response.file: response for response in manifest.responses}
    assert set(by_file) == {source.file for source in case.sources}, (
        f"{case.id}: note and manifest list different files; re-record"
    )
    entries: dict[str, CacheEntry] = {}
    for source in case.sources:
        body = (data_dir / source.file).read_bytes()
        if hashlib.sha256(body).hexdigest() != source.sha256:
            pytest.fail(
                f"{case.id}: {source.file} differs from the note's checksum; "
                "re-record it (record_fixture) if the change is intended"
            )
        response = by_file[source.file]
        entries[key_digest(response.key)] = CacheEntry(
            body.decode("utf-8"), response.retrieved_at_utc
        )
    clock = FakeClock()
    now = max(source.retrieved_at_utc for source in case.sources)
    services = CatalogServices.build(
        load_config(case.input.get("config")),
        KeyedCache(entries),
        no_network,
        clock=clock,
        sleep=clock.sleep,
        now=lambda: now,
        guard_dir=None,  # nothing is ever sent
    )
    return audit(**case.input, offline=True, now=now, services=services)


def data_root() -> Path:
    value = os.environ.get(DATA_DIR_ENV)
    if not value:
        pytest.skip(f"{DATA_DIR_ENV} is not set: real-object data is local only")
    return Path(value)


@pytest.mark.parametrize("path", NOTE_FILES, ids=[path.stem for path in NOTE_FILES])
def test_real_case(path: Path) -> None:
    root = data_root()
    case = load_note(path)
    assert_report(case, replay(case, root / case.id))


@pytest.mark.parametrize("path", NOTE_FILES, ids=[path.stem for path in NOTE_FILES])
def test_note_is_valid(path: Path) -> None:
    """Runs without the data too: every note parses and holds references only."""
    load_note(path)
    size = path.stat().st_size
    assert size < 20_000, f"{path.name}: {size} bytes is no reference note"
