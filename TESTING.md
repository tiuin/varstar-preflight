# varstar-preflight — Testing Strategy & Golden Test Set

**Status:** Active for MVP  
**Goal:** Deterministic, offline-first verification of check behavior, provenance, and failure modes.

---

## 1. Testing Principles

- Public, reproducible data only; zero scraping of `aavso.org`.
- The repository contains only synthetic test data (Apache-2.0, original). Real catalog/service responses are never committed: they live in a local directory outside the repository, and the repository holds only reference notes pointing to them (§5).
- Default CI is strictly offline (`pytest -m "not network"`). Live API checks are opt-in via `@pytest.mark.network`.
- Missing optional inputs, timeouts, HTTP 429/5xx, or offline cache misses must return `NOT_CHECKED` (or `MANUAL_REVIEW` where specified), never silent `PASS`.
- False `FAIL`s on clean objects are high-severity defects.
- Never weaken assertions, alter thresholds, or delete golden cases to make CI pass.

---

## 2. Test Layers & Layout

- `tests/unit/`: Coordinate normalization, epoch propagation math, flux-contamination ratios, alias proximity, config hashing, `AuditReport` schema validation, AST boundary checks (`tests/unit/test_module_boundaries.py`: the import rules and the source rules of AGENTS.md, plus self-tests proving the checker flags each kind of violation). Numeric helpers (propagation, separation, flux ratio, alias candidates) must cover: zero-PM and zero-Δt identity; forward-then-back propagation within a stated tolerance; RA wrap at 0°/360° and dec near ±90°; flux ratio vs Δmag consistency ($r = 10^{-0.4\,\Delta m}$); alias candidates against hand-computed values from the one shared frequency-space helper used by both `PERIOD_ALIAS` tests (e.g. $P = 0.3$ d with the sidereal window gives 0.42907 d and 0.23062 d), and a non-positive alias frequency yields no candidate; proper-motion track: zero PM gives a single point, the tangent-plane minimum distance matches brute-force sampling of the track within a stated tolerance, and `best_match_epoch_jyear` lies inside `vsx_track_epoch_range_jyear`; target query radius grows with `|coord_epoch - ref_epoch|` and respects `target_query_radius_cap_arcsec`; missing or non-positive flux yields "missing", never `inf`. Tolerances are explicit in each test.
- `tests/golden/`: Curated YAML/JSON cases replaying synthetic fixture bundles with strict `check_id` and `severity` assertions. Runs in default CI. The runner (case models, loading, bundle services, expectation checks) is `tests/golden/runner.py`; `test_golden.py` holds the tests.
- Shared helpers: fakes and factories used by several test modules live in `tests/fakes.py`, the runners in `tests/golden/runner.py` and `tests/real/runner.py`. A test module never imports from another test module.
- `tests/fixtures/<case_id>/`: Synthetic fixture bundles built from scratch in the source's response format, with clearly synthetic identifiers (e.g. `TEST J123456.7+123456`, `MOCK_OBJ_001`, Gaia `source_id`s from a reserved fake range). Every `manifest.json` has `synthetic: true`.
- `tests/real/cases/<case_id>.yaml`: committed **reference notes** for real-object cases (§5): query URLs, release, retrieval date, response checksums, input, and expected severities. No catalog content.
- `tests/real/`: runner for the reference notes, marked `@pytest.mark.real_data`; reads responses from `$VARSTAR_PREFLIGHT_REAL_DATA_DIR/<case_id>/` and skips when the variable is unset. Never runs in CI.
- `tests/integration/`: opt-in live-API smoke tests (`tests/integration/test_live_smoke.py`, TP-28), marked `@pytest.mark.network` and never run in CI: one online audit of a stable VSX star (NSVS 10078774) through the real adapters, mirrors and service limits, plus one VSX query per known VizieR host. A service that cannot be reached (timeout, 429, 5xx) skips; an answer that cannot be read (`BAD_RESPONSE`, which includes a 404) or a wrong result fails, so a provider changing its interface shows up here first.

---

## 3. Canonical Check IDs & Golden Categories

Assertions must reference the canonical IDs from `SPEC.md`:
`VSX_CROSSMATCH`, `KNOWN_VARIABLES`, `PSF_CONTAMINATION`, `PERIOD_ALIAS`, `SSO_SKYBOT`, `SURVEY_MAG_LIMITS`, `COMPLETENESS`.

