# Data Sources & Terms

varstar-preflight checks a variable-star candidate against public astronomical catalogs before you submit it to VSX. It owns no data: each check asks one public service one question, and the answer decides the finding. This page lists those services, what each is used for, under which terms its data may be used, and how to credit it when you publish.

| Source | Provider | Question it answers | Check |
| --- | --- | --- | --- |
| Gaia DR3 | ESA | Which star is at this position, how does it move, and how bright are its neighbours? | target, `VSX_CROSSMATCH`, `PSF_CONTAMINATION` |
| VSX, through VizieR | AAVSO, via CDS | Is the star already in the International Variable Star Index? | `VSX_CROSSMATCH`, `PERIOD_ALIAS` |
| Known-variable catalogs, through VizieR | ESA, ZTF, ATLAS and ASAS-SN teams, via CDS | Is it already in another published catalog of variable stars? | `KNOWN_VARIABLES` |
| SkyBoT | IMCCE / LTE | Was a known asteroid or comet there at the time of the event? | `SSO_SKYBOT` |
| Survey pages | ASAS-SN, ATLAS, ZTF | Which papers does a survey ask you to cite? (read once by the maintainer, never queried) | `COMPLETENESS` |

The other checks use only your input. Nothing is queried unless you run with `--online`, and every answer is cached on your machine. The rest of this page is the record behind each row: what the provider's terms say, the date each page was read, and the exact credit lines that reports copy into `citations`.

SIMBAD, the CDS database of published objects, is not used yet: CDS's servers in Strasbourg have been down since a security incident in November 2026 (CDS's notice at https://vizier.unistra.fr/), and SIMBAD's mirrors could not be reached (checked 2026-12-22). VizieR's mirrors still answer, so VSX and the known-variable catalogs are unaffected. SIMBAD will be added to `KNOWN_VARIABLES` once it is reachable again (BACKLOG TP-45).

## Licences and credit

varstar-preflight's code is licensed under Apache-2.0. The catalogs and services it queries at runtime are not: their data stays under each provider's own terms, copyright, and database rights, and requires the provider's acknowledgment when results are published or redistributed. varstar-preflight is independent and not affiliated with or endorsed by any provider below.

This repository contains no data from these sources. Tests use synthetic data; real-object test cases are stored outside the repository and referenced only by query URL and checksum (see `TESTING.md` §5).

Entries are filled only from each provider's own pages, with the page linked and the date checked. Anything not confirmed that way is marked "to be confirmed" in bold (TP-03) and blocks a release: `python -m tests.tools.release_check` lists every such entry, every unverified citation and any draft requirements profile. Reports include the acknowledgments in their `citations` field (`SPEC.md` §4). Each source below also has an **In brief** line: this project's one-sentence summary of the provider's terms, shown in the terminal summary and at the start of every `--online` run. It is a pointer, not legal advice: the provider's own pages govern.

## Gaia DR3 (and DR4, experimental) — ESA / Gaia DPAC

Used for astrometry, proper motions, and neighbor fluxes. Checked 2026-12-18.

