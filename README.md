# VSXlint

**Pre-submission linter for the AAVSO Variable Star Index (VSX)**

`vsxlint` is a local-first, open-source command-line tool and Python library that audits candidate variable-star submissions against common VSX quality expectations **before** you submit.

It is designed to catch preventable issues that frequently cause moderator bounce-backs or rejections:

- Already-known VSX entries (including cases shifted by proper motion)
- PSF blend / flux contamination from neighboring stars
- Trivial period aliases
- Possible solar-system object (asteroid/minor planet) contaminants
- Incomplete or malformed submission metadata

`vsxlint` never auto-submits to VSX and never claims discoveries. It only produces a clear, provenance-stamped audit report that helps you improve a submission.

---

## Status

MVP specification is locked. Implementation is in progress; public PyPI and conda-forge packages are not yet published.

---

## Key Features (MVP)

- **Epoch-propagated VSX cross-match** using Gaia proper motions
- **Survey-specific PSF blend / contamination checks** (ASAS-SN, ZTF, ATLAS, TESS, or custom radius)
- **Period-alias screening** (when a period is supplied)
- **Solar System object check** via SkyBoT (when a peak epoch is supplied)
- **Submission completeness checklist**
- Structured `AuditReport` (JSON) + human-readable summary + optional Markdown snippet
- Optional diagnostic plots (strictly limited)
- Full provenance on every check
- Conservative by design: ambiguous cases become `MANUAL_REVIEW`

---

## Installation

`vsxlint` is currently installed from source while initial releases are being prepared:

```bash
git clone [https://github.com/](https://github.com/)<org-or-user>/vsxlint.git
cd vsxlint
pip install -e .
