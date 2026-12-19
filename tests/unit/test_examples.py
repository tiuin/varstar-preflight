"""EXAMPLES.md is generated output and must match the code (TP-32)."""

from __future__ import annotations

from tests.golden.test_golden import case_input, load_case
from tests.tools import write_examples


def test_examples_match_their_generator() -> None:
    committed = write_examples.EXAMPLES.read_text(encoding="utf-8")
    assert committed == write_examples.render(), (
        "EXAMPLES.md is out of date: run .venv/bin/python -m tests.tools.write_examples"
    )


def test_example_command_matches_the_case() -> None:
    """The shown command gives the same inputs as the case it claims to be."""
    case = load_case(
        write_examples.ROOT
        / "tests"
        / "golden"
        / "cases"
        / f"{write_examples.CASE}.yaml"
    )
    inputs = case_input(case)
    text = write_examples.render()
    for name, value in inputs.items():
        if name == "offline":
            continue
        flag = "--" + name.replace("_", "-")
        assert f"{flag} {value}" in text, f"{flag} {value} is not in the command"
