"""Configuration loading, validation, overrides and config_hash (TP-05, TP-40)."""

from __future__ import annotations

import re
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

from varstar_preflight.config import (
    DEFAULT_CONFIG_RESOURCE,
    KNOWN_HOSTS,
    SERVICE_OF_HOST,
    Config,
    load_config,
)
from varstar_preflight.models import Source, Survey

# Changes only when a default value or the set of keys changes. Update it in
# the same commit as default_config.toml, after reviewing the change.
PINNED_DEFAULT_HASH = "d62c219105dfe0ea3939ce37df84c3533b4439385b0f102587aeb040dcbb8bd3"

SPEC = Path(__file__).resolve().parents[2] / "SPEC.md"


def default_data() -> dict[str, Any]:
    text = (
        resources.files("varstar_preflight")
        .joinpath(DEFAULT_CONFIG_RESOURCE)
        .read_text(encoding="utf-8")
    )
    return tomllib.loads(text)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "override.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_load() -> None:
    config = load_config()
    assert config.vsx_fail_arcsec == 2.0
    assert config.alias_orders_k == (1,)
    assert config.vsx_track_epoch_range_jyear.end is None


def test_defaults_hash_is_pinned() -> None:
    assert load_config().config_hash() == PINNED_DEFAULT_HASH


def test_spec_threshold_keys_match_config() -> None:
    """The SPEC 3.2 key list and the Config fields must not drift apart."""
    spec = SPEC.read_text(encoding="utf-8")
    line = next(ln for ln in spec.splitlines() if ln.startswith("**Thresholds**"))
    spec_keys = {name.split(".")[0] for name in re.findall(r"`([^`]+)`", line)}
    assert spec_keys == set(Config.model_fields)


def test_every_survey_has_a_psf_radius() -> None:
    radii = load_config().psf_radius_arcsec
    assert {survey: radii.get(survey) for survey in Survey} == {
        Survey.ASAS_SN: 30.0,
        Survey.ZTF: 4.0,
        Survey.ATLAS: 8.0,
        Survey.TESS: 120.0,
    }


def test_no_survey_aperture_exceeds_its_blending_radius() -> None:
    config = load_config()
    apertures = {s: config.aperture_radius_arcsec.get(s) for s in Survey}
    assert apertures == {
        Survey.ASAS_SN: 17.0,
        Survey.ZTF: 2.0,
        Survey.ATLAS: 7.0,
        Survey.TESS: 120.0,
    }
    assert all(apertures[s] <= config.psf_radius_arcsec.get(s) for s in Survey)


def test_per_source_lookup() -> None:
    config = load_config()
    assert [config.timeout_s.get(s) for s in Source] == [30.0, 30.0, 60.0, 30.0]


def test_per_service_lookup() -> None:
    """Sources read from one service share its limits and hosts (SPEC 5)."""
    config = load_config()
    assert Source.VSX.hosts == Source.KNOWN_VARIABLES.hosts == "vizier"
    assert Source.GAIA.hosts == "gaia"
    for source in Source:
        assert config.mirrors.get(source.hosts)
    # Every known host belongs to a service with its own limits.
    for hosts in KNOWN_HOSTS.values():
        for host in hosts:
            assert config.daily_request_budget.get(SERVICE_OF_HOST[host]) >= 50


def test_hash_ignores_key_order() -> None:
    data = default_data()
    reordered = dict(reversed(list(data.items())))
    assert Config.from_mapping(reordered).config_hash() == PINNED_DEFAULT_HASH


def test_hash_changes_with_any_value() -> None:
    data = default_data()
    data["psf_radius_arcsec"]["ZTF"] = 4.5
    assert Config.from_mapping(data).config_hash() != PINNED_DEFAULT_HASH


def test_override_layers_over_defaults(tmp_path: Path) -> None:
    override = write(
        tmp_path,
        "alias_rel_tol = 0.01\n"
        "[psf_radius_arcsec]\nZTF = 5.0\n"
        "[vsx_track_epoch_range_jyear]\nstart = 1950.0\n",
    )
    config = load_config(override)
    assert config.alias_rel_tol == 0.01
    assert config.psf_radius_arcsec.get("ZTF") == 5.0
    assert config.psf_radius_arcsec.get("ASAS-SN") == 30.0  # untouched default
    assert config.vsx_track_epoch_range_jyear.start == 1950.0
    assert config.config_hash() != PINNED_DEFAULT_HASH


def test_empty_override_equals_defaults(tmp_path: Path) -> None:
    assert load_config(write(tmp_path, "")).config_hash() == PINNED_DEFAULT_HASH


@pytest.mark.parametrize(
    "text",
    [
        "not_a_key = 1.0",
        "[psf_radius_arcsec]\nSDSS = 2.0",
        "[ttl_days]\nsimbad = 1.0",
        "[min_request_interval_s]\nvsx = 15.0",  # per service: vizier
        '[mirrors]\nknown_variables = ["vizier.cds.unistra.fr"]',
        "vsx_fail_arcsec = -1.0",
        "vsx_fail_arcsec = 0.0",
        "vsx_fail_arcsec = nan",
        "vsx_fail_arcsec = inf",
        'vsx_fail_arcsec = "2.0"',
        "allow_stale_offline = 1",
        "min_lightcurve_points = true",
        "min_lightcurve_points = 2.5",
        "vsx_fail_arcsec = 20.0",
        "flux_ratio_warn = 2.0",
        "target_ambiguity_arcsec = 3.0",
        "alias_rel_tol = 1.0",
        "alias_multiples = []",
        "alias_orders_k = [0]",
        "max_plausible_fractional_variation = 1.5",
        "[total_budget_s]\ngaia = 10.0",
        "[vsx_track_epoch_range_jyear]\nend = 1980.0",
        "vsx_fail_arcsec = 1979-05-27",
        "vsx_fail_arcsec = ",
        "psf_radius_arcsec = 3.0",
    ],
)
def test_invalid_override_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValueError):
        load_config(write(tmp_path, text))


