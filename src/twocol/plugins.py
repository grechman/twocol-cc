"""Simple plugin system for twocol-cc.

Plugins are .py files placed in ~/.twocol-plugins/. Each plugin module can define:
- COMMANDS: dict[str, str] — commands it registers (name -> description)
- handle_command(name, arg, messages, console, state) -> bool
- on_response(text, console) -> str | None
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

PLUGIN_DIR = Path.home() / ".twocol-plugins"

PLUGIN_COMMANDS: dict[str, str] = {"/plugins": "List loaded plugins"}


@dataclass
class Plugin:
    """A loaded plugin."""

    name: str
    commands: dict[str, str] = field(default_factory=dict)
    handle_command: Callable[..., bool] | None = None
    on_response: Callable[[str, Any], str | None] | None = None
    on_branch: Callable[..., None] | None = None
    tama_policy: Callable[[], dict[str, list[str]]] | None = None


def _load_plugin(path: Path) -> Plugin | None:
    """Import a single plugin file and return a Plugin, or None on failure."""
    module_name = f"twocol_plugin_{path.stem}"
    try:
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)

        commands: dict[str, str] = getattr(module, "COMMANDS", {})
        handle_cmd: Callable[..., bool] | None = getattr(
            module, "handle_command", None
        )
        on_resp: Callable[[str, Any], str | None] | None = getattr(
            module, "on_response", None
        )

        on_branch: Callable[..., None] | None = getattr(
            module, "on_branch", None
        )
        tama_pol: Callable[[], dict[str, list[str]]] | None = getattr(
            module, "tama_policy", None
        )

        return Plugin(
            name=path.stem,
            commands=commands,
            handle_command=handle_cmd,
            on_response=on_resp,
            on_branch=on_branch,
            tama_policy=tama_pol,
        )
    except Exception as exc:  # noqa: BLE001
        # One bad plugin must not crash the app.
        print(f"[plugins] Failed to load {path.name}: {exc}")
        return None


def load_plugins() -> list[Plugin]:
    """Scan the plugin directory and return all successfully loaded plugins."""
    if not PLUGIN_DIR.is_dir():
        return []

    plugins: list[Plugin] = []
    for path in sorted(PLUGIN_DIR.glob("*.py")):
        plugin = _load_plugin(path)
        if plugin is not None:
            plugins.append(plugin)
    return plugins


def notify_branch_event(
    plugins: list[Plugin],
    event: str,
    branch_name: str,
    vcs_backend: Any = None,
) -> None:
    """Call ``on_branch`` hooks on all plugins that define one."""
    for plugin in plugins:
        if plugin.on_branch is not None:
            try:
                plugin.on_branch(event, branch_name, vcs_backend)
            except Exception:  # noqa: BLE001
                pass


def handle_plugins_command(
    arg: str, console: Any, plugins: list[Plugin]
) -> bool:
    """Handle the /plugins command — list loaded plugins and their commands."""
    if not plugins:
        console.print("[dim]No plugins loaded.[/dim]")
        return True

    for plugin in plugins:
        label = f"[bold]{plugin.name}[/bold]"
        if plugin.commands:
            cmds = ", ".join(
                f"{name} ({desc})" for name, desc in plugin.commands.items()
            )
            console.print(f"  {label}: {cmds}")
        else:
            console.print(f"  {label}: (no commands)")
    return True
