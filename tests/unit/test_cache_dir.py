"""Cache directory resolution (TP-06): every platform branch, on any OS."""

from __future__ import annotations

from pathlib import Path

import pytest

from varstar_preflight.adapters.cache_dir import CACHE_DIR_ENV, default_cache_dir

HOME = Path("/home/tester")


def test_override_wins_on_every_platform(tmp_path: Path) -> None:
    env = {CACHE_DIR_ENV: str(tmp_path), "XDG_CACHE_HOME": "/xdg"}
    for platform in ("linux", "darwin", "win32"):
        assert default_cache_dir(env, platform, HOME) == tmp_path


def test_relative_override_is_rejected() -> None:
    with pytest.raises(ValueError, match=CACHE_DIR_ENV):
        default_cache_dir({CACHE_DIR_ENV: "cache"}, "linux", HOME)


def test_empty_override_is_ignored() -> None:
    assert default_cache_dir({CACHE_DIR_ENV: ""}, "linux", HOME) == (
        HOME / ".cache" / "varstar-preflight"
    )


def test_override_expands_user() -> None:
    result = default_cache_dir({CACHE_DIR_ENV: "~/vp-cache"}, "linux", HOME)
    assert result.is_absolute()
    assert result.name == "vp-cache"


@pytest.mark.parametrize(
    ("xdg", "expected"),
    [
        (None, HOME / ".cache" / "varstar-preflight"),
        ("", HOME / ".cache" / "varstar-preflight"),
        ("relative/dir", HOME / ".cache" / "varstar-preflight"),
        ("/var/xdg", Path("/var/xdg") / "varstar-preflight"),
    ],
)
def test_linux_follows_xdg(xdg: str | None, expected: Path) -> None:
    env = {} if xdg is None else {"XDG_CACHE_HOME": xdg}
    assert default_cache_dir(env, "linux", HOME) == expected


def test_macos() -> None:
    assert default_cache_dir({}, "darwin", HOME) == (
        HOME / "Library" / "Caches" / "varstar-preflight"
    )


def test_windows_uses_localappdata() -> None:
    local = "C:/Users/tester/AppData/Local"
    assert default_cache_dir({"LOCALAPPDATA": local}, "win32", HOME) == (
        Path(local) / "varstar-preflight" / "Cache"
    )


def test_windows_without_localappdata() -> None:
    assert default_cache_dir({}, "win32", HOME) == (
        HOME / "AppData" / "Local" / "varstar-preflight" / "Cache"
    )


def test_nothing_is_created(tmp_path: Path) -> None:
    target = tmp_path / "not-yet"
    default_cache_dir({CACHE_DIR_ENV: str(target)}, "linux", HOME)
    assert not target.exists()
