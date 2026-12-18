# Project Proposal: VSXlint

> Historical document. The project was renamed **varstar-preflight** on 2026-12-19 ("VSX" is an AAVSO trademark); see `SPEC.md` for current behavior.
**(Pre-Submission Linter for AAVSO Variable Star Index)**

> Historical document, not maintained. Where it differs from `SPEC.md`, `SPEC.md` governs.

**Date:** December 2026  
**Approach:** Solo software developer, LLM-assisted
**Primary Development Environment:** Ubuntu Linux  
**Target Platforms:** Linux, Windows, macOS  
**Status:** Specification Lock (Ready for MVP Build)

---

## 1. Executive Summary

VSXlint (`vsxlint`) is a local-first, open-source command-line linter and Python library that audits candidate variable-star submissions against AAVSO Variable Star Index (VSX) quality standards before human submission.

It ingests a target's coordinates, optional candidate period/amplitude, and photometry survey source, then runs a deterministic suite of physical and catalog checks—including proper-motion epoch propagation, survey-PSF flux contamination modeling, duplicate detection, and period-alias screening. It outputs a structured, provenance-stamped report (`JSON` + human-readable terminal/Markdown summary) categorizing checks into `PASS`, `WARN`, `FAIL`, and `MANUAL_REVIEW`. VSXlint never auto-submits or asserts discovery claims; it strictly prevents avoidable moderator rejections.

---

## 2. Problem Statement

VSX moderators repeatedly bounce back or reject submissions due to a small set of preventable physical and procedural errors:

- The star is already cataloged in VSX under a shifted coordinate (epoch mismatch / high proper motion) or alternate ID.
- The observed variability is contamination from a brighter neighboring star falling inside the photometry survey's point-spread function (PSF) (e.g., ASAS-SN or TESS blends).
- The reported period is a trivial alias ($P/2$, $2P$, or 1-day sidereal diurnal alias).
- A single-epoch brightening or sparse flare is actually a passing Solar System object (asteroid/minor planet).

No dedicated, scriptable, offline-friendly "pre-flight linter" currently automates these checks cleanly against official VSX expectations.

---

## 3. Core Architecture & Design Principles

- **Library-First, CLI-Wrapper:** The core engine is a pure Python API (`vsxlint.audit(...) -> AuditReport`) returning a strict, versioned JSON schema. The `vsxlint` CLI is a thin wrapper over this API, allowing future front-ends (e.g., a local Streamlit/FastAPI web UI for non-technical Windows observers) without refactoring.
- **Zero Web Scraping:** VSX checks run strictly against the VizieR (`B/vsx/vsx`) catalog or a cached local snapshot—never by scraping live `aavso.org/vsx` HTML.
- **Full Provenance & Conservative Defaults:** Every flag records the exact catalog release, query timestamp, angular radius, and formula threshold used. Ambiguous cases default to `MANUAL_REVIEW` rather than false `PASS` verdicts.

---

## 4. MVP Scope & Specific Physics Checks

### In Scope (Automated Checks)

- **Epoch-Propagated VSX Cross-Match:**  
  Query Gaia DR3/DR4 astrometry (epoch 2016.0+) and mathematically propagate positions via proper motion ($\mu_{\alpha^*}, \mu_\delta$) to J2000.0 (VSX reference frame) and the target survey's mean epoch.  
  Flag existing VSX entries within configurable proximity tolerances.

- **Survey-Specific PSF Blend & Flux-Contamination Audit:**  
  User specifies the photometry source (`ASAS-SN`, `ZTF`, `ATLAS`, `TESS`, or custom arcsec radius).  
  Query Gaia $G/BP/RP$ neighbors within the survey's effective aperture/PSF radius.  
  Compute the flux-contamination ratio against the candidate's reported variability amplitude ($\Delta m$); emit `WARN` or `FAIL` if a neighbor is bright enough to mimic or heavily dilute the observed signal.

- **Period-Aliasing Hygiene** (when candidate $P$ is provided):  
  Check for proximity to the 1-day sidereal alias ($\lvert 1/P \pm 1\rvert$), half/double period ($P/2$, $2P$), and lunar synodic period (~29.53 d). Flag matches for human review.

- **Solar System Object (SSO) Check** (when peak-brightness epoch is provided):  
  Query IMCCE SkyBoT (with graceful offline fallback) for known asteroids/minor planets crossing the position at the exact timestamp of transient/flare peak.

- **Submission Completeness Checklist:**  
  Validate presence and formatting of required metadata (J2000 coordinates, epoch, magnitude band, variability amplitude, minimum supporting evidence).

### Outputs

