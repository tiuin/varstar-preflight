"""Reading VizieR ``asu-tsv`` answers, shared by every VizieR adapter (SPEC 5).

VSX (``B/vsx/vsx``), the known-variable catalogs and VizieR's copy of Gaia
DR3 (``I/355/gaiadr3``) are all asked through VizieR's ASU tab-separated
interface, at the hosts in ``config.KNOWN_HOSTS``.

An answer is ``#`` comment lines (the answering server, then per table a
``#Table`` line, its title and column descriptions), and per table that holds
rows: a header line, a units line, a dashes line and one tab-separated line
per row. Each adapter checks its own tables, columns and units; this module
only splits the answer up and checks the layout. Anything else is
``ResponseError``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from varstar_preflight.adapters.cache import ResponseError
from varstar_preflight.config import KNOWN_HOSTS

ASU_TSV_PATH = "/viz-bin/asu-tsv"

# The header names the answering server, e.g. "VizieR Astronomical Server
# vizier.cfa.harvard.edu".
_SERVER = re.compile(r"^#\s*VizieR Astronomical Server\s+(\S+)", re.M)


def endpoint(host: str) -> str:
    """The ASU tab-separated URL on ``host``."""
    return f"https://{host}{ASU_TSV_PATH}"


def answering_host(text: str) -> str | None:
    """The known VizieR host an answer names, if any (only known hosts are
    echoed, so an answer cannot put anything else in a report)."""
    match = _SERVER.search(text)
    if match is None or match.group(1) not in KNOWN_HOSTS["vizier"]:
        return None
    return match.group(1)


def lines_of(text: str) -> list[str]:
    """The answer's lines, without line-end carriage returns."""
    return [line.rstrip("\r") for line in text.split("\n")]


def is_data(line: str) -> bool:
    """A line of a table block: not blank and not a ``#`` comment."""
    return bool(line.strip()) and not line.startswith("#")


@dataclass(frozen=True)
class Block:
    """One table's rows: column names and units as given, cells per row."""

    names: tuple[str, ...]
    units: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


def read_block(data: list[str], table: str) -> Block | None:
    """The block made of a table's ``data`` lines; ``None`` if it has none.

    Checks the header, units and dashes lines and that every row has one
    cell per column; ``table`` names the table in errors.
    """
    if not data:
        return None
    if len(data) < 3:
        raise ResponseError(f"{table}: truncated table header")
    header, units, dashes, *rows = data
    if set(dashes.replace("\t", "")) != {"-"}:
        raise ResponseError(f"{table}: missing header separator")
    names = tuple(cell.strip() for cell in header.split("\t"))
    cells = [tuple(row.split("\t")) for row in rows]
    for row in cells:
        if len(row) != len(names):
            raise ResponseError(f"{table}: expected {len(names)} cells, got {len(row)}")
    return Block(
        names=names,
        units=tuple(cell.strip() for cell in units.split("\t")),
        rows=tuple(cells),
    )
