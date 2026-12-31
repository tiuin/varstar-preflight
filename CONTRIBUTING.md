# Contributing to varstar-preflight

varstar-preflight is licensed under Apache-2.0. By contributing, you agree your contribution is your original work (or from an Apache-2.0-compatible source, attributed) and is licensed under Apache-2.0.

## Architecture

See [docs/architecture.md](docs/architecture.md): how an audit flows through the package, what each module owns, and the rules that keep that shape.

## Rules

The engineering, data-licensing, and testing rules live in one place, [AGENTS.md](AGENTS.md), and apply to human and AI contributors alike. The most important:

- **Never commit real catalog or service data** (VSX, Gaia, SkyBoT, VizieR, SIMBAD, ...). Test fixtures are synthetic, with clearly fake identifiers. Real-object checks are stored outside the repository and referenced by URL and checksum ([TESTING.md](TESTING.md) §5).
- **Write original prose.** Don't paste text from provider documentation into code, comments, or messages; link to it.
- **No live network calls in default tests.** Network tests are opt-in (`@pytest.mark.network`).

## Before Opening a Pull Request

- [ ] Behavior matches [SPEC.md](SPEC.md); spec changes are in the same pull request.
- [ ] New rules or parsers have tests with synthetic edge cases.
- [ ] The verification commands in [AGENTS.md](AGENTS.md) pass.
- [ ] The commit message cites its `TP-NN` task from [BACKLOG.md](BACKLOG.md).

## Reporting Issues

[Open an issue](https://github.com/tiuin/varstar-preflight/issues/new/choose); the form asks for what is needed.

- **Problems:** give the command you typed, what it printed, and what you expected. Issues are public, so don't give the position of an unpublished candidate: show the problem with a known star if you can.
- **New checks:** describe the VSX requirement in your own words, link the source, and explain which submission error it prevents.
