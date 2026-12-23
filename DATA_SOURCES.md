# Data Sources & Terms

varstar-preflight's code is licensed under Apache-2.0. The catalogs and services it queries at runtime are not: their data stays under each provider's own terms, copyright, and database rights, and requires the provider's acknowledgment when results are published or redistributed. varstar-preflight is independent and not affiliated with or endorsed by any provider below.

This repository contains no data from these sources. Tests use synthetic data; real-object test cases are stored outside the repository and referenced only by query URL and checksum (see `TESTING.md` §5).

Entries are filled only from each provider's own pages, with the page linked and the date checked. Anything not confirmed that way is marked **to be confirmed** (TP-03). Reports include the acknowledgments in their `citations` field (`SPEC.md` §4). Each source below also has an **In brief** line: this project's one-sentence summary of the provider's terms, shown in the terminal summary and at the start of every `--online` run. It is a pointer, not legal advice: the provider's own pages govern.

## Gaia DR3 (DR4 once enabled) — ESA / Gaia DPAC

Used for astrometry, proper motions, and neighbor fluxes. Checked 2026-12-18.

- **In brief:** Gaia data is licensed under CC BY-NC 3.0 IGO: credit is required and the licence does not cover commercial use, which is governed by ESA's ESDC terms.
- **License:** CC BY-NC 3.0 IGO ([Gaia license page](https://www.cosmos.esa.int/web/gaia-users/license)). Note the **NonCommercial** term: commercial use of Gaia data is governed by the [ESDC terms and conditions](https://www.cosmos.esa.int/web/esdc/terms-and-conditions) (not yet reviewed). This applies to users' use of the data, not to varstar-preflight's code.
- **Acknowledgment** ([DR3 credit and citation instructions](https://gea.esac.esa.int/archive/documentation/GDR3/Miscellaneous/sec_credit_and_citation_instructions/)): "This work has made use of data from the European Space Agency (ESA) mission Gaia (https://www.cosmos.esa.int/gaia), processed by the Gaia Data Processing and Analysis Consortium (DPAC, https://www.cosmos.esa.int/web/gaia/dpac/consortium). Funding for the DPAC has been provided by national institutions, in particular the institutions participating in the Gaia Multilateral Agreement." Minimum credit: "ESA/Gaia/DPAC".
- **Papers to cite** (same page: cite both):
  - Gaia Collaboration, Prusti, T., de Bruijne, J. H. J., et al. 2016, "The Gaia mission", A&A 595, A1, doi:10.1051/0004-6361/201629272
  - Gaia Collaboration, Vallenari, A., Brown, A. G. A., et al. 2023, "Gaia Data Release 3. Summary of the content and survey properties", A&A 674, A1, doi:10.1051/0004-6361/202243940
- **DR4:** to be confirmed when DR4 is enabled (TP-09).

## VizieR — CDS, Strasbourg

Access service for the VSX catalogue (`B/vsx/vsx`). Checked 2026-12-18.

- **Hosts (TP-56):** VizieR is queried at the Center for Astrophysics | Harvard & Smithsonian (`vizier.cfa.harvard.edu`; verified 2026-12-19 to serve `B/vsx/vsx` in the same format) first, then at the Inter-University Institute for Data Intensive Astronomy, Cape Town (`vizier.idia.ac.za`; an official VizieR mirror listed by CDS, verified 2026-12-19 to serve `B/vsx/vsx` identically), then at CDS (`vizier.cds.unistra.fr`), all over HTTPS. The CDS terms cover mirror sites, so the same terms apply to data served by CfA and IDIA.

- **Terms** ([CDS legal notice](https://cds.unistra.fr/legals/)): users must comply with the licence specific to each dataset, shown on that dataset's page; public-information datasets are under an open licence, ODbL, or CC-BY. Commercial use of CDS content other than the datasets requires CDS's written consent.
- **Datasets without a licence of their own:** varstar-preflight assumes (decided 2026-12-23) that a VizieR dataset showing no licence of its own is under CDS's default open licence for public-information datasets (open licence, ODbL or CC-BY). The CDS citation requirement below still applies, as does any acknowledgment the dataset's authors ask for (e.g. ASAS-SN's). A dataset's licence or metadata shown on an official mirror counts as CDS's own.
- **Acknowledgment** ([CDS legal notice](https://cds.unistra.fr/legals/), "Consulting and downloading data"; terms last updated 2026-01-07, read 2026-12-19): datasets must be cited in any work or product that uses them, with the DOI if available and the CDS service that supplied them, at least "CDS/VizieR". VizieR's metadata for `B/vsx` gives no DOI (checked 2026-12-19), so reports cite: "CDS/VizieR, catalogue B/vsx". CDS's fuller recommended citation sentences (the "one of these citations" page) are **to be confirmed**: that page and the dataset pages were unavailable on 2026-12-19.

## AAVSO International Variable Star Index (VSX) — AAVSO

Used for the duplicate check and catalog periods, via VizieR `B/vsx/vsx`; its submission guidance defines the `COMPLETENESS` requirements. All pages below were checked 2026-12-19 (vsx.aavso.org and aavso.org answered automated requests that day).

- **In brief** (VizieR and VSX terms together): VSX data, read through CDS VizieR, must be cited with CDS/VizieR; AAVSO allows its VSX material to be used for personal, non-commercial purposes only.
- **Acknowledgment** ([VSX Acknowledgments page](https://vsx.aavso.org/index.php?view=about.acknowledgments), "VSX in Your Research"): "This research has made use of the International Variable Star Index (VSX) database, operated at AAVSO, Cambridge, Massachusetts, USA."
- **Reference:** VizieR's metadata for `B/vsx` (checked 2026-12-19) names the origin to cite, bibcode `2006SASS...25...47W`, creator "Watson C.": reports cite "Watson, C., et al. 2006, SASS 25, 47 (2006SASS...25...47W)".
- **Copyright and trademarks** ([VSX Copyright page](https://vsx.aavso.org/index.php?view=about.copyright)): material on the VSX site is © AAVSO or the original creator; permission is granted to display, copy, and download it for personal, non-commercial use only, without modification, and it may not be mirrored on another server without AAVSO's permission. "The International Variable Star Index", "VSX" and the light curve logo are trademarks of AAVSO. varstar-preflight reads VSX through VizieR, never the VSX site, and keeps only a local per-user cache (TP-11). This project was renamed from VSXlint to varstar-preflight on 2026-12-19 so that its name does not use the VSX trademark.
- **Licence of `B/vsx` on VizieR:** none of its own (VizieR metadata at the IDIA mirror, checked 2026-12-23), so CDS's default open licence is assumed (see VizieR above). AAVSO's own terms above still apply.
- **Submission requirements** (profile `requirements-2026-12-19-draft`, `SPEC.md` §3.2 #5). VSX does not version its requirements, so the profile records the date these pages were read. The profile is the maintainer's best-effort reading of these public pages, not reviewed by VSX moderators or AAVSO; the pages and the moderators always take precedence:
  - [VSX submission guidelines](https://vsx.aavso.org/index.php?view=about.notice) ("Submitting Variables to VSX"): required fields (V), magnitude range forms (IV.c), HJD epoch (V.d), survey ID (V.a), survey references (IX), companion distances per survey (V.f, used for `psf_radius_arcsec`), survey magnitude limits (V.e), submission limits (I).
  - [VSX FAQ](https://vsx.aavso.org/index.php?view=about.faq): phase plot required for periodic variables; contamination remark example.
  - [VSX manual (PDF)](https://vsx.aavso.org/_images/Manual.pdf): epoch of minimum or maximum by type; "VSX expects HJD for the epoch".
  - [Forum post by S. Otero, 2026-07-27](https://forums.aavso.org/t/new-people-submitting-to-vsx-things-to-keep-in-mind/4856): remarks only for information the form fields cannot hold.
  - [Blog post by S. Otero, "Artificial Intelligence and the Future of VSX", 2026-11-24](https://aavso.org/blog/ai-and-vsx/): 1 submission for first-time submitters until approved, then 5 per week; missing references and literature checks as the most common problems; VSX 2.0 announced for 2027.
  - Also consulted, not used as a source: [mferraznw/vsx-submitter-skills](https://github.com/mferraznw/vsx-submitter-skills) (MIT), an independent submitter aid whose `obligations.json` (reviewed 2026-11-27) pointed to these pages.

## SkyBoT — IMCCE (now LTE, Paris Observatory)

Used to find known solar-system objects. IMCCE merged into the Laboratoire Temps Espace (LTE) on 2025-01-01. Checked 2026-12-18.

- **In brief:** IMCCE asks that its data be credited; its software is free for private or educational use, and commercial or professional use needs IMCCE's authorization.
- **Terms** ([IMCCE legal notice](https://www.imcce.fr/mentions-legales)): data may be used if the source is clearly identified; interactive software is free for private or educational use, and commercial or professional use requires IMCCE authorization. The notice does not say whether that clause covers the SkyBoT web service; varstar-preflight assumes it does (decided 2026-12-22), so commercial or professional use of SkyBoT through this tool needs IMCCE's authorization, as its In brief line and the `--online` notice say.
- **Acknowledgment** ([SkyBoT page, "How to cite SkyBoT"](https://ssp.imcce.fr/webservices/skybot/)): "This research has made use of LTE SkyBoT VO tool", or cite the paper below.
- **Paper:** Berthier, J., et al. 2006, "SkyBoT, a new VO service to identify Solar System objects", ASP Conf. Ser. 351, 367 ([2006ASPC..351..367B](https://ui.adsabs.harvard.edu/abs/2006ASPC..351..367B/abstract)).
- **Automated clients:** no rate limit is published; SPEC §5's service limits (request spacing, daily budget, cool-downs) still apply.
- **Interface:** the cone search at `https://ssp.imcce.fr/webservices/skybot/api/conesearch.php` (plain-text output; format checked against the live service 2026-12-19). Requests send `-from=varstar-preflight` alongside the generic `User-Agent`.

## Survey citation requests (TP-48)

`COMPLETENESS` checks that the references include what each survey's own page asks publications using its data to cite (profile `survey_references`, `SPEC.md` §3.2 #5). varstar-preflight queries none of these services; only bibcodes and DOIs are recorded. Pages read 2026-12-19:

- **ASAS-SN** ([ASAS-SN Variable Stars Database](https://asas-sn.osu.edu/variables)): Shappee et al. 2014 (2014ApJ...788...48S) and one of the ASAS-SN Catalog of Variable Stars papers. The page links papers II and X by their arXiv bibcodes (2018arXiv180907329J, 2022arXiv220502239C); their journal DOIs, given as "Related DOI" on the arXiv records ([arXiv:1809.07329](https://arxiv.org/abs/1809.07329): doi:10.1093/mnras/stz844; [arXiv:2205.02239](https://arxiv.org/abs/2205.02239): doi:10.1093/mnras/stac3801; read 2026-12-19), are accepted too, so citing either version matches.
- **ATLAS** ([ATLAS Forced Photometry Server](https://fallingstar-data.com/forcedphot/)): Tonry et al. 2018 (2018PASP..130f4505T) and, for variable object science, Heinze et al. 2018 (2018AJ....156..241H).
- **ZTF** ([IRSA ZTF page](https://irsa.ipac.caltech.edu/Missions/ztf.html)): the canonical papers Masci et al. 2019 (doi:10.1088/1538-3873/aae8ac) and Bellm et al. 2019 (doi:10.1088/1538-3873/aaecbe). The page lists them under "Canonical Papers" without saying whether to cite both or either; varstar-preflight's reading is that either is enough (the milder reading of a page that asks for nothing explicitly), by DOI or ADS bibcode. Citing both is never wrong.
- **TESS:** the MAST archive asks for an acknowledgement sentence rather than a paper, so no reference is checked.
