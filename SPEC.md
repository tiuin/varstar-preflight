# varstar-preflight — MVP Specification

**Status:** Locked for MVP implementation  
**Date:** December 2026  
**Tool name:** varstar-preflight (distribution and command `varstar-preflight`, import package `varstar_preflight`).

Single source of truth for varstar-preflight MVP behavior, contracts, and boundaries. Implementation and tests must conform to this specification.

---

## 1. Scope & Interfaces

varstar-preflight checks a variable-star candidate before it is submitted to VSX. It is assistance only.

### 1.1 Interfaces

- **CLI (primary):** `varstar-preflight`, a thin wrapper over the library with no check logic or catalog I/O.
- **Library:** `varstar_preflight.audit()`, which returns an `AuditReport` (§4):

```python
audit(ra, dec, *, <§2.1 fields>, config=None, now=None, services=None) -> AuditReport
```

| Argument | Meaning | If left `None` |
|----------|---------|----------------|
| §2.1 fields | The candidate and the run options | "Not given": the field's default applies, and it is absent from `provided_fields` |
| `config` | A configuration override file (§6) | The packaged defaults |
| `now` (library only) | The current time, as a UTC datetime | The system clock |
| `services` (library only) | Where catalog data comes from: a `DataServices` implementation | The packaged adapters, over the user's cache directory and the §5 service limits. They reach the network only when `offline` is false |

Invalid input or config raises `ValueError`.

### 1.2 Read-only, never submits (TP-55)

This is permanent, not an MVP limit. varstar-preflight is a checker:

- It never submits, uploads or registers anything with VSX or any other service.
- It never logs in or handles credentials.
- It never acts for the user on any website. Submitting is always the user's own action, through VSX's own interface.

**Network traffic** is only catalog queries (position, radius, epoch) to the read-only endpoints of §5: VizieR and its mirrors, Gaia at ESA and its mirrors, and SkyBoT at IMCCE/LTE. The one network component refuses any other host, plain HTTP, and redirects that leave those hosts.

Adding a host is a SPEC change, and a submission service is never one.

### 1.3 Non-goals (MVP)

- Automated variability classification
- Authoritative period finding
- Full literature search
- Hosted web service
- GUI
- Real-time alert ingestion
- Plots (OPTIONAL future work, BACKLOG TP-23, TP-24, TP-25, TP-49)

### 1.4 Versioning

