# VSXlint — MVP Specification

**Status:** Locked for MVP implementation  
**Date:** December 2026  
**Tool name:** VSXlint (`vsxlint`)

Single source of truth for VSXlint MVP behavior, contracts, and boundaries. Implementation and tests must conform to this specification.

---

## 1. Scope & Interfaces

- **Primary interface:** CLI `vsxlint` (thin wrapper over the library; no check logic or catalog I/O).
- **Library interface:** `vsxlint.audit(...) -> AuditReport`.
- **Non-goals (MVP):** Automated variability classification, authoritative period finding, direct VSX submission, full literature search, hosted web service, GUI, real-time alert ingestion, >2 diagnostic plot types/files.
- **Disclaimers:** Assistance only; never claim discovery, approval, or submission readiness. Include explicit disclaimers in all human-readable outputs.

---

## 2. Inputs, Frames & Time Scales

### 2.1 Required & Optional Inputs
- **Required:** Sky position (`ra`, `dec`) in J2000/ICRS decimal degrees or sexagesimal.
- **Optional:** `coord_epoch_mjd_utc` (default `51544.5`, i.e. J2000.0 = JD 2451545.0 TT; the ~64 s TT-UTC offset is ignored), `period_days`, `amplitude_mag`, `band`, `survey` (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`) xor `radius_arcsec` (both given -> `ValueError`), `peak_epoch_mjd_utc`, `lightcurve_csv` (for optional phase plot), `gaia_release` (`DR3` default), `offline` (boolean).
- **Library-only:** keyword-only `now` (UTC `datetime`, default current time) drives cache TTL decisions and `generated_at_utc`; tests always inject it.
- **CLI naming:** flags are the kebab-case of the field names (`--period-days`, `--coord-epoch-mjd-utc`, `--radius-arcsec`, ...). `--json PATH` writes the report; `--plots DIR` writes PNGs.
- **Exit codes:** `0` no `FAIL` finding; `1` at least one `FAIL`; `2` invalid input (`ValueError`); `3` internal error.

### 2.2 Normalization & Validation Rules
- Input coordinates are ICRS positions valid at `coord_epoch_mjd_utc`. The input carries no proper motion, so the target's motion comes from Gaia (see target resolution in §3.2) and propagation happens inside the checks, not in input parsing. Parsing only converts sexagesimal to degrees; record raw input, parsed degrees, and epoch in `input_summary`.
- Time scales: **MJD-UTC** for epochs and light-curve timestamps unless explicitly converted and tagged.
- Reject `NaN`/`inf`, out-of-range coordinates, or non-positive periods/radii/apertures at the boundary with `ValueError`.

---

## 3. Checks & Severity Contract

### 3.1 Severities
`PASS` | `WARN` | `FAIL` | `MANUAL_REVIEW` | `NOT_CHECKED`

- Worst-to-best order, used for `overall_severity`: `FAIL` > `MANUAL_REVIEW` > `WARN` > `NOT_CHECKED` > `PASS`. A report with any unchecked item is never overall `PASS`.
- Every audit emits exactly one finding per check ID in §3.2 (so golden `expected` maps are total).
- Prefer `MANUAL_REVIEW`, `WARN`, or `NOT_CHECKED` over silent `PASS`.
- Missing optional inputs, timeouts, HTTP 429/5xx, or `--offline` cache misses must emit `NOT_CHECKED` with `reason`, `reason_code`, and provenance. `reason_code` is one of `INPUT_MISSING`, `TIMEOUT`, `RATE_LIMITED`, `SERVER_ERROR`, `OFFLINE_MISS`, `STALE_DISALLOWED`, `BAD_RESPONSE`; tests assert the code, never the prose.
- A finding computed from any `STALE_*` data is never `PASS` (promote to `WARN`).

### 3.2 Canonical Check IDs

**Target resolution (shared by checks 1, 2, 3).** Gaia cone search around the input position with radius `target_match_radius_arcsec` (must cover proper-motion drift over `|coord_epoch - ref_epoch|`, with `ref_epoch` read from the Gaia row). Propagate candidates to `coord_epoch_mjd_utc` (`astropy` `apply_space_motion`; use parallax when present, no RV) and pick the nearest. Outcomes: `RESOLVED`; `NONE`; `AMBIGUOUS` (second candidate within `target_ambiguity_arcsec`); `PM_UNKNOWN` (2-parameter Gaia solution, no proper motion). `NONE`/`AMBIGUOUS`/`PM_UNKNOWN` can never yield `PASS` on checks 1 and 2 (`MANUAL_REVIEW`, or `WARN` for `PM_UNKNOWN` with no VSX match). Record the outcome and `source_id` in `input_summary.target`.

**Thresholds** are named config keys with defaults and rationale in the packaged config (TP-40): `target_match_radius_arcsec`, `target_ambiguity_arcsec`, `high_pm_mas_yr`, `vsx_search_radius_arcsec`, `vsx_warn_arcsec`, `vsx_fail_arcsec`, `psf_radius_arcsec.<survey>`, `flux_ratio_warn`, `flux_ratio_fail`, `max_plausible_fractional_variation`, `alias_rel_tol`, `alias_multiples`, `sso_radius_arcsec`, `min_lightcurve_points`, `ttl_days.<source>`, `timeout_s.<source>`, `max_attempts.<source>`, `backoff_base_s`, `total_budget_s.<source>`, `allow_stale_offline`.
1. `VSX_CROSSMATCH` — Query Gaia catalog release (`DR3`/`DR4` selectable) for position & proper motion; propagate to `coord_epoch_mjd_utc` and J2000.0 (no survey-epoch propagation in MVP); cross-match VSX (`B/vsx/vsx` cone query); flag high-PM duplicates (`pm_mas_yr >= high_pm_mas_yr`). VSX cone (`vsx_search_radius_arcsec`) is searched at the raw input position and at the resolved target's position propagated to J2000.0. Minimum separation `s`: `s <= vsx_fail_arcsec` -> `FAIL`; `<= vsx_warn_arcsec` -> `WARN`; else `PASS` (only if target `RESOLVED` and VSX answered). Metrics: `sep_raw_arcsec`, `sep_propagated_arcsec`, `matched_only_after_propagation`, `pm_mas_yr`, matched VSX `name`/`period_days`. A match is strong evidence of duplication, not proof; `reason` says so. VizieR may lag live VSX: provenance records the mirror release date and the `PASS` reason says "no match in mirror release X".
2. `PSF_CONTAMINATION` — Query Gaia neighbors within survey PSF radius or `radius_arcsec`; compute neighbor-to-target flux ratio $F_{\text{neighbor}}/F_{\text{target}}$ (and $\Delta\text{mag}$); emit `WARN`/`FAIL` per `flux_ratio_warn`/`flux_ratio_fail` on the brightest neighbor. Uses Gaia `G` regardless of survey band (band mismatch is recorded in `reason`); neighbors are counted by a top-hat radius, not a PSF profile. Target missing `G` -> `MANUAL_REVIEW`. If `amplitude_mag` `A` is given, also report `required_neighbor_fractional_variation` = $(1-10^{-0.4A})(1+r)/r$ with $r=F_{\text{neighbor}}/F_{\text{target}}$; `WARN` if it is `<= max_plausible_fractional_variation` (a neighbor could produce the signal). No `survey` and no `radius_arcsec` -> `NOT_CHECKED` (`INPUT_MISSING`).
3. `PERIOD_ALIAS` — When `period_days` is given, run two tests (a period cannot be an alias of itself, so each needs a reference): (a) **trap values:** `WARN` if `P` is within `alias_rel_tol` of `m*T` for `m` in `alias_multiples` (default 1/2, 1, 2) and `T` in {sidereal day 0.99727 d, lunar synodic month 29.53 d}; metrics list candidate true periods `1/|1/P ± k*f_sid|`, `f_sid = 1.0027379 d^-1`. (b) **ratio to catalog period:** if the `VSX_CROSSMATCH` match has a period, `MANUAL_REVIEW` when `P/P_vsx` is within `alias_rel_tol` of 1/2 or 2; if there is no VSX period, skip (b) and state so in `reason`. No `period_days` -> `NOT_CHECKED` (`INPUT_MISSING`).
4. `SSO_SKYBOT` — When `peak_epoch_mjd_utc` is given, cone-query IMCCE SkyBoT at the input position, epoch `peak_epoch_mjd_utc`, radius `sso_radius_arcsec`, strict `timeout_s.skybot`. Any object returned -> `WARN` (metrics: `name`, `sep_arcsec`, `vmag`); empty response -> `PASS` ("no known SSO", not "no SSO"); error/timeout/429/5xx -> `NOT_CHECKED`. No `peak_epoch_mjd_utc` -> `NOT_CHECKED` (`INPUT_MISSING`).
5. `COMPLETENESS` — `WARN` (listing `metrics.missing_fields`) if any of `amplitude_mag`, `band`, `period_days`, `peak_epoch_mjd_utc`, `survey`/`radius_arcsec` is absent, or if `amplitude_mag` is given without `band`, or if `lightcurve_csv` has fewer than `min_lightcurve_points` rows; else `PASS`. Never `FAIL` (invalid values raise at the boundary).

---

## 4. `AuditReport` JSON Schema Contract

Top-level keys (versioned via `schema_version`, e.g. `"1.0.0"`):

- `schema_version`: string
- `tool_version`: string
- `config_hash`: SHA-256 hex digest of effective configuration
- `generated_at_utc`: ISO-8601 UTC timestamp
- `offline_mode`: boolean
- `overall_severity`: worst finding severity per §3.1 order
- `input_summary`: raw and parsed coordinates, frame, epochs, survey/radius, `gaia_release`, `target` (`status`, `source_id`), provided optional fields
- `findings`: list of objects, each containing:
  - `check_id`: one of Section 3.2 IDs
  - `severity`: one of Section 3.1 severities
  - `summary`: short string
  - `reason`: string (required for `NOT_CHECKED`, `MANUAL_REVIEW`, `WARN`, `FAIL`)
  - `reason_code`: enum from §3.1 (required for `NOT_CHECKED`, else null)
  - `metrics`: object (numeric values + unit suffixes, e.g. `sep_arcsec`, `flux_ratio`)
  - `provenance`: object (`source`, `release_or_snapshot`, `query_timestamp_utc`, `cache_status`, `attempts`, `parameters`, `thresholds`); `query_timestamp_utc`/`cache_status`/`attempts` are null when no query was attempted (`INPUT_MISSING`). Timings and other volatile values are logged, never reported (reruns must be byte-identical)
- `disclaimer`: string

Schema changes follow semver: removing/renaming a key is major, adding one is minor.

---

## 5. Data Access, Caching & Resilience

- **Sources:** VizieR `B/vsx/vsx` cone query (local snapshot backend is post-MVP, TP-33), Gaia TAP (`DR3` default; `DR4` selectable only once enabled per TP-09), IMCCE SkyBoT.
- **Failure model:** adapters return `Unavailable(reason_code, reason, provenance)` instead of raising for timeouts/429/5xx/offline misses; `api` maps it to `NOT_CHECKED`.
- **No scraping:** Zero `aavso.org` HTML scraping or parsing.
- **Retry policy:** only adapters retry, via one shared helper. Timeouts, connection errors, 429 (honoring `Retry-After` if it fits the budget), and 5xx are retried up to `max_attempts.<source>` with exponential backoff from `backoff_base_s`, all within `total_budget_s.<source>`. Other 4xx and unparseable or schema-changed responses are never retried (`BAD_RESPONSE`). Exhaustion -> `Unavailable` carrying the last failure's `reason_code`; `provenance.attempts` records the count.
- **Cache & TTL policy:**
  - Cache key: source + release + query parameters in canonical form (coordinates rounded to a configured precision, sorted keys). TTL is per source (`ttl_days.<source>`).
  - Cache miss + online: fetch, store, `cache_status="FETCHED"`; fetch failure -> `NOT_CHECKED`.
  - Cache hit within TTL: serve cached, `cache_status="HIT"`.
  - Cache hit past TTL + online: refresh; on failure, serve stale with `cache_status="STALE_FALLBACK"` (finding capped per §3.1).
  - Cache hit past TTL + `--offline`: serve stale with `cache_status="STALE_OFFLINE"` (or `NOT_CHECKED`/`STALE_DISALLOWED` if `allow_stale_offline` is false).
  - Cache miss + `--offline`: `NOT_CHECKED` (`cache_status="MISS"`).

---

## 6. Outputs & Configuration

- **Outputs:** JSON `AuditReport`, terminal summary, optional Markdown snippet for VSX notes, optional `--plots` (at most two PNG files: Gaia finder chart with PSF circle; phase-folded plot only if CSV + period provided; plotting never mutates severities).
- **Configuration:** All thresholds, PSF radii, alias tolerances, TTLs, and timeouts live in declarative config (no hardcoded check cutoffs).
- **Portability & Quality Gates:** Pure Python, `pathlib`, UTF-8; CI passes on Ubuntu, Windows, and macOS; 100% golden-set severity match; zero false `FAIL`s on clean negative controls; reproducible reports for fixed inputs, config hash, and snapshots.
