# VSXlint — Development Backlog

**Last updated:** December 2026  
**Current focus:** MVP  
**ID scheme:** `TP-NN` (immutable sequential task-package IDs; mark dropped items deprecated rather than renumbering)

Items are ordered for a thin-vertical-slice path to MVP.

---

## MVP — Must Complete

### 1. Project Skeleton & Legal Hygiene
- [x] **TP-01:** Create package structure (`src/vsxlint/` with `api.py`, `cli.py`, `config.py`, `models.py`, `report.py`, `plotting.py`, `checks/`, `adapters/`)
- [x] **TP-02:** Write `pyproject.toml` (build system, dependencies, SPDX `Apache-2.0` metadata, `ruff`/`mypy`/`pytest` config, `dev` dependency group); `vsxlint` entry point moves to TP-04
- [ ] **TP-03:** `LICENSE` (Apache-2.0), `NOTICE`, `DATA_SOURCES.md`, `CONTRIBUTING.md` (drafted); before first release, verify each provider's terms and required acknowledgment text from its own pages, fill the `to be confirmed` entries in `DATA_SOURCES.md`, and mark every entry in `src/vsxlint/citations.toml` `verified = true` (VSX is still unverified); confirm the VSX requirements profile (SPEC §3.2 #5) against AAVSO's submission guidance and drop its `-draft` suffix
- [x] **TP-04:** Implement CLI and add the `vsxlint` console script to `pyproject.toml` (flags per SPEC §2.1/§6, exit codes `0/1/2/3/4`) as a thin wrapper over `vsxlint.audit()`
- [x] **TP-05:** Declarative config loader (thresholds, survey PSF radii, alias windows, TTLs, timeouts, SHA-256 `config_hash`, user override file); logging setup moves to TP-04 (only `cli` configures logging)
- [ ] **TP-06:** Cross-platform cache directory handling (`pathlib.Path`, UTF-8, no shell assumptions)

### 2. Data Access Layer
- [x] **TP-07:** Coordinate parser and validator (decimal degrees + sexagesimal, ICRS/J2000 normalization, `NaN`/`inf` and bounds checks)
- [ ] **TP-08:** VSX catalog adapter (`B/vsx/vsx` via VizieR cone query, cached; local snapshot backend is TP-33, not MVP; zero `aavso.org` HTML scraping)
- [ ] **TP-09:** Gaia TAP adapter (`DR3` default; position, proper motion, `ref_epoch`, neighbor queries, release provenance). `DR4` (public since 2026-12-02) is enabled only after its table/column names are verified against DR4 docs and a DR4 fixture passes; until then `gaia_release="DR4"` raises `ValueError`
- [ ] **TP-10:** IMCCE SkyBoT adapter with strict timeout and `NOT_CHECKED` fallback on timeout/429/5xx
- [ ] **TP-11:** Disk cache with per-source TTL, canonical cache keys, injectable clock, and offline/stale policy (`HIT`, `FETCHED`, `STALE_FALLBACK`, `STALE_OFFLINE`, `MISS`; see SPEC §5)
- [ ] **TP-42:** Shared retry/backoff helper (SPEC §5 retry policy, `min_request_interval_s`, generic `User-Agent`, injected sleep/clock) used by every adapter; deterministic tests per branch (TESTING §3 cat. 9)
- [x] **TP-12:** Provenance helpers (`schema_version`, `tool_version`, `config_hash`, catalog ID/snapshot, UTC timestamps, parameters, `citations`)
- [x] **TP-39:** `vsxlint.api.audit()` orchestrator: target resolution (SPEC §3.2), adapter `Unavailable` -> `NOT_CHECKED` mapping, injectable `now`, `overall_severity`
- [ ] **TP-41:** `tests/tools/record_fixture.py` (network-marked): records Gaia/VSX/SkyBoT responses for a target into `$VSXLINT_REAL_DATA_DIR/<case_id>/` (outside the repo) with redaction, and writes the committed reference note `tests/real/cases/<case_id>.yaml` (URLs, checksums; TESTING §5); prerequisite for TP-44
- [ ] **TP-43:** Light-curve CSV adapter (SPEC §2.1 format; `time_mjd_utc` only in MVP; invalid file -> `ValueError`); needed by `COMPLETENESS` row count and TP-24
- [x] **TP-40:** Packaged default config defining every threshold key named in SPEC §3/§5 (defaults + rationale comments) and a `config_hash` stability test

