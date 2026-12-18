# VSXlint — Testing Strategy & Golden Test Set

**Status:** Active for MVP
**Goal:** Ensure deterministic, auditable check behavior before trusting reports for VSX preparation.

## 1. Testing Principles
- Public, reproducible data only; zero scraping of `aavso.org`.
- Every test run records `vsxlint` version, config hash, and catalog snapshot identifiers/dates.
- Missing data or upstream outages must produce `NOT_CHECKED` or `MANUAL_REVIEW`, never silent `PASS`.
- False `FAIL`s on clean stars are treated as high-severity defects.
- Default CI must be deterministic and offline-safe via fixtures; live API checks are opt-in.

## 2. Test Layers
1. **Unit tests:** Epoch propagation, contamination math, alias tolerances, input parsing, JSON schema validation.
2. **Fixture / golden tests:** Curated cases with recorded catalog/API snapshots and pre-declared expected severities.
3. **Live integration tests (opt-in):** End-to-end checks against VizieR, Gaia, and SkyBoT (`pytest -m network`).
4. **Regression tests:** Frozen inputs verifying no silent drift in severities or provenance fields.

## 3. Golden Test Set Categories
- **Positive controls (VSX duplicates):** Known VSX entries at catalog positions -> `FAIL` or strong `WARN`.
- **High proper-motion ($\mu \gtrsim 100\text{ mas yr}^{-1}$):** Cataloged stars requiring epoch propagation to match -> duplicate detected after propagation.
- **PSF blend / contamination:** Brighter Gaia neighbors inside ASAS-SN/TESS/custom radii -> `WARN`/`FAIL` or `MANUAL_REVIEW`.
- **Period aliases:** Known variables supplied with $P/2$, $2P$, 1-day sidereal, or lunar-adjacent periods -> `MANUAL_REVIEW`/`WARN`.
- **Clean negative controls:** Isolated, well-documented variables -> zero false `FAIL`s.
- **Incomplete inputs:** Missing period, amplitude, epoch, or survey -> completeness flags without crashes.
- **SSO / outage cases:** Matching asteroid epochs vs. timeouts/errors -> expected flag or `NOT_CHECKED`.

## 4. Recommended Golden Case Format
```yaml
id: pm_high_001
description: High proper-motion star already in VSX
ra: 123.456789
dec: -45.678901
frame: ICRS
coord_epoch_mjd: 51544.0 # J2000.0
survey: ZTF
period: null
amplitude: 0.4
peak_epoch_mjd: null
fixture_bundle: tests/fixtures/pm_high_001/
catalog_snapshot:
  vsx: vizier-B-vsx-vsx-2026-12-01
  gaia: gaiadr3-tap-fixture-v1
expected:
  vsx_duplicate: FAIL
  blend: PASS
  alias: NOT_CHECKED
  sso: NOT_CHECKED
  completeness: PASS
