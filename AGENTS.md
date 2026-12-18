# AGENTS.md

Source of truth for behavior: `SPEC.md`, `TESTING.md`, `BACKLOG.md`.

## Module Boundaries (Forbidden Imports)
- `vsxlint.cli`: may import `vsxlint.api`, `vsxlint.report`, `vsxlint.models`. Forbidden: `vsxlint.adapters.*`, `astroquery`, `requests`, `urllib`.
- `vsxlint.checks.*`: may import `vsxlint.models`, `vsxlint.config`, `astropy.*`. Forbidden: `vsxlint.cli`, `vsxlint.plotting`, `vsxlint.adapters.*`, network/HTTP clients.
- `vsxlint.adapters.*`: owns all external I/O and cache reads/writes. Forbidden: `vsxlint.cli`, `vsxlint.plotting`, `vsxlint.checks.*`.
- `vsxlint.plotting`: optional (`--plots`). Forbidden: mutating `AuditReport` severities.

## Data & Physics Contracts
- Boundary types: validate external inputs in `vsxlint.models` (Pydantic v2 or frozen dataclasses). Reject `NaN`/`inf`, out-of-range RA/Dec, non-positive periods/radii with `ValueError`.
- Units/frames: store angles/separations/epochs as `astropy.units.Quantity` / `astropy.time.Time` (or explicit `*_deg`, `*_arcsec`, `*_mjd_utc` suffixed fields); never mix raw floats across frames.
- Thresholds: read from loaded config only; no hardcoded PSF radii, alias windows, or contamination cutoffs in `checks/`.
- Scraping: zero `aavso.org` HTML scraping/parsing.

## Failure & Severity Rules
- Caller contract bugs (bad types, impossible schema states): raise exceptions.
- Missing optional inputs, HTTP timeouts/429/5xx, cache misses under `--offline`: return `Finding(..., severity="NOT_CHECKED", reason=...)` with provenance. Never return `PASS` on missing/failed lookups.
- Ambiguous matches: `MANUAL_REVIEW` or `WARN`.

## Fixtures & IO
- Offline tests must use deterministic fixtures under `tests/fixtures/` with no live network calls.
- Live API tests must carry `@pytest.mark.network`.
- Paths: `pathlib.Path`, `encoding="utf-8"`, no `shell=True` or OS-specific path separators.

## Required Verification Before Handoff
Run and report exit status:
1. `ruff check . && ruff format --check .`
2. `mypy src/vsxlint` (or `pyright`)
3. `pytest -m "not network"`

Stop conditions:
- If a test fails, fix the code or document the exact failure; do not weaken assertions or delete golden cases to pass.
- Do not add runtime dependencies, new plot types, or new check IDs without updating `SPEC.md` and `TESTING.md` in the same diff.
- Every PR/commit note must cite its `TP-NN` ID from `BACKLOG.md`.
