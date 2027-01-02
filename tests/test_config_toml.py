"""Tests for self-documenting commented TOML configuration, --init-config, and legacy fallback."""

from __future__ import annotations

import os
import stat
import tomllib
from pathlib import Path

from tabula.__main__ import main
from tabula.config import (
    CONFIG_FIELD_SPECS,
    ConfigStore,
    UserPreferences,
    render_commented_toml,
)


def test_default_toml_comments_out_all_unchosen_options_with_descriptions() -> None:
    toml_text = render_commented_toml(UserPreferences())
    # Valid TOML document with zero active overrides when nothing is chosen
    parsed = tomllib.loads(toml_text)
    assert parsed == {}

    # Every configurable parameter must appear commented out AND accompanied by its description
    for spec in CONFIG_FIELD_SPECS:
        assert f"# {spec.description}" in toml_text
        assert f"# {spec.key} = " in toml_text
        assert f"\n{spec.key} = " not in toml_text


def test_chosen_options_are_uncommented_while_unchosen_remain_commented(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    store = ConfigStore(cfg_path)

    # Save with only theme and page_size chosen
    store.update(theme="dracula", page_size=120)
    raw = cfg_path.read_text(encoding="utf-8")

    # Owner-only 0600 permissions preserved
    assert stat.S_IMODE(os.stat(cfg_path).st_mode) == 0o600

    # Valid TOML containing ONLY the chosen keys under their active sections
    parsed = tomllib.loads(raw)
    assert parsed == {
        "ui": {"theme": "dracula"},
        "database": {"page_size": 120},
    }

    # Unchosen options remain commented out with descriptions
    assert "# ascii_borders = false" in raw
    assert "# editor_mode = \"standard\"" in raw
    assert "# sanitize_csv_formulas = true" in raw
    assert "# [export]" in raw

    # Subsequent update preserves prior explicit choice AND updates the new one
    store.update(theme="nord")
    loaded, explicit = store.load_with_explicit()
    assert loaded.theme == "nord"
    assert loaded.page_size == 120
    assert explicit == {"theme", "page_size"}


def test_init_config_cli_and_examples_config_toml_in_sync(tmp_path: Path) -> None:
    out_cfg = tmp_path / "sub" / "config.toml"
    rc = main(["--init-config", "--config", str(out_cfg)])
    assert rc == 0
    assert out_cfg.is_file()
    assert tomllib.loads(out_cfg.read_text(encoding="utf-8")) == {}

    # Calling --init-config again must NOT overwrite existing user customizations
    out_cfg.write_text('[ui]\ntheme = "monokai"\n', encoding="utf-8")
    rc2 = main(["--init-config", "--config", str(out_cfg)])
    assert rc2 == 0
    assert ConfigStore(out_cfg).load().theme == "monokai"

    # Bundled examples/config.toml matches default commented template and parses cleanly
    repo_example = Path(__file__).resolve().parent.parent / "examples" / "config.toml"
    assert repo_example.is_file()
    assert repo_example.read_text(encoding="utf-8") == render_commented_toml(UserPreferences())


def test_legacy_json_fallback_when_config_toml_missing(tmp_path: Path) -> None:
    legacy = tmp_path / "config.json"
    legacy.write_text('{"theme": "gruvbox", "page_size": 80}\n', encoding="utf-8")

    store = ConfigStore(tmp_path / "config.toml")
    loaded = store.load()
    assert loaded.theme == "gruvbox"
    assert loaded.page_size == 80
