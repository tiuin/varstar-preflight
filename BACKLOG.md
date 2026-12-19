# varstar-preflight — Development Backlog

**Last updated:** December 2026  
**Current focus:** MVP  
**ID scheme:** `TP-NN` (immutable sequential task-package IDs; mark dropped items deprecated rather than renumbering)

Items are ordered for a thin-vertical-slice path to MVP.

---

## MVP — Must Complete

### 1. Project Skeleton & Legal Hygiene
- [x] **TP-01:** Create package structure (`src/varstar_preflight/` with `api.py`, `cli.py`, `config.py`, `models.py`, `report.py`, `checks/`, `adapters/`)
- [x] **TP-02:** Write `pyproject.toml` (build system, dependencies, SPDX `Apache-2.0` metadata, `ruff`/`mypy`/`pytest` config, `dev` dependency group); `varstar-preflight` entry point moves to TP-04
- [ ] **TP-03:** `LICENSE` (Apache-2.0), `NOTICE`, `DATA_SOURCES.md`, `CONTRIBUTING.md` (drafted); before first release, verify each provider's terms and required acknowledgment text from its own pages, fill the `to be confirmed` entries in `DATA_SOURCES.md`, and mark every entry in `src/varstar_preflight/citations.toml` `verified = true` (all three are verified as of 2026-12-19); review the VSX requirements profile (SPEC §3.2 #5, drafted from the VSX guidelines on 2026-12-19) and drop its `-draft` suffix
- [x] **TP-04:** Implement CLI and add the `varstar-preflight` console script to `pyproject.toml` (flags per SPEC §2.1/§6, exit codes `0/1/2/3/4`) as a thin wrapper over `varstar_preflight.audit()`
- [x] **TP-05:** Declarative config loader (thresholds, survey PSF radii, alias windows, TTLs, timeouts, SHA-256 `config_hash`, user override file); logging setup moves to TP-04 (only `cli` configures logging)
- [x] **TP-06:** Cross-platform cache directory handling (`pathlib.Path`, UTF-8, no shell assumptions); `varstar_preflight.adapters.cache_dir`, location rules in SPEC §5

