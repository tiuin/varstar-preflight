# VSXlint — MVP Specification

**Status:** Locked for MVP implementation  
**Date:** December 2026  
**Tool name:** VSXlint (`vsxlint`)

This document is the single source of truth for the VSXlint Minimum Viable Product.  
All implementation decisions for the MVP must conform to this specification.

---

## 1. Goal

Provide a reliable, local, scriptable pre-submission audit for candidates intended for the AAVSO Variable Star Index (VSX). The tool focuses on preventable physical and procedural errors that commonly cause moderator rejections or bounce-backs.

VSXlint assists preparation only. It does **not** approve submissions, claim discoveries, or replace human judgment.

---

## 2. Core Requirements

### 2.1 Interfaces

- **Primary interface:** Command-line tool `vsxlint`
- **Secondary interface:** Importable Python library
  - Core entry point: `vsxlint.audit(...) -> AuditReport`
- The CLI must be a thin wrapper over the library API.
- Future front-ends (e.g. local web UI) must be able to reuse the same library without refactoring core logic.

### 2.2 Inputs

**Required**
- Sky position (`ra`, `dec`) in decimal degrees or sexagesimal.
  - Default frame and epoch: **ICRS / J2000.0** (matching standard VSX reference coordinates).
  - If the user supplies an explicit `epoch` or `frame`, it overrides the default and must be recorded in provenance.

**Optional**
- Candidate period (`period`, in days)
- Variability amplitude (`amplitude`, in magnitudes)
- Photometry survey name (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`) or custom radius in arcseconds (`radius_arcsec`)
- Peak-brightness epoch (`peak_epoch`, in **MJD UTC** or **JD UTC**) for Solar System object check
- Light-curve data (CSV) with documented time column (`MJD` or `JD`, assumed UTC unless specified) for optional phase plot
- Gaia catalog release selector (`gaia_release`, default `DR3`; optional `DR4` when TAP endpoint is available)
- Offline mode flag (`offline=True` / `--offline`)

### 2.3 Outputs & `AuditReport` Contract

- Machine-readable `AuditReport` using a versioned JSON schema
- Human-readable terminal summary
- Optional Markdown snippet suitable for pasting into VSX submission notes
- Optional diagnostic plots (maximum of two PNG files, enabled only with `--plots`)

**Required top-level JSON fields:**
- `schema_version` (semver string, e.g. `"1.0.0"`)
- `vsxlint_version` (string)
- `config_hash` (SHA-256 hex digest of the active configuration)
- `input` (normalized target coordinates, frame, epoch, and optional parameters)
- `summary` (counts by severity and disclaimer text)
- `checks` (array of check result objects)
- `provenance` (catalog identifiers, releases/snapshot dates, query timestamps in ISO-8601 UTC, cache status)

**Every check result object must include:**
- `check_id` (stable snake_case identifier, e.g. `vsx_crossmatch`, `psf_blend`, `period_alias`, `sso_skybot`, `submission_completeness`)
- `severity`: `PASS` | `WARN` | `FAIL` | `MANUAL_REVIEW` | `NOT_CHECKED`
- `message` (concise human-readable explanation)
- `metrics` (object of numeric/structured values where applicable)
- `provenance` (catalog, release/version, query timestamp, parameters, thresholds used, cache hit/stale indicator)

### 2.4 Severity Policy

| Severity         | Meaning                                            |
|------------------|----------------------------------------------------|
| `PASS`           | Check completed with no issues detected            |
| `WARN`           | Potential issue; human attention recommended       |
| `FAIL`           | Clear problem that should be resolved              |
| `MANUAL_REVIEW`  | Ambiguous or complex case requiring human judgment |
| `NOT_CHECKED`    | Check could not be performed (missing data/service)|

**Rules**
- Prefer `MANUAL_REVIEW` or `WARN` over false `PASS`
- Never claim discovery or submission readiness
- Explicit disclaimers are required in all human-readable output

---

## 3. MVP Automated Checks

### 3.1 Epoch-Propagated VSX Cross-Match (`vsx_crossmatch`)

- Query Gaia (`DR3` default, `DR4` selectable) for position and proper motion ($\mu_{\alpha^*}, \mu_\delta$)
- Propagate Gaia astrometry to **J2000.0** (VSX reference frame) and to the target survey's mean epoch (when known)
- Cross-match against VSX (VizieR `B/vsx/vsx` or local snapshot) using the propagated position
- Flag existing entries within a configurable angular tolerance (`arcsec`)
- High proper-motion objects must be handled correctly

### 3.2 Survey-Specific PSF Blend / Flux Contamination (`psf_blend`)

- Accept a survey name (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`) or a custom radius in arcseconds
- Query Gaia neighbors within the effective PSF / aperture radius of the survey
- Compute flux contamination as the neighbor-to-target flux ratio $F_{\text{neighbor}} / F_{\text{target}}$ (derived from Gaia $G$ magnitudes, alongside $\Delta\text{mag}$) relative to the reported variability amplitude
- Emit `WARN` or `FAIL` when contamination crosses configured thresholds and could mimic or significantly dilute the observed signal