- Machine-readable `AuditReport` (`JSON` schema) containing check IDs, severity (`PASS`/`WARN`/`FAIL`/`MANUAL_REVIEW`/`NOT_CHECKED`), numeric metrics, and provenance.
- Clean terminal summary + optional Markdown snippet formatted for pasting into VSX submission notes.
- Minimal Diagnostic Plots (Optional Flag `--plots`): Strictly limited to two static PNGs to prevent scope creep:  
  (1) Gaia-overlay finder chart showing the survey PSF circle, and  
  (2) basic phase-folded plot if a light-curve CSV and period are supplied.

### Explicitly Out of Scope for MVP

- Automated variability classification or authoritative period finding.
- Direct automated submission to AAVSO VSX.
- Full literature search replacement (e.g., ADS/Simbad full-text parsing).
- Graphical user interface (GUI) or hosted web service.
- Real-time alert-stream ingestion.

---

## 5. Data Sources & Resilience

- **VSX:** VizieR (`B/vsx/vsx`) + optional local SQLite/Parquet snapshot for fast offline repeat runs.
- **Astrometry & Photometry:** Gaia DR3/DR4 via Astroquery/TAP.
- **Minor Planets:** IMCCE SkyBoT API (strict timeout + explicit `NOT_CHECKED` flag on failure—never silent pass).
- **Caching:** Local disk cache with configurable TTL to respect public server rate limits and ensure reproducible reruns.

---

## 6. Trustworthiness & Golden Test Set

Before the CLI wrapper is finalized, the core library must pass a curated golden test set anchored on public data:

- **Positive Control (Known VSX):** Previously cataloged variables (must trigger `FAIL`/`WARN` duplicate flags).
- **High Proper-Motion Test:** A known star with $\mu > 100\,\mathrm{mas\,yr^{-1}}$ already in VSX (must be caught via epoch propagation to J2000.0).
- **Crowded-Field Blend:** A known variable contaminated by a brighter neighbor within ASAS-SN/TESS PSF radii (must trigger contamination warning).
- **Alias Case:** An eclipsing binary fed in at $P/2$ (must flag alias review).
- **Clean Negative Control:** A validated, isolated variable star with complete metadata (must return zero false `FAIL`s).

All unit/integration tests record expected vs. actual severity levels and numeric outputs.

---

## 7. Packaging & Distribution Strategy

- **Environment:** Developed on Ubuntu Linux; strictly platform-independent Python (`pathlib`, no shell assumptions).
- **Packaging:** Modern `pyproject.toml`, installable via `pip` and `conda`/`mamba`/`pixi`.
- **CI Matrix:** GitHub Actions running automated tests across Ubuntu, Windows, and macOS.

---

## 8. Effort & Resource Estimates

| Item | Estimate |
|------|----------|
| **Timeline (part-time, 10–15 hrs/week)** | 6–12 weeks |
| **Timeline (focused, ~20 hrs/week)** | 4–8 weeks |
| **LLM/API Cost** | $20–$80 (disciplined use of lower-cost models for boilerplate/tests, stronger models for astrometric edge cases) |
| **Infrastructure Cost** | $0 (public catalogs, local execution, standard laptop) |

---

## 9. Target Users & Adoption Strategy

**Primary Users:** Pro-am observers, serious amateurs, students, and researchers preparing VSX submissions.

**Adoption Path:** Ship the CLI + JSON library first to validate scientific accuracy with 3–5 active VSX submitters/moderators. If the core audit proves valuable, build a thin local web UI wrapper in v1.1 to lower the barrier for Windows observers who avoid terminals.

---

## 10. Key Risks & Mitigations

| Risk | Mitigation |
|------|----------|
| API rate limits / server downtime | Use VizieR snapshots + local disk cache; never scrape VSX HTML. |
| False confidence ("linter approved my discovery") | Explicit disclaimers in CLI/Markdown output; default ambiguous states to `MANUAL_REVIEW`. |
| Plot scope creep delaying MVP | Lock plots behind `--plots` flag; cap strictly at 2 static PNG templates. |
| VSX submission rule drift | Isolate check thresholds in a declarative config file aligned with official VSX guidelines. |

---

## 11. Success Criteria (Go / No-Go Post-MVP)

**Go:**  
- Passes 100% of the golden test set (including high-PM propagation and blend detection).  
- Zero IP bans / scraping fragility.  
- Early VSX submitters report catching at least one real error before submission.

**No-Go:**  
- Frequent false-positive `FAIL`s on clean stars.  
- Unreliable VizieR/Gaia/SkyBoT query stability making local runs slower than manual browser checks.

---

**End of Proposal**