### 2. Data Access Layer
- [x] **TP-07:** Coordinate parser and validator (decimal degrees + sexagesimal, ICRS/J2000 normalization, `NaN`/`inf` and bounds checks)
- [x] **TP-08:** VSX catalog adapter (`B/vsx/vsx` via VizieR cone query, cached; local snapshot backend is TP-33, not MVP; zero `aavso.org` HTML scraping); `varstar_preflight.adapters.vsx`, columns checked against VizieR table version 2026-10-18 on 2026-12-19
- [x] **TP-09:** Gaia TAP adapter (`DR3` default; position, proper motion, `ref_epoch`, neighbor queries, release provenance). `DR4` (public since 2026-12-02) is enabled only after its table/column names are verified against DR4 docs and a DR4 fixture passes; until then `gaia_release="DR4"` raises `ValueError`; DR3 landed as `varstar_preflight.adapters.gaia` (columns checked against the live service on 2026-12-19), DR4 still gated. Both adapters are wired into `audit()` with TP-13
- [x] **TP-10:** IMCCE SkyBoT adapter with strict timeout and `NOT_CHECKED` fallback on timeout/429/5xx; `varstar_preflight.adapters.skybot` (plain-text cone search, response format checked 2026-12-19), in `CatalogServices`
- [x] **TP-11:** Disk cache with per-source TTL, canonical cache keys, injectable clock, and offline/stale policy (`HIT`, `FETCHED`, `STALE_FALLBACK`, `STALE_OFFLINE`, `MISS`; see SPEC §5). Landed as `varstar_preflight.adapters.cache` (`DiskCache`, `cached_query`); `api` keeps the empty offline cache as its default until TP-08/09 adapters use it
- [x] **TP-42:** Shared retry/backoff helper (SPEC §5 retry policy, `min_request_interval_s`, generic `User-Agent`, injected sleep/clock) used by every adapter; deterministic tests per branch (TESTING §3 cat. 9); landed as `varstar_preflight.adapters.http_client` (`PoliteClient`, stdlib `UrllibTransport`), returning the `Fetched`/`FetchFailed` that `cached_query` takes
- [x] **TP-12:** Provenance helpers (`schema_version`, `tool_version`, `config_hash`, catalog ID/snapshot, UTC timestamps, parameters, `citations`)
- [x] **TP-39:** `varstar_preflight.api.audit()` orchestrator: target resolution (SPEC §3.2), adapter `Unavailable` -> `NOT_CHECKED` mapping, injectable `now`, `overall_severity`
- [x] **TP-41:** `tests/tools/record_fixture.py` (network-marked): records Gaia/VSX/SkyBoT responses for a target into `$VARSTAR_PREFLIGHT_REAL_DATA_DIR/<case_id>/` (outside the repo) with redaction, and writes the committed reference note `tests/real/cases/<case_id>.yaml` (URLs, checksums; TESTING §5); prerequisite for TP-44
- [x] **TP-43:** Light-curve CSV adapter (SPEC §2.1 format; `time_mjd_utc` only in MVP; invalid file -> `ValueError`); needed by `COMPLETENESS` row count and TP-24. Landed as `varstar_preflight.adapters.lightcurve.read_lightcurve_csv` (points in file order, for TP-24), read by both data services before any query; columns that look like another time scale are refused, as is a JD given as MJD; golden cases for a BJD column, a NaN magnitude and a short light curve (CSVs in `tests/golden/lightcurves/`)
- [x] **TP-52:** Good-citizen service safeguards, enforced in every mode: request spacing, cool-downs after any failed query (429, other 4xx, 5xx, timeouts, unreachable, unreadable answers), and a daily per-service request budget, shared across processes through a locked per-service state file in the cache directory; all timings are config keys (`min_request_interval_s`, `backoff_base_s`, `max_attempts`, `total_budget_s`, `cooldown_after_rate_limit_s`, `cooldown_after_error_s`, `daily_request_budget`), checked against fixed limits a user config cannot pass (config rejected, never clamped); query radii capped; user `radius_arcsec` capped at 300" (input/report schema 2.0.0). A blocked query is `NOT_CHECKED` (`RATE_LIMITED`). Landed as `varstar_preflight.adapters.service_guard`, wired into `PoliteClient` (required `guard` argument) and `CatalogServices.build(guard_dir=...)`; defaults 15 s spacing, 5 s backoff base, 50 requests per service per day.
- [x] **TP-53:** Real data services as the `audit()`/CLI default (disk cache in the SPEC §5 location, `UrllibTransport`, TP-52 safeguards), offline by default: network access only with an explicit `--online` flag (`offline=False` in the library; `offline` now defaults to true, folded into the unreleased schema 2.0.0); the terminal summary names the services contacted. Landed as `CatalogServices.for_user`, the `audit()` default.
- [x] **TP-55:** Read-only guarantee, made explicit and enforced: SPEC §1 states permanently that varstar-preflight never submits, uploads, logs in or acts for the user (it was only an MVP non-goal); `UrllibTransport` refuses any host but `ALLOWED_HOSTS` (Gaia TAP, VizieR, SkyBoT), plain HTTP, and redirects leaving them; tests cover each.
- [x] **TP-56:** Mirrors first, for every service: `config.KNOWN_HOSTS` lists each service's main server and verified official HTTPS mirrors (VSX: VizieR at CfA, then CDS; Gaia and SkyBoT have none known), `mirrors.<source>` orders them (unknown or repeated hosts rejected); `PoliteClient.fetch_first` asks them in order within one time budget (one attempt per host, full retries on the last) and moves on after a failure or unparseable answer; cool-downs are per host and remember when a host started failing; after a day of failures the reason asks the user to report the host as an issue. The VSX release names the answering mirror. Only VizieR at CfA and CDS is used.
- [x] **TP-40:** Packaged default config defining every threshold key named in SPEC §3/§5 (defaults + rationale comments) and a `config_hash` stability test

