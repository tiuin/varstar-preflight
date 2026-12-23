"""The real-object case runner (TP-44, TESTING 5), used by tests.

Note and manifest models, loading, and ``replay``: each recorded response is
served under its exact cache key through the real adapters, offline, at the
time it was recorded. ``tests/real/test_real.py`` runs the cases; see its
docstring for when they skip or fail.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Self

import pytest
import yaml
from pydantic import Field, HttpUrl, model_validator

from tests.golden.runner import (
    INPUT_FIELDS,
    Expectation,
    FakeClock,
    Strict,
    no_network,
)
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
    # The answering host (recorded since TP-57; older recordings have none).
    host: str | None = None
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
            body.decode("utf-8"), response.retrieved_at_utc, response.host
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
