"""Where the query cache lives on disk (TP-06, SPEC 5 "Cache location").

Resolution order:

1. ``VARSTAR_PREFLIGHT_CACHE_DIR``, if set and non-empty (must be absolute);
2. the platform's per-user cache directory:
   Windows ``%LOCALAPPDATA%\\varstar-preflight\\Cache``,
   macOS ``~/Library/Caches/varstar-preflight``,
   others ``$XDG_CACHE_HOME/varstar-preflight`` (``~/.cache`` when
   ``XDG_CACHE_HOME`` is unset, empty or relative, as the XDG spec says).

The environment, platform and home directory are parameters so every branch
can be tested on any OS. Nothing is created here: the cache makes its
directories when it first writes.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

CACHE_DIR_ENV = "VARSTAR_PREFLIGHT_CACHE_DIR"
APP_DIR_NAME = "varstar-preflight"


def default_cache_dir(
    environ: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    """The cache root for this user and platform.

    Raises ``ValueError`` if ``VARSTAR_PREFLIGHT_CACHE_DIR`` is relative: a
    cache that moves with the working directory would silently miss.
    """
    env = os.environ if environ is None else environ
    plat = sys.platform if platform is None else platform

    override = env.get(CACHE_DIR_ENV, "")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ValueError(f"{CACHE_DIR_ENV} must be an absolute path: {override!r}")
        return path

    user_home = Path.home() if home is None else home
    if plat == "win32":
        local = env.get("LOCALAPPDATA", "")
        base = Path(local) if local else user_home / "AppData" / "Local"
        return base / APP_DIR_NAME / "Cache"
    if plat == "darwin":
        return user_home / "Library" / "Caches" / APP_DIR_NAME
    xdg = env.get("XDG_CACHE_HOME", "")
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else user_home / ".cache"
    return base / APP_DIR_NAME