### 3. Core Checks
- [x] **TP-13:** Proper-motion epoch propagation (Gaia `ref_epoch` -> `coord_epoch_mjd_utc` using `astropy`), proper-motion track over `vsx_track_epoch_range_jyear` with tangent-plane minimum distance, and target resolution per SPEC §3.2 (computed query radius, ambiguity judged after propagation); helpers in `varstar_preflight.checks.astrometry`, `resolve_target` in `checks.target`, wired into `audit()`. Using the track for the VSX cone and separations is TP-14
- [x] **TP-14:** `VSX_CROSSMATCH` check (raw + track separations, match definition, `matched_only_after_propagation`, high-PM flag); `varstar_preflight.checks.vsx_crossmatch`, wired into `audit()`; VSX records name the mirror table version. Golden cases for categories 1-2 need fixture-backed services (TP-27 slice 2)
- [x] **TP-15:** `PSF_CONTAMINATION` check (survey PSF radii + custom `radius_arcsec`, summed neighbor-to-target flux ratio for severity, brightest neighbor for the could-it-be-the-source test, no-neighbor and missing-`G` cases); `varstar_preflight.checks.psf_contamination`, wired into `audit()`
- [x] **TP-16:** `PERIOD_ALIAS` check (trap values; $P/2$, $2P$ and window aliases of the VSX period via one frequency-space helper over `alias_window_periods_days`/`alias_orders_k`)
- [x] **TP-17:** `SSO_SKYBOT` check (peak-epoch minor-planet lookup with `NOT_CHECKED` on failure); `varstar_preflight.checks.sso_skybot`, wired into `audit()`
- [x] **TP-18:** `COMPLETENESS` check (required fields from the VSX guidelines, keyed on user-declared `variability_kind` per SPEC §3.2; profile `requirements-2026-12-19-draft`; `ephemeris_epoch_hjd_utc` presence and full-JD check only, no time-scale conversion)

### 4. Report System
- [x] **TP-19:** Versioned `AuditReport` schema + JSON serialization/deserialization
- [x] **TP-20:** Human-readable terminal summary with mandatory disclaimer
- [x] **TP-22:** Enforce conservative severity rules (`MANUAL_REVIEW`, `WARN`, `NOT_CHECKED` over silent `PASS`)
- [x] **TP-50:** Versioned contract artifacts, one source of truth each: JSON Schemas (2020-12) generated from the models into `schemas/<format>/<MAJOR.MINOR.PATCH>.schema.json` for `varstar-preflight-input`, `varstar-preflight-report` and `varstar-preflight-profile`, every file pinned by SHA-256 (`tests/unit/test_schemas.py`; generator `tests/tools/write_schemas.py`); the requirements profile as packaged dated TOML (`src/varstar_preflight/profiles/requirements-2026-12-19-draft.toml`) read by `COMPLETENESS`, reviewed profiles immutable; SPEC links instead of restating; AGENTS.md "Validity: One Source Each"; `.gitattributes` keeps pinned files LF. No new dependencies
- [x] **TP-51:** Publish the schemas at permanent URLs before the first release. Decided 2026-12-19: the GitHub repository itself; each current schema's `$id` is `https://raw.githubusercontent.com/tiuin/varstar-preflight/main/schemas/<format>/<version>.schema.json` (if the repository moves, later versions take the new address). Reports carry no `$schema`; `schema_version` names the schema. No separate publishing step: the files resolve once the repository is public