def test_missing_override_file_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        load_config(tmp_path / "missing.toml")


def test_missing_key_rejected() -> None:
    data = default_data()
    del data["sso_radius_arcsec"]
    with pytest.raises(ValueError):
        Config.from_mapping(data)


def test_config_is_frozen() -> None:
    config = load_config()
    with pytest.raises(ValueError):
        config.vsx_fail_arcsec = 1.0  # type: ignore[misc]


def test_values_for_snapshot() -> None:
    snapshot = load_config().values_for(
        [
            "vsx_warn_arcsec",
            "psf_radius_arcsec.ZTF",
            "alias_multiples",
            "timeout_s.gaia",
        ]
    )
    assert snapshot == {
        "alias_multiples": (0.5, 1.0, 2.0),
        "psf_radius_arcsec.ZTF": 4.0,
        "timeout_s.gaia": 60.0,
        "vsx_warn_arcsec": 16.0,
    }
    assert list(snapshot) == sorted(snapshot)


@pytest.mark.parametrize(
    "key", ["nope", "psf_radius_arcsec", "psf_radius_arcsec.SDSS", "vsx_warn_arcsec.x"]
)
def test_values_for_unknown_key(key: str) -> None:
    with pytest.raises(KeyError):
        load_config().values_for([key])


@pytest.mark.parametrize(
    ("precision", "ok"),
    [
        (1.0e-6, True),
        (1.0, True),
        (0.001, True),
        (5.0e-7, False),
        (1.0e-13, False),
        (2.0, False),
    ],
)
def test_cache_precision_is_power_of_ten(
    tmp_path: Path, precision: float, ok: bool
) -> None:
    override = write(tmp_path, f"cache_coord_precision_deg = {precision!r}")
    if ok:
        assert load_config(override).cache_coord_precision_deg == precision
    else:
        with pytest.raises(ValueError):
            load_config(override)


def test_cache_coord_decimals() -> None:
    assert load_config().cache_coord_decimals == 6


# --- Service limits (TP-52, SPEC 5) ------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "[min_request_interval_s]\ngaia = 4.9",
        "[min_request_interval_s]\nvizier = 0.001",
        "backoff_base_s = 1.0",
        "[max_attempts]\nskybot = 6",
        "[cooldown_after_rate_limit_s]\nvizier = 599.0",
        "[cooldown_after_error_s]\ngaia = 60.0",
        "[daily_request_budget]\nskybot = 501",
        "target_query_radius_cap_arcsec = 601.0",
        "vsx_search_radius_arcsec = 3600.0",
        "sso_radius_arcsec = 900.0",
        "known_variables_radius_arcsec = 900.0",
        "[psf_radius_arcsec]\nTESS = 700.0",
    ],
)
def test_service_limits_cannot_be_loosened(tmp_path: Path, text: str) -> None:
    with pytest.raises(ValueError, match="service limits"):
        load_config(write(tmp_path, text))


def test_service_limits_themselves_are_accepted(tmp_path: Path) -> None:
    override = write(
        tmp_path,
        "backoff_base_s = 5.0\n"
        "target_query_radius_cap_arcsec = 600.0\n"
        "[min_request_interval_s]\ngaia = 5.0\n"
        "[max_attempts]\ngaia = 5\n"
        "[cooldown_after_rate_limit_s]\ngaia = 600.0\n"
        "[cooldown_after_error_s]\ngaia = 300.0\n"
        "[daily_request_budget]\ngaia = 500\n",
    )
    config = load_config(override)
    assert config.min_request_interval_s.gaia == 5.0
    assert config.daily_request_budget.gaia == 500


@pytest.mark.parametrize(
    "text",
    [
        '[mirrors]\nvizier = ["vizier.example.invalid"]',
        '[mirrors]\ngaia = ["vizier.cds.unistra.fr"]',  # another service's host
        '[mirrors]\nvizier = ["vizier.cds.unistra.fr", "vizier.cds.unistra.fr"]',
    ],
)
def test_only_known_mirrors_are_accepted(tmp_path: Path, text: str) -> None:
    """TP-56: nothing outside KNOWN_HOSTS is ever contacted."""
    with pytest.raises(ValueError, match="mirrors"):
        load_config(write(tmp_path, text))


def test_a_service_needs_a_mirror(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        load_config(write(tmp_path, "[mirrors]\nskybot = []"))


def test_default_mirrors_put_the_main_server_last() -> None:
    """Be a good citizen: well-known mirrors first, CDS VizieR as fallback."""
    config = load_config()
    assert config.mirrors.vizier == (
        "vizier.cfa.harvard.edu",
        "vizier.idia.ac.za",
        "vizier.cds.unistra.fr",
    )
    for source, hosts in KNOWN_HOSTS.items():
        assert set(config.mirrors.get(source)) == set(hosts)


def test_defaults_are_stricter_than_the_limits() -> None:
    config = load_config()
    for service in ("vizier", "gaia", "irsa", "skybot"):
        assert config.min_request_interval_s.get(service) >= 15.0
        # VizieR also serves Gaia (TP-57): up to four requests per audit.
        assert config.daily_request_budget.get(service) <= 100
