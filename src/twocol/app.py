from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.history import FileHistory
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from .config import Config, load_config, needs_setup, run_setup, save_meta
from .renderer import render_twocol

# Enable UTF-8 on Windows cmd.exe
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass

console = Console(highlight=False)

PROMPT_CHAR = "\u276f"  # ❯

class _CommandCompleter(Completer):
    """Slash command completer with full descriptions."""

    def __init__(self, commands: dict[str, str]) -> None:
        self.commands = commands

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor.lstrip()
        if not text.startswith("/"):
            return
        for cmd in sorted(self.commands):
            if cmd.startswith(text):
                desc = self.commands[cmd]
                yield Completion(
                    cmd,
                    start_position=-len(text),
                    display=cmd,
                    display_meta=desc,
                )


_ANSI_COLORS = {
    "red": "31", "green": "32", "yellow": "33", "blue": "34",
    "magenta": "35", "cyan": "36", "white": "37",
    "bright_red": "91", "bright_green": "92", "bright_yellow": "93",
    "bright_blue": "94", "bright_magenta": "95", "bright_cyan": "96",
    "orange": "33", "purple": "35", "pink": "95",
}

# Mutable state for accent color
_state = {
    "color": "bright_magenta",  # Rich color name
    "ansi": "95",               # ANSI code
    "session_name": "",
}

# Claude Code built-in commands (not discoverable from filesystem)
_BUILTIN_COMMANDS: dict[str, str] = {
    # twocol
    "/columns": "Toggle or set column count (1/2/3)",
    "/clear": "Clear screen and history",
    "/cost": "Toggle cost display",
    "/quit": "Exit twocol",
    "/exit": "Exit twocol",
    "/help": "Show available commands",
    # Claude Code built-in
    "/compact": "Compact conversation context",
    "/context": "Show context window usage",
    "/model": "Change or view model",
    "/rename": "Set session display name",
    "/color": "Change accent color (e.g. /color blue)",
    "/setup": "Re-run first-time setup (plan, budget)",
    "/init": "Initialize CLAUDE.md in project",
    "/resume": "Resume a previous session",
    "/vim": "Toggle vim mode",
    "/config": "Show configuration",
    "/permissions": "Manage tool permissions",
    "/mcp": "MCP server management",
    "/terminal-setup": "Configure terminal",
    "/doctor": "Diagnose issues",
    "/login": "Log in to Anthropic",
    "/logout": "Log out",
    "/status": "Show status",
    "/listen": "Toggle listen mode",
    "/memory": "Show memory usage",
    "/bugs": "Report a bug",
    "/allowed-tools": "Manage allowed tools",
}

# Commands only available in interactive Claude Code
_INTERACTIVE_ONLY = {
    "/compact", "/context", "/init", "/resume", "/vim",
    "/config", "/permissions", "/mcp", "/terminal-setup", "/doctor",
    "/login", "/logout", "/status", "/listen", "/memory", "/bugs",
    "/allowed-tools",
}


def main() -> None:
    if needs_setup():
        config = run_setup()
    else:
        config = _parse_args()
    messages: list[tuple[str, str]] = []
    session_id: str | None = None
    total_cost = 0.0

    claude_bin = shutil.which("claude")
    if not claude_bin:
        print("Error: 'claude' not found on PATH")
        sys.exit(1)

    version = _get_version(claude_bin)
    _print_banner(version)
    _check_cc_update(version, config)

    # Build command registry with descriptions
    all_commands = _discover_commands()

    # Tab completion with full descriptions
    session: PromptSession | None = None
    try:
        completer = _CommandCompleter(all_commands)
        history_path = Path.home() / ".twocol_history"
        session = PromptSession(
            history=FileHistory(str(history_path)),
            completer=completer,
        )
    except Exception:
        pass

    while True:
        try:
            prompt_ansi = f"\x1b[1;{_state['ansi']}m{PROMPT_CHAR}\x1b[0m "
            if session:
                text = session.prompt(ANSI(prompt_ansi)).strip()
            else:
                text = input(f"{PROMPT_CHAR} ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not text:
            continue

        if text.startswith("/"):
            if _handle_command(text, config, messages, total_cost):
                continue

            cmd_name = text.split()[0].lower()

            # Interactive-only Claude Code commands
            if cmd_name in _INTERACTIVE_ONLY:
                console.print(
                    f"[dim]{cmd_name} requires interactive Claude Code "
                    f"(not available in twocol mode)[/]"
                )
                continue

            # Unknown command
            if cmd_name not in all_commands:
                console.print(f"[dim]Unknown command: {cmd_name}[/]")
                console.print("[dim]Tab to see available commands.[/]")
                continue

            # Known skill — forward to Claude as message

        messages.append(("user", text))

        cmd = [
            claude_bin, "-p",
            "--output-format", "json",
        ]
        if session_id:
            cmd.extend(["--resume", session_id])
        if config.claude.model:
            cmd.extend(["--model", config.claude.model])
        if config.claude.permission_mode != "default":
            cmd.extend(["--permission-mode", config.claude.permission_mode])
        for tool in config.claude.allowed_tools:
            cmd.extend(["--allowedTools", tool])
        cmd.extend(config.claude.extra_args)
        cmd.append(text)

        with console.status("[dim]Thinking...[/]", spinner="dots"):
            proc = subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", stdin=subprocess.DEVNULL,
            )

        if proc.returncode != 0:
            err = proc.stderr.strip() or "unknown error"
            console.print(f"[red]{err}[/]")
            continue

        result_text, cost, sid = _parse_result(proc.stdout)
        if sid:
            session_id = sid
        total_cost += cost
        clean = result_text.strip()

        if clean:
            console.print()
            rendered = render_twocol(
                clean, console.width, config.layout, config.theme.code_theme
            )
            console.print(rendered)
            messages.append(("assistant", clean))
            if config.behavior.show_cost:
                budget = config.behavior.five_hour_budget_usd
                if budget > 0:
                    pct = (total_cost / budget) * 100
                    console.print(
                        f"\n  [dim]${cost:.4f}  "
                        f"(session: ${total_cost:.4f} / "
                        f"${budget:.2f} = {pct:.1f}% of 5h)[/]"
                    )
                else:
                    console.print(f"\n  [dim]${cost:.4f}[/]")
            console.print()