Versions follow [Semantic Versioning 2.0.0](https://semver.org/) (`MAJOR.MINOR.PATCH`) as closely as each versioned thing allows:

| Part | Raised for |
|------|------------|
| Major | A change that can break a user of the versioned thing |
| Minor | A backward-compatible addition |
| Patch | A fix that changes no contract |

Each of these has its own version or identifier:

| Thing | Identified by |
|-------|---------------|
| The tool: package, CLI and library | Package version (semver) |
| Input and report JSON Schemas | `schema_version` (semver, §4.6) |
| Requirements-profile TOML format | `format_version` (semver, §4.6) |
| A requirements profile | Its date, not semver (§3.2 #5) |
| The packaged default config | Its `config_hash`, not semver (§6) |

- **Breaking changes to the tool** include changing an exit code's meaning (§2.1), removing or renaming a flag, input field or config key, and tightening what input or config is accepted.
- **Pre-releases of the tool** are written like `1.1.0rc1`, not `1.1.0-rc.1`, because Python packaging requires PEP 440 spelling.
- **Schema files:** there is one immutable file per version. A released file is never amended; a change gets a new version.

### 1.5 Disclaimers

- Never claim discovery, approval or submission readiness.
- Every human-readable output includes an explicit disclaimer.

---

## 2. Inputs, Frames & Time Scales

### 2.1 Required & Optional Inputs
Per-field types, ranges and enums are published as [`schemas/varstar-preflight-input/<schema_version>.schema.json`](schemas/varstar-preflight-input/3.0.0.schema.json) (JSON Schema 2020-12, generated from `AuditInput`; TP-50; same version line as the report, which embeds the input). This section defines what the fields mean and the rules across fields, which the schema cannot express.

- **Required:** `ra`, `dec`: the sky position in J2000/ICRS, as decimal degrees or sexagesimal (§2.2).
- **Optional:** everything in the tables below. Text fields (`*_band`, `variability_type`, `survey_id`, each reference) must not be blank.
- **Any broken rule below raises `ValueError`.**

#### Position and magnitudes

| Field | Meaning | Rules |
|-------|---------|-------|
| `coord_epoch_mjd_utc` | Epoch at which the position is valid | A plausible MJD (§2.2). Default `51544.5`, i.e. J2000.0 = JD 2451545.0 TT; the ~64 s TT-UTC offset is ignored |
| `max_mag` | Range form: magnitude at maximum light (the brightest, numerically smallest) | `max_mag < min_mag` |
| `min_mag` | Range form: magnitude at minimum light | |
| `range_band` | Range form: passband of both | |
| `mean_mag` | Mean form: a catalogue magnitude (e.g. V), taken as the mean | |
| `mean_band` | Mean form: passband of `mean_mag` | |
| `amplitude_mag` | Mean form: observed peak-to-peak amplitude | > 0 |
| `amplitude_band` | Mean form: passband of `amplitude_mag` | May differ from `mean_band` |

The magnitude range is given in **one of the two forms** ([VSX guidelines](https://vsx.aavso.org/index.php?view=about.notice) IV.c), range or mean; giving fields of both is an error.

#### Variability and times

| Field | Meaning | Rules |
|-------|---------|-------|
| `variability_type` | VSX type, e.g. `EA`, `RRAB` | Free text, never checked against the VSX type list: that needs AAVSO's written permission to use its list (BACKLOG TP-47) |
| `variability_kind` | `periodic` or `aperiodic` | Declared by the user, never inferred from `variability_type` or other inputs; no other value |
| `period_days` | Period | See §2.2 |
| `ephemeris_epoch_hjd_utc` | Epoch of a periodic candidate as VSX expects it: full Heliocentric JD on the UTC scale | At least 2400000.5 (a smaller value is a reduced date) |
| `peak_epoch_mjd_utc` | Observed time of a transient/flare peak, used for the SkyBoT query | A plausible MJD (§2.2). Distinct from `ephemeris_epoch_hjd_utc` |

**Which epoch** (VSX guidelines V.d and VSX manual): of minimum for eclipsing, rotating, ellipsoidal and RV Tau stars; of maximum for pulsating, reflection and magnetic variables.

#### Data source

| Field | Meaning | Rules |
|-------|---------|-------|
| `survey` | The survey the candidate was found in: `ASAS-SN`, `ZTF`, `ATLAS`, `TESS` | Not together with `radius_arcsec` |
| `radius_arcsec` | Blending radius for the observer's own data | Not together with `survey` |
| `survey_id` | The object's ID in that survey | |
| `references` | Bibcodes or URLs for the data and papers used | Non-empty list, no repeats |
| `lightcurve_csv` | Light curve, for the `COMPLETENESS` row count | See "Light-curve CSV" below |

#### Run options

| Field | Meaning | Rules |
|-------|---------|-------|
| `gaia_release` | `DR3` (default) or `DR4`; CLI `--gaia-release` | `DR4` is experimental while ESA is still updating it after its 2026-12-02 release: the terminal summary says so and links ESA's known-issues page (BACKLOG TP-09) |
| `offline` | Boolean, default `true`: only cached data is used and nothing is sent | Network access is opt-in, CLI `--online` (see "Network opt-in" below) |
| `config` | Keyword-only path to a TOML file; CLI `--config PATH` | Sets any subset of the §3.2 keys, layered over the packaged defaults. Unknown keys, invalid values or an unreadable file are errors. `config_hash` covers the effective (merged) configuration |
| `now` | Library-only, keyword-only UTC `datetime`, default current time | Drives cache TTL decisions and `generated_at_utc`; tests always inject it |

#### Light-curve CSV (TP-43)

Read by an adapter (`varstar_preflight.adapters.lightcurve`), like all external input, before any service is queried. Errors name the file and line.

| Column | Required | Content |
|--------|----------|---------|
| `time_mjd_utc` | yes | MJD on the UTC scale; a value that is not a plausible MJD is an error (§2.2) |
| `mag` | yes | Magnitude |
| `mag_err` | no | Blank = missing, else >= 0 |

- **Format:** UTF-8 (a byte-order mark is allowed), comma-separated, one header row, columns in any order. Header names are trimmed. Lines that are blank or start with `#` are skipped.
- **Counting:** data rows are counted in file order, unsorted and with duplicates as given.
- **Other columns** are ignored, unless they look like a time. That is an error in MVP, rather than a silent conversion or a silently ignored time. A name looks like a time when, case-blind, it is `time`, `date`, `epoch`, `t`, `jd`, `hjd`, `bjd`, `mjd` or `rjd`, alone or followed by `_` or punctuation (e.g. `time_bjd_tdb`).
- **File errors:** missing, unreadable or non-UTF-8 file.
- **Header errors:** no header; a missing, repeated or unnamed column.
- **Row errors:** a different number of fields than the header; an empty or non-numeric `time_mjd_utc` or `mag`; `NaN`/`inf` values.

#### Network opt-in

- **CLI:** network access is chosen per run and never remembered. There is no saved setting, so every run that may query a service needs `--online`.
- Each `--online` run first prints each source's `terms` from `citations.toml` and that the user is responsible for following the providers' terms (`DATA_SOURCES.md`), before anything is sent, so the opt-in is informed every time.
- **Library:** `audit()` prints nothing; library callers decide with `offline`.

#### Command line

- **Flags** are the kebab-case of the field names (`--period-days`, `--coord-epoch-mjd-utc`, `--radius-arcsec`, ...). A value of `--ra`/`--dec` may start with `-` (`--dec -45:40:40.8`).
- **Output:** `--json PATH` writes the report (UTF-8, `\n` line endings on every platform). The terminal summary goes to stdout, with short data credits, or the full ones with `--full-citations` (§6); logs and errors go to stderr (`-v` info, `-vv` debug).
- `python -m varstar_preflight` is the same command.

**Exit codes** are derived from `overall_severity`:

| Code | Meaning |
|------|---------|
| `0` | Overall `PASS`, `WARN` or `NOT_CHECKED` |
| `1` | At least one `FAIL`; takes precedence over `4` |
| `2` | Invalid input (`ValueError`, invalid flags, or an unwritable `--json` path) |
| `3` | Internal error |
| `4` | Overall `MANUAL_REVIEW` (no `FAIL`) |

Codes are part of the CLI contract: changing a meaning is a major version bump.

### 2.2 Normalization & Validation Rules
- Input coordinates are ICRS positions valid at `coord_epoch_mjd_utc`. The input carries no proper motion, so the target's motion comes from Gaia (see target resolution in §3.2) and propagation happens inside the checks, not in input parsing. Parsing only converts sexagesimal to degrees; record raw input, parsed degrees, and epoch in `input_summary`. Numbers and numeric strings are decimal degrees. Sexagesimal RA is read as hours and sexagesimal Dec as degrees, unless the string carries explicit unit markers (`h`/`d`/`m`/`s`, e.g. `123d27m21.6s`). Fields out of range (e.g. hour 24, minute or second 60) are rejected, never wrapped. RA must be in [0, 360) and Dec in [-90, 90] degrees.
- Time scales: **MJD-UTC** for epochs and light-curve timestamps unless explicitly converted and tagged. The one tagged exception is `ephemeris_epoch_hjd_utc` (HJD on the UTC scale, because that is what VSX asks for); MVP only records it and checks its presence and that it is a full JD, never converts it to or from MJD-UTC. HJD-UTC differs from BJD-TDB by up to about 70 s, which shows at the 4 decimals VSX accepts for short periods, so a BJD-TDB value must be converted by the user, not entered as HJD.
- **Plausible MJD (TP-75):** `coord_epoch_mjd_utc` and `peak_epoch_mjd_utc` must be at least 10000 (April 1886) and below 2400000.5. A larger value is a full Julian Date; a smaller one is a year or a shortened Julian Date, such as TESS's (BTJD). The error says so and gives the likely MJD where it can; nothing is converted automatically. The same holds for `time_mjd_utc` in the light curve (§2.1). A period in the wrong unit cannot be rejected, since any positive period is possible: see `PERIOD_ALIAS` (§3.2 #3).
- Reject `NaN`/`inf`, out-of-range coordinates, or non-positive periods/radii/apertures/amplitudes at the boundary with `ValueError`. Magnitudes may be negative. The amplitude a check uses is `min_mag - max_mag` (range form) or `amplitude_mag` (mean form), with its passband; either is the light as measured, i.e. including any blended flux.

---

## 3. Checks & Severity Contract

### 3.1 Severities
`PASS` | `WARN` | `FAIL` | `MANUAL_REVIEW` | `NOT_CHECKED`

- Worst-to-best order, used for `overall_severity`: `FAIL` > `MANUAL_REVIEW` > `WARN` > `NOT_CHECKED` > `PASS`. A report with any unchecked item is never overall `PASS`.
- Every audit emits exactly one finding per check ID in §3.2 (so golden `expected` maps are total).
- Prefer `MANUAL_REVIEW`, `WARN`, or `NOT_CHECKED` over silent `PASS`.
- `INPUT_MISSING` takes precedence: when an input a check needs is absent, no query is attempted for that check.
- Missing optional inputs, timeouts, HTTP 429/5xx, or offline cache misses must emit `NOT_CHECKED` with `reason`, `reason_code`, and provenance. `reason_code` is one of `INPUT_MISSING`, `TIMEOUT`, `RATE_LIMITED`, `SERVER_ERROR`, `OFFLINE_MISS`, `STALE_DISALLOWED`, `BAD_RESPONSE`; tests assert the code, never the prose.
- A finding with any `provenance.sources` record whose `cache_status` is `STALE_*` is never `PASS` (promote to `WARN`).

### 3.2 Canonical Check IDs

| # | Check | Question | Needs (besides the position) | Can end in |
|---|-------|----------|------------------------------|------------|
| 1 | `VSX_CROSSMATCH` | Is it already in VSX? | | any verdict |
| 2 | `PSF_CONTAMINATION` | Is a neighbor blending in? | `survey` or `radius_arcsec` | any verdict |
| 3 | `PERIOD_ALIAS` | Is the period an artifact? | `period_days` | all but `FAIL` |
| 4 | `SSO_SKYBOT` | Was it a known solar-system object? | `peak_epoch_mjd_utc` | `PASS`, `WARN`, `NOT_CHECKED` |
| 5 | `COMPLETENESS` | Is anything VSX asks for missing? | | `PASS`, `WARN` |
| 6 | `SURVEY_MAG_LIMITS` | Is it within the survey's useful range? | `survey`, magnitudes in one of its bands | `PASS`, `WARN`, `NOT_CHECKED` |
| 7 | `KNOWN_VARIABLES` | Is it in another variable-star catalog? | | `PASS`, `WARN`, `NOT_CHECKED` |

- **Numbers** are stable references (`SPEC 3.2 #7`), not the report order.
- **Report order:** `VSX_CROSSMATCH`, `KNOWN_VARIABLES`, `PSF_CONTAMINATION`, `PERIOD_ALIAS`, `SSO_SKYBOT`, `SURVEY_MAG_LIMITS`, `COMPLETENESS`.
- **Verdict tables** below are read top to bottom and the first matching row decides, unless the table says otherwise. The §3.1 rules apply on top: in particular, stale data caps `PASS` at `WARN`.
- **Failed query** means timeout, 429, 5xx, another service error or an offline miss. The finding is then `NOT_CHECKED` with that query's `reason_code`.

**Thresholds** are named config keys with defaults and rationale in the packaged config (TP-40): `target_match_radius_arcsec`, `target_ambiguity_arcsec`, `max_pm_mas_yr`, `target_query_radius_cap_arcsec`, `unknown_pm_note_mas_yr`, `gaia_ref_epoch_jyear.<release>`, `high_pm_mas_yr`, `vsx_search_radius_arcsec`, `vsx_track_epoch_range_jyear`, `vsx_warn_arcsec`, `vsx_fail_arcsec`, `known_variables_radius_arcsec`, `psf_radius_arcsec.<survey>`, `aperture_radius_arcsec.<survey>`, `survey_bands.<survey>`, `survey_bright_mag.<survey>`, `survey_faint_mag.<survey>`, `flux_ratio_warn`, `flux_ratio_fail`, `max_plausible_fractional_variation`, `alias_rel_tol`, `alias_agreement_factor`, `alias_multiples`, `alias_window_periods_days`, `alias_orders_k`, `sso_radius_arcsec`, `sso_comet_radius_arcsec`, `min_lightcurve_points`, `ttl_days.<source>`, `timeout_s.<source>`, `slow_retry_timeout_s.<source>`, `max_attempts.<source>`, `backoff_base_s`, `total_budget_s.<source>`, `min_request_interval_s.<service>`, `cooldown_after_rate_limit_s.<service>`, `cooldown_after_error_s.<service>`, `daily_request_budget.<service>`, `mirrors.<service>`, `allow_stale_offline`, `cache_coord_precision_deg`.

#### Target resolution (shared by checks 1, 2, 3, 7)

Decides which Gaia star the input position refers to. The outcome and `source_id` are recorded in `input_summary.target`.

**Query:** one Gaia cone around the input position. Its radius is computed, not fixed:

`target_match_radius_arcsec + (max_pm_mas_yr / 1000) * |coord_epoch - ref_epoch|` (years), capped at `target_query_radius_cap_arcsec`

- The cone covers the drift of any star moving up to `max_pm_mas_yr` (default above Barnard's Star, ~10.4″/yr).
- When the cap binds, the `reason` of the target-dependent findings states the proper motion above which a target could be missed.
- For the radius only, epochs are converted to Julian years ignoring time-scale offsets (an error of about a minute).
- Before rows exist, the radius uses `gaia_ref_epoch_jyear.<release>` from config. After the query, every propagation uses the `ref_epoch` read from each row (Julian year, TCB).

**Choosing the target**

1. Propagate every candidate with proper motion to `coord_epoch_mjd_utc` (`astropy` `apply_space_motion`, no RV). Use the parallax when it is positive; a non-positive parallax is ignored, i.e. a large distance is assumed.
2. Compare 2-parameter candidates (no proper motion) at their catalog position.
3. Order candidates by separation from the input position, then by `source_id`, so row order never matters.
4. Pick the nearest within `target_match_radius_arcsec`.

| Outcome (first match) | When | `source_id` recorded |
|-----------------------|------|----------------------|
| `UNAVAILABLE` | Gaia could not be queried or did not answer | no |
| `NONE` | Gaia answered, with no candidate within `target_match_radius_arcsec` | no |
| `AMBIGUOUS` | A second candidate lies within `target_ambiguity_arcsec` | no |
| `PM_UNKNOWN` | The nearest is a 2-parameter Gaia solution, without proper motion | yes |
| `RESOLVED` | Otherwise | yes |

- Ambiguity is judged after propagation, so a wide query cone alone never causes `AMBIGUOUS`.
- **`NONE` with a possible drifter (TP-61):** a fast star whose Gaia solution has no proper motion cannot be moved to the input epoch, so it can lie outside `target_match_radius_arcsec`. The target note in `reason` then names the nearest 2-parameter source within `target_match_radius_arcsec + (unknown_pm_note_mas_yr / 1000) * |coord_epoch - ref_epoch|` (years, the row's `ref_epoch`). This is wording only: the outcome stays `NONE`, `source_id` stays empty and no severity changes.
- `NONE`, `AMBIGUOUS`, `PM_UNKNOWN` and `UNAVAILABLE` can never yield `PASS` on checks 1 and 2. Each check's verdict table gives the result; for `UNAVAILABLE`, `PSF_CONTAMINATION` is `NOT_CHECKED`, because it needs the target's `G`.

**Proper-motion track** (used by check 1): a polyline of 17 epochs evenly spaced over `vsx_track_epoch_range_jyear`, or one vertex, at the range end, for zero proper motion. A range whose start is after its end raises `ValueError`.

#### 1. `VSX_CROSSMATCH` (TP-14)

**Is the candidate already in VSX?**

**Why a track:** VSX coordinates are in the J2000 frame (equinox), but each entry's position epoch depends on its source catalog and is not recorded in `B/vsx/vsx`. The check therefore never assumes an epoch; it compares entries with everywhere the star has been.

**Query:** one VSX cone (`B/vsx/vsx`) centred on the raw input position. Radius: `vsx_search_radius_arcsec` plus the largest distance from the input to the track (`RESOLVED`), or the distance to the Gaia catalog position (`PM_UNKNOWN`).

**Track:** for a `RESOLVED` target, positions from `apply_space_motion` over `vsx_track_epoch_range_jyear` (Julian years, TCB; default from 1990.0 to the Gaia row's `ref_epoch`). No survey-epoch propagation in MVP.

**Separations, per VSX entry**

| Separation | Measured to | Available for target |
|------------|-------------|----------------------|
| `sep_raw_arcsec` | the raw input position | any status |
| `sep_track_arcsec` | the nearest point of the track, at `best_match_epoch_jyear` | `RESOLVED`, else null |
| `sep_gaia_arcsec` | the Gaia catalog position | `PM_UNKNOWN`, else null |

- `s` is the smallest available separation of an entry. The **nearest entry** has the smallest `s` (ties by VSX OID).
- A **match** is the nearest entry when its `s <= vsx_warn_arcsec`.
- `sep_track_arcsec` is computed in the tangent plane at the target, valid because tracks span at most arcminutes.

| Situation | Verdict |
|-----------|---------|
| VSX query failed | `NOT_CHECKED` |
| `s <= vsx_fail_arcsec`, whatever the target status | `FAIL` |
| `s <= vsx_warn_arcsec`, whatever the target status | `WARN` |
| No match, target `RESOLVED` | `PASS` |
| No match, target `PM_UNKNOWN` | `WARN` |
| No match, target `NONE`, `AMBIGUOUS` or `UNAVAILABLE` | `MANUAL_REVIEW` |

**What `reason` must say**

- On a match: it is strong evidence of duplication, not proof.
- When further entries also have `s <= vsx_fail_arcsec` (a close pair, or a duplicate in VSX): the name, OID, `s` and any variability-flag note of each, nearest first (TP-66). The verdict and metrics still come from the nearest entry.
- On no match with target `NONE`: check the position given, as neither catalog has a star there (TP-77).
- On `PASS`: "no match in mirror release X". VizieR may lag live VSX, so provenance records the mirror release date.

**Metrics**

- Of the nearest entry, even when it is not a match: `sep_raw_arcsec`, `sep_track_arcsec`, `best_match_epoch_jyear`, `sep_gaia_arcsec`.
- Of the matched entry, null if none: `vsx_name`, `vsx_period_days` (read by `PERIOD_ALIAS`). A catalog period flagged as a limit or mean cycle (`<`, `>`, `(`) is reported as `vsx_period_days = null`, so `PERIOD_ALIAS` does not test aliases against it.
- `matched_only_after_propagation`: true when the matched entry has `sep_track_arcsec <= vsx_warn_arcsec` and `sep_raw_arcsec > vsx_warn_arcsec`.
- `pm_mas_yr`, and `high_pm` (`pm_mas_yr >= high_pm_mas_yr`).
- `n_vsx_entries`: the number of entries returned.

#### 2. `PSF_CONTAMINATION` (TP-15)

**Could neighboring stars blend into the photometry?**

**Needs:** `survey`, whose radius is `psf_radius_arcsec.<survey>` (each at least the companion distance in VSX guidelines V.f), or `radius_arcsec`.

**Aperture (TP-67):** only neighbors with `sep <= aperture_radius_arcsec.<survey>`, by default the companion distance in V.f, can cause `FAIL`. Farther ones, out to the radius, can cause `WARN` only: their light reaches the aperture in part. With `radius_arcsec`, the whole radius is the aperture.

**Neighbors** are Gaia sources other than the target's `source_id` with `sep <= radius` of the circle's centre:

| Target | Centre of the circle | Excluded from the neighbors |
|--------|----------------------|------------------------------|
| `RESOLVED` | the target's Gaia catalog position | the target |
| `PM_UNKNOWN` | the raw input position | the target; its `G` is used |
| `NONE`, `AMBIGUOUS` | the raw input position | nothing: every source counts, and no flux metrics are reported |

**Queries**

- The target query's rows are reused when its cone contains the circle (centre offset + radius <= query radius). Otherwise one more Gaia cone is queried at the circle.
- If the target query is `UNAVAILABLE`, no second Gaia query is made, because the target's `G` is unknown.
- Provenance holds one record per source, so it lists the query whose rows were measured. A stale target query also caps `PASS` at `WARN`.

**Calculation**

- Per neighbor: `Δm = G_neighbor - G_target` and `r = F_neighbor/F_target = 10^(-0.4 Δm)`.
- Severity uses **summed** ratios, `flux_ratio_total = Σr` over all neighbors and `flux_ratio_aperture` over those in the aperture: several faint neighbors blend as much as one bright one. This matches the ASAS-SN crowding cut (cumulative neighbor flux vs. source flux).
- The brightest neighbor has the largest `r` (ties by `source_id`).
- If an amplitude `A` is known (§2.2: `min_mag - max_mag` or `amplitude_mag`) and a neighbor exists, `required_neighbor_fractional_variation` = $(1-10^{-0.4A})(1+r_{\text{tot}})/r$ for the brightest neighbor. Here `r` is its own ratio and $r_{\text{tot}}$ the summed ratio, because the blended light includes every neighbor.

**When the check cannot run** (first matching row)

| Situation | Verdict |
|-----------|---------|
| Neither `survey` nor `radius_arcsec` | `NOT_CHECKED` (`INPUT_MISSING`) |
| Target `UNAVAILABLE` | `NOT_CHECKED`, with the target query's `reason_code` and record |
| The second Gaia query failed | `NOT_CHECKED`, with its `reason_code` |

**Otherwise** the verdict is the worst of every row that applies

| Situation | Verdict |
|-----------|---------|
| `flux_ratio_aperture >= flux_ratio_fail` | `FAIL` |
| `flux_ratio_total >= flux_ratio_warn` | `WARN` |
| `required_neighbor_fractional_variation <= max_plausible_fractional_variation` (a neighbor could produce the signal) | `WARN` |
| The target has no `G` | `MANUAL_REVIEW` |
| Any neighbor in the radius has no `G` (its flux is unknown, not zero) | `MANUAL_REVIEW` |
| Target `PM_UNKNOWN`, `NONE` or `AMBIGUOUS` | `MANUAL_REVIEW` |
| None of the above, including no neighbors | `PASS` |

When some neighbor's `G` is missing, the known neighbors' sums are lower bounds and still set `WARN`/`FAIL`, so a known `FAIL` stays `FAIL`.

**Metrics**

| Metric | No neighbors | Some `G` missing |
|--------|---------------|------------------|
| `n_neighbors` | 0 | the count |
| `flux_ratio_total`, `flux_ratio_aperture` | 0 | null |
| `flux_ratio_brightest`, `delta_mag_brightest` | null | null |
| `required_neighbor_fractional_variation` | null | null |

**What `reason` must say:** that blending also dilutes the measured amplitude, and any mismatch between Gaia `G` and the amplitude's passband.

**Stated approximations (MVP)**

- Target and neighbors are compared at the same Gaia `ref_epoch`, so nothing is propagated; neighbor motion between `ref_epoch` and the survey epochs is ignored.
- Gaia `G` is used whatever the amplitude's passband.
- Neighbors are counted by a top-hat radius, not a PSF profile.
- Gaia mean fluxes stand in for fluxes at maximum light.

#### 3. `PERIOD_ALIAS`

**Is the period a sampling artifact, or an alias of the catalog period?**

**Needs:** `period_days` (`P`). A period cannot be an alias of itself, so each of the two tests has its own reference.

**Shared definitions**

- **Windows `T`:** `alias_window_periods_days` (default: sidereal day 0.99726957 d, lunar synodic month 29.530589 d).
- **Window aliases:** one shared helper works in frequency space: the aliases of frequency `f` are `|f ± k/T|` (a negative frequency is observed as its absolute value), for `k` in `alias_orders_k` (default `[1]`). Periods are derived only for reporting. An alias frequency of zero yields no candidate (never `inf`).
- **Tolerance:** `alias_rel_tol` is relative on period, equal to first order to the same relative tolerance on frequency (`|ΔP/P| = |Δf/f|`). The physically exact tolerance depends on the observing baseline (`δf ≈ 1/T_baseline`); MVP does not use it (stated simplification).

**Test (a), trap values:** is `P` within `alias_rel_tol` of `m*T`, for `m` in `alias_multiples` (default 1/2, 1, 2)?

**Test (b), relation to the catalog period:** uses the period `P_vsx` of the entry matched by `VSX_CROSSMATCH`. Is `P/P_vsx` within `alias_rel_tol` of 1/2 or 2, or `P` within `alias_rel_tol` of a window alias `1/|1/P_vsx ± k/T|`? A window alias does not count when `P` is the same period, as defined next.

**Same period:** the relative difference between `P` and `P_vsx`, times `alias_agreement_factor` (default 10), is at most the relative difference between `P` and the nearest window alias. This matters for periods below about 3.5 hours, whose lunar aliases all lie within `alias_rel_tol` of the period itself.

The verdict is the worst of (a) and (b) in §3.1 order, then capped per the stale rule.

| Test | Situation | Verdict | `catalog_test` |
|------|-----------|---------|----------------|
| both | No `period_days` | `NOT_CHECKED` (`INPUT_MISSING`) | |
| (a) | Near a trap value | `WARN` | |
| (a) | Otherwise | `PASS` | |
| (b) | `VSX_CROSSMATCH` is `NOT_CHECKED` | `NOT_CHECKED`, same `reason_code` | `NOT_CHECKED` |
| (b) | VSX answered with no match, or the match has no period | skipped; `reason` states that aliases of a catalog period could not be checked | `NO_CATALOG_PERIOD` |
| (b) | Related to `P_vsx` | `MANUAL_REVIEW` | `RUN` |
| (b) | `P/P_vsx` within `alias_rel_tol` of 24 or 1440, and no other relation | `WARN`; `reason` asks whether `P` was given in hours or minutes (TP-75) | `RUN` |
| (b) | Not related to `P_vsx` | `PASS`; `reason` gives `P_vsx` and says whether `P` agrees with it | `RUN` |

If `P` agrees with `P_vsx` within `alias_rel_tol` but not closely enough to be the same period, and a window alias is also within `alias_rel_tol`, the verdict is `MANUAL_REVIEW` and `reason` says that the two cannot be told apart.

"No catalog period" and "catalog unavailable" are different outcomes. Provenance lists the VSX source record(s) that (b) relied on.

**Metrics**

- `period_days`, `vsx_period_days`, `catalog_test`.
- `trap_hits`: records `{window_period_days, multiple}`.
- `alias_candidates`: candidate true periods `1/|1/P ± k/T|` for every window, as records `{window_period_days, k, period_days}` (`k` signed).
- `vsx_relation`: `HALF`, `DOUBLE`, `WINDOW_ALIAS`, `HOURS`, `MINUTES`, or null.

#### 4. `SSO_SKYBOT` (TP-17)

**Was a known solar-system object there at the peak?**

**Needs:** `peak_epoch_mjd_utc`.

**Query:** IMCCE SkyBoT cone at the input position and epoch `peak_epoch_mjd_utc`, strict `timeout_s.skybot`. Radius: the larger of `sso_radius_arcsec` and `sso_comet_radius_arcsec`.

**Radius cut (TP-68):** a comet counts within that whole cone, because SkyBoT can misplace one by arcminutes. Any other object counts only within `sso_radius_arcsec`; farther ones are left out of the report.

| Situation | Verdict |
|-----------|---------|
| No `peak_epoch_mjd_utc` | `NOT_CHECKED` (`INPUT_MISSING`) |
| Query failed | `NOT_CHECKED` |
| Any object that counts | `WARN` |
| Only objects too faint to matter | `PASS`; `reason` names them |
| No object within its radius | `PASS`: "no known SSO", not "no SSO" |
| `PASS` from a stale cached answer | `WARN` instead |

- **Too faint to matter (TP-64):** with a `survey` given, an object whose predicted V magnitude is fainter than `survey_faint_mag.<survey> - 2.5 log10(flux_ratio_warn)` does not count. It has less than `flux_ratio_warn` (at most 1 here) of the flux of the faintest star the survey is useful for. With the defaults this is 2.5 mag beyond the survey's faint limit; the difference between V and the survey's band is ignored.
- **Comets always count**, whatever their predicted magnitude: an outburst can make one far brighter than predicted.
- Every other object within its radius counts, including one without a magnitude, and all of them when no `survey` is given.
- **What `reason` must say:** on a `PASS`, and when a comet beyond `sso_radius_arcsec` counts, that SkyBoT can misplace comets, and to check with JPL's Small-Body Identification Tool.
- `sep_arcsec` is recomputed from the returned position.
- A numbered object is named `(<number>) <name>`; a comet by its full designation, e.g. `62P/Tsuchinshan`.
- SkyBoT covers asteroids, planets, their moons, and comets. Glare from a bright planet beyond `sso_radius_arcsec` is not detected.
- **Stated simplifications:** positions are geocentric, so an object closer than about 0.3 au can appear more than 30″ away for a ground observer; and SkyBoT's position is taken as given, although a comet can be off by more than `sso_comet_radius_arcsec`. Either can turn a real object into a `PASS`.

**Metrics:** `objects`, every object within its radius, too faint or not, as records `{name, sep_arcsec, vmag}` sorted by `sep_arcsec`, ties by name. `vmag` is null when SkyBoT gives none, which for a comet it writes as 0.0.

#### 5. `COMPLETENESS`

**Does the submission have what VSX asks for?** Checked against the **requirements profile `requirements-2026-12-19`.**

**The profile**

- VSX publishes no versioned submission schema, so varstar-preflight versions its own reading of what a submission needs. The requirement list carries this ID, and every `COMPLETENESS` finding records it in `provenance.thresholds.requirements_profile`.
- The rules themselves (which fields, under which condition, with guideline section references) live only in the packaged file [`src/varstar_preflight/profiles/<id>.toml`](src/varstar_preflight/profiles/requirements-2026-12-19.toml); this SPEC does not restate them.
- Any change to the list changes the ID. Released profiles are never edited: a new reading is a new file and ID, and tests pin reviewed profiles by SHA-256.
- **Sources**, checked 2026-12-19 and recorded in `DATA_SOURCES.md`: the [VSX submission guidelines](https://vsx.aavso.org/index.php?view=about.notice) ("VSX guidelines" in this SPEC; section numbers refer to it), the [VSX FAQ](https://vsx.aavso.org/index.php?view=about.faq) and the [VSX manual](https://vsx.aavso.org/_images/Manual.pdf).
- **Review:** the maintainer reviewed this reading against the pages on 2026-12-23 (TP-03), which dropped its `-draft` suffix.
- VSX 2.0 (announced for 2027 in the [VSX blog post of 2026-11-24](https://aavso.org/blog/ai-and-vsx/), with mandatory fields and automated checks) will need a new profile.

**When a rule applies:** always, only for a declared `variability_kind`, or only when a given input is present.

- Required fields depend on the user-declared `variability_kind`, never on which other inputs happen to be present. If it is absent, kind-specific fields are not evaluated (no kind is guessed).
- Fields not required for the declared kind never cause `WARN`.
- `survey`/`radius_arcsec` and `peak_epoch_mjd_utc` are not VSX fields (they feed `PSF_CONTAMINATION` and `SSO_SKYBOT`) and are never required here.

**Pseudo-field `magnitude_range`:** one complete magnitude-range form. When no magnitude field is given it is reported as `magnitude_range`; otherwise the missing fields of the form begun are listed.

**Pseudo-field `survey_reference`** (guidelines IX): `references` include what the declared `survey`'s own pages ask publications using its data to cite.

- The profile's `survey_references` give, per survey, the page, the date it was read, and groups of bibcodes or DOIs.
- A group is matched when any reference contains one of its identifiers, ignoring case, so ADS and doi.org URLs count.
- Unmatched groups are listed in `metrics.missing_survey_references` and named in `reason` with the page.
- When `references` is absent altogether, `reason` suggests the survey's references.
- A survey without an entry (TESS: its archive asks for an acknowledgement, not a paper) is not checked this way.

| Situation | Verdict |
|-----------|---------|
| Any required field is absent | `WARN` |
| `lightcurve_csv` has fewer than `min_lightcurve_points` rows | `WARN` |
| Otherwise | `PASS` |

Never `FAIL`: invalid values raise at the boundary.

**Metrics**

- `missing_fields`: sorted.
- `missing_survey_references`: see above.
- `variability_kind`: as declared, null if absent.
- `lightcurve_rows`: the light curve's row count, null without `lightcurve_csv`.
- `unchecked_requirements`: what varstar-preflight cannot check from its inputs (the profile's `unchecked` list). Listed in every finding and named in `reason`, so a `PASS` never reads as "everything checked".

#### 6. `SURVEY_MAG_LIMITS` (TP-46)

**Is the star within the survey's useful magnitude range?**

**Why:** VSX guidelines V.e: "Always use data from surveys within their useful magnitude limits: too bright data will be saturated and too faint data will be too scattery."

**Needs:** `survey`, and magnitudes in one of its bands.

**Limits, per survey:** the bands they apply to (`survey_bands.<survey>`, VSX band names) and the useful range, `survey_bright_mag.<survey>` to `survey_faint_mag.<survey>`, inclusive. `survey_bright_mag` must be smaller than `survey_faint_mag`. Defaults, from the V.e table:

| Survey | Bands | Useful range (mag) |
|--------|-------|--------------------|
| ASAS-SN | V | 10-16.5 |
| ATLAS | c/o | 11-18 |
| ZTF | g/r | 13-21 |
| TESS | | 2-15 (V.e adds that selected TESS objects go down to 19th mag) |

**The candidate's span**

- Range form: `max_mag` to `min_mag`.
- Mean form: `mean_mag ± amplitude_mag / 2` when `amplitude_band` equals `mean_band`, else `mean_mag` alone (no amplitude, no amplitude band, or another band). `reason` then says that only the mean was checked, and why.

| Situation | Verdict |
|-----------|---------|
| No `survey` (the limits are for survey data, not the observer's own) | `NOT_CHECKED` (`INPUT_MISSING`) |
| Neither `max_mag`, `min_mag` and `range_band`, nor `mean_mag` and `mean_band`, are given | `NOT_CHECKED` (`INPUT_MISSING`) |
| The span's band is not one of the survey's bands (no conversion is attempted) | `NOT_CHECKED` (`INPUT_MISSING`) |
| Any of the span is brighter than the bright limit (saturation) | `WARN` |
| Any of the span is fainter than the faint limit (scatter) | `WARN` |
| Otherwise | `PASS` |

Never `FAIL`.

**Metrics:** `survey`, `band`, `magnitude_form` (`range` or `mean`), `brightest_mag`, `faintest_mag`, `too_bright`, `too_faint`. Provenance: thresholds are the survey's three keys; no sources.

#### 7. `KNOWN_VARIABLES` (TP-45)

**Is the candidate already in another variable-star catalog?**

**Why:** VSX guidelines I and III.c: VSX is not complete, so the candidate may already be published elsewhere.

**Query:** one VizieR cone covering four catalogs, each used because its licence was confirmed (`DATA_SOURCES.md`):

| Catalog | VizieR table |
|---------|--------------|
| Gaia DR3 variability classifications | `I/358/vclassre` |
| ZTF periodic variables | `J/ApJS/249/18/table2` |
| ATLAS variables | `J/AJ/156/241/table4` |
| ASAS-SN variables | `II/366/catv2021` |

- **Centre:** the target's Gaia catalog position when target resolution gave a target (`RESOLVED`, `PM_UNKNOWN`), otherwise the raw input position; `reason` names the centre. Nothing is propagated: the catalogs' epochs, 2015-2019, are near Gaia's 2016.
- **Radius:** `known_variables_radius_arcsec`. No second cut.
- **Positions** are VizieR's computed `_RAJ2000`/`_DEJ2000`.
- **Doubtful entries (TP-69):** an ATLAS entry of class `dubious` ("star might not be a real variable"; over 90% of that catalog) does not count. `reason` names it, and it stays in the metrics.
- **Merging:** entries with the same catalog identifier are merged. Gaia lists a source once per classifier; their classes are joined with `/`.

| Situation | Verdict |
|-----------|---------|
| Query failed | `NOT_CHECKED` |
| Any entry that counts | `WARN` |
| No entry, or only doubtful ones | `PASS` |
| No entry that counts, from a stale cached answer | `WARN` instead of `PASS` |

**What `reason` must say**

- On an entry: if it is this star, it is already published, so cite the catalog, compare type and period, and check VSX does not list it under another name.
- Always (`PASS`, `WARN`, `NOT_CHECKED`): SIMBAD and the wider literature were not searched (SIMBAD is future work, BACKLOG TP-45).

**Metrics**

- `n_entries`: all entries, doubtful ones included.
- `entries`: records `{catalog, name, sep_arcsec, variability_type, period_days}` sorted by `sep_arcsec`, then catalog, then name. `catalog` is the VizieR table. `period_days` is null where the table gives none: Gaia, and ATLAS, which gives three fits.

Provenance: the target query's record and the catalog query's.

---

## 4. `AuditReport` JSON Schema Contract

The structure is published as [`schemas/varstar-preflight-report/<schema_version>.schema.json`](schemas/varstar-preflight-report/3.0.0.schema.json) (JSON Schema 2020-12, generated from `AuditReport`; TP-50). This section adds the meaning of each key and the rules that span several fields, which are not in the schema.

The report model enforces these rules at construction, so a report that violates them cannot be built or loaded:

- one finding per check ID, in report order, and `overall_severity` is the worst of them;
- the `reason`, `reason_code` and `INPUT_MISSING` rules in §4.3;
- a finding from stale data is never `PASS` (§3.1), nor are checks 1 and 2 without a `RESOLVED` target (§3.2);
- `target.source_id` is present or absent as in §4.2;
- `offline_mode` matches the input, `provided_fields` and `sources` are sorted without repeats, and `citations` has one record per source used.

The verdict rules themselves (§3.2 thresholds) are applied by the checks and covered by tests; the model cannot detect a wrong verdict.

### 4.1 Top-level keys

| Key | Content |
|-----|---------|
| `schema_version` | String, e.g. `"3.0.0"`; versions these keys (§4.6) |
| `tool_version` | String |
| `config_hash` | SHA-256 hex digest of effective configuration |
| `generated_at_utc` | ISO-8601 UTC timestamp |
| `offline_mode` | Boolean |
| `overall_severity` | Worst finding severity per §3.1 order |
| `input_summary` | What was asked, and the target found (§4.2) |
| `findings` | List, one object per check (§4.3) |
| `citations` | List, one record per external source used (§4.4) |
| `disclaimer` | String |

### 4.2 `input_summary`

| Key | Content |
|-----|---------|
| `frame` | `"ICRS"` |
| `input` | Every audit input, with the position both as given (`ra_input`, `dec_input`) and parsed (`ra_deg`, `dec_deg`) |
| `provided_fields` | The optional inputs the user actually set (sorted) |
| `target` | `status`, and the Gaia `source_id`: required for `RESOLVED`/`PM_UNKNOWN`, absent for `NONE`/`UNAVAILABLE`. For `AMBIGUOUS` none is recorded (§3.2), though the model accepts one |

### 4.3 `findings`

| Key | Content |
|-----|---------|
| `check_id` | One of the §3.2 IDs |
| `severity` | One of the §3.1 severities |
| `summary` | Short string |
| `reason` | String; required for `NOT_CHECKED`, `MANUAL_REVIEW`, `WARN`, `FAIL` |
| `reason_code` | Enum from §3.1; required for `NOT_CHECKED`, else null. `INPUT_MISSING` implies `provenance.sources` is empty |
| `metrics` | Object, see below |
| `provenance` | Object with `thresholds` (config values the check used) and `sources`, see below |

**`metrics`**

- Keys carry unit suffixes (e.g. `sep_arcsec`, `flux_ratio`).
- Values are scalars (number, string, bool, null), lists of scalars, or lists of flat records whose values are scalars with suffixed keys. No deeper nesting.

**`provenance.sources`:** one record per external source the finding depends on, sorted by `source`.

| Key | Content |
|-----|---------|
| `source` | The source's name (§5.1) |
| `release_or_snapshot` | The data release (§5.1) |
| `host` | The host that sent the data (§5.1) |
| `query_timestamp_utc` | When the data was fetched (§5.6) |
| `cache_status` | See §5.6. `MISS` when no usable data was obtained |
| `attempts` | Requests made. With `MISS`, it tells why there is no data: 0 offline, >0 after failed fetches |
| `parameters` | The query parameters |

- A finding that depends on another finding's data (e.g. `PERIOD_ALIAS` on the VSX match) lists that source too.
- `sources` is empty when no query was attempted (`INPUT_MISSING`, or checks with no external data).
- Timings and other volatile values are logged, never reported (reruns must be byte-identical).

### 4.4 `citations`

One record per external source whose data any finding used, sorted by `source`. A `MISS` record obtained no data and is not cited.

| Key | Content |
|-----|---------|
| `source` | The source's name |
| `acknowledgment` | The credit text |
| `references` | The papers and data-service credits the provider asks to be cited, e.g. "CDS/VizieR, catalogue B/vsx" for VSX read through VizieR. For Gaia, those of the release queried (`gaia_release`) |
| `terms` | One sentence summarising, in this project's words, the provider's terms of use for its data, e.g. a non-commercial licence. The full terms and their pages are in `DATA_SOURCES.md`; it informs, it is not legal advice |
| `retrieved` | The date, `YYYY-MM-DD`, the text was read from the provider |
| `retrieved_from` | The pages or catalog records it was copied from |
| `via` | Credit asked by a service that served the source's data on the provider's behalf, e.g. CDS/VizieR or IRSA for Gaia (TP-57); empty otherwise |

- **`via` records:** `{service, acknowledgment?, references, retrieved, retrieved_from}`, one per service whose host sent the data (the records' `host`) and that asks for its own credit, sorted by service.
- **Text** comes from the packaged `citations.toml`, copied only from each provider's own pages (TP-03), never improvised. An entry not yet confirmed says so in its text and blocks release.

### 4.5 Serialization

Canonical JSON, so identical reports are byte-identical: keys sorted, 2-space indent, UTF-8, trailing newline, timestamps as ISO-8601 with `Z`.

### 4.6 Schema versions

These rules version every published format: `varstar-preflight-input`, `varstar-preflight-report` and `varstar-preflight-profile` (the requirements profile file format, §3.2 #5).

| Change | Version bump |
|--------|--------------|
| Removing or renaming a key, or tightening a rule (data valid before becomes invalid) | major |
| Adding a key | minor |
| Descriptions only, never what validates | patch |

- **Files:** `schemas/<format>/<MAJOR.MINOR.PATCH>.schema.json`, one immutable file per version. Tests pin every schema file by SHA-256, so a change to the structure needs a `schema_version` bump.
- **Published at (TP-51):** each schema's `$id` is its file in the GitHub repository, `https://raw.githubusercontent.com/tiuin/varstar-preflight/main/schemas/<format>/<version>.schema.json`. Should the repository ever move, later versions take the new address and released files keep theirs.
- **Reports do not carry `$schema`:** `schema_version` names the report schema at that address.
- **Requirements profiles themselves** are content, identified by date (`requirements-<YYYY-MM-DD>`), not by semver.

---

## 5. Data Access, Caching & Resilience

**One query, step by step**

1. Look in the cache (§5.6). A fresh entry is used and nothing is sent.
2. Offline, use a stale entry if allowed, otherwise report `NOT_CHECKED`.
3. Online, ask the hosts in `mirrors` order (§5.3), each request passing the service limits (§5.5).
4. Store a readable answer in the cache. If every host fails, serve a stale entry if there is one, otherwise report `NOT_CHECKED`.

**Two terms**

- A **source** is a dataset with its own cache, TTL, timeout and citation.
- A **service** answers queries at a set of hosts and owns their traffic limits (`config.SERVICE_OF_HOST`: `vizier`, `gaia` for the ESA Gaia archive, `irsa`, `skybot`).

One service may serve several sources (VizieR: VSX, the known-variable catalogs and a copy of Gaia DR3), and one source may be read from several services (Gaia, TP-57). Each request counts against its host's service.

**No scraping:** zero `aavso.org` HTML scraping or parsing. Use standard VO/service endpoints (VizieR, Gaia TAP, SkyBoT cone search).

### 5.1 Sources and endpoints

| Source | Data | Read from |
|--------|------|-----------|
| VSX | `B/vsx/vsx`, one cone query (local snapshot backend is post-MVP, TP-33) | VizieR |
| `known_variables` | The known-variable catalogs (§3.2 #7), in one cone query | VizieR |
| Gaia `DR3` (default) | `I/355/gaiadr3` at VizieR; `gaiadr3.gaia_source` at ESA; `gaia_dr3_source` at IRSA | VizieR, the ESA Gaia archive or IRSA |
| Gaia `DR4` (experimental) | `gaiadr4.gaia_source` | the ESA archive only |
| SkyBoT | Known solar-system objects | IMCCE |

| Service | Endpoint | Protocol |
|---------|----------|----------|
| VizieR | `https://<mirror>/viz-bin/asu-tsv` (§5.3) | ASU, tab-separated |
| ESA Gaia archive | `https://gea.esac.esa.int/tap-server/tap/sync` | TAP sync, ADQL, CSV |
| IRSA | `https://irsa.ipac.caltech.edu/TAP/sync` | TAP sync, same columns as ESA |
| SkyBoT | `https://ssp.imcce.fr/webservices/skybot/api/conesearch.php` | Cone search, plain text |

- **VizieR columns:** decimal-degree `RAJ2000`/`DEJ2000`; for Gaia, `Source`, `RA_ICRS`, `DE_ICRS` at Ep=2016.0, `pmRA`, `pmDE`, `Plx`, `Gmag`.
- **SkyBoT query:** epoch as a UTC Julian date, geocentric observer; asteroids, planets and comets. An empty cone is HTTP 204 with no body.
- **VSX entries** keep the catalog's variability flag and period flags as given; a non-positive catalog period is missing.
- **`BAD_RESPONSE`:** a response whose columns or units differ from the expected ones, or a Gaia cone with more than 20000 sources.

**What a source record says about its origin**

| Source | `release_or_snapshot` |
|--------|-----------------------|
| VSX | `vizier:B/vsx/vsx@<table version>`, the version from the response's table title (e.g. `@2026-10-18`); bare `vizier:B/vsx/vsx` when absent or when no data was obtained |
| Known variables | `vizier:I/358/vclassre+J/ApJS/249/18/table2+J/AJ/156/241/table4+II/366/catv2021` (published catalogs carry no version) |
| Gaia | `gaia<release>`, e.g. `gaiadr3` |
| SkyBoT | `skybot` (the service publishes no version) |

`host` names the host that sent the data (e.g. `vizier.cfa.harvard.edu`), since mirrors may lag each other (VizieR) or round values differently (Gaia, TP-57).

- It is the host the answer was fetched from, kept with the cache entry. For entries stored without one, it is read from a VizieR answer's server line when that names a known host (TAP answers do not name their host).
- It is `null` when no data was obtained or the host is unknown (cache entries written before hosts were recorded).

### 5.2 Failures and retries

**Failure model:** for timeouts, 429, 5xx and offline misses, adapters do not raise. They return `Unavailable(reason_code, reason, record)` with one source record, and `api` maps it to `NOT_CHECKED`. Its `reason_code` is never `INPUT_MISSING`, which means no query was made.

**Retries:** only adapters retry, via one shared helper.

| Answer | Retried | `reason_code` |
|--------|---------|---------------|
| Timeout | yes | `TIMEOUT` |
| Service cannot be reached (DNS failure, refused or reset connection) | yes | `SERVER_ERROR` |
| 5xx | yes | `SERVER_ERROR` |
| 429 | yes, honoring `Retry-After` if it fits the budget | `RATE_LIMITED` |
| Other 4xx | never | `BAD_RESPONSE` |
| Unparseable or schema-changed response | never | `BAD_RESPONSE` |
| 2xx body that is not valid text in its declared charset (default UTF-8) | never | `BAD_RESPONSE` |

- **Limits:** up to `max_attempts.<source>` attempts, with exponential backoff from `backoff_base_s`, all within `total_budget_s.<source>`.
- **When attempts run out:** `Unavailable` carries the last failure's `reason_code`; `provenance.attempts` records the count.
- **`Retry-After`** is read as seconds, or as an HTTP-date measured against the response's `Date` header (no wall clock is read). A value that does not fit the remaining budget ends the retries; an unusable one falls back to the backoff delay.

### 5.3 Mirrors (TP-56)

**Why:** to spare each service's main server, a query goes first to a well-known official mirror.

`config.KNOWN_HOSTS` lists, per kind of data (the `mirrors` keys), the main server and the official HTTPS mirrors verified to serve the same data in the same format. No others are known to qualify. In default order:

| `mirrors` key | Hosts |
|---------------|-------|
| `vizier` (VSX and the known-variable catalogs) | `vizier.cfa.harvard.edu` (CfA), `vizier.idia.ac.za` (IDIA), `vizier.cds.unistra.fr` (CDS) |
| `gaia` (TP-57) | VizieR's copy of DR3 at `vizier.cfa.harvard.edu` and `vizier.idia.ac.za`, the ESA archive `gea.esac.esa.int`, IRSA `irsa.ipac.caltech.edu` |
| `skybot` | `ssp.imcce.fr` |

**Configuration**

- `mirrors.<key>` orders a non-empty subset of that key's hosts. A host not listed for that key, or listed twice, is rejected.
- A Gaia release that no listed host has is a `ValueError`. The ESA archive is Gaia's home and the only host for DR4.
- Endpoints are fixed in code; only their order among the known mirrors is configurable. Hosts change only with a SPEC change and a release.

**Trying hosts**

1. Hosts are tried in order within one `total_budget_s`. Each host but the last gets one attempt; the last gets the full retry policy.
2. A host that is cooling down (§5.5) is skipped without a request.
3. A host that fails, or whose answer cannot be parsed, is cooled down and the next host is asked.
4. **Slow host (TP-70):** when every host fails, the first one whose single attempt timed out is asked once more, waiting up to `slow_retry_timeout_s.<source>` (at least `timeout_s.<source>`). This happens only while more than `timeout_s` of the budget is left. Such a host is cooled down only if this fails too, or once another host has answered. The retry passes the §5.5 limits like any request.
5. When every host still fails, the reason names each host's failure.

A host's first failure time is kept until it answers again. When every host fails and one has failed for a day or more, the reason also asks the user to report it at `https://github.com/tiuin/varstar-preflight/issues` (it may have moved or closed).

**"The same data" for Gaia** means the same sources, and values to within rounding far below Gaia's errors and any check's tolerance. VizieR and IRSA give proper motion to 0.001 mas/yr, parallax to 0.0001 mas and positions to 1e-11 degrees (checked live on 2026-12-23).

### 5.4 Polite clients

- Every request sends `User-Agent: varstar-preflight/<version> (+https://github.com/tiuin/varstar-preflight)`, with no user or machine details.
- Every request waits at least `min_request_interval_s.<service>` since the previous request to that service, sent by any varstar-preflight process of the same user (§5.5). For VSX, the known-variable catalogs and Gaia asked of a VizieR host, the service is `vizier`.

### 5.5 Service limits (TP-52)

**Why:** varstar-preflight must stay a polite client of free services however it is configured or scripted, including by a careless or hostile user.

Every request passes through limits shared by all varstar-preflight processes of the user. They are kept in a per-service state file under `<cache dir>/services/`, updated under an exclusive file lock.

| Limit | Applies per | Rule |
|-------|-------------|------|
| **Spacing** | service | Each request takes the next free slot, `min_request_interval_s.<service>` after the previous one, and waits for it. A slot further away than the query's remaining `total_budget_s` is refused |
| **Daily budget** | service | At most `daily_request_budget.<service>` requests per UTC day; cache hits do not count |
| **Cool-down** | host | A host that fails a query for good gets no requests for a while; the service's other mirrors are still asked |

**Cool-down length**

- After a 429: `cooldown_after_rate_limit_s.<service>` or the `Retry-After`, whichever is longer.
- After any other failure (another 4xx, 5xx, timeouts, unreachable, an undecodable or unparseable answer): `cooldown_after_error_s.<service>`.

**When a limit refuses a request**, it is not sent. The query is `Unavailable` with `RATE_LIMITED` (stale cache data, if any, is served as `STALE_FALLBACK`) and the reason names the limit. If the state file cannot be read or written, or its contents are damaged (including a format this version does not know), requests are refused (fail closed). A damaged file is never overwritten: the reason names it, so the user can look at it and delete it.

**Fixed bounds** that no configuration may pass. The config is rejected with `ValueError`, never clamped:

| Setting | Bound |
|---------|-------|
| `min_request_interval_s` | >= 5 s |
| `backoff_base_s` | >= 5 s |
| `max_attempts` | <= 5 |
| `cooldown_after_rate_limit_s` | >= 600 s |
| `cooldown_after_error_s` | >= 300 s |
| `daily_request_budget` | <= 500 |
| Every configured query radius: `target_query_radius_cap_arcsec`, `vsx_search_radius_arcsec`, `known_variables_radius_arcsec`, `psf_radius_arcsec.<survey>`, `sso_radius_arcsec`, `sso_comet_radius_arcsec` | <= 600″ |

The user's `radius_arcsec` is bounded in the input schema. The bounds are constants in `varstar_preflight.config`; the defaults (stricter) are in the packaged config.

### 5.6 Cache and TTL

**Key:** source + release + query parameters in canonical form (coordinates rounded to `cache_coord_precision_deg`, sorted keys). TTL is per source (`ttl_days.<source>`).

| Cache entry | Online | Offline |
|-------------|--------|---------|
| Within TTL | Serve cached: `HIT` | Serve cached: `HIT` |
| Past TTL | Refresh: `FETCHED`; on failure, serve stale: `STALE_FALLBACK` (finding capped per §3.1) | Serve stale: `STALE_OFFLINE`; if `allow_stale_offline` is false, `NOT_CHECKED` with `STALE_DISALLOWED` |
| None | Fetch and store: `FETCHED`; on failure, `NOT_CHECKED` | `NOT_CHECKED` (`cache_status="MISS"`) |

`HIT`, `FETCHED`, `STALE_FALLBACK`, `STALE_OFFLINE` and `MISS` are `cache_status` values; `STALE_DISALLOWED` is a `reason_code`.

- `query_timestamp_utc` is when a record's data was fetched (the injected `now` at fetch time; `null` for `MISS`).
- An unparseable fetched response is `BAD_RESPONSE` and is never stored.
- A cache entry that is unreadable or no longer parses counts as absent.

**Cache location:** `$VARSTAR_PREFLIGHT_CACHE_DIR` if set (must be absolute, else `ValueError`); otherwise the per-user cache directory:

| System | Directory |
|--------|-----------|
| Windows | `%LOCALAPPDATA%\varstar-preflight\Cache` |
| macOS | `~/Library/Caches/varstar-preflight` |
| Elsewhere | `$XDG_CACHE_HOME/varstar-preflight` (default `~/.cache`) |

One UTF-8 JSON file per query; writes are atomic (temporary file, then rename).

---

## 6. Outputs & Configuration

**Outputs**

There are two, and no other report formats:

| Output | Contents |
|--------|----------|
| JSON | The full `AuditReport` (§4) |
| Terminal summary | The findings, plus the items below |

The terminal summary also states:

- **The Gaia release** used, flagged if it is experimental.
- **Network use:** that the run was offline, or that it was online and which services it sent requests to (from the provenance `attempts`).
- **Data credits (TP-71, TP-72):** by default, one short credit per source in `citations`: who made the data and the service that sent it, then that each provider's terms apply, some for non-commercial use only, and where the terms and full credits are. With `--full-citations`, the acknowledgments, references and `terms` in `citations`: a headed block per source with labelled parts, references as a list, and web addresses never broken. The JSON report always has the full texts.

**Not produced**

Anything not needed to check a candidate's accuracy before submission is OPTIONAL future work (BACKLOG "OPTIONAL"). That includes:

- **Plots** (TP-23, TP-24, TP-25, TP-49): they are aids for the submitter, not a check.
- **Remark text for the VSX form** (TP-21): it would not be part of the report.

VSX requires light curve plots with a submission (guidelines IV.d-e). varstar-preflight cannot see from its inputs whether they are included, so `light_curve_plot` is always listed in `unchecked_requirements`.

**Configuration**

All thresholds, PSF radii, alias tolerances, TTLs and timeouts live in declarative config; no check has a hardcoded cutoff. The effective configuration has two layers:

1. The packaged `default_config.toml`, which holds every key with a comment giving its rationale.
2. An optional user override file on top (`config`, §2.1).

`config_hash` identifies the result: the SHA-256 of the effective configuration as canonical JSON (sorted keys, no whitespace), so the order of keys in a file does not matter.

**Portability**

- The code is pure Python and stays portable: `pathlib` paths, UTF-8 text.
- CI and the maintainer test on Ubuntu only. Windows and macOS are untested; contributors may add them (BACKLOG TP-58).

**Quality gates**

- Every golden case gives its expected severities (100% match).
- Clean negative controls give no `FAIL`.
- The same inputs, `config_hash` and snapshots give the same report.

### 6.1 Dependencies

`pyproject.toml` is the list pip reads. This section records why each runtime dependency exists and which modules may import it. Adding, removing or changing one updates both in the same commit (AGENTS.md stop conditions).

| Package | Minimum | Why | May be imported by |
|---------|---------|-----|--------------------|
| `astropy` | 8.0 | Angle parsing, time scales, proper-motion propagation | `models`, `checks`, `api`, `adapters` |
| `pydantic` | 2.14 | Frozen, strictly validated boundary models (inputs, reports, packaged TOML) | `models`, `config`, `provenance` |

- **Versions:** each minimum is the oldest version tested. Bounds are lower only (`>=`), with no upper caps.
- **Imports** from any other module need a change to this table first. `tests/unit/test_module_boundaries.py` enforces the last column.
- **Optional features** would use extras, imported lazily. There are none now.
- **Python:** `requires-python` is currently `>=3.11`. It is the higher of the oldest CPython release still receiving security fixes and the highest floor the runtime dependencies require.
- **Dev tools:** the `dev` dependency group, installed at the exact versions in `dev-constraints.txt` so that local and CI runs are reproducible.
