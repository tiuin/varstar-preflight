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
- **Optional:** `coord_epoch_mjd_utc` (defaults to `51544.0` / J2000.0), `period_days`, `amplitude_mag`, `band`, `survey` (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`) or `radius_arcsec`, `peak_epoch_mjd_utc`, `lightcurve_csv` (for optional phase plot), `offline` (boolean).

### 2.2 Normalization & Validation Rules
- Normalize coordinates to **ICRS** at J2000.0 unless an explicit input epoch/frame is provided; record both raw and normalized values in provenance.
- Time scales: **MJD-UTC** for epochs and light-curve timestamps unless explicitly converted and tagged.
- Reject `NaN`/`inf`, out-of-range coordinates, or non-positive periods/radii/apertures at the boundary with `ValueError`.

---

## 3. Checks & Severity Contract

### 3.1 Severities
`PASS` | `WARN` | `FAIL` | `MANUAL_REVIEW` | `NOT_CHECKED`

- Prefer `MANUAL_REVIEW`, `WARN`, or `NOT_CHECKED` over silent `PASS`.
- Missing optional inputs, timeouts, HTTP 429/5xx, or `--offline` cache misses must emit `NOT_CHECKED` with reason and provenance.

### 3.2 Canonical Check IDs
1. `VSX_CROSSMATCH` — Query Gaia catalog release (`DR3`/`DR4` selectable) for position & proper motion; propagate to J2000.0 and survey epoch; cross-match VSX (`B/vsx/vsx` or local snapshot); flag high-PM duplicates.
2. `PSF_CONTAMINATION` — Query Gaia neighbors within survey PSF radius or `radius_arcsec`; compute neighbor-to-target flux ratio $F_{\text{neighbor}}/F_{\text{target}}$ (and $\Delta\text{mag}$); emit `WARN`/`FAIL` per config thresholds.
3. `PERIOD_ALIAS` — When `period_days` is given, check proximity to $P/2$, $2P$, 1-day sidereal alias, and lunar synodic (~29.53 d); emit `WARN` or `MANUAL_REVIEW`.
4. `SSO_SKYBOT` — When `peak_epoch_mjd_utc` is given, query IMCCE SkyBoT with strict timeout; return `NOT_CHECKED` on error/timeout.
5. `COMPLETENESS` — Validate presence/formatting of coordinates, epoch, magnitude band/amplitude, and supporting evidence indicators.

---

## 4. `AuditReport` JSON Schema Contract

Top-level keys (versioned via `schema_version`, e.g. `"1.0.0"`):

- `schema_version`: string
- `tool_version`: string
- `config_hash`: SHA-256 hex digest of effective configuration
- `generated_at_utc`: ISO-8601 UTC timestamp
- `offline_mode`: boolean
- `input_summary`: normalized coordinates, frame, epochs, survey/radius, provided optional fields
- `findings`: list of objects, each containing:
  - `check_id`: one of Section 3.2 IDs
  - `severity`: one of Section 3.1 severities
  - `summary`: short string
  - `reason`: string (required for `NOT_CHECKED`, `MANUAL_REVIEW`, `WARN`, `FAIL`)
  - `metrics`: object (numeric values + unit suffixes, e.g. `sep_arcsec`, `flux_ratio`)
  - `provenance`: object (`source`, `release_or_snapshot`, `query_timestamp_utc`, `cache_status`, `parameters`, `thresholds`)
- `disclaimer`: string

---

## 5. Data Access, Caching & Resilience

- **Sources:** VizieR `B/vsx/vsx` (local snapshot preferred), Gaia TAP (`DR3`/`DR4` explicit selector), IMCCE SkyBoT.
- **No scraping:** Zero `aavso.org` HTML scraping or parsing.
- **Cache & TTL policy:**
  - Cache hit within TTL: serve cached, `cache_status="HIT"`.
  - Cache hit past TTL + online: refresh; on failure, serve stale with `cache_status="STALE_FALLBACK"` and `WARN`/provenance flag.
  - Cache hit past TTL + `--offline`: serve stale with `cache_status="STALE_OFFLINE"` (or fail closed to `NOT_CHECKED` if config disallows stale data).
  - Cache miss + `--offline`: `NOT_CHECKED` (`cache_status="MISS"`).

---

## 6. Outputs & Configuration

- **Outputs:** JSON `AuditReport`, terminal summary, optional Markdown snippet for VSX notes, optional `--plots` (at most two PNG files: Gaia finder chart with PSF circle; phase-folded plot only if CSV + period provided; plotting never mutates severities).
- **Configuration:** All thresholds, PSF radii, alias tolerances, TTLs, and timeouts live in declarative config (no hardcoded check cutoffs).
- **Portability & Quality Gates:** Pure Python, `pathlib`, UTF-8; CI passes on Ubuntu, Windows, and macOS; 100% golden-set severity match; zero false `FAIL`s on clean negative controls; reproducible reports for fixed inputs, config hash, and snapshots.
