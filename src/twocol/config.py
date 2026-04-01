from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path


PLAN_BUDGETS = {
    "pro": 5.0,
    "max5x": 25.0,
    "max20x": 100.0,
}

DEFAULT_CONFIG = """\
# twocol-cc configuration

[claude]
model = ""
permission_mode = "default"
bypass_permissions = false
allowed_tools = []
extra_args = []

[layout]
columns = 2
gutter_width = 4
min_column_width = 30
full_width_types = ["code", "table", "heading"]

[theme]
code_theme = "monokai"

[behavior]
stream_single_column = true
show_cost = true
persist_sessions = true
# Your 5-hour budget in USD. Common values:
#   Pro ($20/mo): 5.0  |  Max 5x ($100/mo): 25.0  |  Max 20x ($200/mo): 100.0
five_hour_budget_usd = {budget}

[auto_tama]
mode = "off"
classifier_model = "sonnet"
max_denials = 20
max_consecutive_denials = 3
personality_modifiers = true
warn_burn_rate = true

[vcs]
backend = "auto"
branch_prefix = "twocol"

[buddy]
enabled = true

[meta]
last_cc_version = ""
"""


@dataclass
class ClaudeConfig:
    model: str = ""
    permission_mode: str = "default"
    bypass_permissions: bool = False
    allowed_tools: list[str] = field(default_factory=list)
    extra_args: list[str] = field(default_factory=list)


@dataclass
class LayoutConfig:
    columns: int = 2
    gutter_width: int = 4
    min_column_width: int = 30
    full_width_types: list[str] = field(
        default_factory=lambda: ["code", "table", "heading"]
    )


@dataclass
class ThemeConfig:
    name: str = "default"
    code_theme: str = "monokai"


@dataclass
class BehaviorConfig:
    stream_single_column: bool = True
    show_cost: bool = True
    persist_sessions: bool = True
    five_hour_budget_usd: float = 0.0


@dataclass
class AutoTamaConfig:
    mode: str = "off"
    classifier_model: str = "sonnet"
    max_denials: int = 20
    max_consecutive_denials: int = 3
    personality_modifiers: bool = True
    warn_burn_rate: bool = True


@dataclass
class VcsConfig:
    backend: str = "auto"
    branch_prefix: str = "twocol"


@dataclass
class BuddyConfig:
    enabled: bool = True


@dataclass
class MetaConfig:
    last_cc_version: str = ""
    last_session_id: str = ""
    companion_name: str = ""
    companion_personality: str = ""
    companion_hatched_at: str = ""


@dataclass
class Config:
    claude: ClaudeConfig = field(default_factory=ClaudeConfig)
    layout: LayoutConfig = field(default_factory=LayoutConfig)
    theme: ThemeConfig = field(default_factory=ThemeConfig)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    auto_tama: AutoTamaConfig = field(default_factory=AutoTamaConfig)
    vcs: VcsConfig = field(default_factory=VcsConfig)
    buddy: BuddyConfig = field(default_factory=BuddyConfig)
    meta: MetaConfig = field(default_factory=MetaConfig)
    _config_path: Path | None = field(default=None, repr=False)


def _merge(dc_class: type, data: dict) -> dict:
    valid = {f.name for f in dc_class.__dataclass_fields__.values()}
    return {k: v for k, v in data.items() if k in valid}


def config_dir() -> Path:
    """Return %APPDATA%/twocol-cc (or ~/.config/twocol-cc on non-Windows)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "twocol-cc"
    return Path.home() / ".config" / "twocol-cc"


def load_config(path: Path | None = None) -> Config:
    """Load config. Search: explicit path > ./config.toml > %APPDATA%/twocol-cc/."""
    candidates: list[Path] = []
    if path:
        candidates.append(path)
    candidates.append(Path("config.toml"))
    candidates.append(config_dir() / "config.toml")

    raw: dict = {}
    config_file: Path | None = None
    for p in candidates:
        if p.is_file():
            raw = tomllib.loads(p.read_text(encoding="utf-8"))
            config_file = p
            break

    return Config(
        claude=ClaudeConfig(**_merge(ClaudeConfig, raw.get("claude", {}))),
        layout=LayoutConfig(**_merge(LayoutConfig, raw.get("layout", {}))),
        theme=ThemeConfig(**_merge(ThemeConfig, raw.get("theme", {}))),
        behavior=BehaviorConfig(**_merge(BehaviorConfig, raw.get("behavior", {}))),
        auto_tama=AutoTamaConfig(**_merge(AutoTamaConfig, raw.get("auto_tama", {}))),
        vcs=VcsConfig(**_merge(VcsConfig, raw.get("vcs", {}))),
        buddy=BuddyConfig(**_merge(BuddyConfig, raw.get("buddy", {}))),
        meta=MetaConfig(**_merge(MetaConfig, raw.get("meta", {}))),
        _config_path=config_file,
    )


def run_setup() -> Config:
    """Interactive first-run setup. Creates config in %APPDATA%/twocol-cc/."""
    print()
    print("  Welcome to twocol-cc! Let's set up your config.\n")
    print("  What's your Claude plan?\n")
    print("    1) Pro ($20/mo)")
    print("    2) Max 5x ($100/mo)")
    print("    3) Max 20x ($200/mo)")
    print("    4) API key / other\n")

    choice = ""
    while choice not in ("1", "2", "3", "4"):
        try:
            choice = input("  Enter 1-4: ").strip()
        except (EOFError, KeyboardInterrupt):
            choice = "4"

    budget_map = {"1": 5.0, "2": 25.0, "3": 100.0, "4": 0.0}
    budget = budget_map[choice]

    # Write config
    dest = config_dir() / "config.toml"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(DEFAULT_CONFIG.format(budget=budget), encoding="utf-8")
    print(f"\n  Config saved to: {dest}")
    if budget > 0:
        print(f"  5h budget: ${budget:.2f}")
    print()

    return load_config()


def needs_setup() -> bool:
    """True if no config file exists anywhere."""
    candidates = [Path("config.toml"), config_dir() / "config.toml"]
    return not any(p.is_file() for p in candidates)


def save_meta(config: Config) -> None:
    """Update only the [meta] section in config.toml."""
    path = config._config_path
    if not path:
        path = config_dir() / "config.toml"
        path.parent.mkdir(parents=True, exist_ok=True)

    if path.is_file():
        content = path.read_text(encoding="utf-8")
    else:
        content = ""

    meta_block = (
        f'[meta]\n'
        f'last_cc_version = "{config.meta.last_cc_version}"\n'
        f'last_session_id = "{config.meta.last_session_id}"\n'
        f'companion_name = "{config.meta.companion_name}"\n'
        f'companion_personality = "{config.meta.companion_personality}"\n'
        f'companion_hatched_at = "{config.meta.companion_hatched_at}"\n'
    )

    if re.search(r"^\[meta\]", content, re.MULTILINE):
        content = re.sub(
            r"^\[meta\].*?(?=^\[|\Z)", meta_block,
            content, count=1, flags=re.MULTILINE | re.DOTALL,
        )
    else:
        content = content.rstrip() + "\n\n" + meta_block

    path.write_text(content, encoding="utf-8")
