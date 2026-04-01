"""Unit tests for twocol.config."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path

import pytest

from twocol.config import (
    AutoTamaConfig,
    BehaviorConfig,
    BuddyConfig,
    ClaudeConfig,
    Config,
    LayoutConfig,
    MetaConfig,
    ThemeConfig,
    VcsConfig,
    _merge,
    config_dir,
    load_config,
    needs_setup,
    save_meta,
)


# ── load_config: no file -> all defaults ──────────────────────────────


class TestLoadConfigDefaults:
    """load_config with no file on disk returns a Config with all defaults."""

    def test_returns_config_instance(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert isinstance(cfg, Config)

    def test_default_layout_columns(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.layout.columns == 2

    def test_default_gutter_width(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.layout.gutter_width == 4

    def test_default_min_column_width(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.layout.min_column_width == 30

    def test_default_full_width_types(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.layout.full_width_types == ["code", "table", "heading"]

    def test_default_show_cost(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.behavior.show_cost is True

    def test_default_stream_single_column(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.behavior.stream_single_column is True

    def test_default_five_hour_budget(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.behavior.five_hour_budget_usd == 0.0

    def test_default_code_theme(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.theme.code_theme == "monokai"

    def test_default_model_empty(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.claude.model == ""

    def test_default_permission_mode(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg.claude.permission_mode == "default"

    def test_no_config_path_set(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = load_config()
        assert cfg._config_path is None


# ── load_config: with temp TOML file ─────────────────────────────────


SAMPLE_TOML = """\
[claude]
model = "opus"
permission_mode = "trusted"
allowed_tools = ["bash", "read"]

[layout]
columns = 3
gutter_width = 8
min_column_width = 50
full_width_types = ["code"]

[theme]
code_theme = "dracula"

[behavior]
stream_single_column = false
show_cost = false
five_hour_budget_usd = 25.0

[meta]
last_cc_version = "1.2.3"
"""


class TestLoadConfigFromFile:
    """load_config with an explicit TOML path loads values correctly."""

    def test_claude_model(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.claude.model == "opus"

    def test_claude_permission_mode(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.claude.permission_mode == "trusted"

    def test_claude_allowed_tools(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.claude.allowed_tools == ["bash", "read"]

    def test_layout_columns(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.layout.columns == 3

    def test_layout_gutter_width(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.layout.gutter_width == 8

    def test_layout_min_column_width(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.layout.min_column_width == 50

    def test_layout_full_width_types(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.layout.full_width_types == ["code"]

    def test_theme_code_theme(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.theme.code_theme == "dracula"

    def test_behavior_stream_single_column(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.behavior.stream_single_column is False

    def test_behavior_show_cost(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.behavior.show_cost is False

    def test_behavior_five_hour_budget(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.behavior.five_hour_budget_usd == 25.0

    def test_meta_last_cc_version(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.meta.last_cc_version == "1.2.3"

    def test_config_path_set(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text(SAMPLE_TOML, encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg._config_path == cfg_file


# ── _merge: only picks dataclass fields ──────────────────────────────


class TestMerge:
    """_merge filters out keys that don't exist in the target dataclass."""

    def test_picks_valid_fields(self) -> None:
        data = {"columns": 5, "gutter_width": 10}
        result = _merge(LayoutConfig, data)
        assert result == {"columns": 5, "gutter_width": 10}

    def test_drops_unknown_keys(self) -> None:
        data = {"columns": 5, "nonexistent_key": "ignored"}
        result = _merge(LayoutConfig, data)
        assert "nonexistent_key" not in result
        assert result == {"columns": 5}

    def test_empty_dict_returns_empty(self) -> None:
        result = _merge(LayoutConfig, {})
        assert result == {}

    def test_all_unknown_keys_returns_empty(self) -> None:
        data = {"foo": 1, "bar": 2}
        result = _merge(LayoutConfig, data)
        assert result == {}

    def test_works_with_all_dataclass_types(self) -> None:
        for dc in (
            ClaudeConfig, LayoutConfig, ThemeConfig, BehaviorConfig,
            AutoTamaConfig, VcsConfig, BuddyConfig, MetaConfig,
        ):
            expected_names = {f.name for f in fields(dc)}
            dummy = {name: "x" for name in expected_names}
            result = _merge(dc, dummy)
            assert set(result.keys()) == expected_names


# ── MetaConfig fields ────────────────────────────────────────────────


