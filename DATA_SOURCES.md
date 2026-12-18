# Data Sources & Terms

VSXlint's code is licensed under Apache-2.0. The catalogs and services it queries at runtime are not: their data stays under each provider's own terms, copyright, and database rights, and requires the provider's acknowledgment when results are published or redistributed. VSXlint is independent and not affiliated with or endorsed by any provider below.

This repository contains no data from these sources. Tests use synthetic data; real-object test cases are stored outside the repository and referenced only by query URL and checksum (see `TESTING.md` §5).

Entries are filled only from each provider's own pages, with the page linked and the date checked. Anything not confirmed that way is marked **to be confirmed** (TP-03). Reports include the acknowledgments in their `citations` field (`SPEC.md` §4).

## Gaia DR3 (DR4 once enabled) — ESA / Gaia DPAC

Used for astrometry, proper motions, and neighbor fluxes. Checked 2026-12-18.

- **License:** CC BY-NC 3.0 IGO ([Gaia license page](https://www.cosmos.esa.int/web/gaia-users/license)). Note the **NonCommercial** term: commercial use of Gaia data is governed by the [ESDC terms and conditions](https://www.cosmos.esa.int/web/esdc/terms-and-conditions) (not yet reviewed). This applies to users' use of the data, not to VSXlint's code.
- **Acknowledgment** ([DR3 credit and citation instructions](https://gea.esac.esa.int/archive/documentation/GDR3/Miscellaneous/sec_credit_and_citation_instructions/)): "This work has made use of data from the European Space Agency (ESA) mission Gaia (https://www.cosmos.esa.int/gaia), processed by the Gaia Data Processing and Analysis Consortium (DPAC, https://www.cosmos.esa.int/web/gaia/dpac/consortium). Funding for the DPAC has been provided by national institutions, in particular the institutions participating in the Gaia Multilateral Agreement." Minimum credit: "ESA/Gaia/DPAC".
- **Papers to cite** (same page: cite both):
  - Gaia Collaboration, Prusti, T., de Bruijne, J. H. J., et al. 2016, "The Gaia mission", A&A 595, A1, doi:10.1051/0004-6361/201629272
  - Gaia Collaboration, Vallenari, A., Brown, A. G. A., et al. 2023, "Gaia Data Release 3. Summary of the content and survey properties", A&A 674, A1, doi:10.1051/0004-6361/202243940
- **DR4:** to be confirmed when DR4 is enabled (TP-09).

## VizieR — CDS, Strasbourg

Access service for the VSX catalogue (`B/vsx/vsx`). Checked 2026-12-18.

- **Terms** ([CDS legal notice](https://cds.unistra.fr/legals/)): users must comply with the licence specific to each dataset, shown on that dataset's page; public-information datasets are under an open licence, ODbL, or CC-BY. Commercial use of CDS content other than the datasets requires CDS's written consent.
- **Acknowledgment:** minimum credit "CDS/VizieR", plus the dataset's DOI if available (same page). The full recommended sentence and DOI: **to be confirmed** (the linked acknowledgment page returned 404).

## AAVSO International Variable Star Index (VSX) — AAVSO

Used for the duplicate check and catalog periods, via VizieR `B/vsx/vsx`.

- **Licence of `B/vsx` on its VizieR dataset page:** **to be confirmed** (the page renders client-side and could not be read automatically).
- **AAVSO terms and requested citation:** **to be confirmed**. aavso.org refuses automated access, so this needs a manual check in a browser.
- **Submission requirements** (the fields `COMPLETENESS` checks, profile `vsx-requirements-2026.12-draft` in `SPEC.md` §3.2): **to be confirmed** against AAVSO's VSX submission guidance. VSX does not version its submission requirements, so record the page and the date checked here.

## SkyBoT — IMCCE (now LTE, Paris Observatory)

Used to find known solar-system objects. IMCCE merged into the Laboratoire Temps Espace (LTE) on 2025-01-01. Checked 2026-12-18.

- **Terms** ([IMCCE legal notice](https://www.imcce.fr/mentions-legales)): data may be used if the source is clearly identified; interactive software is free for private or educational use, and commercial or professional use requires IMCCE authorization. Whether that last clause covers the SkyBoT web service is **to be confirmed** (contact address on the SkyBoT page).
- **Acknowledgment** ([SkyBoT page, "How to cite SkyBoT"](https://ssp.imcce.fr/webservices/skybot/)): "This research has made use of LTE SkyBoT VO tool", or cite the paper below.
- **Paper:** Berthier, J., et al. 2006, "SkyBoT, a new VO service to identify Solar System objects", ASP Conf. Ser. 351, 367 ([2006ASPC..351..367B](https://ui.adsabs.harvard.edu/abs/2006ASPC..351..367B/abstract)).
- **Automated clients:** no rate limit is published; SPEC §5's `min_request_interval_s` still applies.