def _print_banner(version: str) -> None:
    cwd = os.getcwd()
    banner = Text()
    banner.append("  \u2733 ", style=f"bold {_state['color']}")
    banner.append("Claude Code", style="bold")
    if version:
        banner.append(f" {version}")
    banner.append(" (two-column mode)", style="dim")

    console.print()
    console.print(
        Panel(
            f"{banner}\n\n"
            f"  [dim]/help[/] for help\n\n"
            f"  [dim]cwd:[/] {cwd}",
            border_style=_state["color"],
            expand=False,
            padding=(0, 1),
        )
    )
    console.print()


def _check_cc_update(version: str, config: Config) -> None:
    """Warn if Claude Code version changed since last run."""
    if not version:
        return
    last = config.meta.last_cc_version
    if last and last != version:
        console.print(
            f"  [bold yellow]\u26a0[/]  Claude Code updated: "
            f"[dim]{last}[/] \u2192 [bold]{version}[/]\n"
            f"     [dim]New commands or features may be available. "
            f"Review changelog and consider adding to twocol.[/]\n"
        )
    if last != version:
        config.meta.last_cc_version = version
        try:
            save_meta(config)
        except Exception:
            pass


def _discover_commands() -> dict[str, str]:
    """Build {'/command': 'description'} from builtins + filesystem scan."""
    commands: dict[str, str] = dict(_BUILTIN_COMMANDS)
    home = Path.home()

    # Claude Code global commands (.md files)
    cmd_dir = home / ".claude" / "commands"
    if cmd_dir.is_dir():
        for p in cmd_dir.glob("*.md"):
            name = "/" + p.stem
            if name not in commands:
                commands[name] = _read_md_desc(p)

    # Claude Code global skills (directories with SKILL.md)
    skills_dir = home / ".claude" / "skills"
    if skills_dir.is_dir():
        for p in skills_dir.iterdir():
            if p.is_dir():
                name = "/" + p.name
                if name not in commands:
                    commands[name] = _read_skill_desc(p)

    # Project-level commands/skills
    for d in [Path(".claude/commands"), Path(".claude/skills")]:
        if d.is_dir():
            for p in d.iterdir():
                if p.is_file() and p.suffix == ".md":
                    name = "/" + p.stem
                    if name not in commands:
                        commands[name] = _read_md_desc(p)
                elif p.is_dir():
                    name = "/" + p.name
                    if name not in commands:
                        commands[name] = _read_skill_desc(p)

    return commands


def _read_skill_desc(skill_dir: Path) -> str:
    """Extract description from SKILL.md frontmatter."""
    skill_file = skill_dir / "SKILL.md"
    if not skill_file.is_file():
        return ""
    try:
        text = skill_file.read_text(encoding="utf-8", errors="ignore")[:500]
        m = re.search(r'description:\s*["\']?(.+?)["\']?\s*$', text, re.MULTILINE)
        if m:
            return m.group(1).strip()[:80]
    except Exception:
        pass
    return ""


def _read_md_desc(md_path: Path) -> str:
    """Extract first meaningful line from a command .md file."""
    try:
        lines = md_path.read_text(encoding="utf-8", errors="ignore").splitlines()[:10]
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and not line.startswith("---"):
                return line[:80]
    except Exception:
        pass
    return ""