### 3. Core Checks
- [ ] **TP-13:** Proper-motion epoch propagation (Gaia `ref_epoch` -> `coord_epoch_mjd_utc` using `astropy`), proper-motion track over `vsx_track_epoch_range_jyear` with tangent-plane minimum distance, and target resolution per SPEC §3.2 (computed query radius, ambiguity judged after propagation)
- [ ] **TP-14:** `VSX_CROSSMATCH` check (raw + track separations, match definition, `matched_only_after_propagation`, high-PM flag)
- [ ] **TP-15:** `PSF_CONTAMINATION` check (survey PSF radii + custom `radius_arcsec`, summed neighbor-to-target flux ratio for severity, brightest neighbor for the could-it-be-the-source test, no-neighbor and missing-`G` cases)
- [x] **TP-16:** `PERIOD_ALIAS` check (trap values; $P/2$, $2P$ and window aliases of the VSX period via one frequency-space helper over `alias_window_periods_days`/`alias_orders_k`)
- [ ] **TP-17:** `SSO_SKYBOT` check (peak-epoch minor-planet lookup with `NOT_CHECKED` on failure)
- [x] **TP-18:** `COMPLETENESS` check (required fields keyed on user-declared `variability_kind` per SPEC §3.2; `ephemeris_epoch_bjd_tdb` presence only, no time-scale conversion)

### 4. Report System
- [x] **TP-19:** Versioned `AuditReport` schema + JSON serialization/deserialization
- [x] **TP-20:** Human-readable terminal summary with mandatory disclaimer
- [ ] **TP-21:** Optional Markdown snippet suitable for VSX submission notes
- [x] **TP-22:** Enforce conservative severity rules (`MANUAL_REVIEW`, `WARN`, `NOT_CHECKED` over silent `PASS`)

### 5. Optional Plots (`--plots`)
- [ ] **TP-23:** Gaia-overlay finder chart with survey PSF circle (`matplotlib` in optional `plots` extra, lazy import)
- [ ] **TP-24:** Phase-folded light-curve plot (only when CSV light curve + period are provided)
- [ ] **TP-25:** Enforce MVP plot cap (at most two PNG files / plot types; plotting never mutates severities)

### 6. Testing & CI
- [ ] **TP-26:** Unit tests + AST module-boundary check (all rules in `AGENTS.md`) + socket-disable in pytest config; boundary test landed with TP-01 (`tests/unit/test_module_boundaries.py`); socket-disable landed with TP-02 (`tests/unit/test_socket_guard.py`)
- [ ] **TP-27:** Offline synthetic golden test set (20–40 cases; every `manifest.json` has `synthetic: true`; test enforcing synthetic-only fixtures). Runner, bundle checks, and 6 slice-1 cases (categories 4/6/7 offline, 10) landed; fixture-backed services follow with slice 2
- [ ] **TP-44:** Real-object reference cases: `tests/real/` runner (`@pytest.mark.real_data`, skips without `VSXLINT_REAL_DATA_DIR`, fails on checksum mismatch) and at least one case per golden category 1-5 (TESTING §6)
- [ ] **TP-28:** Opt-in live-API smoke tests (`@pytest.mark.network`, excluded from default PR CI)
- [ ] **TP-29:** Regression checks on frozen report outputs (schema, severities, provenance)
- [ ] **TP-30:** GitHub Actions CI matrix (Ubuntu, Windows, macOS: `ruff`, `mypy`, `pytest -m "not network"`)

### 7. Documentation
- [ ] **TP-31:** Keep `README.md`, `SPEC.md`, `TESTING.md`, and `AGENTS.md` synchronized with implementation
- [ ] **TP-32:** Document cache/offline usage and example CLI/JSON outputs (snapshot preparation only if TP-33 lands)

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
- Slice 1 (no network): TP-01, 02, 04, 05, 07, 12, 19, 22, 26, 39, 40 + pure checks `COMPLETENESS` and `PERIOD_ALIAS` -> CLI -> JSON -> golden harness with 2-3 cases (TESTING §6). TP-39 lands without target resolution (that is TP-13); the adapter interface (`DataServices`) lands with `vsxlint.adapters.empty_cache`, the slice-1 default, which behaves as an empty offline cache (`Unavailable(OFFLINE_MISS)`; online queries raise `NotImplementedError`), replaced by the real cache path in slice 2 with no change to the golden cases. Slice 2: TP-06, 08, 09, 11, 12, 13, 14 (`VSX_CROSSMATCH`) on recorded fixtures. Only then PSF, SkyBoT, plots.
- Keep all thresholds, radii, TTLs, and timeouts in declarative configuration rather than hard-coded constants.
