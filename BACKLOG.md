# VSXlint — Development Backlog

**Last updated:** December 2026  
**Current focus:** MVP

Items are ordered roughly by recommended implementation sequence.  
Use checkboxes to track progress.

---

## MVP — Must Complete

### 1. Project Skeleton
- [ ] Create package structure (`src/vsxlint/`)
- [ ] Write `pyproject.toml` (build system, dependencies, script entry point)
- [ ] Implement minimal CLI (`vsxlint --help`)
- [ ] Basic logging setup
- [ ] Configuration loading (defaults + optional config file)
- [ ] Local cache directory handling

### 2. Data Access Layer
- [ ] VSX catalog access via VizieR (`B/vsx/vsx`) with local snapshot support
- [ ] Gaia DR3/DR4 queries (position, proper motion, nearby sources)
- [ ] SkyBoT client with strict timeout and `NOT_CHECKED` fallback
- [ ] Disk cache with configurable TTL
- [ ] Provenance recording helpers (catalog, version, timestamp, parameters)

### 3. Core Checks
- [ ] Epoch propagation (proper motion to J2000.0 and survey epoch)
- [ ] VSX cross-match check
- [ ] PSF blend / flux-contamination check (survey radii + custom radius)
- [ ] Period-alias checks ($P/2$, $2P$, 1-day sidereal, lunar)
- [ ] Solar System object (SSO) check
- [ ] Submission completeness checklist

### 4. Report System
- [ ] `AuditReport` data model (versioned)
- [ ] JSON serialization / deserialization
- [ ] Human-readable terminal summary
- [ ] Optional Markdown snippet output
- [ ] Explicit disclaimers in all human-readable output

### 5. Optional Plots (`--plots`)
- [ ] Gaia-overlay finder chart with survey PSF circle
- [ ] Simple phase-folded plot (only if light curve + period supplied)
- [ ] Enforce hard limit of two plot types

### 6. Testing
- [ ] Unit tests for coordinate math and individual checks
- [ ] Golden test set (minimum 20–30 cases covering all categories)
- [ ] Expected-severity assertions for golden cases
- [ ] CI matrix (Ubuntu, Windows, macOS)

### 7. Documentation
- [ ] Keep `README.md` accurate
- [ ] Keep `SPEC.md` and `TESTING.md` in sync with implementation
- [ ] Provide example commands and example report output

---

## MVP Stretch (Only If Time Remains)

- [ ] Helper to download / update a local VSX snapshot
- [ ] Declarative configuration file for all thresholds and survey radii
- [ ] Batch mode (list of targets from CSV)

---

## Post-MVP (v0.2+)

- [ ] Thin local web UI (Streamlit or FastAPI) for non-CLI users
- [ ] Expand golden test set from real user feedback
- [ ] Additional / improved survey PSF models
- [ ] Refined contamination modeling
- [ ] conda-forge packaging
- [ ] Performance improvements for large neighbor queries

---

## Explicitly Deferred / Out of Scope

- Automated variability classification
- Authoritative period finding
- Direct submission to VSX
- Full literature search
- Hosted cloud service
- Real-time alert ingestion
- Complex graphical user interface

---

## Working Notes

- Prefer finishing a thin vertical slice early (one real check → report → one golden test).
- Do not add new check types until the existing ones are stable and covered by tests.
- Any feature not listed in the MVP section requires explicit prioritization before work begins.
- Keep thresholds and survey parameters in configuration, not hard-coded.configuration rather than hard-coded constants[cite: 2].