- **In brief:** Gaia data is licensed under CC BY-NC 3.0 IGO: credit is required and the licence does not cover commercial use, which is governed by ESA's ESDC terms.
- **License:** CC BY-NC 3.0 IGO ([Gaia license page](https://www.cosmos.esa.int/web/gaia-users/license)). Note the **NonCommercial** term: commercial use of Gaia data is governed by the [ESDC terms and conditions](https://www.cosmos.esa.int/web/esdc/terms-and-conditions) (not yet reviewed). This applies to users' use of the data, not to varstar-preflight's code.
- **Acknowledgment** ([DR3 credit and citation instructions](https://gea.esac.esa.int/archive/documentation/GDR3/Miscellaneous/sec_credit_and_citation_instructions/)): "This work has made use of data from the European Space Agency (ESA) mission Gaia (https://www.cosmos.esa.int/gaia), processed by the Gaia Data Processing and Analysis Consortium (DPAC, https://www.cosmos.esa.int/web/gaia/dpac/consortium). Funding for the DPAC has been provided by national institutions, in particular the institutions participating in the Gaia Multilateral Agreement." Minimum credit: "ESA/Gaia/DPAC".
- **Papers to cite** (same page: cite both):
  - Gaia Collaboration, Prusti, T., de Bruijne, J. H. J., et al. 2016, "The Gaia mission", A&A 595, A1, doi:10.1051/0004-6361/201629272
  - Gaia Collaboration, Vallenari, A., Brown, A. G. A., et al. 2023, "Gaia Data Release 3. Summary of the content and survey properties", A&A 674, A1, doi:10.1051/0004-6361/202243940
- **DR4** (experimental, `--gaia-release DR4`; read 2026-12-23): the [DR4 credit and citation instructions](https://gea.esac.esa.int/archive/documentation/GDR4/Miscellaneous/sec_credit_and_citation_instructions/) ask for the same acknowledgment as DR3 and say "The Gaia data are open and free to use, provided credit is given to 'ESA/Gaia/DPAC'"; the licence is the same. They ask to cite the mission paper and the DR4 release paper, which the [DR4 bibliography](https://gea.esac.esa.int/archive/documentation/GDR4/bib.html) lists as submitted, with no journal reference yet. Reports from a DR4 run cite:
  - Gaia Collaboration, Prusti, T., de Bruijne, J. H. J., et al. 2016, "The Gaia mission", A&A 595, A1, doi:10.1051/0004-6361/201629272
  - Gaia Collaboration, Brown, A., Vallenari, A. 2026, "Gaia Data Release 4: content and properties", submitted
- **Why DR4 is experimental:** DR4 was released on 2026-12-02. ESA's DR4 content page says the release is "pending one final update", and its [known-issues page](https://www.cosmos.esa.int/web/gaia/dr4-known-issues) is still being added to (entries dated up to 2026-12-22). One issue leaves proper motion and parallax empty in `gaia_source` for about 3 million binary sources; varstar-preflight reports those as proper motion unknown. DR4 source IDs are not DR3's. DR3 stays the default until ESA's final update is out and the DR4 paper is published (TP-09).
- **Where Gaia DR3 is read from (TP-57, checked 2026-12-23):** VizieR's copy (`I/355/gaiadr3`) at CfA, then at IDIA, then the [ESA Gaia archive](https://gea.esac.esa.int/archive/), then [IRSA](https://irsa.ipac.caltech.edu/Missions/gaia.html) (NASA/IPAC). ESA's [data-access page](https://www.cosmos.esa.int/web/gaia/data-access) lists CDS among its partner data centres and IRSA among its affiliates. The mirrors give the same values as the archive, rounded (positions to 1e-11 degrees, proper motion to 0.001 mas/yr, parallax to 0.0001 mas), far below Gaia's own errors and anything the checks use. Gaia DR4 is read from the ESA archive only. The licence and the Gaia credit above apply whichever host answered; a mirror's own credit is added when it did:
  - **VizieR's copy:** the CDS terms (below) ask for "CDS/VizieR" and the dataset's DOI, which VizieR's metadata for I/355 gives (`citation=doi:10.26093/cds/vizier.1355`, read 2026-12-23). Reports cite: "CDS/VizieR, catalogue I/355/gaiadr3, doi:10.26093/cds/vizier.1355".
  - **IRSA** ([acknowledging IRSA](https://irsa.ipac.caltech.edu/ack.html), read 2026-12-23): "This research has made use of the NASA/IPAC Infrared Science Archive, which is funded by the National Aeronautics and Space Administration and operated by the California Institute of Technology." It also asks for the dataset's DOI, from [IPAC's DOI list](https://www.ipac.caltech.edu/dois) ("Gaia Source Catalogue DR3"). Reports cite: "IRSA, Gaia Source Catalogue DR3, doi:10.26131/IRSA544". IRSA's [TAP page](https://irsa.ipac.caltech.edu/docs/program_interface/TAP.html) offers "program-friendly interfaces to all of its catalogs" and states no rate limit; IRSA states no licence of its own for Gaia data, so Gaia's applies.

## VizieR — CDS, Strasbourg

Access service for the VSX catalogue (`B/vsx/vsx`), the known-variable catalogs and a copy of Gaia DR3 (`I/355/gaiadr3`). Checked 2026-12-18.

- **Hosts (TP-56):** VizieR is queried at the Center for Astrophysics | Harvard & Smithsonian (`vizier.cfa.harvard.edu`; verified 2026-12-19 to serve `B/vsx/vsx` in the same format) first, then at the Inter-University Institute for Data Intensive Astronomy, Cape Town (`vizier.idia.ac.za`; an official VizieR mirror listed by CDS, verified 2026-12-19 to serve `B/vsx/vsx` identically), then at CDS (`vizier.cds.unistra.fr`), all over HTTPS. The CDS terms cover mirror sites, so the same terms apply to data served by CfA and IDIA.

- **Terms** ([CDS legal notice](https://cds.unistra.fr/legals/)): users must comply with the licence specific to each dataset, shown on that dataset's page; public-information datasets are under an open licence, ODbL, or CC-BY. Commercial use of CDS content other than the datasets requires CDS's written consent.
- **Datasets without a licence of their own:** varstar-preflight assumes (decided 2026-12-23) that a VizieR dataset showing no licence of its own is under CDS's default open licence for public-information datasets (open licence, ODbL or CC-BY). The CDS citation requirement below still applies, as does any acknowledgment the dataset's authors ask for (e.g. ASAS-SN's). A dataset's licence or metadata shown on an official mirror counts as CDS's own.
- **Acknowledgment** ([CDS legal notice](https://cds.unistra.fr/legals/), "Consulting and downloading data"; terms last updated 2026-01-07, read 2026-12-19): datasets must be cited in any work or product that uses them, with the DOI if available and the CDS service that supplied them, at least "CDS/VizieR". VizieR's metadata for `B/vsx` gives no DOI (checked 2026-12-19), so reports cite: "CDS/VizieR, catalogue B/vsx". CDS's fuller recommended citation sentences (the "one of these citations" page) are **to be confirmed**: that page and the dataset pages were unavailable on 2026-12-19.

## AAVSO International Variable Star Index (VSX) — AAVSO

Used for the duplicate check and catalog periods, via VizieR `B/vsx/vsx`; its submission guidance defines the `COMPLETENESS` requirements. All pages below were checked 2026-12-19 (vsx.aavso.org and aavso.org answered automated requests that day).

- **In brief** (VizieR and VSX terms together): VSX data, read through CDS VizieR, must be cited with CDS/VizieR; AAVSO allows its VSX material to be used for personal, non-commercial purposes only.
- **Acknowledgment** ([VSX Acknowledgments page](https://vsx.aavso.org/index.php?view=about.acknowledgments), "VSX in Your Research"): "This research has made use of the International Variable Star Index (VSX) database, operated at AAVSO, Cambridge, Massachusetts, USA."
- **Reference:** VizieR's metadata for B/vsx (checked 2026-12-19) names the origin to cite, bibcode `2006SASS...25...47W`, creator "Watson C.": reports cite "Watson, C., et al. 2006, SASS 25, 47 (2006SASS...25...47W)".
- **Copyright and trademarks** ([VSX Copyright page](https://vsx.aavso.org/index.php?view=about.copyright)): material on the VSX site is © AAVSO or the original creator; permission is granted to display, copy, and download it for personal, non-commercial use only, without modification, and it may not be mirrored on another server without AAVSO's permission. "The International Variable Star Index", "VSX" and the light curve logo are trademarks of AAVSO. varstar-preflight reads VSX through VizieR, never the VSX site, and keeps only a local per-user cache (TP-11). This project was renamed from VSXlint to varstar-preflight on 2026-12-19 so that its name does not use the VSX trademark.
- **Licence of `B/vsx` on VizieR:** none of its own (VizieR metadata at the IDIA mirror, checked 2026-12-23), so CDS's default open licence is assumed (see VizieR above). AAVSO's own terms above still apply.
- **Submission requirements** (profile `requirements-2026-12-19`, reviewed by the maintainer 2026-12-23, `SPEC.md` §3.2 #5). VSX does not version its requirements, so the profile records the date these pages were read. The profile is the maintainer's best-effort reading of these public pages, not reviewed by VSX moderators or AAVSO; the pages and the moderators always take precedence:
  - [VSX submission guidelines](https://vsx.aavso.org/index.php?view=about.notice) ("Submitting Variables to VSX"): required fields (V), magnitude range forms (IV.c), HJD epoch (V.d), survey ID (V.a), survey references (IX), companion distances per survey (V.f, used for `psf_radius_arcsec` and `aperture_radius_arcsec`), survey magnitude limits (V.e), submission limits (I).
  - [VSX FAQ](https://vsx.aavso.org/index.php?view=about.faq): phase plot required for periodic variables; contamination remark example.
  - [VSX manual (PDF)](https://vsx.aavso.org/_images/Manual.pdf): epoch of minimum or maximum by type; "VSX expects HJD for the epoch".
  - [Forum post by S. Otero, 2026-07-27](https://forums.aavso.org/t/new-people-submitting-to-vsx-things-to-keep-in-mind/4856): remarks only for information the form fields cannot hold.
  - [Blog post by S. Otero, "Artificial Intelligence and the Future of VSX", 2026-11-24](https://aavso.org/blog/ai-and-vsx/): 1 submission for first-time submitters until approved, then 5 per week; missing references and literature checks as the most common problems; VSX 2.0 announced for 2027.
  - Also consulted, not used as a source: [mferraznw/vsx-submitter-skills](https://github.com/mferraznw/vsx-submitter-skills) (MIT), an independent submitter aid whose `obligations.json` (reviewed 2026-11-27) pointed to these pages.

## Known-variable catalogs on VizieR (TP-45)

Used by `KNOWN_VARIABLES` (`SPEC.md` §3.2 #7) to find whether a candidate is already in a published catalog of variable stars. All four tables are read in one query through the same VizieR hosts as VSX (see VizieR above). Checked 2026-12-23.

- **In brief:** Gaia variability data is CC BY-NC 3.0 IGO (not for commercial use); the ZTF and ATLAS catalogs are CC BY 4.0, and the ASAS-SN catalog is taken to be under CDS's default open licence; all must be cited, with CDS/VizieR.
- **Catalogs, licences and pages** (read 2026-12-23 unless stated):
  - `I/358/vclassre`, Gaia DR3 variability classifications: CC BY-NC 3.0 IGO, as Gaia above ([Gaia license page](https://www.cosmos.esa.int/web/gaia-users/license), read 2026-12-18). Its [ReadMe at the CfA mirror](https://vizier.cfa.harvard.edu/ftp/cats/I/358/ReadMe) says "Acknowledge and cite Gaia DR3" and points to Gaia's credits page.
  - `J/ApJS/249/18/table2`, ZTF periodic variables (Chen et al. 2020): CC BY 4.0, on the authors' [Zenodo record of the catalog](https://zenodo.org/records/3886372).
  - `J/AJ/156/241/table4`, ATLAS variables (Heinze et al. 2018): CC BY 4.0, on [MAST's ATLAS-VAR page](https://archive.stsci.edu/hlsp/atlas-var) ("These HLSP data products are licensed for use under CC BY 4.0"; DOI 10.17909/T9H98D).
  - `II/366/catv2021`, ASAS-SN variables: no licence of its own in VizieR's metadata, its [ReadMe at the CfA mirror](https://vizier.cfa.harvard.edu/ftp/cats/II/366/ReadMe) or the [ASAS-SN Variable Stars Database](https://asas-sn.osu.edu/variables), so CDS's default open licence is assumed (see VizieR above, [CDS legal notice](https://cds.unistra.fr/legals/)). Both pages ask publications using ASAS-SN light curves to cite Shappee et al. 2014 and one of the catalog papers.
- **Acknowledgment:** the Gaia DPAC sentence above, because `I/358` is Gaia data; the other three providers ask for citations only.
- **References:** each catalog's CDS dataset DOI and paper, as given in the `#INFO cites` and `citation` lines of [VizieR's answer for the four tables at the CfA mirror](https://vizier.cfa.harvard.edu/viz-bin/asu-tsv?-source=I/358/vclassre+J/ApJS/249/18/table2+J/AJ/156/241/table4+II/366/catv2021) (no DOI is given for `II/366`), the Gaia papers above, and the ASAS-SN papers its pages ask for:
  - CDS/VizieR, catalogue I/358, doi:10.26093/cds/vizier.1358
  - Gaia Collaboration 2023, A&A 674, A20 (2023A&A...674A..20D)
  - CDS/VizieR, catalogue J/ApJS/249/18, doi:10.26093/cds/vizier.22490018
  - Chen, X., et al. 2020, ApJS 249, 18 (2020ApJS..249...18C)
  - CDS/VizieR, catalogue J/AJ/156/241, doi:10.26093/cds/vizier.51560241
  - Heinze, A. N., et al. 2018, AJ 156, 241 (2018AJ....156..241H)
  - CDS/VizieR, catalogue II/366
  - Shappee, B. J., et al. 2014, ApJ 788, 48 (2014ApJ...788...48S)
  - Jayasinghe, T., et al. 2018, MNRAS 477, 3145 (2018MNRAS.477.3145J)
- **Interface:** VizieR's ASU tab-separated interface, one request for all four tables (`-source` lists them); format and columns checked against the CfA and IDIA mirrors 2026-12-23.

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