class TestMetaConfigFields:
    """MetaConfig has all expected fields."""

    EXPECTED = {
        "last_cc_version",
        "last_session_id",
        "companion_name",
        "companion_personality",
        "companion_hatched_at",
    }

    def test_has_all_expected_fields(self) -> None:
        actual = {f.name for f in fields(MetaConfig)}
        assert actual == self.EXPECTED

    def test_defaults_are_empty_strings(self) -> None:
        meta = MetaConfig()
        for name in self.EXPECTED:
            assert getattr(meta, name) == ""


# ── save_meta ────────────────────────────────────────────────────────


class TestSaveMeta:
    """save_meta writes [meta] section and preserves other sections."""

    def test_writes_meta_section(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text("[layout]\ncolumns = 2\n", encoding="utf-8")

        cfg = Config(_config_path=cfg_file)
        cfg.meta.last_cc_version = "9.8.7"
        cfg.meta.companion_name = "Buddy"
        save_meta(cfg)

        content = cfg_file.read_text(encoding="utf-8")
        assert 'last_cc_version = "9.8.7"' in content
        assert 'companion_name = "Buddy"' in content

    def test_preserves_other_sections(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text("[layout]\ncolumns = 2\n", encoding="utf-8")

        cfg = Config(_config_path=cfg_file)
        save_meta(cfg)

        content = cfg_file.read_text(encoding="utf-8")
        assert "[layout]" in content
        assert "columns = 2" in content

    def test_replaces_existing_meta(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        initial = (
            "[layout]\ncolumns = 2\n\n"
            "[meta]\nlast_cc_version = \"old\"\n"
        )
        cfg_file.write_text(initial, encoding="utf-8")

        cfg = Config(_config_path=cfg_file)
        cfg.meta.last_cc_version = "new"
        save_meta(cfg)

        content = cfg_file.read_text(encoding="utf-8")
        assert 'last_cc_version = "new"' in content
        assert 'last_cc_version = "old"' not in content

    def test_creates_file_when_no_config_path(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        cfg = Config()
        cfg.meta.last_cc_version = "1.0.0"
        save_meta(cfg)

        expected = tmp_path / "appdata" / "twocol-cc" / "config.toml"
        assert expected.is_file()
        content = expected.read_text(encoding="utf-8")
        assert 'last_cc_version = "1.0.0"' in content

    def test_writes_all_meta_fields(self, tmp_path: Path) -> None:
        cfg_file = tmp_path / "config.toml"
        cfg_file.write_text("", encoding="utf-8")

        cfg = Config(_config_path=cfg_file)
        cfg.meta.last_cc_version = "v1"
        cfg.meta.last_session_id = "sess-42"
        cfg.meta.companion_name = "Rex"
        cfg.meta.companion_personality = "bold"
        cfg.meta.companion_hatched_at = "2026-01-01"
        save_meta(cfg)

        content = cfg_file.read_text(encoding="utf-8")
        assert 'last_session_id = "sess-42"' in content
        assert 'companion_personality = "bold"' in content
        assert 'companion_hatched_at = "2026-01-01"' in content


# ── needs_setup ──────────────────────────────────────────────────────


class TestNeedsSetup:
    """needs_setup returns True when no config exists, False otherwise."""

    def test_returns_true_when_no_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        assert needs_setup() is True

    def test_returns_false_when_local_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
        (tmp_path / "config.toml").write_text("[layout]\n", encoding="utf-8")
        assert needs_setup() is False

    def test_returns_false_when_appdata_config(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.chdir(tmp_path)
        appdata = tmp_path / "appdata"
        monkeypatch.setenv("APPDATA", str(appdata))
        cfg_dir = appdata / "twocol-cc"
        cfg_dir.mkdir(parents=True)
        (cfg_dir / "config.toml").write_text("[layout]\n", encoding="utf-8")
        assert needs_setup() is False


# ── config_dir ───────────────────────────────────────────────────────


class TestConfigDir:
    """config_dir returns a Path based on environment."""

    def test_returns_path(self) -> None:
        result = config_dir()
        assert isinstance(result, Path)

    def test_uses_appdata_on_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("APPDATA", r"C:\Users\test\AppData\Roaming")
        result = config_dir()
        assert result == Path(r"C:\Users\test\AppData\Roaming") / "twocol-cc"

    def test_falls_back_to_home_config(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("APPDATA", raising=False)
        result = config_dir()
        assert result == Path.home() / ".config" / "twocol-cc"
