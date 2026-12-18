# VSXlint — Testing Strategy & Golden Test Set

**Status:** Active for MVP  
**Goal:** Deterministic, offline-first verification of check behavior, provenance, and failure modes.

---

## 1. Testing Principles

- Public, reproducible data only; zero scraping of `aavso.org`.
- Default CI is strictly offline (`pytest -m "not network"`). Live API checks are opt-in via `@pytest.mark.network`.
- Missing optional inputs, timeouts, HTTP 429/5xx, or `--offline` cache misses must return `NOT_CHECKED` (or `MANUAL_REVIEW` where specified), never silent `PASS`.
- False `FAIL`s on clean objects are high-severity defects.
- Never weaken assertions, alter thresholds, or delete golden cases to make CI pass.

---

## 2. Test Layers & Layout

- `tests/unit/`: Coordinate normalization, epoch propagation math, flux-contamination ratios, alias proximity, config hashing, `AuditReport` schema validation, AST boundary checks.
- `tests/golden/`: Curated YAML/JSON cases replaying recorded fixture bundles with strict `check_id` and `severity` assertions.
- `tests/fixtures/<case_id>/`: Sanitized, pinned fixture bundles (no auth headers, cookies, or local machine paths).
- `tests/integration/`: End-to-end `audit()` runs with mock/cached adapters; opt-in live-API smoke tests marked `@pytest.mark.network`.

---

## 3. Canonical Check IDs & Golden Categories

Assertions must reference the canonical IDs from `SPEC.md`:
`VSX_CROSSMATCH`, `PSF_CONTAMINATION`, `PERIOD_ALIAS`, `SSO_SKYBOT`, `COMPLETENESS`.

Required golden categories:
1. **Positive controls:** Known VSX entries at catalog positions -> `FAIL` or `WARN` on `VSX_CROSSMATCH`.
2. **High proper motion ($\mu \gtrsim 100\text{ mas yr}^{-1}$):** Cataloged VSX objects requiring epoch propagation -> `VSX_CROSSMATCH` match only after propagation.
3. **PSF blend / contamination:** Brighter Gaia neighbors inside survey PSF or custom radius -> `WARN` or `FAIL` on `PSF_CONTAMINATION`.
4. **Period aliases:** Known variables supplied with $P/2$, $2P$, 1-day sidereal, or lunar synodic (~29.53 d) -> `WARN` or `MANUAL_REVIEW` on `PERIOD_ALIAS`.
5. **Clean negative controls:** Isolated, complete objects -> zero `FAIL`s across all checks.
6. **Incomplete inputs:** Missing period, amplitude, epoch, or survey -> `COMPLETENESS` flags; no crashes.
7. **SSO & outage cases:** Matching asteroid epoch vs. timeout/429/5xx/`--offline` cache miss -> expected flag or `NOT_CHECKED` on `SSO_SKYBOT` with `cache_status` recorded.

---

## 4. Golden Case Schema (YAML)

```yaml
id: pm_high_001
tp_id: TP-27
description: High proper-motion VSX entry recovered via epoch propagation
input:
  ra_deg: 123.456789
  dec_deg: -45.678901
  coord_epoch_mjd_utc: 51544.0
  survey: ZTF
  period_days: null
  amplitude_mag: 0.4
  peak_epoch_mjd_utc: null
  offline: true
fixture_bundle: tests/fixtures/pm_high_001
pinned_snapshots:
  vsx: vizier-B-vsx-vsx-2026-12-01
  gaia: gaiadr3-tap-fixture-v1
expected:
  VSX_CROSSMATCH: FAIL
  PSF_CONTAMINATION: PASS
  PERIOD_ALIAS: NOT_CHECKED
  SSO_SKYBOT: NOT_CHECKED
  COMPLETENESS: PASS
```

---

## 5. Fixture Pinning & Redaction

- Store catalog/API responses under `tests/fixtures/<case_id>/` with a `manifest.json` recording `source`, `release_or_snapshot`, `captured_at_utc`, and SHA-256 checksums.
- Strip headers, tokens, user paths, and volatile server metadata before committing.
- Re-record fixtures only when intentionally updating snapshot versions; note the `TP-NN` ID in the commit message.

---

## 6. Target Sizes & Commands

- **Vertical slice:** 5–10 golden cases (at least 1 per category).
- **MVP release gate:** 20–40 golden cases; 100% expected severity match.

```bash
# Default CI (offline, deterministic)
pytest -m "not network"

# Golden suite only
pytest tests/golden/ -m "not network" -v

# Opt-in live API smoke tests
pytest -m network -v
```

---

## 7. Release & CI Gates

- CI matrix runs on **Ubuntu**, **Windows**, and **macOS** with `pathlib` and UTF-8.
- Identical inputs, `config_hash`, and pinned fixture snapshots produce identical `AuditReport` findings and provenance (excluding unpinned `generated_at_utc` if not frozen).
- Every report in tests must include non-empty `schema_version`, `config_hash`, `disclaimer`, and per-finding `provenance`.
