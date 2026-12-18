# CLAUDE.md

See [AGENTS.md](AGENTS.md) for all repository engineering, module-boundary, and testing rules.

## Source of Truth
- Behavior & contracts: `SPEC.md`
- Testing & fixtures: `TESTING.md`
- Task IDs (`TP-NN`): `BACKLOG.md`

## Verification Before Handoff
```bash
ruff check . && ruff format --check .
mypy src/vsxlint
pytest -m "not network"
```
