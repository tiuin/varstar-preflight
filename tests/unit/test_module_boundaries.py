"""Module-boundary rules from AGENTS.md, enforced by parsing source files.

Nothing under ``src/`` is imported: the rules are checked on the syntax tree,
so a violation is caught even in code that would fail to import.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
PACKAGE = "varstar_preflight"

NETWORK_CLIENTS = frozenset(
    {
        "aiohttp",
        "astroquery",
        "http",
        "httpx",
        "pyvo",
        "requests",
        "socket",
        "urllib",
        "urllib3",
    }
)


@dataclass(frozen=True)
class Rule:
    """Import rule for every module at or below one package path.

    ``allowed_internal`` is an allowlist of ``varstar_preflight`` modules;
    ``None`` means any ``varstar_preflight`` module except those in
    ``forbidden_internal``.
    """

    allowed_internal: frozenset[str] | None
    forbidden_internal: frozenset[str] = field(default_factory=frozenset)
    forbidden_external: frozenset[str] = field(default_factory=frozenset)


# One entry per bullet in AGENTS.md "Module Boundaries".
RULES: dict[str, Rule] = {
    "varstar_preflight.cli": Rule(
        allowed_internal=frozenset(
            {
                "varstar_preflight.api",
                "varstar_preflight.report",
                "varstar_preflight.models",
            }
        ),
        forbidden_external=NETWORK_CLIENTS,
    ),
    "varstar_preflight.checks": Rule(
        allowed_internal=frozenset(
            {
                "varstar_preflight.models",
                "varstar_preflight.config",
                "varstar_preflight.checks",
            }
        ),
        forbidden_external=NETWORK_CLIENTS,
    ),
    "varstar_preflight.adapters": Rule(
        allowed_internal=None,
        forbidden_internal=frozenset(
            {
                "varstar_preflight.cli",
                "varstar_preflight.plotting",
                "varstar_preflight.checks",
            }
        ),
    ),
    "varstar_preflight.plotting": Rule(
        allowed_internal=frozenset({"varstar_preflight.models"})
    ),
    "varstar_preflight.api": Rule(
        allowed_internal=None, forbidden_internal=frozenset({"varstar_preflight.cli"})
    ),
    "varstar_preflight.report": Rule(
        allowed_internal=frozenset({"varstar_preflight.models"})
    ),
    "varstar_preflight.provenance": Rule(
        allowed_internal=frozenset(
            {"varstar_preflight.models", "varstar_preflight.config"}
        ),
        forbidden_external=NETWORK_CLIENTS,
    ),
    "varstar_preflight.models": Rule(allowed_internal=frozenset()),
    "varstar_preflight.config": Rule(allowed_internal=frozenset()),
    "varstar_preflight.__main__": Rule(
        allowed_internal=frozenset({"varstar_preflight.cli"})
    ),
}

# Runtime dependencies and the modules that may import them: the "May be
# imported by" column of SPEC 6.1.
RUNTIME_DEPENDENCIES: dict[str, frozenset[str]] = {
    "astropy": frozenset(
        {
            "varstar_preflight.models",
            "varstar_preflight.checks",
            "varstar_preflight.api",
            "varstar_preflight.adapters",
        }
    ),
    "pydantic": frozenset(
        {
            "varstar_preflight.models",
            "varstar_preflight.config",
            "varstar_preflight.provenance",
        }
    ),
}

# The package root only re-exports the public API; it has no rule of its own.
UNRULED = frozenset({PACKAGE})

# Wall-clock reads and sleeps are allowed only at injected seams (AGENTS.md).
CLOCK_CALLS = {
    "datetime": frozenset({"now", "utcnow", "today"}),
    "date": frozenset({"today"}),
    "time": frozenset({"time", "time_ns", "sleep", "monotonic", "perf_counter"}),
}
CLOCK_SEAMS: dict[str, frozenset[str]] = {
    "varstar_preflight.provenance": frozenset({"datetime.now"}),
    # Real monotonic clock and sleep behind PoliteClient's injected seams.
    "varstar_preflight.adapters.http_client": frozenset(
        {"time.monotonic", "time.sleep"}
    ),
}


def within(name: str, prefix: str) -> bool:
    return name == prefix or name.startswith(prefix + ".")


def module_name(path: Path) -> str:
    parts = list(path.relative_to(SRC).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def rule_for(module: str) -> Rule | None:
    matches = [prefix for prefix in RULES if within(module, prefix)]
    return RULES[max(matches, key=len)] if matches else None


def source_files() -> list[Path]:
    return sorted((SRC / PACKAGE).rglob("*.py"))


def known_modules() -> frozenset[str]:
    return frozenset(module_name(p) for p in source_files())


def resolve_from(module: str, is_package: bool, node: ast.ImportFrom) -> str:
    """Absolute name of the module an ``ImportFrom`` reads from."""
    if node.level == 0:
        return node.module or ""
    base = module.split(".")
    if not is_package:
        base = base[:-1]
    base = base[: len(base) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else []))


def imported_names(
    module: str, is_package: bool, tree: ast.Module, known: frozenset[str]
) -> list[tuple[str, int, bool]]:
    """``(imported module, line, at import time)`` for every import in ``tree``.

    Imports inside function bodies are not executed at import time (lazy).
    """
    found: list[tuple[str, int, bool]] = []

    def visit(node: ast.AST, in_function: bool) -> None:
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((alias.name, node.lineno, not in_function))
        elif isinstance(node, ast.ImportFrom):
            source = resolve_from(module, is_package, node)
            for alias in node.names:
                candidate = f"{source}.{alias.name}"
                target = candidate if candidate in known else source
                found.append((target, node.lineno, not in_function))
        in_function = in_function or isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
        )
        for child in ast.iter_child_nodes(node):
            visit(child, in_function)

    visit(tree, False)
    return found


def clock_uses(tree: ast.Module) -> list[tuple[str, int]]:
    """``("datetime.now", line)`` for clock calls and ``from time import sleep``."""
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            owner = node.func.value
            owner_name = (
                owner.id
                if isinstance(owner, ast.Name)
                else owner.attr
                if isinstance(owner, ast.Attribute)
                else None
            )
            if owner_name in CLOCK_CALLS and node.func.attr in CLOCK_CALLS[owner_name]:
                found.append((f"{owner_name}.{node.func.attr}", node.lineno))
        elif isinstance(node, ast.ImportFrom) and node.module == "time":
            for alias in node.names:
                if alias.name in CLOCK_CALLS["time"]:
                    found.append((f"time.{alias.name}", node.lineno))
    return found


def find_violations(
    module: str, source: str, known: frozenset[str], is_package: bool = False
) -> list[str]:
    tree = ast.parse(source)
    rule = rule_for(module)
    violations: list[str] = []
    allowed_clock = CLOCK_SEAMS.get(module, frozenset())
    for call, line in clock_uses(tree):
        if call not in allowed_clock:
            violations.append(f"{module}:{line} uses {call}: inject the clock instead")
    for target, line, eager in imported_names(module, is_package, tree, known):
        top = target.split(".")[0]
        where = f"{module}:{line} imports {target}"
        if top == "matplotlib":
            if not within(module, "varstar_preflight.plotting"):
                violations.append(
                    f"{where}: matplotlib is for varstar_preflight.plotting only"
                )
            elif eager:
                violations.append(f"{where}: matplotlib must be imported lazily")
        importers = RUNTIME_DEPENDENCIES.get(top)
        if importers is not None and not any(within(module, m) for m in importers):
            violations.append(f"{where}: not listed for {top} in SPEC 6.1")
        if rule is None:
            continue
        if top == PACKAGE:
            if within(target, module):
                continue
            if rule.allowed_internal is not None and not any(
                within(target, allowed) for allowed in rule.allowed_internal
            ):
                violations.append(f"{where}: not in the allowed list")
            if any(within(target, banned) for banned in rule.forbidden_internal):
                violations.append(f"{where}: forbidden")
        elif top in rule.forbidden_external:
            violations.append(f"{where}: network client forbidden here")
    return violations


def test_source_tree_exists() -> None:
    assert source_files(), f"no Python files under {SRC / PACKAGE}"


def test_every_module_has_a_rule() -> None:
    unruled = sorted(
        m for m in known_modules() if m not in UNRULED and rule_for(m) is None
    )
    assert not unruled, f"add these modules to RULES (and AGENTS.md): {unruled}"


@pytest.mark.parametrize(
    "path", source_files(), ids=lambda p: module_name(p) or PACKAGE
)
def test_module_respects_boundaries(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    violations = find_violations(
        module_name(path), source, known_modules(), path.name == "__init__.py"
    )
    assert not violations, "\n".join(violations)


# The checker itself must catch violations, or the tests above prove nothing.
KNOWN = frozenset(
    {
        "varstar_preflight",
        "varstar_preflight.api",
        "varstar_preflight.cli",
        "varstar_preflight.config",
        "varstar_preflight.models",
        "varstar_preflight.plotting",
        "varstar_preflight.report",
        "varstar_preflight.checks",
        "varstar_preflight.checks.alias",
        "varstar_preflight.adapters",
        "varstar_preflight.adapters.gaia",
        "varstar_preflight.provenance",
    }
)


@pytest.mark.parametrize(
    ("module", "source"),
    [
        ("varstar_preflight.cli", "from varstar_preflight.adapters import gaia"),
        ("varstar_preflight.cli", "import varstar_preflight.adapters.gaia"),
        ("varstar_preflight.cli", "import requests"),
        ("varstar_preflight.checks.alias", "from ..adapters import gaia"),
        ("varstar_preflight.checks.alias", "import urllib.request"),
        ("varstar_preflight.checks.alias", "from varstar_preflight import plotting"),
        (
            "varstar_preflight.adapters.gaia",
            "from varstar_preflight.checks import alias",
        ),
        ("varstar_preflight.api", "from varstar_preflight import cli"),
        ("varstar_preflight.models", "from varstar_preflight import config"),
        ("varstar_preflight.config", "from . import models"),
        ("varstar_preflight.report", "from varstar_preflight import api"),
        ("varstar_preflight.plotting", "import matplotlib.pyplot as plt"),
        ("varstar_preflight.api", "def f():\n    import matplotlib\n"),
        ("varstar_preflight.provenance", "from varstar_preflight import api"),
        ("varstar_preflight.api", "from datetime import datetime\nx = datetime.now()"),
        ("varstar_preflight.api", "import datetime\nx = datetime.datetime.utcnow()"),
        ("varstar_preflight.adapters.gaia", "import time\ntime.sleep(1)"),
        ("varstar_preflight.adapters.gaia", "from time import sleep"),
        ("varstar_preflight.checks.alias", "import time\nt = time.monotonic()"),
        ("varstar_preflight.provenance", "import time\ntime.sleep(1)"),
        ("varstar_preflight.cli", "from pydantic import ValidationError"),
        ("varstar_preflight.report", "import astropy.units as u"),
    ],
)
def test_checker_flags_violation(module: str, source: str) -> None:
    assert find_violations(module, source, KNOWN)


@pytest.mark.parametrize(
    ("module", "source"),
    [
        ("varstar_preflight.cli", "from varstar_preflight import api, models, report"),
        (
            "varstar_preflight.checks.alias",
            "from varstar_preflight import config, models\nimport astropy",
        ),
        ("varstar_preflight.checks.alias", "from . import alias"),
        (
            "varstar_preflight.adapters.gaia",
            "from varstar_preflight import config, models\nimport requests",
        ),
        (
            "varstar_preflight.api",
            "from varstar_preflight import adapters, checks, plotting",
        ),
        (
            "varstar_preflight.plotting",
            "def plot():\n    import matplotlib.pyplot as plt\n",
        ),
        ("varstar_preflight.models", "import math"),
        (
            "varstar_preflight.provenance",
            "from varstar_preflight import config, models",
        ),
        (
            "varstar_preflight.provenance",
            "from datetime import datetime\nx = datetime.now()",
        ),
        ("varstar_preflight.api", "from varstar_preflight import provenance"),
        ("varstar_preflight.adapters.gaia", "from astropy.time import Time"),
        ("varstar_preflight.config", "from pydantic import BaseModel"),
    ],
)
def test_checker_allows_permitted_import(module: str, source: str) -> None:
    assert find_violations(module, source, KNOWN) == []