Required golden categories:
1. **Positive controls:** Known VSX entries at catalog positions -> `FAIL` or `WARN` on `VSX_CROSSMATCH`.
2. **High proper motion ($\mu \gtrsim 100\text{ mas yr}^{-1}$):** Cataloged VSX objects requiring epoch propagation -> `VSX_CROSSMATCH` match only after propagation. Include at least one VSX entry whose position is at a Gaia epoch while the input uses the default J2000.0 epoch.
3. **PSF blend / contamination:** Brighter Gaia neighbors inside survey PSF or custom radius -> `WARN` or `FAIL` on `PSF_CONTAMINATION`; `FAIL` only from neighbors inside the survey's aperture (TP-67). Also: no neighbors -> `PASS` with `n_neighbors = 0`; a neighbor missing `G` -> `MANUAL_REVIEW`; several neighbors each below `flux_ratio_warn` whose sum exceeds it -> `WARN`.
4. **Period aliases:** VSX variables supplied with $P/2$, $2P$, or a sidereal-day or lunar-month window alias of their catalog period ($1/|1/P_{\text{vsx}} \pm k/T|$) -> `MANUAL_REVIEW`; periods at trap values (multiples of the sidereal day or lunar synodic month) -> `WARN` on `PERIOD_ALIAS`.
5. **Clean negative controls:** Isolated objects with all optional inputs supplied (both `periodic` and `aperiodic` kinds represented) -> zero `FAIL`s, and every finding `PASS` except where SPEC mandates otherwise (e.g. `PERIOD_ALIAS` is `PASS` only if `P` is not a trap value and no VSX period exists). Minimum 5 distinct stars, including at least one high-PM and one crowded-but-benign field; false `FAIL`s here are release blockers (SPEC §6 quality gate).
6. **Incomplete inputs:** Missing `variability_type`, magnitude range (none given, or a form begun but incomplete), or `variability_kind`; `periodic` without period or `ephemeris_epoch_hjd_utc`; `survey` given without `survey_id` or `references`, or with `references` lacking what the survey asks to cite (`survey_reference`, `metrics.missing_survey_references` exact) -> `COMPLETENESS` `WARN` with `metrics.missing_fields` exact; dependent checks `NOT_CHECKED`/`INPUT_MISSING`; no crashes. Also: `aperiodic` with no period, epoch, or peak epoch, and own data (`radius_arcsec`) with no `survey_id` -> `COMPLETENESS` `PASS` (fields not required).
7. **SSO & outage cases:** Matching asteroid epoch (`WARN`), empty SkyBoT result (`PASS`), and timeout/429/5xx/offline miss (`NOT_CHECKED` with the matching `reason_code`, `cache_status` recorded). With `period_days` given and VSX unavailable, `PERIOD_ALIAS` is `NOT_CHECKED` with VSX's `reason_code` unless test (a) gives `WARN`.
8. **Target resolution failures:** no Gaia source, two sources inside `target_ambiguity_arcsec`, and 2-parameter solution without PM -> never `PASS` on `VSX_CROSSMATCH`/`PSF_CONTAMINATION` (SPEC §3.2). At least one case runs through the CLI and asserts exit code `4` (overall `MANUAL_REVIEW`, no `FAIL`).
9. **Cache states & retries:** `FETCHED`, `HIT`, `STALE_FALLBACK`, `STALE_OFFLINE`, `MISS`, and `allow_stale_offline=false`; any finding with a `STALE_*` record in `provenance.sources` is never `PASS`. Retry branches with a fake sleep: success on attempt N, exhaustion (last failure's `reason_code`, `attempts` asserted), 429 with `Retry-After`, non-retryable 4xx (exactly 1 attempt), malformed body (`BAD_RESPONSE`, exactly 1 attempt), `min_request_interval_s` respected between consecutive requests, and the `User-Agent` header carries no user or machine details. Service limits (TP-52, `tests/unit/test_service_guard.py`): spacing across two guards on one directory, concurrent callers never losing an update, the daily budget and its UTC-midnight reset, cool-downs after a 429 (`Retry-After` if longer) and after every other failure kind (5xx, timeout, other 4xx, undecodable, unparseable), a refused request never sent, fail-closed on an unusable state directory, and config values past the fixed bounds rejected. Mostly unit-level with an injected clock.
10. **Boundary rejection:** `NaN`/`inf`, RA/Dec out of range, non-positive period/radius/amplitude, `max_mag >= min_mag`, both magnitude forms at once, a reduced `ephemeris_epoch_hjd_utc` (below 2400000.5), `survey` and `radius_arcsec` together, light-curve CSV with a time column other than `time_mjd_utc` or with `NaN` values (CSVs in `tests/golden/lightcurves/`, named by file name in the case), unknown `variability_kind` -> `ValueError` (CLI exit code 2). Gaia DR4 (experimental) runs end to end in `gaia_dr4_experimental_001` (category 5).
11. **Survey magnitude limits (TP-46):** a range brighter than the survey's useful range, a mean-form span fainter than it, and magnitudes in a band the survey does not measure -> `SURVEY_MAG_LIMITS` `WARN`, `WARN`, and `NOT_CHECKED`/`INPUT_MISSING`; exact limits are inclusive (unit tests).
12. **Known-variable catalogs (TP-45):** a candidate listed in several catalogs (Gaia rows from two classifiers merged into one entry) -> `KNOWN_VARIABLES` `WARN` with `n_entries`; every bundle whose VizieR answered for VSX also answers (empty) for the catalogs, so clean cases `PASS`. Parsing, bad answers, the stale cap and the search centre (Gaia target, else input) are unit-level (`tests/unit/test_known_variables.py`).

Provenance of cases: the committed golden set is 100% synthetic, and every category 1-8 and 10-12 has synthetic cases (a synthetic star with known proper motion exercises propagation as well as a real one). Real-object cases (positive, high-PM, blend, alias, clean negative controls) are additionally kept as reference notes (§5) and run locally before releases; they check the tool against real catalog behavior, which synthetic data cannot.

---

## 4. Golden Case Schema (YAML)

```yaml
id: pm_high_001
tp_id: TP-27
description: High-PM VSX entry matched only after propagation (raw input sits at a 2016 epoch)
now_utc: "2026-12-01T00:00:00Z"   # passed to audit() as now; fixtures never expire
input:
  ra: 123.456789                   # degrees; keys are audit() keyword names; position valid at coord_epoch_mjd_utc
  dec: -45.678901
  coord_epoch_mjd_utc: 57388.0     # ~2016.0; raw offset from the VSX position must exceed vsx_warn_arcsec
  survey: ZTF
  period_days: null
  max_mag: 14.1
  min_mag: 14.5
  range_band: V
  peak_epoch_mjd_utc: null
  offline: true
fixture_bundle: tests/fixtures/pm_high   # synthetic: true
pinned_snapshots:              # must equal each non-MISS provenance record's release_or_snapshot
  vsx: vizier:B/vsx/vsx@2099-01-01
  gaia: gaiadr3
expected:
  VSX_CROSSMATCH: {severity: FAIL, metrics: {matched_only_after_propagation: true}}
  PSF_CONTAMINATION: PASS
  PERIOD_ALIAS: {severity: NOT_CHECKED, reason_code: INPUT_MISSING}
  SSO_SKYBOT: {severity: NOT_CHECKED, reason_code: INPUT_MISSING}
  COMPLETENESS: WARN               # no variability_type or variability_kind; no survey_id or references
expected_overall: FAIL
```

Rules: a case has either `expected` + `expected_overall`, or `expected_error: ValueError` + `expected_exit_code: 2` (boundary rejection, category 10: no report exists); the runner fails if a case has neither or both. `expected` lists every check ID (SPEC §3.1 guarantees one finding each). A bare string asserts severity only; the mapping form may also assert `reason_code` and exact-match booleans/enums in `metrics`. Float metrics are asserted with an explicit tolerance in the case file. Never assert on `reason` prose. Report cases may also set `expected_exit_code` (`0`, `1`, or `4`) to run through the CLI.

Runner: `tests/golden/test_golden.py` (helpers in `tests/golden/runner.py`), one test per `tests/golden/cases/<id>.yaml` (the `id` must equal the file name). It validates each case before running it: unknown keys are rejected, `input` keys must be `audit()` field names (`now` and `services` come only from `now_utc` and `fixture_bundle`), and a report case needs `now_utc` and `fixture_bundle`. Metric expectations: booleans, integers, strings, and lists of them match exactly, type included (`1.0` is not `1`); a float must be written `{value: ..., abs_tol: ...}`, and a bare float is rejected. Tests never use the developer's cache: `tests/conftest.py` points `VARSTAR_PREFLIGHT_CACHE_DIR` at a fresh temporary directory for every test, so `audit()` without injected services (the real ones, offline by default) reads and writes nothing outside it. Every report case is run twice and must give byte-identical JSON. With `expected_exit_code`, the runner runs `varstar_preflight.cli.main` with the same `now` and services injected behind it (the CLI has no flags for them). An error case runs both `audit()` (expects `ValueError`) and the CLI (expects exit code `2`).

---

## 5. Fixtures & Real-Object Reference Notes

**Synthetic fixtures (committed).** Stored under `tests/fixtures/<scene>/` (one bundle may serve several cases) with a `manifest.json` recording `synthetic: true`, a `description`, `files` (file name -> SHA-256; every file in the bundle is listed and the runner checks each checksum), and `responses` (source -> `{file, fetched_at_utc}`: the raw response body the service would return, in its real wire format, e.g. Gaia TAP CSV, VizieR TSV, or SkyBoT plain text, where an empty file stands for SkyBoT's empty HTTP 204 answer). Values and identifiers are invented (`TEST J…`, small Gaia `source_id`s, VizieR title `Version 2099-01-01 (synthetic)`), never copied or derived from real records.

Bundles are generated, not hand-edited: `tests/tools/make_fixtures.py` describes each scene as stars and VSX entries at offsets (arcsec east/north) from a field centre, and `.venv/bin/python -m tests.tools.make_fixtures` rewrites every bundle. `test_bundles_match_their_generator` fails if a committed bundle differs from the generator's output.

Replay: the runner serves a bundle through `varstar_preflight.adapters.services.CatalogServices` with the real adapters, parsers, and cache policy. A read-only cache returns each source's recorded response as a cache entry stamped `fetched_at_utc` (so `offline: true` gives `HIT`, or `STALE_OFFLINE` past the TTL), and the transport refuses every request, so an online case with no recorded response ends in `SERVER_ERROR` after the full retry policy (with a fake clock; nothing sleeps). No case ever reaches the network.

**Real-object data (never committed).** `tests/tools/record_fixture.py` (TP-41) is a script, not a test, so it never runs in pytest or CI; it sends real queries only when run by hand. Draft the note `tests/real/cases/<case_id>.yaml` with `id`, `description`, `object` and `input`, then run `VARSTAR_PREFLIGHT_REAL_DATA_DIR=/path/outside/the/repo .venv/bin/python -m tests.tools.record_fixture tests/real/cases/<case_id>.yaml`. It runs one online audit through the real adapters (configured mirrors, retry policy and the service limits shared with normal use), and writes each response body, a `manifest.json` (per response: source, exact cache key, query URL, retrieval time, release, SHA-256, file; `synthetic: false`) and the full `report.json` into `$VARSTAR_PREFLIGHT_REAL_DATA_DIR/<case_id>/`, refusing a directory inside the repository. Responses are keyed by their cache key, so a source queried twice is replayed faithfully. It then fills the note's `sources`, keeping the rest; the maintainer writes `expected` from `report.json`. Unit tests (`tests/unit/test_record_fixture.py`) run it against a fake transport serving a synthetic bundle. The note looks like this:

```yaml
id: real_pm_high_001
description: High-PM VSX entry matched only after propagation
object: <designation as used in the source catalog>
sources:
  - source: gaia
    release_or_snapshot: gaiadr3
    query_url: <exact TAP/cone query URL>
    retrieved_at_utc: "2026-12-01T00:00:00Z"
    sha256: <checksum of the stored response>
  - source: vsx
    release_or_snapshot: <VizieR B/vsx/vsx release date>
    query_url: <exact VizieR query URL>
    retrieved_at_utc: "2026-12-01T00:00:00Z"
    sha256: <checksum>
input: {ra: ..., dec: ..., coord_epoch_mjd_utc: ...}   # audit() keyword names
expected: {...}             # same rules as §4
expected_overall: FAIL
```

The note holds references, checksums, inputs, and our expected outputs; it never holds response content. The runner fails (not skips) if a stored response's checksum differs from the note, telling the maintainer to re-record. Strip headers, tokens, and user paths from stored responses. Re-record only when intentionally updating a release; note the `TP-NN` ID in the commit message.

**Live runs against known stars (by hand, TP-62).** [docs/known-star-tests.md](docs/known-star-tests.md) holds the plan, the stars tried, the inputs and the results. Never part of CI.

---

## 6. Target Sizes & Commands

- **Vertical slice:** 5–10 golden cases (at least 1 per category 1-8, plus category 10; category 9 is unit-level). Slice 1 (no network adapters) covers categories 6 and 10 only: its cases run with `offline: true` and the empty fixture bundle `tests/fixtures/empty` (no files), so Gaia/VSX/SkyBoT-backed checks are honestly `NOT_CHECKED`/`OFFLINE_MISS` (or `INPUT_MISSING` where an input is absent, which takes precedence because no query is attempted). The same cases stay valid unchanged once real adapters land. Slice 2 (Gaia + VSX adapters, fixture bundles) adds categories 1, 2, 8 (target resolution: none, ambiguous, PM unknown), 7 (VSX unreachable), 9 (stale cache offline), and clean VSX negatives. TP-15 adds category 3 (blend `FAIL`, neighbor-could-be-the-variable `WARN`) and a PSF clean negative; TP-17 adds SkyBoT cases (asteroid at the peak `WARN`, SkyBoT unreachable `SERVER_ERROR`) and the first full category 5 case (every check `PASS`).
- **MVP release gate:** 20–40 synthetic golden cases in CI, plus at least one real-object reference case per category 1-5 run locally; 100% expected severity match on both.

```bash
# Default CI (offline, deterministic)
pytest -m "not network"

# Golden suite only
pytest tests/golden/ -m "not network" -v

# Opt-in live API smoke tests
pytest -m network -v

# Local real-object reference cases (data outside the repo)
VARSTAR_PREFLIGHT_REAL_DATA_DIR=/path/to/real-data pytest tests/real/ -m real_data -v
```

---

## 7. Release & CI Gates

- CI (`.github/workflows/ci.yml`, TP-30) runs on **Ubuntu** only, which is the platform the maintainer tests, on every push to `main` and every pull request, offline (no `network` tests; real-object cases skip). Job `pinned`: Python 3.14 with `dev-constraints.txt`, the four handoff checks. Job `oldest`: Python 3.11 with every runtime dependency at its `pyproject.toml` lower bound (read from the file, never restated), `pytest -m "not network"` without the byte-exact frozen reports, which belong to the pinned environment. Actions are pinned by commit SHA. Code stays portable (`pathlib`, UTF-8, per-OS cache and config directories), but Windows and macOS are untested until a contributor adds them (BACKLOG TP-58).
- Identical inputs, injected `now`, `config_hash`, and pinned fixture snapshots produce byte-identical `AuditReport` JSON (a test serializes twice and compares). Frozen-report regression files (`tests/golden/reports/<id>.json`, one per report case, TP-29) hold the whole canonical report: severities, metrics, provenance, citations and prose. Two values that differ between installs are masked: `tool_version` (`<masked>`) and the light-curve path (made relative to the repository). Each file must also load as a valid `AuditReport`; a file without a case, or a report case without a file, fails.
- Frozen-report regression files are regenerated only by an explicit `pytest --update-golden` and the diff is reviewed; they never auto-update in CI.
- Release check (TP-03), opt-in and never in CI because it fails until the work is done: `.venv/bin/python -m tests.tools.release_check` lists each `DATA_SOURCES.md` entry still marked **to be confirmed**, each citation not `verified = true`, and any draft requirements profile, and exits 1 while any remain. Run it before tagging a release; `tests/unit/test_release_check.py` tests its rules.
- `EXAMPLES.md` is generated from golden case `known_vsx_fail_001` (`.venv/bin/python -m tests.tools.write_examples`); `tests/unit/test_examples.py` fails when it no longer matches the tool's output or the case's inputs.
- Boundary rules in `AGENTS.md` are enforced by an AST test that runs in the default suite.
- A test fails if any `tests/fixtures/*/manifest.json` lacks `synthetic: true`, or if a tracked file under `tests/real/` is anything other than a reference note or the runner.
- Every report in tests must include non-empty `schema_version`, `config_hash`, `disclaimer`, and per-finding `provenance` with `thresholds` and `sources` keys; `citations` has exactly one record per source appearing in any finding's `provenance.sources`.
