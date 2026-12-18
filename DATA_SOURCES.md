# Data Sources & Terms

VSXlint's code is licensed under Apache-2.0. The catalogs and services it queries at runtime are not: their data stays under each provider's own terms, copyright, and database rights, and requires the provider's acknowledgment when results are published or redistributed. VSXlint is independent and not affiliated with or endorsed by any provider below.

This repository contains no data from these sources. Tests use synthetic data; real-object test cases are stored outside the repository and referenced only by query URL and checksum (see `TESTING.md` §5).

| Source | Provider | Used for | Terms | Required acknowledgment |
|--------|----------|----------|-------|-------------------------|
| VSX (via VizieR `B/vsx/vsx`) | AAVSO | Duplicate check, catalog periods | to be confirmed (TP-03) | to be confirmed (TP-03) |
| VizieR | CDS, Strasbourg | Access service for VSX | to be confirmed (TP-03) | to be confirmed (TP-03) |
| Gaia DR3 (DR4 once enabled) | ESA / Gaia DPAC | Astrometry, proper motions, neighbor fluxes | to be confirmed (TP-03) | to be confirmed (TP-03) |
| SkyBoT | IMCCE, Paris Observatory | Known solar-system objects | to be confirmed (TP-03) | to be confirmed (TP-03) |

Entries are filled only from each provider's own published terms, with a link to the page used. Reports include these acknowledgments in their `citations` field (`SPEC.md` §4).
