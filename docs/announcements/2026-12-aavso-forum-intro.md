**varstar-preflight: a free pre-submission checker for VSX candidates**

Hello all,

An LLM-assisted software development experiment on a well-bounded problem led me to build **varstar-preflight**: a checker that runs before one submits a variable-star candidate to VSX, based on my reading of the VSX guidelines. The tool itself uses no AI and writes nothing for your submission; it only checks what you give it. (I used Claude code to help develop it; _when it runs: it uses no AI_ ; it is just a simple checker tool. I'm not affiliated with AAVSO.

**What it checks:** existing VSX and survey-catalogue entries, blending by neighbors, period aliases, asteroids, magnitudes outside the survey's useful range, and missing details (epoch, survey ID, references). Each finding gives a plain reason. A check it can't run is reported as not checked, never as passed. Reports include the citations each data provider asks for. It doesn't analyze light curves or plot; existing tools like VStar already do that.

**How it runs:** offline from its cache by default. With `--online` it queries VizieR, Gaia and the minor-planet service, using mirrors first and limiting its own request rate. It never submits anything. Its reports are advisory; submitters and moderators decide.

**Known gap:** SIMBAD lookups and CDS's citation wording will be added once CDS is back online to test against.

If you're new to VSX, read the [AAVSO VSX submission guidelines](https://vsx.aavso.org/index.php?view=about.notice) and Sebastian Otero's forum post [New people submitting to VSX: things to keep in mind](https://forums.aavso.org/t/new-people-submitting-to-vsx-things-to-keep-in-mind/4856) first. This tool only aids to catch mechanical slips; it doesn't replace human submitters or moderators.

```
pip install "git+https://github.com/tiuin/varstar-preflight.git@v1.0.0"
```

Python 3.11+, Apache 2.0. Guide and examples: https://github.com/tiuin/varstar-preflight

Corrections are welcome as GitHub issues, especially if I've read the VSX rules wrong, etc.

Clear skies, steady seeing, and happy hunting!
