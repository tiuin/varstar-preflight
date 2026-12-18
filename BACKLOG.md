# VSXlint — Development Backlog

**Last updated:** December 2026  
**Current focus:** MVP  
**ID scheme:** `TP-NN` (immutable sequential task-package IDs; mark dropped items deprecated rather than renumbering)

Items are ordered for a thin-vertical-slice path to MVP.

---

## MVP — Must Complete

### 1. Project Skeleton & Legal Hygiene
- [ ] **TP-01:** Create package structure (`src/vsxlint/` with `api.py`, `cli.py`, `config.py`, `models.py`, `report.py`, `plotting.py`, `checks/`, `adapters/`)
- [ ] **TP-02:** Write `pyproject.toml` (build system, dependencies, `vsxlint` entry point, SPDX `Apache-2.0` metadata, `ruff`/`mypy`/`pytest` config)
- [ ] **TP-03:** Add `LICENSE` (Apache-2.0), `NOTICE`, and upstream data-attribution notes
- [ ] **TP-04:** Implement minimal CLI (`vsxlint --help`, `--version`, `--offline`) as a thin wrapper over `vsxlint.audit()`
- [ ] **TP-05:** Declarative config loader (thresholds, survey PSF radii, alias windows, TTLs, timeouts, SHA-256 `config_hash`) and structured logging
- [ ] **TP-06:** Cross-platform cache directory handling (`pathlib.Path`, UTF-8, no shell assumptions)

### 2. Data Access Layer
- [ ] **TP-07:** Coordinate parser and validator (decimal degrees + sexagesimal, ICRS/J2000 normalization, `NaN`/`inf` and bounds checks)
- [ ] **TP-08:** VSX catalog adapter (`B/vsx/vsx` via VizieR with local snapshot/index support; zero `aavso.org` HTML scraping)
- [ ] **TP-09:** Gaia TAP adapter (`DR3` default, `DR4` selectable: position, proper motion, neighbor queries, release provenance)
- [ ] **TP-10:** IMCCE SkyBoT adapter with strict timeout and `NOT_CHECKED` fallback on timeout/429/5xx
- [ ] **TP-11:** Disk cache with TTL and offline/stale-cache policy (`HIT`, `STALE_FALLBACK`, `STALE_OFFLINE`, `MISS`)
- [ ] **TP-12:** Provenance helpers (`schema_version`, `tool_version`, `config_hash`, catalog ID/snapshot, UTC timestamps, parameters)

### 3. Core Checks
- [ ] **TP-13:** Proper-motion epoch propagation (to J2000.0 and survey/observation epoch using `astropy`)
- [ ] **TP-14:** `VSX_CROSSMATCH` check (propagated cross-match, high-PM duplicate handling)
- [ ] **TP-15:** `PSF_CONTAMINATION` check (survey PSF radii + custom `radius_arcsec`, neighbor-to-target flux ratio)
- [ ] **TP-16:** `PERIOD_ALIAS` check ($P/2$, $2P$, 1-day sidereal alias, lunar synodic ~29.53 d)
- [ ] **TP-17:** `SSO_SKYBOT` check (peak-epoch minor-planet lookup with `NOT_CHECKED` on failure)
- [ ] **TP-18:** `COMPLETENESS` check (coordinates, epoch, magnitude band/amplitude, supporting evidence indicators)

### 4. Report System
- [ ] **TP-19:** Versioned `AuditReport` schema + JSON serialization/deserialization
- [ ] **TP-20:** Human-readable terminal summary with mandatory disclaimer
- [ ] **TP-21:** Optional Markdown snippet suitable for VSX submission notes
- [ ] **TP-22:** Enforce conservative severity rules (`MANUAL_REVIEW`, `WARN`, `NOT_CHECKED` over silent `PASS`)

### 5. Optional Plots (`--plots`)
- [ ] **TP-23:** Gaia-overlay finder chart with survey PSF circle
- [ ] **TP-24:** Phase-folded light-curve plot (only when CSV light curve + period are provided)
- [ ] **TP-25:** Enforce MVP plot cap (at most two PNG files / plot types; plotting never mutates severities)

### 6. Testing & CI
- [ ] **TP-26:** Unit tests + AST module-boundary check (`cli`, `checks`, `adapters`, `plotting` forbidden imports)
- [ ] **TP-27:** Offline fixture/replay golden test set (20–40 cases with `manifest.json` pinning and redaction)
- [ ] **TP-28:** Opt-in live-API smoke tests (`@pytest.mark.network`, excluded from default PR CI)
- [ ] **TP-29:** Regression checks on frozen report outputs (schema, severities, provenance)
- [ ] **TP-30:** GitHub Actions CI matrix (Ubuntu, Windows, macOS: `ruff`, `mypy`, `pytest -m "not network"`)

### 7. Documentation
- [ ] **TP-31:** Keep `README.md`, `SPEC.md`, `TESTING.md`, and `AGENTS.md` synchronized with implementation
- [ ] **TP-32:** Document snapshot preparation, cache/offline usage, and example CLI/JSON outputs

---

## MVP Stretch (Only If Time Remains)
- [ ] **TP-33:** Helper command to build/update a local VSX snapshot
- [ ] **TP-34:** CSV batch audit mode (`vsxlint batch targets.csv`)

## Post-MVP (v0.2+)
- [ ] **TP-35:** Thin local web UI (Streamlit or FastAPI) over `vsxlint.audit()`
- [ ] **TP-36:** Expand golden set from real moderator/submitter feedback
- [ ] **TP-37:** Refined PSF/contamination models and neighbor-query indexing
- [ ] **TP-38:** `conda-forge` packaging

## Explicitly Deferred / Out of Scope
- Automated variability classification
- Authoritative period finding
- Direct submission to VSX
- Full literature search
- Hosted cloud service or real-time alert ingestion
- Full desktop/web GUI in MVP

## Working Notes
- Ship a thin vertical slice early (`TP-01`–`TP-02` -> one check -> `AuditReport` -> one offline golden test) before broadening coverage.
- Keep all thresholds, radii, TTLs, and timeouts in declarative configuration rather than hard-coded constants.
