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

- `tests/unit/`: Coordinate normalization, epoch propagation math, flux-contamination ratios, alias proximity, config hashing, `AuditReport` schema validation, AST boundary checks. Numeric helpers (propagation, separation, flux ratio, alias candidates) must cover: zero-PM and zero-Δt identity; forward-then-back propagation within a stated tolerance; RA wrap at 0°/360° and dec near ±90°; flux ratio vs Δmag consistency ($r = 10^{-0.4\,\Delta m}$); alias candidates against hand-computed values; missing or non-positive flux yields "missing", never `inf`. Tolerances are explicit in each test.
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
5. **Clean negative controls:** Isolated objects with all optional inputs supplied -> zero `FAIL`s, and every finding `PASS` except where SPEC mandates otherwise (e.g. `PERIOD_ALIAS` is `PASS` only if `P` is not a trap value and no VSX period exists). Minimum 5 distinct stars, including at least one high-PM and one crowded-but-benign field; false `FAIL`s here are release blockers (SPEC §1 quality gate).
6. **Incomplete inputs:** Missing period, amplitude, band, peak epoch, or survey -> `COMPLETENESS` `WARN` with `metrics.missing_fields` exact; dependent checks `NOT_CHECKED`/`INPUT_MISSING`; no crashes.
7. **SSO & outage cases:** Matching asteroid epoch (`WARN`), empty SkyBoT result (`PASS`), and timeout/429/5xx/`--offline` miss (`NOT_CHECKED` with the matching `reason_code`, `cache_status` recorded).
8. **Target resolution failures:** no Gaia source, two sources inside `target_ambiguity_arcsec`, and 2-parameter solution without PM -> never `PASS` on `VSX_CROSSMATCH`/`PSF_CONTAMINATION` (SPEC §3.2).
9. **Cache states & retries:** `FETCHED`, `HIT`, `STALE_FALLBACK`, `STALE_OFFLINE`, `MISS`, and `allow_stale_offline=false`; stale-derived findings are never `PASS`. Retry branches with a fake sleep: success on attempt N, exhaustion (last failure's `reason_code`, `attempts` asserted), 429 with `Retry-After`, non-retryable 4xx (exactly 1 attempt), malformed body (`BAD_RESPONSE`, exactly 1 attempt). Mostly unit-level with an injected clock.
10. **Boundary rejection:** `NaN`/`inf`, RA/Dec out of range, non-positive period/radius, `survey` and `radius_arcsec` together, `gaia_release="DR4"` while disabled -> `ValueError` (CLI exit code 2).

Provenance of cases: positive, PM, blend, and alias cases come from real objects recorded once via `tests/tools/record_fixture.py` (network-marked, writes the `manifest.json`). Failure/outage/cache cases may use synthetic fixtures, labeled `synthetic: true` in `manifest.json`. At most 1/3 of the golden set may be synthetic.

---

## 4. Golden Case Schema (YAML)

```yaml
id: pm_high_001
tp_id: TP-27
description: High-PM VSX entry matched only after propagation (raw input sits at a 2016 epoch)
now_utc: "2026-12-01T00:00:00Z"   # injected clock; fixtures never expire
input:
  ra_deg: 123.456789               # position valid at coord_epoch_mjd_utc
  dec_deg: -45.678901
  coord_epoch_mjd_utc: 57388.0     # ~2016.0; raw offset from VSX J2000 position must exceed vsx_fail_arcsec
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
  VSX_CROSSMATCH: {severity: FAIL, metrics: {matched_only_after_propagation: true}}
  PSF_CONTAMINATION: PASS
  PERIOD_ALIAS: {severity: NOT_CHECKED, reason_code: INPUT_MISSING}
  SSO_SKYBOT: {severity: NOT_CHECKED, reason_code: INPUT_MISSING}
  COMPLETENESS: WARN               # no band, period, or peak epoch
expected_overall: FAIL
```

Rules: `expected` lists all five check IDs (SPEC §3.1 guarantees one finding each). A bare string asserts severity only; the mapping form may also assert `reason_code` and exact-match booleans/enums in `metrics`. Float metrics are asserted with an explicit tolerance in the case file. Never assert on `reason` prose. The runner fails if a case file contains no `expected_overall`.

---

## 5. Fixture Pinning & Redaction

- Store catalog/API responses under `tests/fixtures/<case_id>/` with a `manifest.json` recording `source`, `release_or_snapshot`, `captured_at_utc`, and SHA-256 checksums.
- Strip headers, tokens, user paths, and volatile server metadata before committing.
- Re-record fixtures only when intentionally updating snapshot versions; note the `TP-NN` ID in the commit message.

---

## 6. Target Sizes & Commands

- **Vertical slice:** 5–10 golden cases (at least 1 per category 1-8). Slice 1 (no network adapters) covers categories 6 and 10 only, because a clean negative control needs Gaia/VSX fixtures; category 5 starts in slice 2 and the rest follow with their adapters (see `BACKLOG.md` Working Notes).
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
- Identical inputs, injected `now`, `config_hash`, and pinned fixture snapshots produce byte-identical `AuditReport` JSON (a test serializes twice and compares). `tool_version` is the one field masked in frozen-report regression files.
- Frozen-report regression files (TP-29) are regenerated only by an explicit `--update-golden` flag and the diff is reviewed; they never auto-update in CI.
- Boundary rules in `AGENTS.md` are enforced by an AST test that runs in the default suite.
- Every report in tests must include non-empty `schema_version`, `config_hash`, `disclaimer`, and per-finding `provenance`.
