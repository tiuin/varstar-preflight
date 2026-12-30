"""Known solar-system objects near a position at an epoch: IMCCE SkyBoT (TP-10).

Uses the SkyBoT cone-search web service in its plain-text form
(https://ssp.imcce.fr/webservices/skybot/). The response shape was checked
against the live service on 2026-12-19:

- objects found: HTTP 200, ``# Flag: 1``, ``# Ticket: ...``, a ``# Num | Name
  | ...`` header and one ``|``-separated line per object (RA in sexagesimal
  hours, Dec in sexagesimal degrees, J2000 equatorial);
- nothing found: HTTP 204 with an empty body (``# Flag: 0`` is accepted too);
- comets (checked 2026-12-30): class ``Comet``, the full designation in the
  ``Num`` column (``62P/Tsuchinshan``) and a short one in ``Name`` (``62P``),
  and a magnitude of ``0.0`` when none is predicted;
- moons come with the planets, class ``Satellite``, many without a magnitude;
- a bad request: HTTP 400 with ``# Flag: -1`` (the client reports it as
  ``BAD_RESPONSE``).

The observer is the geocentre (``-loc=500``): ground-based survey sites shift
main-belt asteroids by a few arcsec at most, well inside ``sso_radius_arcsec``.
"""

from __future__ import annotations

import re

from varstar_preflight.adapters.cache import (
    CacheKey,
    CachePolicy,
    DiskCache,
    ResponseError,
    cached_query,
)
from varstar_preflight.adapters.http_client import HttpRequest, PoliteClient
from varstar_preflight.adapters.tabular import optional_float
from varstar_preflight.config import Config
from varstar_preflight.models import (
    CatalogResult,
    QueryContext,
    Source,
    SsoObject,
    Unavailable,
)

SKYBOT_SERVICE = "skybot"
SKYBOT_CONESEARCH_PATH = "/webservices/skybot/api/conesearch.php"


def endpoint(host: str) -> str:
    """The service URL on ``host``, one of ``config.mirrors`` (TP-56)."""
    return f"https://{host}{SKYBOT_CONESEARCH_PATH}"


MJD_TO_JD = 2400000.5
GEOCENTRE = "500"
# Bit mask of object kinds to return: asteroids, planets (with moons), comets.
ALL_OBJECT_KINDS = "111"

COLUMNS = (
    "Num",
    "Name",
    "RA(h)",
    "DE(deg)",
    "Class",
    "Mv",
    "Err(arcsec)",
    "d(arcsec)",
)
COMET_CLASS = "Comet"
FLAG_PATTERN = re.compile(r"^# Flag: (-?\d+)\s*$")


class SkybotAdapter:
    """Cached, polite SkyBoT cone searches."""

    def __init__(
        self,
        cache: DiskCache,
        client: PoliteClient,
        config: Config,
    ) -> None:
        if client.source is not Source.SKYBOT:
            raise ValueError("the SkyBoT adapter needs the SkyBoT client")
        self._cache = cache
        self._client = client
        self._policy = CachePolicy.for_source(config, Source.SKYBOT)
        self._coord_decimals = config.cache_coord_decimals
        self._urls = tuple(endpoint(host) for host in config.mirrors.skybot)

    def cone(
        self,
        context: QueryContext,
        *,
        ra_deg: float,
        dec_deg: float,
        radius_arcsec: float,
        epoch_mjd_utc: float,
    ) -> CatalogResult[SsoObject] | Unavailable:
        key = CacheKey.of(
            Source.SKYBOT,
            SKYBOT_SERVICE,
            {
                "ra_deg": ra_deg,
                "dec_deg": dec_deg,
                "radius_arcsec": radius_arcsec,
                "epoch_mjd_utc": epoch_mjd_utc,
            },
            self._coord_decimals,
        )
        requests = tuple(
            HttpRequest(
                "GET",
                url,
                (
                    ("-ep", repr(key.number("epoch_mjd_utc") + MJD_TO_JD)),
                    ("-ra", repr(key.number("ra_deg"))),
                    ("-dec", repr(key.number("dec_deg"))),
                    ("-rd", repr(key.number("radius_arcsec") / 3600.0)),
                    ("-mime", "text"),
                    ("-output", "object"),
                    ("-loc", GEOCENTRE),
                    ("-filter", "0"),
                    ("-objFilter", ALL_OBJECT_KINDS),
                    ("-refsys", "EQJ2000"),
                    ("-from", "varstar-preflight"),
                ),
            )
            for url in self._urls
        )
        return cached_query(
            self._cache,
            context,
            key,
            self._policy,
            lambda: self._client.fetch_first(requests, parse_skybot_text),
            parse_skybot_text,
        )


def parse_skybot_text(text: str) -> tuple[SsoObject, ...]:
    """Objects in a SkyBoT plain-text cone-search response."""
    lines = [line.rstrip("\r") for line in text.split("\n") if line.strip()]
    if not lines:
        return ()  # HTTP 204: nothing in the cone
    flag = FLAG_PATTERN.match(lines[0])
    if flag is None:
        raise ResponseError(f"not a SkyBoT response: {lines[0]!r}")
    if flag.group(1) == "0":
        return ()
    if flag.group(1) != "1":
        raise ResponseError(f"SkyBoT error: {' '.join(lines[1:])[:200]!r}")
    header = next((line for line in lines if line.startswith("# Num ")), None)
    if header is None:
        raise ResponseError("missing column header")
    if tuple(_cells(header.removeprefix("#"))) != COLUMNS:
        raise ResponseError(f"unexpected columns: {header!r}")
    return tuple(_object(line) for line in lines if not line.startswith("#"))


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.split("|")]


def _object(line: str) -> SsoObject:
    cells = _cells(line)
    if len(cells) != len(COLUMNS):
        raise ResponseError(f"expected {len(COLUMNS)} cells, got {len(cells)}")
    cell = dict(zip(COLUMNS, cells, strict=True))
    name = cell["Name"]
    if not name:
        raise ResponseError("object without a name")
    number = cell["Num"]
    is_comet = cell["Class"] == COMET_CLASS
    if number not in ("", "-"):
        name = number if is_comet else f"({number}) {name}"
    mv = cell["Mv"]
    try:
        return SsoObject(
            name=name,
            ra_deg=(15.0 * _sexagesimal(cell["RA(h)"], "RA(h)")) % 360.0,
            dec_deg=_sexagesimal(cell["DE(deg)"], "DE(deg)"),
            vmag=_magnitude(mv, is_comet),
            is_comet=is_comet,
        )
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        raise ResponseError(f"invalid SkyBoT row: {exc}") from exc


def _magnitude(text: str, is_comet: bool) -> float | None:
    """Predicted V, or ``None``. For a comet, SkyBoT's 0.0 means no prediction."""
    value = None if text == "-" else optional_float(text, "Mv")
    return None if is_comet and value == 0.0 else value


def _sexagesimal(text: str, column: str) -> float:
    """``"+12 00 33.030"`` -> 12.009175; the sign applies to the whole value."""
    parts = text.split()
    if len(parts) != 3:
        raise ResponseError(f"{column}: not sexagesimal: {text!r}")
    sign = -1.0 if parts[0].startswith("-") else 1.0
    try:
        d, m, s = (abs(float(part)) for part in parts)
    except ValueError as exc:
        raise ResponseError(f"{column}: not sexagesimal: {text!r}") from exc
    if m >= 60.0 or s >= 60.0:
        raise ResponseError(f"{column}: minutes or seconds out of range: {text!r}")
    return sign * (d + m / 60.0 + s / 3600.0)
