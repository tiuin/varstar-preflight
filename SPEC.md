# VSXlint — MVP Specification

**Status:** Locked for MVP implementation  
**Date:** December 2026  
**Tool name:** VSXlint (`vsxlint`)

Single source of truth for VSXlint MVP behavior, contracts, and boundaries. Implementation and tests must conform to this specification.

---

## 1. Scope & Interfaces

- **Primary interface:** CLI `vsxlint` (thin wrapper over the library; no check logic or catalog I/O).
- **Library interface:** `vsxlint.audit(ra, dec, *, <§2.1 fields>, config=None, now=None, services=None) -> AuditReport`. A field left `None` is "not given" (its default applies and it is absent from `provided_fields`). `config` is an override file (§6). Library-only seams: `now` (UTC datetime; default the system clock) and `services` (a `DataServices` implementation; default the packaged adapters). Raises `ValueError` for invalid input or config.
- **Non-goals (MVP):** Automated variability classification, authoritative period finding, direct VSX submission, full literature search, hosted web service, GUI, real-time alert ingestion, >2 diagnostic plot types/files.
- **Disclaimers:** Assistance only; never claim discovery, approval, or submission readiness. Include explicit disclaimers in all human-readable outputs.

---

## 2. Inputs, Frames & Time Scales

### 2.1 Required & Optional Inputs
- **Required:** Sky position (`ra`, `dec`) in J2000/ICRS decimal degrees or sexagesimal.
- **Optional:** `coord_epoch_mjd_utc` (default `51544.5`, i.e. J2000.0 = JD 2451545.0 TT; the ~64 s TT-UTC offset is ignored), `period_days`, `amplitude_mag`, `band`, `survey` (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`) xor `radius_arcsec` (both given -> `ValueError`), `variability_kind` (`periodic` | `aperiodic`; declared by the user, never inferred from other inputs; any other value -> `ValueError`), `ephemeris_epoch_bjd_tdb` (epoch of minimum/maximum for periodic candidates, BJD in the TDB scale; distinct from `peak_epoch_mjd_utc`), `peak_epoch_mjd_utc` (observed time of a transient/flare peak, used for the SkyBoT query), `lightcurve_csv` (for optional phase plot; UTF-8 CSV with a header row; required columns `time_mjd_utc`, `mag`; optional `mag_err`; any other time column such as `time_bjd_tdb` -> `ValueError` in MVP rather than a silent conversion; read by an adapter like all external input; missing/unreadable/malformed file or `NaN`/`inf` values -> `ValueError`), `gaia_release` (`DR3` default), `offline` (boolean).
- **Configuration:** keyword-only `config` (path to a TOML file; CLI `--config PATH`) sets any subset of the §3.2 keys, layered over the packaged defaults; unknown keys, invalid values, or an unreadable file -> `ValueError`. `config_hash` covers the effective (merged) configuration.
- **Library-only:** keyword-only `now` (UTC `datetime`, default current time) drives cache TTL decisions and `generated_at_utc`; tests always inject it.
- **CLI naming:** flags are the kebab-case of the field names (`--period-days`, `--coord-epoch-mjd-utc`, `--radius-arcsec`, ...). `--json PATH` writes the report (UTF-8, `\n` line endings on every platform); `--plots DIR` writes PNGs (added with TP-23). The terminal summary goes to stdout; logs and errors go to stderr (`-v` info, `-vv` debug). A value of `--ra`/`--dec` may start with `-` (`--dec -45:40:40.8`). `python -m vsxlint` is the same command.
- **Exit codes:** derived from `overall_severity`: `0` overall `PASS`, `WARN`, or `NOT_CHECKED`; `1` at least one `FAIL`; `4` overall `MANUAL_REVIEW` (no `FAIL`); `2` invalid input (`ValueError`, invalid flags, or an unwritable `--json` path); `3` internal error. `1` takes precedence over `4`. Codes are part of the CLI contract: changing a meaning is a major version bump.

### 2.2 Normalization & Validation Rules
- Input coordinates are ICRS positions valid at `coord_epoch_mjd_utc`. The input carries no proper motion, so the target's motion comes from Gaia (see target resolution in §3.2) and propagation happens inside the checks, not in input parsing. Parsing only converts sexagesimal to degrees; record raw input, parsed degrees, and epoch in `input_summary`. Numbers and numeric strings are decimal degrees. Sexagesimal RA is read as hours and sexagesimal Dec as degrees, unless the string carries explicit unit markers (`h`/`d`/`m`/`s`, e.g. `123d27m21.6s`). Fields out of range (e.g. hour 24, minute or second 60) are rejected, never wrapped. RA must be in [0, 360) and Dec in [-90, 90] degrees.
- Time scales: **MJD-UTC** for epochs and light-curve timestamps unless explicitly converted and tagged. The one tagged exception is `ephemeris_epoch_bjd_tdb` (BJD-TDB); MVP only records it and checks its presence, never converts it to or from MJD-UTC.
- Reject `NaN`/`inf`, out-of-range coordinates, or non-positive periods/radii/apertures/amplitudes at the boundary with `ValueError`. `amplitude_mag` is the peak-to-peak range `m_faint - m_bright` (> 0) of the light as measured, i.e. including any blended flux.

---

## 3. Checks & Severity Contract

### 3.1 Severities
`PASS` | `WARN` | `FAIL` | `MANUAL_REVIEW` | `NOT_CHECKED`

- Worst-to-best order, used for `overall_severity`: `FAIL` > `MANUAL_REVIEW` > `WARN` > `NOT_CHECKED` > `PASS`. A report with any unchecked item is never overall `PASS`.
- Every audit emits exactly one finding per check ID in §3.2 (so golden `expected` maps are total).
- Prefer `MANUAL_REVIEW`, `WARN`, or `NOT_CHECKED` over silent `PASS`.
- `INPUT_MISSING` takes precedence: when an input a check needs is absent, no query is attempted for that check.
- Missing optional inputs, timeouts, HTTP 429/5xx, or `--offline` cache misses must emit `NOT_CHECKED` with `reason`, `reason_code`, and provenance. `reason_code` is one of `INPUT_MISSING`, `TIMEOUT`, `RATE_LIMITED`, `SERVER_ERROR`, `OFFLINE_MISS`, `STALE_DISALLOWED`, `BAD_RESPONSE`; tests assert the code, never the prose.
- A finding with any `provenance.sources` record whose `cache_status` is `STALE_*` is never `PASS` (promote to `WARN`).

### 3.2 Canonical Check IDs

**Target resolution (shared by checks 1, 2, 3).** Gaia cone search around the input position. The query radius is computed, not fixed: `target_match_radius_arcsec + (max_pm_mas_yr / 1000) * |coord_epoch - ref_epoch|` (years), so the cone covers the drift of any star moving up to `max_pm_mas_yr` (default above Barnard's Star, ~10.4″/yr), capped at `target_query_radius_cap_arcsec` (for the radius only, epochs are converted to Julian years ignoring time-scale offsets, an error of about a minute); when the cap binds, `reason` states the proper motion above which a target could be missed. Before rows exist the radius uses `gaia_ref_epoch_jyear.<release>` from config; after the query every propagation uses the `ref_epoch` read from each row (Julian year, TCB). Propagate every candidate with proper motion to `coord_epoch_mjd_utc` (`astropy` `apply_space_motion`; use parallax when present, no RV); 2-parameter candidates are compared at their catalog position. Pick the nearest within `target_match_radius_arcsec` of the input position. Ambiguity is judged after propagation, so a wide query cone alone never causes `AMBIGUOUS`. Outcomes: `RESOLVED`; `NONE` (no candidate within `target_match_radius_arcsec`); `AMBIGUOUS` (second candidate within `target_ambiguity_arcsec`); `PM_UNKNOWN` (nearest is a 2-parameter Gaia solution, no proper motion); `UNAVAILABLE` (Gaia could not be queried or did not answer; distinct from `NONE`, where Gaia answered with no candidate). `NONE`/`AMBIGUOUS`/`PM_UNKNOWN`/`UNAVAILABLE` can never yield `PASS` on checks 1 and 2 (`MANUAL_REVIEW`, or `WARN` for `PM_UNKNOWN` with no VSX match). Record the outcome and `source_id` in `input_summary.target`.

**Thresholds** are named config keys with defaults and rationale in the packaged config (TP-40): `target_match_radius_arcsec`, `target_ambiguity_arcsec`, `max_pm_mas_yr`, `target_query_radius_cap_arcsec`, `gaia_ref_epoch_jyear.<release>`, `high_pm_mas_yr`, `vsx_search_radius_arcsec`, `vsx_track_epoch_range_jyear`, `vsx_warn_arcsec`, `vsx_fail_arcsec`, `psf_radius_arcsec.<survey>`, `flux_ratio_warn`, `flux_ratio_fail`, `max_plausible_fractional_variation`, `alias_rel_tol`, `alias_multiples`, `alias_window_periods_days`, `alias_orders_k`, `sso_radius_arcsec`, `min_lightcurve_points`, `ttl_days.<source>`, `timeout_s.<source>`, `max_attempts.<source>`, `backoff_base_s`, `total_budget_s.<source>`, `min_request_interval_s.<source>`, `allow_stale_offline`, `cache_coord_precision_deg`.
1. `VSX_CROSSMATCH` — VSX coordinates are in the J2000 frame (equinox), but each entry's position epoch depends on its source catalog and is not recorded in `B/vsx/vsx`, so the check never assumes one. For a `RESOLVED` target, compute its proper-motion track: positions from `apply_space_motion` over `vsx_track_epoch_range_jyear` (Julian years, TCB; default from 1990.0 to the Gaia row's `ref_epoch`). No survey-epoch propagation in MVP. One VSX cone query (`B/vsx/vsx`) centered on the raw input position, radius `vsx_search_radius_arcsec` plus the largest distance from the input to the track. Per VSX entry: `sep_raw_arcsec` (to the raw input) and `sep_track_arcsec` (minimum distance to the track, computed in the tangent plane at the target, valid because tracks span at most arcminutes) with `best_match_epoch_jyear`. Without a track (`NONE`/`AMBIGUOUS`: raw input only; `PM_UNKNOWN`: raw input and the Gaia catalog position), `sep_track_arcsec` is null. `s = min(sep_raw_arcsec, sep_track_arcsec)`; the matched entry is the one with the smallest `s`. A **match** is an entry with `s <= vsx_warn_arcsec`. Severity: `s <= vsx_fail_arcsec` -> `FAIL`; `<= vsx_warn_arcsec` -> `WARN`; else `PASS` (only if target `RESOLVED` and VSX answered). `matched_only_after_propagation` is true when the matched entry has `sep_track_arcsec <= vsx_warn_arcsec` and `sep_raw_arcsec > vsx_warn_arcsec`. Metrics: `sep_raw_arcsec`, `sep_track_arcsec`, `best_match_epoch_jyear`, `matched_only_after_propagation`, `pm_mas_yr`, `high_pm` (`pm_mas_yr >= high_pm_mas_yr`), `vsx_name` and `vsx_period_days` of the matched entry (null if none; `PERIOD_ALIAS` reads `vsx_period_days`). A match is strong evidence of duplication, not proof; `reason` says so. VizieR may lag live VSX: provenance records the mirror release date and the `PASS` reason says "no match in mirror release X".
2. `PSF_CONTAMINATION` — Neighbors are Gaia sources other than the target's `source_id` within the survey PSF radius or `radius_arcsec` of the resolved target's Gaia catalog position. Target and neighbors are compared at the same Gaia `ref_epoch`, so no propagation is needed; neighbor motion between `ref_epoch` and the survey epochs is ignored (stated MVP simplification). Without a `RESOLVED` target the cone is centered on the raw input position and the target-resolution rule above applies. If the Gaia target query is `UNAVAILABLE`, no second Gaia query is made: the finding is `NOT_CHECKED` with the target query's `reason_code` and record (the target's `G` is unknown). For each neighbor `Δm = G_neighbor - G_target` and `r = F_neighbor/F_target = 10^(-0.4 Δm)`. Severity uses the **summed** ratio `flux_ratio_total = Σr` (several faint neighbors blend as much as one bright one; this matches the ASAS-SN crowding cut, cumulative neighbor flux vs. source flux): `WARN`/`FAIL` per `flux_ratio_warn`/`flux_ratio_fail`. Metrics: `n_neighbors`, `flux_ratio_total`, `flux_ratio_brightest`, `delta_mag_brightest`. No neighbors -> `PASS` with `n_neighbors = 0`, `flux_ratio_total = 0`, brightest-neighbor metrics null. `reason` notes that blending also dilutes the measured amplitude. Uses Gaia `G` regardless of survey band (band mismatch is recorded in `reason`); neighbors are counted by a top-hat radius, not a PSF profile. Target missing `G` -> `MANUAL_REVIEW`; any neighbor in the radius missing `G` -> `MANUAL_REVIEW` (its flux is unknown, not zero). If `amplitude_mag` `A` is given and a neighbor exists, also report `required_neighbor_fractional_variation` = $(1-10^{-0.4A})(1+r_{\text{tot}})/r$ for the brightest neighbor (`r` its own ratio, $r_{\text{tot}}$ the summed ratio: the blended light includes every neighbor) (Gaia mean fluxes stand in for fluxes at maximum light, a stated approximation); `WARN` if it is `<= max_plausible_fractional_variation` (a neighbor could produce the signal). No `survey` and no `radius_arcsec` -> `NOT_CHECKED` (`INPUT_MISSING`).
3. `PERIOD_ALIAS` — When `period_days` is given, run two tests (a period cannot be an alias of itself, so each needs a reference). Both use one window list, `alias_window_periods_days` (default: sidereal day 0.99726957 d, lunar synodic month 29.530589 d), and one shared helper working in frequency space: window aliases of frequency `f` are `f ± k/T` for `T` in the window list and `k` in `alias_orders_k` (default `[1]`); periods are derived only for reporting, and a non-positive alias frequency yields no candidate (never `inf`). Tolerance: `alias_rel_tol` is relative on period, equal to first order to the same relative tolerance on frequency (`|ΔP/P| = |Δf/f|`). The physically exact tolerance depends on the observing baseline (`δf ≈ 1/T_baseline`); MVP does not use it (stated simplification). (a) **trap values:** `WARN` if `P` is within `alias_rel_tol` of `m*T` for `m` in `alias_multiples` (default 1/2, 1, 2) and `T` in the window list; metric `alias_candidates` lists candidate true periods `1/|1/P ± k/T|` for every window as records `{window_period_days, k, period_days}` (`k` signed). (b) **relation to catalog period:** uses the `VSX_CROSSMATCH` matched entry. If it has a period `P_vsx`, `MANUAL_REVIEW` when `P/P_vsx` is within `alias_rel_tol` of 1/2 or 2, or `P` is within `alias_rel_tol` of a window alias `1/|1/P_vsx ± k/T|`. If VSX answered with no match, or the match has no period, skip (b) and state in `reason` that aliases of a catalog period could not be checked. If `VSX_CROSSMATCH` is `NOT_CHECKED`, (b) is `NOT_CHECKED` with the same `reason_code`: "no catalog period" and "catalog unavailable" are different outcomes. Severity is the worst of (a) and (b) in §3.1 order, then capped per the stale rule; provenance lists the VSX source record(s) (b) relied on. Metrics: `period_days`, `trap_hits` (records `{window_period_days, multiple}`), `alias_candidates`, `catalog_test` (`RUN`, `NO_CATALOG_PERIOD`, `NOT_CHECKED`), `vsx_period_days`, `vsx_relation` (`HALF`, `DOUBLE`, `WINDOW_ALIAS`, or null). No `period_days` -> `NOT_CHECKED` (`INPUT_MISSING`).
4. `SSO_SKYBOT` — When `peak_epoch_mjd_utc` is given, cone-query IMCCE SkyBoT at the input position, epoch `peak_epoch_mjd_utc`, radius `sso_radius_arcsec`, strict `timeout_s.skybot`. Any object returned -> `WARN` (metric `objects`: records `{name, sep_arcsec, vmag}` sorted by `sep_arcsec`); empty response -> `PASS` ("no known SSO", not "no SSO"); error/timeout/429/5xx -> `NOT_CHECKED`. No `peak_epoch_mjd_utc` -> `NOT_CHECKED` (`INPUT_MISSING`).
5. `COMPLETENESS` — **VSX requirements profile `vsx-requirements-2026.12-draft`.** VSX publishes no versioned submission schema, so VSXlint versions its own reading of what a submission needs: the field list below carries this ID, every `COMPLETENESS` finding records it in `provenance.thresholds.vsx_requirements_profile`, and any change to the list changes the ID. Source: AAVSO VSX submission guidance, **to be confirmed** (page and date recorded here and in `DATA_SOURCES.md` when checked; the `-draft` suffix is dropped then). Required fields depend on the user-declared `variability_kind`, never on which other inputs happen to be present. Always required: `amplitude_mag`, `band`, `survey`/`radius_arcsec`, `variability_kind`. `periodic` additionally requires `period_days` and `ephemeris_epoch_bjd_tdb`; `aperiodic` additionally requires `peak_epoch_mjd_utc`. If `variability_kind` is absent, only the always-required set is evaluated (no kind is guessed). `WARN` (listing `metrics.missing_fields`, sorted; the survey/radius pair is reported as `survey_or_radius_arcsec`) if any required field is absent, or if `amplitude_mag` is given without `band`, or if `lightcurve_csv` has fewer than `min_lightcurve_points` rows; else `PASS`. Fields not required for the declared kind never cause `WARN`. Never `FAIL` (invalid values raise at the boundary).

---

## 4. `AuditReport` JSON Schema Contract

Top-level keys (versioned via `schema_version`, e.g. `"1.0.0"`):

- `schema_version`: string
- `tool_version`: string
- `config_hash`: SHA-256 hex digest of effective configuration
- `generated_at_utc`: ISO-8601 UTC timestamp
- `offline_mode`: boolean
- `overall_severity`: worst finding severity per §3.1 order
- `input_summary`: `frame` (`"ICRS"`); `input`, every audit input with the position both as given (`ra_input`, `dec_input`) and parsed (`ra_deg`, `dec_deg`); `provided_fields`, the optional inputs the user actually set (sorted); `target` (`status`, Gaia `source_id`: required for `RESOLVED`/`PM_UNKNOWN`, absent for `NONE`/`UNAVAILABLE`)
- `findings`: list of objects, each containing:
  - `check_id`: one of Section 3.2 IDs
  - `severity`: one of Section 3.1 severities
  - `summary`: short string
  - `reason`: string (required for `NOT_CHECKED`, `MANUAL_REVIEW`, `WARN`, `FAIL`)
  - `reason_code`: enum from §3.1 (required for `NOT_CHECKED`, else null; `INPUT_MISSING` implies `provenance.sources` is empty)
  - `metrics`: object; keys carry unit suffixes (e.g. `sep_arcsec`, `flux_ratio`); values are scalars (number, string, bool, null), lists of scalars, or lists of flat records whose values are scalars with suffixed keys. No deeper nesting.
  - `provenance`: object with `thresholds` (config values the check used) and `sources`, a list with one record per external source the finding depends on, sorted by `source` (`source`, `release_or_snapshot`, `query_timestamp_utc`, `cache_status`, `attempts`, `parameters`). A finding that depends on another finding's data (e.g. `PERIOD_ALIAS` on the VSX match) lists that source too. `sources` is empty when no query was attempted (`INPUT_MISSING`, or checks with no external data). Timings and other volatile values are logged, never reported (reruns must be byte-identical)
- `citations`: list of `{source, acknowledgment}` records, one per external source whose data any finding used (a `MISS` record obtained no data and is not cited), sorted by `source`; text comes from the packaged `citations.toml`, copied only from each provider's own pages (TP-03), never improvised; an entry not yet confirmed says so in its text and blocks release
- `disclaimer`: string

Serialization: canonical JSON (keys sorted, 2-space indent, UTF-8, trailing newline, timestamps as ISO-8601 with `Z`), so identical reports are byte-identical. A source record's `cache_status` is `MISS` when no usable data was obtained; `attempts` (0 offline, >0 after failed fetches) tells which. The report model enforces every rule in §3.1, §3.2 and this section at construction: a report that violates them cannot be built or loaded.

Schema changes follow semver: removing/renaming a key is major, adding one is minor.

---

## 5. Data Access, Caching & Resilience

- **Sources:** VizieR `B/vsx/vsx` cone query (local snapshot backend is post-MVP, TP-33), Gaia TAP (`DR3` default; `DR4` selectable only once enabled per TP-09), IMCCE SkyBoT.
- **Failure model:** adapters return `Unavailable(reason_code, reason, record)` (one source record; `reason_code` is never `INPUT_MISSING`, which means no query was made) instead of raising for timeouts/429/5xx/offline misses; `api` maps it to `NOT_CHECKED`.
- **No scraping:** Zero `aavso.org` HTML scraping or parsing. Use standard VO/service endpoints (VizieR, Gaia TAP, SkyBoT cone search).
- **Polite clients:** every request sends `User-Agent: vsxlint/<version> (+https://github.com/tiuin/vsxlint)`, with no user or machine details, and waits at least `min_request_interval_s.<source>` since the previous request to that source (enforced in the shared retry helper).
- **Retry policy:** only adapters retry, via one shared helper. Timeouts, connection errors, 429 (honoring `Retry-After` if it fits the budget), and 5xx are retried up to `max_attempts.<source>` with exponential backoff from `backoff_base_s`, all within `total_budget_s.<source>`. Other 4xx and unparseable or schema-changed responses are never retried (`BAD_RESPONSE`). Exhaustion -> `Unavailable` carrying the last failure's `reason_code`; `provenance.attempts` records the count.
- **Cache & TTL policy:**
  - Cache key: source + release + query parameters in canonical form (coordinates rounded to `cache_coord_precision_deg`, sorted keys). TTL is per source (`ttl_days.<source>`).
  - Cache miss + online: fetch, store, `cache_status="FETCHED"`; fetch failure -> `NOT_CHECKED`.
  - Cache hit within TTL: serve cached, `cache_status="HIT"`.
  - Cache hit past TTL + online: refresh; on failure, serve stale with `cache_status="STALE_FALLBACK"` (finding capped per §3.1).
  - Cache hit past TTL + `--offline`: serve stale with `cache_status="STALE_OFFLINE"` (or `NOT_CHECKED`/`STALE_DISALLOWED` if `allow_stale_offline` is false).
  - Cache miss + `--offline`: `NOT_CHECKED` (`cache_status="MISS"`).

---

## 6. Outputs & Configuration

- **Outputs:** JSON `AuditReport`, terminal summary, optional Markdown snippet for VSX notes (terminal summary and Markdown snippet include the `citations` acknowledgments), optional `--plots` (at most two PNG files: Gaia finder chart with PSF circle; phase-folded plot only if CSV + period provided, with phase zero at the first CSV timestamp, since `ephemeris_epoch_bjd_tdb` is in a different time scale; plotting never mutates severities).
- **Configuration:** All thresholds, PSF radii, alias tolerances, TTLs, and timeouts live in declarative config (no hardcoded check cutoffs): packaged `default_config.toml` (every key, with rationale comments) plus an optional user override file (§2.1). `config_hash` is the SHA-256 of the effective configuration as canonical JSON (sorted keys, no whitespace), independent of key order.
- **Portability & Quality Gates:** Pure Python, `pathlib`, UTF-8; CI passes on Ubuntu, Windows, and macOS; 100% golden-set severity match; zero false `FAIL`s on clean negative controls; reproducible reports for fixed inputs, config hash, and snapshots.

### 6.1 Dependencies

`pyproject.toml` is the list pip reads; this table records why each runtime dependency exists and where it may be imported. Adding, removing, or changing one updates both in the same commit (AGENTS.md stop conditions).

- **Python:** `requires-python` is the highest of (a) the oldest CPython release still receiving security fixes and (b) the floors required by the runtime dependencies below. Currently `>=3.11`.
- **Runtime dependencies:** lower bounds only (`>=`), no upper caps. Optional features use extras (e.g. `plots` for `matplotlib`), imported lazily.
- **Dev tools:** the `dev` dependency group, installed at the exact versions in `dev-constraints.txt` for reproducible local and CI runs.

| Package | Minimum | Extra | Why | May be imported by |
|---------|---------|-------|-----|--------------------|
| `astropy` | 8.0 | | Angle parsing, time scales, proper-motion propagation | `models`, `checks`, `api`, `adapters` |
| `pydantic` | 2.14 | | Frozen, strictly validated boundary models (inputs, reports, packaged TOML) | `models`, `config`, `provenance` |

Minimums are the oldest versions tested. Imports outside the listed modules need a table update first; `tests/unit/test_module_boundaries.py` enforces the last column.