### 6. Testing & CI
- [x] **TP-26:** Unit tests + AST module-boundary check (all rules in `AGENTS.md`) + socket-disable in pytest config; boundary test landed with TP-01 (`tests/unit/test_module_boundaries.py`); socket-disable landed with TP-02 (`tests/unit/test_socket_guard.py`). Completed 2026-12-19: a rule for the package root, and the AGENTS source rules that can be read from the syntax tree (explicit `Time` scale, UTF-8 text I/O, no `shell=`, printing and logging setup only in `cli`), each with self-tests
- [x] **TP-27:** Offline synthetic golden test set (20–40 cases; every `manifest.json` has `synthetic: true`; test enforcing synthetic-only fixtures). Runner, bundle checks, and 6 slice-1 cases (categories 4/6/7 offline, 10) landed. Slice 2 landed: `CatalogServices`, generated fixture bundles (`tests/tools/make_fixtures.py`, drift-tested), and 10 cases (categories 1, 2, 7, 8, 9, clean VSX negatives). TP-15 added category 3 (`psf_blend_fail_001`, `psf_neighbor_source_001`) and a PSF clean negative. TP-17 added SkyBoT cases (`sso_hit_001`, `sso_unreachable_001`) and the all-checks clean negative `clean_negative_all_001` (category 5). Completed 2026-12-19 with 43 cases (a little over the 20–40 aim, so that every sub-case TESTING §3 lists for categories 3, 4, 5, 6 and 10 has one): a neighbor without `G` (MANUAL_REVIEW) and faint neighbors whose sum crosses WARN; a sidereal-day window alias of a catalog period; five distinct clean stars, among them a high-PM star and a crowded-but-benign field; a survey without ID or references; and the remaining boundary rejections (Dec out of range, zero radius, `max_mag` = `min_mag`, unknown kind, DR4 disabled)
- [x] **TP-44:** Real-object reference cases: `tests/real/` runner (`@pytest.mark.real_data`, skips without `VARSTAR_PREFLIGHT_REAL_DATA_DIR`, fails on checksum mismatch) and at least one case per golden category 1-5 (TESTING §6). Landed 2026-12-19: five notes in `tests/real/cases/` (NSVS 10078774 known VSX entry; Barnard's Star given at epoch 2016, matched only along its track; a Gaia DR3 star with a brighter neighbour 1.9 arcsec away; CSS_J075622.0+193510 at twice its period; a quiet high-latitude field star), recorded from the CfA VizieR mirror, the ESA Gaia archive and SkyBoT; data kept outside the repository
- [ ] **TP-28:** Opt-in live-API smoke tests (`@pytest.mark.network`, excluded from default PR CI)
- [x] **TP-29:** Regression checks on frozen report outputs (schema, severities, provenance). Landed as `tests/golden/reports/<id>.json` for every golden report case, compared byte for byte with `tool_version` and the light-curve path masked, each validated as an `AuditReport`; rewritten only by `pytest --update-golden`
- [ ] **TP-30:** GitHub Actions CI on Ubuntu (`ruff`, `mypy`, `pytest -m "not network"`). Ubuntu only (decided 2026-12-19): the maintainer tests on Ubuntu; Windows and macOS are TP-58

### 7. Documentation
- [ ] **TP-31:** Keep `README.md`, `SPEC.md`, `TESTING.md`, and `AGENTS.md` synchronized with implementation
- [ ] **TP-32:** Document cache/offline usage and example CLI/JSON outputs (snapshot preparation only if TP-33 lands)

---

## Post-MVP (v0.2+)
- [ ] **TP-36:** Expand golden set from real moderator/submitter feedback
- [ ] **TP-37:** Refined PSF/contamination models and neighbor-query indexing

## From the VSX guidelines review (2026-12-19)
Gaps between the VSX submission guidelines and varstar-preflight (SPEC §3.2 #5, `metrics.unchecked_requirements`; DATA_SOURCES.md lists the pages).
- [ ] **TP-45:** Literature check beyond VSX: cone search of known-variable catalogs on VizieR (Gaia DR3 variability `I/358/vclassre`, ZTF periodic variables `J/ApJS/249/18/table2`, ATLAS variables `J/AJ/156/241/table4`, ASAS-SN variables `II/366/catv2021`; each used only once its licence is confirmed open on the provider's own pages, with its citation added) and SIMBAD, as the guidelines require (I, III.c: "VSX is not complete"). Not a full literature search (out of scope below). Probably a sixth check ID, so a `schema_version` bump
- [x] **TP-46:** Survey magnitude limits: `WARN` when the given magnitudes fall outside the survey's useful range (guidelines V.e, e.g. ASAS-SN V 10-16.5, ZTF g/r 13-21, ATLAS c/o 11-18), with the ranges in config and cited. Landed as a sixth check, `SURVEY_MAG_LIMITS` (`varstar_preflight.checks.survey_mag_limits`, reported before `COMPLETENESS`): config keys `survey_bands`, `survey_bright_mag`, `survey_faint_mag` per survey, defaults quoted from V.e (checked 2026-12-19); only magnitudes in a survey band are compared, else `NOT_CHECKED`; report schema 2.0.0 amended in place (unreleased); golden category 11
- [x] **TP-48:** Survey references: suggest the standard reference for the declared `survey` (e.g. ZTF: Masci et al. 2019, 2019PASP..131a8003M) when `references` lacks it; bibcodes taken from the survey's own pages. Landed in `COMPLETENESS` as the profile pseudo-field `survey_reference` with per-survey `survey_references` (ASAS-SN, ATLAS, ZTF; pages read 2026-12-19); profile format 1.1.0; metric `missing_survey_references`

## OPTIONAL (future)
Mandatory is only what lints a candidate or makes the checks more accurate before submission (decided 2026-12-19). Everything below is nice to have, not needed for that, and is left for the future; an item moves back only if it turns out to affect checking accuracy.

- [ ] **TP-21:** Optional short remark text for the VSX remarks field, rescoped 2026-12-19: only facts the form fields cannot hold, in the moderators' style (VSX FAQ example: "ASAS-3 magnitudes contaminated by GSC 00000-00000 (V= 14.5; sep. 17\"). Range has been corrected."), never varstar-preflight output or method explanations (VSX forum post 2026-07-27; VSX blog post 2026-11-24: verbose AI-written remarks are a main moderation burden). The report itself stays for the submitter, not for VSX
- [ ] **TP-57:** Gaia DR3 from other data centres (e.g. GAVO TAP, VizieR `I/355`) as mirrors of the ESA archive, after checking they serve the same columns and precision; needs a per-host query dialect.
- [ ] **TP-24:** Phase-folded light-curve plot (only when CSV light curve + period are provided). Built in 7c20cda (`varstar_preflight.plotting`, CLI `--plots DIR`, `matplotlib` as the `plots` extra) and removed 2026-12-19 as optional: plots are aids, not checks. Restore from that commit if wanted
- [ ] **TP-23:** Gaia-overlay finder chart with survey PSF circle (`matplotlib` in optional `plots` extra, lazy import)
- [ ] **TP-25:** Enforce MVP plot cap (at most two PNG files / plot types; plotting never mutates severities)
- [ ] **TP-49:** Plot requirements: varstar-preflight's own plots follow the guidelines (time plot with brightest at the top; phase plot for periodic stars; jpg/png/gif, never bmp or FITS: guidelines IV.d-e). A convenience, not a check (decided 2026-12-19): `light_curve_plot` stays in `unchecked_requirements` even if plots return, since a plot on disk does not show that the submission includes one
- [ ] **TP-47:** Validate `variability_type` and passbands against the VSX lists ([Variability Types](https://vsx.aavso.org/index.php?view=about.vartypes), [Passbands](https://vsx.aavso.org/index.php?view=about.passbands)); note unfiltered passbands (guidelines II.b: discouraged, more evidence requested). **Not in scope (decided 2026-12-19):** it needs copies of AAVSO's type and passband lists, and the [VSX copyright terms](https://vsx.aavso.org/index.php?view=about.copyright) allow its material for personal, non-commercial use only, without modification, and not mirrored on another server without AAVSO's permission; downloading the pages at runtime would scrape aavso.org. It remains an optional future feature only if AAVSO, or another official organization, wishes to fork or extend the repository in that direction with AAVSO's written permission. Until then `variability_type` stays free text and `variability_type_in_vsx_list` stays an unchecked requirement
- [ ] **TP-58:** Windows and macOS: add them to the CI matrix and fix what fails. Left to contributors (decided 2026-12-19: the maintainer tests on Ubuntu only); a merge request is welcome
- [ ] **TP-33:** Helper command to build/update a local VSX snapshot
- [ ] **TP-34:** CSV batch audit mode (`varstar-preflight batch targets.csv`), caveated 2026-12-19: for vetting one's own candidate list locally only. VSX limits first-time submitters to 1 submission until approved and everyone to 5 per week (VSX guidelines I; blog post 2026-11-24), so batch output must say so and must not produce anything submission-ready in bulk
- [ ] **TP-35:** Thin local web UI (Streamlit or FastAPI) over `varstar_preflight.audit()`
- [ ] **TP-38:** `conda-forge` packaging

## Explicitly Deferred / Out of Scope
- Automated variability classification
- Authoritative period finding
- Direct submission to VSX
- Full literature search
- Hosted cloud service or real-time alert ingestion
- Full desktop/web GUI in MVP

## Working Notes
- Slice 1 (no network): TP-01, 02, 04, 05, 07, 12, 19, 22, 26, 39, 40 + pure checks `COMPLETENESS` and `PERIOD_ALIAS` -> CLI -> JSON -> golden harness with 2-3 cases (TESTING §6). TP-39 lands without target resolution (that is TP-13); the adapter interface (`DataServices`) lands with `varstar_preflight.adapters.empty_cache`, the slice-1 default, which behaves as an empty offline cache (`Unavailable(OFFLINE_MISS)`; online queries raise `NotImplementedError`), replaced by the real cache path in slice 2 with no change to the golden cases. Slice 2: TP-06, 08, 09, 11, 12, 13, 14 (`VSX_CROSSMATCH`) on recorded fixtures. Only then PSF, SkyBoT, plots.
- Keep all thresholds, radii, TTLs, and timeouts in declarative configuration rather than hard-coded constants.
