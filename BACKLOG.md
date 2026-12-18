# VSXlint — Development Backlog

**Last updated:** December 2026  
**Current focus:** MVP  
**ID scheme:** `TP-NN` (sequential task-package IDs; do not renumber completed or deferred items)

Items are ordered roughly by recommended implementation sequence.

## MVP — Must Complete

### 1. Project Skeleton & Legal Hygiene
- [ ] **TP-01:** Create package structure (`src/vsxlint/`)[cite: 2]
- [ ] **TP-02:** Write `pyproject.toml` (build system, dependencies, `vsxlint` entry point, SPDX license metadata)[cite: 2]
- [ ] **TP-03:** Add `LICENSE` (Apache-2.0), `NOTICE`, and upstream data-attribution notes[cite: 2]
- [ ] **TP-04:** Implement minimal CLI (`vsxlint --help`, `--version`, `--offline`)[cite: 2]
- [ ] **TP-05:** Structured logging setup and declarative config loader (thresholds, survey PSF radii, alias tolerances)[cite: 2]
- [ ] **TP-06:** Cross-platform cache directory handling (`pathlib`, no shell assumptions)[cite: 2]

### 2. Data Access Layer
- [ ] **TP-07:** Coordinate parser and validator (decimal degrees + sexagesimal, frame/epoch metadata)[cite: 2]
- [ ] **TP-08:** VSX catalog access via VizieR (`B/vsx/vsx`) with local snapshot/index support[cite: 2]
- [ ] **TP-09:** Gaia DR3/DR4 TAP client (position, proper motion, neighbor queries, catalog version recording)[cite: 2]
- [ ] **TP-10:** IMCCE SkyBoT client with strict timeout and `NOT_CHECKED` fallback[cite: 2]
- [ ] **TP-11:** Disk cache with configurable TTL and offline/stale-cache policy[cite: 2]
- [ ] **TP-12:** Provenance helpers (tool version, config hash, catalog ID/version, query timestamp, parameters)[cite: 2]

### 3. Core Checks
- [ ] **TP-13:** Proper-motion epoch propagation (to J2000.0 and survey/observation epoch)[cite: 2]
- [ ] **TP-14:** VSX cross-match check[cite: 2]
- [ ] **TP-15:** PSF blend / flux-contamination check (survey radii + custom radius)[cite: 2]
- [ ] **TP-16:** Period-alias checks ($P/2$, $2P$, 1-day sidereal, lunar synodic)[cite: 2]
- [ ] **TP-17:** Solar System object (SSO) check[cite: 2]
- [ ] **TP-18:** Submission completeness checklist[cite: 2]

### 4. Report System
- [ ] **TP-19:** Versioned `AuditReport` schema + JSON serialization/deserialization[cite: 2]
- [ ] **TP-20:** Human-readable terminal summary with mandatory disclaimer[cite: 2]
- [ ] **TP-21:** Optional Markdown snippet for VSX notes[cite: 2]
- [ ] **TP-22:** Enforce conservative severity rules (`MANUAL_REVIEW` / `NOT_CHECKED` over false `PASS`)[cite: 2]

### 5. Optional Plots (`--plots`)
- [ ] **TP-23:** Gaia-overlay finder chart with survey PSF circle[cite: 2]
- [ ] **TP-24:** Phase-folded light-curve plot (only when CSV light curve + period are provided)[cite: 2]
- [ ] **TP-25:** Enforce MVP plot cap (at most two plot types/files)[cite: 2]

### 6. Testing & CI
- [ ] **TP-26:** Unit tests (coordinate math, contamination formulas, alias logic, schema validation)[cite: 2]
- [ ] **TP-27:** Offline fixture/replay golden test set (20–30+ cases across all categories)[cite: 2]
- [ ] **TP-28:** Opt-in live-API smoke tests (`-m network`, excluded from PR blocking runs)[cite: 2]
- [ ] **TP-29:** Regression checks on frozen report outputs (version, config hash, snapshot ID)[cite: 2]
- [ ] **TP-30:** GitHub Actions CI matrix (Ubuntu, Windows, macOS)[cite: 2]

### 7. Documentation
- [ ] **TP-31:** Keep `README.md`, `SPEC.md`, and `TESTING.md` synchronized with code[cite: 2]
- [ ] **TP-32:** Document snapshot preparation and example CLI/JSON outputs[cite: 2]

## MVP Stretch (Only If Time Remains)
- [ ] **TP-33:** Helper command to build/update a local VSX snapshot[cite: 2]
- [ ] **TP-34:** CSV batch audit mode (`vsxlint batch targets.csv`)[cite: 2]

## Post-MVP (v0.2+)
- [ ] **TP-35:** Thin local web UI (Streamlit or FastAPI) over `vsxlint.audit()`[cite: 2]
- [ ] **TP-36:** Expand golden set from real moderator/submitter feedback[cite: 2]
- [ ] **TP-37:** Refined PSF/contamination models and neighbor-query indexing[cite: 2]
- [ ] **TP-38:** `conda-forge` packaging[cite: 2]

## Explicitly Deferred / Out of Scope
- Automated variability classification[cite: 2]
- Authoritative period finding[cite: 2]
- Direct submission to VSX[cite: 2]
- Full literature search[cite: 2]
- Hosted cloud service or real-time alert ingestion[cite: 2]
- Full desktop/web GUI in MVP[cite: 2]

## Working Notes
- Ship a thin vertical slice early (one check -> `AuditReport` -> golden test) before expanding check coverage[cite: 2].
- Keep all thresholds and survey radii in configuration rather than hard-coded constants[cite: 2].