def _get_version(claude_bin: str) -> str:
    try:
        out = subprocess.run(
            [claude_bin, "--version"],
            capture_output=True, text=True, encoding="utf-8", timeout=5,
        )
        return out.stdout.strip().split()[0] if out.stdout.strip() else ""
    except Exception:
        return ""


def _parse_result(stdout: str) -> tuple[str, float, str]:
    """Returns (result_text, cost, session_id)."""
    try:
        data = json.loads(stdout)
        return (
            data.get("result", stdout),
            data.get("total_cost_usd", 0.0),
            data.get("session_id", ""),
        )
    except json.JSONDecodeError:
        return stdout.strip(), 0.0, ""


def _handle_command(
    cmd: str,
    config: Config,
    messages: list[tuple[str, str]],
    total_cost: float,
) -> bool:
    parts = cmd.strip().split(maxsplit=1)
    name = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""

    if name in ("/quit", "/exit"):
        raise SystemExit(0)

    if name == "/clear":
        console.clear()
        messages.clear()
        return True

    if name == "/columns":
        n = int(arg) if arg.isdigit() else (1 if config.layout.columns > 1 else 2)
        config.layout.columns = max(1, min(3, n))
        _redraw(messages, config)
        console.print(f"[dim]Columns: {config.layout.columns}[/]")
        return True

    if name == "/cost":
        config.behavior.show_cost = not config.behavior.show_cost
        state = "on" if config.behavior.show_cost else "off"
        console.print(f"[dim]Cost display: {state} (total: ${total_cost:.4f})[/]")
        return True

    if name == "/model":
        if arg:
            config.claude.model = arg
            console.print(f"[dim]Model set to: {arg}[/]")
        else:
            current = config.claude.model or "(default)"
            console.print(f"[dim]Current model: {current}[/]")
        return True

    if name == "/rename":
        if arg:
            _state["session_name"] = arg
            console.print(f"[dim]Session renamed to: {arg}[/]")
        else:
            current = _state["session_name"] or "(unnamed)"
            console.print(f"[dim]Session name: {current}[/]")
        return True

    if name == "/color":
        if not arg:
            console.print(f"[dim]Current: {_state['color']}[/]")
            console.print(f"[dim]Available: {', '.join(sorted(_ANSI_COLORS))}[/]")
            return True
        color = arg.lower().replace(" ", "_")
        if color not in _ANSI_COLORS:
            console.print(f"[dim]Unknown color. Available: {', '.join(sorted(_ANSI_COLORS))}[/]")
            return True
        _state["color"] = color
        _state["ansi"] = _ANSI_COLORS[color]
        console.print(f"[{color}]Accent color set to: {color}[/]")
        return True

    if name == "/setup":
        new_config = run_setup()
        config.behavior.five_hour_budget_usd = new_config.behavior.five_hour_budget_usd
        config._config_path = new_config._config_path
        console.print("[dim]Config updated.[/]")
        return True

    if name == "/help":
        c = _state["color"]
        console.print(f"\n[bold]twocol commands:[/]")
        console.print(f"  [bold {c}]/columns[/] [1|2|3]  Toggle or set column count")
        console.print(f"  [bold {c}]/clear[/]            Clear screen")
        console.print(f"  [bold {c}]/cost[/]             Toggle cost display")
        console.print(f"  [bold {c}]/model[/] [name]     Change or view model")
        console.print(f"  [bold {c}]/rename[/] [name]    Set session display name")
        console.print(f"  [bold {c}]/color[/] [name]     Change accent color")
        console.print(f"  [bold {c}]/quit[/]             Exit")
        console.print()
        console.print("  [dim]Tab to autocomplete all commands with descriptions.[/]")
        console.print("  [dim]Up/Down for history.[/]")
        console.print()
        return True

    return False


def _redraw(messages: list[tuple[str, str]], config: Config) -> None:
    console.clear()
    for role, content in messages:
        if role == "user":
            console.print(f"[bold {_state['color']}]{PROMPT_CHAR}[/] {content}")
        else:
            console.print()
            rendered = render_twocol(
                content, console.width, config.layout, config.theme.code_theme
            )
            console.print(rendered)
            console.print()


def _parse_args() -> Config:
    parser = argparse.ArgumentParser(description="Two-column Claude Code wrapper")
    parser.add_argument("--config", type=Path, help="Path to config.toml")
    parser.add_argument("--columns", type=int, choices=[1, 2, 3], help="Column count")
    parser.add_argument("--model", help="Claude model")
    args = parser.parse_args()

    config = load_config(args.config)
    if args.columns:
        config.layout.columns = args.columns
    if args.model:
        config.claude.model = args.model
    return config