### 3.3 Period-Aliasing Hygiene (`period_alias`)

When a period $P$ (days) is supplied:
- Check proximity to the 1-day sidereal alias ($|1/P \pm 1|$)
- Check half-period ($P/2$) and double-period ($2P$)
- Check proximity to the lunar synodic period (~29.53 days)
- Flag matches within configured relative tolerances as `MANUAL_REVIEW` or `WARN`

### 3.4 Solar System Object (SSO) Check (`sso_skybot`)

When a peak-brightness epoch (`MJD UTC` or `JD UTC`) is supplied:
- Query IMCCE SkyBoT for known asteroids/minor planets at that position and time
- On timeout, network failure, or service error → return `NOT_CHECKED` (never silent `PASS`)

### 3.5 Submission Completeness Checklist (`submission_completeness`)

Validate presence and basic formatting of:
- Coordinates (`ra`, `dec`, frame/epoch)
- Epoch information (when required by the submitted evidence)
- Magnitude band and variability amplitude
- Minimum supporting evidence indicators (at least one of: light-curve CSV, candidate period, or survey photometry reference)

---

## 4. Explicitly Out of Scope (MVP)

The following are **not** part of the MVP:

- Automated variability classification
- Authoritative period finding or period-search algorithms
- Direct submission to AAVSO VSX
- Full literature search (ADS, Simbad full-text, etc.)
- Graphical user interface (GUI)
- Hosted web service
- Real-time alert-stream ingestion
- More than two types of diagnostic plots

---

## 5. Data Sources & Resilience

| Source              | Usage                                | Notes                                            |
|---------------------|--------------------------------------|--------------------------------------------------|
| VizieR `B/vsx/vsx`  | VSX catalog                          | Prefer local snapshot when available             |
| Gaia DR3 (def.)/DR4 | Astrometry, proper motion, neighbors | Via astroquery / TAP; release selectable         |
| IMCCE SkyBoT        | Minor planet / SSO check             | Strict timeout; `NOT_CHECKED` on failure         |

**Mandatory rules**
- No scraping of `aavso.org` HTML
- Local disk cache with configurable TTL is required
- **Offline & stale-cache behavior:** When `--offline` is enabled or a network call fails:
  - A valid (non-expired) cache hit is used normally.
  - A stale (expired) cache hit may be used if allowed by config, and **must** emit a provenance flag (`cache_status: "stale"`) plus a `WARN` note.
  - If no cache entry exists, affected checks must return `NOT_CHECKED` (never silent `PASS`).
- Catalog versions, query parameters, and timestamps must appear in provenance

---

## 6. Packaging & Platform Requirements

- Pure Python implementation
- Strictly platform-independent code (`pathlib`, no shell assumptions)
- Packaging via modern `pyproject.toml`
- Installable with `pip` and `conda` / `mamba` / `pixi`
- Continuous Integration must pass on Ubuntu, Windows, and macOS

---

## 7. Quality Gates for MVP Completion

The MVP may be considered complete only when all of the following are true:

- All golden-test cases pass (see `TESTING.md`)
- High proper-motion and blend cases are correctly detected
- Clean negative controls produce zero false `FAIL` results
- No web scraping is used
- Reports are reproducible for identical inputs and catalog versions
- Clear disclaimers are present in all human-readable output
- Documentation is sufficient for a new user to run an audit successfully

---

## 8. Configuration

Thresholds must be externalized in a declarative configuration file (e.g. `config.toml`) so they can be updated without changing core code:
- VSX cross-match angular tolerances (`arcsec`)
- Survey PSF/aperture radii (`arcsec`)
- Flux-contamination ratio thresholds ($F_{\text{neighbor}} / F_{\text{target}}$) for `WARN` and `FAIL`
- Period-alias proximity tolerances (fractional / frequency space)
- SkyBoT query timeout (`seconds`) and search radius (`arcsec`)
- Cache TTL (`days`) and stale-cache policy

---

## 9. Versioning & Provenance

Every `AuditReport` must record:

- `schema_version`
- `vsxlint_version`
- `config_hash` (or version)
- Catalog identifiers and versions / snapshot dates
- Query timestamps (ISO-8601 UTC) and cache status

---

**End of Specification**
