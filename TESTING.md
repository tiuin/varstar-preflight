# VSXlint — Testing Strategy & Golden Test Set

**Status:** Active for MVP  
**Goal:** Make results trustworthy enough that careful users will rely on the reports.

---

## 1. Testing Principles

- Use public, reproducible data only.
- Every automated check must have known expected outcomes on the golden set.
- Record tool version, catalog versions/snapshots, and configuration hash with every test run.
- Ambiguous or data-missing cases must surface as `MANUAL_REVIEW` or `NOT_CHECKED`, never as silent `PASS`.
- False `FAIL` on clean objects is treated as a high-severity defect.
- Network / service failures must degrade gracefully.

---

## 2. Test Layers

1. **Unit tests**  
   Individual check functions, coordinate propagation math, contamination formulas, alias logic, report serialization.

2. **Integration tests**  
   End-to-end `audit()` calls using cached or live public data.

3. **Golden test set**  
   Curated real-world cases with pre-declared expected severities.

4. **Regression suite**  
   Frozen inputs that must continue to produce the same key findings after code changes.

---

## 3. Golden Test Set Categories

The MVP golden set must include examples from each of the following categories:

### 3.1 Positive Controls (Already in VSX)
- Known VSX variables at their catalogued positions.
- **Expected:** Duplicate / existing-entry flag at `FAIL` or strong `WARN`.

### 3.2 High Proper-Motion Cases
- Stars with $\mu \gtrsim 100$ mas yr$^{-1}$ that are already in VSX.
- Test that epoch propagation correctly recovers the match.
- **Expected:** Existing-entry flag after proper-motion correction.

### 3.3 Crowded-Field / Blend Cases
- Objects with significantly brighter Gaia neighbors inside typical ASAS-SN or TESS PSF radii.
- **Expected:** Contamination `WARN` or `FAIL`.

### 3.4 Period-Alias Cases
- Known periodic variables deliberately supplied with $P/2$ or $2P$.
- **Expected:** Alias-related `MANUAL_REVIEW` or `WARN`.

### 3.5 Clean Negative Controls
- Isolated, well-documented variables with complete metadata and no obvious problems.
- **Expected:** No false `FAIL`s. Only `PASS`, harmless `WARN`s, or explicit `NOT_CHECKED` where data are missing.

### 3.6 Incomplete Input Cases
- Missing period, missing amplitude, missing survey, etc.
- **Expected:** Completeness checklist flags; no crashes.

### 3.7 SSO Edge Cases (when peak epoch is supplied)
- Known cases where a transient peak coincides with a minor planet, plus clear non-matches.
- **Expected:** Correct flag, or clean `NOT_CHECKED` on service failure.

---

## 4. Recommended Golden Case Format

Store each case as a small YAML (or JSON) file:

```yaml
id: pm_high_001
description: High proper-motion star already in VSX
ra: 123.456789
dec: -45.678901
survey: ZTF
period: null
amplitude: 0.4
peak_epoch: null
expected:
  vsx_duplicate: FAIL
  blend: PASS
  alias: NOT_CHECKED
  sso: NOT_CHECKED
  completeness: PASS
notes: "Must be caught only after PM propagation"
```

The exact schema may evolve, but expected severities for the major checks must be declared in advance.

---

## 5. Minimum Viable Golden Set Size

| Stage                        | Target size      |
|-----------------------------|------------------|
| Initial development         | 15–20 cases      |
| Before declaring MVP done   | ≥ 30–40 cases    |
| After first external users  | Expand based on real failures |

All major categories listed in Section 3 must be represented.

---

## 6. Running Tests

```bash
# Full test suite
pytest tests/

# Golden set only
pytest tests/golden/ -v

# With verbose provenance output (once implemented)
pytest tests/golden/ -v --show-provenance
```

Continuous Integration must run the test suite on **Ubuntu**, **Windows**, and **macOS**.

---

## 7. Acceptance Criteria for Trustworthiness

The MVP testing requirements are met only when:

- 100% of golden-set expected severities match actual results
- High proper-motion cases are correctly detected via epoch propagation
- Blend / contamination cases produce appropriate `WARN` or `FAIL`
- Clean negative controls produce zero false `FAIL` results
- Reports remain identical across re-runs when catalog snapshots and configuration are fixed
- SkyBoT / network failures degrade to `NOT_CHECKED` (no crashes, no silent passes)
- Provenance information is present and accurate in every report

---

## 8. Maintenance Rules

- Any change to check logic or thresholds requires re-running the full golden set.
- Catalog snapshot dates and tool version must be recorded with test results.
- New failure modes discovered in real use should be added to the golden set promptly.
- Thresholds should live in configuration, not be hard-coded, so test expectations remain stable when configuration is versioned.

---

## 9. Test Data Sources (Public)

- VSX catalog (VizieR `B/vsx/vsx` or public snapshots)
- Gaia DR3/DR4
- Public survey light curves (e.g. via varchive or direct survey archives) where needed
- IMCCE SkyBoT (for SSO cases)

No proprietary or private data are required.

---

**End of TESTING**
