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

import os
from pathlib import Path

import pytest

from tests.golden.runner import (
    assert_report,
)
from tests.real.runner import (
    NOTE_FILES,
    load_note,
    replay,
)
from tests.tools.record_fixture import DATA_DIR_ENV

pytestmark = pytest.mark.real_data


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
