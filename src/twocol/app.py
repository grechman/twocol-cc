from __future__ import annotations

import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
import termios
import tty
from pathlib import Path

from prompt_toolkit.completion import Completer, Completion
from rich.console import Console
from rich.theme import Theme

from ._patch_banner import print_banner
from ._patch_commands import EXTRA_COMMANDS, handle_extra_commands
from .autocols import auto_columns
from .bookmarks import BOOKMARK_COMMANDS, handle_bookmark_command
from .auto_tama import TAMA_COMMANDS, AutoTama, handle_auto_tama_command
from .branches import BRANCH_COMMANDS, handle_branch_command
from .buddy import EXTRA_BUDDY_COMMANDS, handle_buddy_command, roll_companion
from .cache import CACHE_COMMANDS, get_cached, handle_cache_command, is_cache_disabled, set_cached
from .diff import DIFF_COMMANDS, handle_diff_command
from .export import EXPORT_COMMANDS, handle_export_command
from .plugins import PLUGIN_COMMANDS, handle_plugins_command, load_plugins
from .pty_wrapper import PtyWrapper, build_claude_cmd
from .screen import ScreenParser
from .templates import TEMPLATE_COMMANDS, handle_template_command
from .themes import THEME_COMMANDS, handle_theme_command
from .visual import format_cost_line, print_separator
from ._patch_input import (
    bottom_toolbar_factory,
    create_prompt_session,
    get_prompt_ansi,
    prompt_with_continuation,
)
from .config import Config, load_config, needs_setup, run_setup, save_meta
from .renderer import render_twocol

# Enable UTF-8 on Windows cmd.exe
if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:
        pass

# Match Claude Code's markdown styling
_CC_THEME = Theme({
    "markdown.code": "rgb(177,185,249)",
    "markdown.h1": "bold italic underline",
    "markdown.h2": "bold",
    "markdown.h3": "bold",
    "markdown.h4": "bold",
    "markdown.link": "blue",
    "markdown.link_url": "dim blue",
    "markdown.block_quote": "italic",
})

console = Console(highlight=False, theme=_CC_THEME)

PROMPT_CHAR = "\u276f"  # ❯

# Commands handled locally (highlighted cyan in autocomplete)
_LOCAL_COMMANDS = {
    "/columns", "/clear", "/cost", "/quit", "/exit", "/help",
    "/model", "/rename", "/color", "/setup",
    "/search", "/pin", "/copy", "/buddy",
    "/theme", "/export", "/bookmark", "/bookmarks", "/goto",
    "/diff", "/template", "/cache", "/plugins",
    "/branch", "/branches", "/switch",
    "/auto-tama",
}


class _CommandCompleter(Completer):
    def __init__(self, commands: dict[str, str]) -> None:
        self.commands = commands

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor.lstrip()
        if not text.startswith("/"):
            return
        for cmd in sorted(self.commands):
            if cmd.startswith(text):
                desc = self.commands[cmd]
                if cmd in _LOCAL_COMMANDS:
                    display = [("class:completion-menu.completion ansicyan", cmd)]
                else:
                    display = cmd
                yield Completion(
                    cmd, start_position=-len(text),
                    display=display, display_meta=desc,
                )


_ANSI_COLORS = {
    "red": "31", "green": "32", "yellow": "33", "blue": "34",
    "magenta": "35", "cyan": "36", "white": "37",
    "bright_red": "91", "bright_green": "92", "bright_yellow": "93",
    "bright_blue": "94", "bright_magenta": "95", "bright_cyan": "96",
    "orange": "33", "purple": "35", "pink": "95",
}

_state = {
    "color": "bright_magenta",
    "ansi": "95",
    "session_name": "",
    "pins": [],
}

# All built-in commands
_BUILTIN_COMMANDS: dict[str, str] = {
    # twocol core
    "/columns": "Toggle or set column count (1/2/3)",
    "/clear": "Clear screen and history (preserves pins)",
    "/cost": "Toggle cost display",
    "/quit": "Exit twocol",
    "/exit": "Exit twocol",
    "/help": "Show available commands",
    "/model": "Change or view model",
    "/rename": "Set session display name",
    "/color": "Change accent color (e.g. /color blue)",
    "/setup": "Re-run first-time setup (plan, budget)",
    # feature modules
    **EXTRA_COMMANDS,
    **EXTRA_BUDDY_COMMANDS,
    **THEME_COMMANDS,
    **EXPORT_COMMANDS,
    **BOOKMARK_COMMANDS,
    **DIFF_COMMANDS,
    **TEMPLATE_COMMANDS,
    **CACHE_COMMANDS,
    **PLUGIN_COMMANDS,
    **BRANCH_COMMANDS,
    **TAMA_COMMANDS,
    # Claude Code built-in (interactive only)
    "/compact": "Compact conversation context",
    "/context": "Show context window usage",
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
    total_cost = 0.0

    # Resume previous session
    session_id: str | None = config.meta.last_session_id or None
    if session_id:
        _state["resumed"] = True

    # Hydrate companion from persisted meta
    if config.meta.companion_name:
        try:
            bones = roll_companion(getpass.getuser())
            bones.name = config.meta.companion_name
            bones.personality = config.meta.companion_personality
            _state["companion"] = bones
        except Exception:
            pass

    # Smart auto-columns on startup
    if config.layout.columns == 2:
        config.layout.columns = auto_columns(console.width)

    # Load plugins
    plugins = load_plugins()
    _state["plugins"] = plugins

    # Detect VCS backend
    from .vcs import detect_vcs
    _state["vcs_backend"] = detect_vcs(config)

    # Initialize Auto-Tama
    auto_tama = AutoTama.from_config(config.auto_tama)
    _state["auto_tama"] = auto_tama

    # Apply companion personality modifiers if companion exists
    companion = _state.get("companion")
    if companion:
        from .buddy import get_personality_modifiers
        modifiers = get_personality_modifiers(companion)
        auto_tama.apply_personality_modifiers(modifiers)

    claude_bin = shutil.which("claude")
    if not claude_bin:
        print("Error: 'claude' not found on PATH")
        sys.exit(1)

    version = _get_version(claude_bin)
    print_banner(version, config, _state, console)
    _check_cc_update(version, config)

    all_commands = _discover_commands()
    # Add plugin commands
    for p in plugins:
        for cmd, desc in p.commands.items():
            all_commands[cmd] = f"[plugin:{p.name}] {desc}"

    completer = _CommandCompleter(all_commands)
    history_path = str(Path.home() / ".twocol_history")
    session = create_prompt_session(completer, history_path, config, _state, all_commands)
    toolbar = bottom_toolbar_factory(config, _state, all_commands)

    # Build PTY command for interactive Claude.
    pty_cmd = build_claude_cmd(
        claude_bin,
        model=config.claude.model,
        bypass_permissions=config.claude.bypass_permissions,
        resume=session_id or "",
        extra_args=config.claude.extra_args or [],
    )
    pty: PtyWrapper | None = None
    screen = ScreenParser(rows=console.height or 24, cols=console.width or 80)
    _state["pty"] = None
    _state["screen"] = screen
    _state["passthrough_mode"] = False

    while True:
        try:
            # If PTY is active and in passthrough mode, forward raw keys.
            if _state.get("passthrough_mode") and pty and pty.alive:
                _run_passthrough(pty, screen, messages, config, plugins)
                _state["passthrough_mode"] = False
                continue

            if session:
                text = prompt_with_continuation(
                    session, get_prompt_ansi(_state), toolbar
                ).strip()
            else:
                text = input(f"{PROMPT_CHAR} ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not text:
            continue

        # Extract /commands from any line
        lines = text.split("\n")
        chat_lines = []

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("/"):
                cmd_name = stripped.split()[0].lower()
                if _handle_command(stripped, config, messages, total_cost, plugins):
                    pass  # handled
                elif cmd_name in _INTERACTIVE_ONLY:
                    # In PTY mode, forward interactive commands to Claude.
                    chat_lines.append(line)
                elif cmd_name not in all_commands:
                    console.print(f"[dim]Unknown command: {cmd_name}[/]")
                else:
                    chat_lines.append(line)
            else:
                chat_lines.append(line)

        # Handle branch switches
        switch = _state.pop("switch_to", None)
        if switch:
            messages.clear()
            messages.extend(switch.get("messages", []))
            session_id = switch.get("session_id", session_id)
            if "total_cost" in switch:
                total_cost = switch["total_cost"]
            continue

        # Handle goto (redisplay from bookmark)
        goto = _state.pop("goto_messages", None)
        if goto:
            _redraw(goto, config)
            continue

        text = "\n".join(chat_lines).strip()
        if not text:
            continue

        messages.append(("user", text))

        # Check cache (disabled in gate mode)
        if _state.get("cache_enabled") and not is_cache_disabled(_state):
            vcs_be = _state.get("vcs_backend")
            _branch = vcs_be.current_branch() if vcs_be else ""
            cached = get_cached(text, session_id, messages=messages, branch_name=_branch)
            if cached:
                _state["cache_hits"] = _state.get("cache_hits", 0) + 1
                clean, cost = cached
                console.print()
                console.print("[dim](cached)[/]")
                rendered = render_twocol(clean, console.width, config.layout, config.theme.code_theme)
                console.print(rendered)
                messages.append(("assistant", clean))
                console.print()
                continue
            _state["cache_misses"] = _state.get("cache_misses", 0) + 1

        # Start PTY if not already running.
        if pty is None or not pty.alive:
            pty = PtyWrapper(pty_cmd)
            pty.start()
            _state["pty"] = pty
            screen.reset()
            # Let Claude initialize before sending input.
            _drain_pty_output(pty, screen, timeout=1.0)

        # Send user text to PTY (type it + Enter).
        pty.write((text + "\n").encode("utf-8"))

        # Read PTY output until Claude finishes responding.
        clean, cost = _collect_response(pty, screen, console)

        # Try to extract cost from screen output.
        cost_info = screen.extract_cost()
        if cost_info:
            cost, _ = cost_info
        total_cost += cost

        # Cache the response (skip in gate mode)
        if _state.get("cache_enabled") and clean and not is_cache_disabled(_state):
            vcs_be = _state.get("vcs_backend")
            _branch = vcs_be.current_branch() if vcs_be else ""
            set_cached(text, session_id, clean, cost, messages=messages, branch_name=_branch)

        if clean:
            # Run plugin post-processors
            for p in plugins:
                if p.on_response:
                    try:
                        modified = p.on_response(clean, console)
                        if modified:
                            clean = modified
                    except Exception:
                        pass

            print_separator(console)
            rendered = render_twocol(
                clean, console.width, config.layout, config.theme.code_theme
            )
            console.print(rendered)
            messages.append(("assistant", clean))

            if config.behavior.show_cost:
                cost_line = format_cost_line(
                    cost, total_cost, config.behavior.five_hour_budget_usd
                )
                console.print(cost_line)
            console.print()

    # Cleanup PTY on exit.
    if pty and pty.alive:
        pty.stop()


def _drain_pty_output(
    pty: PtyWrapper, screen: ScreenParser, timeout: float = 1.0
) -> None:
    """Read and discard PTY output for *timeout* seconds (initialization)."""
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        data = pty.read(timeout=0.05)
        if data:
            screen.feed(data)


def _collect_response(
    pty: PtyWrapper,
    screen: ScreenParser,
    rich_console: Console,
) -> tuple[str, float]:
    """Read PTY output until Claude's response appears complete.

    Passes raw output through to the terminal so the user sees Claude
    working in real time. Once the response settles (no new output for
    a quiet period), extracts the assistant markdown via ScreenParser.

    Returns (clean_text, cost).
    """
    import time

    screen.reset()
    quiet_threshold = 2.0  # seconds of silence = response done
    last_output = time.monotonic()
    cost = 0.0

    while pty.alive:
        data = pty.read(timeout=0.1)
        if data:
            last_output = time.monotonic()
            screen.feed(data)
            # Pass through raw output so the user sees Claude working.
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
        else:
            # Check if we've been quiet long enough.
            if time.monotonic() - last_output > quiet_threshold:
                break

    # Extract the assistant's response from the screen.
    clean = screen.get_assistant_markdown() or ""
    cost_info = screen.extract_cost()
    if cost_info:
        cost = cost_info[0]

    # Clear the raw output Claude printed so we can re-render it.
    # Move cursor to start and clear screen below.
    lines_to_clear = clean.count("\n") + 20  # generous estimate
    if lines_to_clear > 0:
        sys.stdout.write(f"\033[{lines_to_clear}A\033[J")
        sys.stdout.flush()

    return clean.strip(), cost


def _run_passthrough(
    pty: PtyWrapper,
    screen: ScreenParser,
    messages: list[tuple[str, str]],
    config: Config,
    plugins: list,
) -> None:
    """Run in passthrough mode: forward raw keystrokes to PTY.

    This is used when Claude enters an interactive sub-mode (e.g. editor).
    Exits when the PTY child exits or when the user presses Escape.
    """
    import select as _select

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        while pty.alive:
            # Check for input from user.
            readable, _, _ = _select.select([fd, pty.master_fd], [], [], 0.05)
            for r in readable:
                if r == fd:
                    key = os.read(fd, 1024)
                    if key == b"\x1b" and not screen.detect_alt_screen():
                        # Escape pressed outside alt-screen: exit passthrough.
                        return
                    pty.write(key)
                elif r == pty.master_fd:
                    data = pty.read(timeout=0)
                    if data:
                        screen.feed(data)
                        sys.stdout.buffer.write(data)
                        sys.stdout.buffer.flush()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def _check_cc_update(version: str, config: Config) -> None:
    if not version:
        return
    last = config.meta.last_cc_version
    if last and last != version:
        console.print(
            f"  [bold yellow]\u26a0[/]  Claude Code updated: "
            f"[dim]{last}[/] \u2192 [bold]{version}[/]\n"
            f"     [dim]New commands or features may be available.[/]\n"
        )
    if last != version:
        config.meta.last_cc_version = version
        try:
            save_meta(config)
        except Exception:
            pass


def _discover_commands() -> dict[str, str]:
    commands: dict[str, str] = dict(_BUILTIN_COMMANDS)
    home = Path.home()

    cmd_dir = home / ".claude" / "commands"
    if cmd_dir.is_dir():
        for p in cmd_dir.glob("*.md"):
            name = "/" + p.stem
            if name not in commands:
                commands[name] = _read_md_desc(p)

    skills_dir = home / ".claude" / "skills"
    if skills_dir.is_dir():
        for p in skills_dir.iterdir():
            if p.is_dir():
                name = "/" + p.name
                if name not in commands:
                    commands[name] = _read_skill_desc(p)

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
    skill_file = skill_dir / "SKILL.md"
    if not skill_file.is_file():
        return ""
    try:
        text = skill_file.read_text(encoding="utf-8", errors="ignore")[:500]
        m = re.search(r'description:\s*["\']?(.+?)["\']?\s*$', text, re.MULTILINE)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return ""


def _read_md_desc(md_path: Path) -> str:
    try:
        lines = md_path.read_text(encoding="utf-8", errors="ignore").splitlines()[:10]
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and not line.startswith("---"):
                return line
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


def _handle_command(
    cmd: str,
    config: Config,
    messages: list[tuple[str, str]],
    total_cost: float,
    plugins: list = (),
) -> bool:
    parts = cmd.strip().split(maxsplit=1)
    name = parts[0].lower()
    arg = parts[1] if len(parts) > 1 else ""

    # Delegate to search/pin/copy
    if handle_extra_commands(name, arg, config, messages, console, _state):
        return True

    # Buddy
    if name == "/buddy":
        handle_buddy_command(arg, {}, console, _state)
        comp = _state.get("companion")
        if comp:
            config.meta.companion_name = getattr(comp, "name", "")
            config.meta.companion_personality = getattr(comp, "personality", "")
            config.meta.companion_hatched_at = str(getattr(comp, "hatched_at", ""))
            try:
                save_meta(config)
            except Exception:
                pass
        return True

    # Theme
    if name == "/theme":
        handle_theme_command(arg, console, _state)
        return True

    # Export
    if name == "/export":
        handle_export_command(arg, messages, console)
        return True

    # Bookmarks / goto
    if name in ("/bookmark", "/bookmarks", "/goto"):
        handle_bookmark_command(name, arg, messages, console, _state)
        return True

    # Diff
    if name == "/diff":
        handle_diff_command(arg, messages, console, state=_state)
        return True

    # Templates
    if name == "/template":
        result = handle_template_command(arg, console, _state)
        if isinstance(result, str):
            # Template text returned — inject as next message
            console.print(f"[dim]Template: {result[:60]}...[/]" if len(result) > 60 else f"[dim]Template: {result}[/]")
        return True

    # Cache
    if name == "/cache":
        handle_cache_command(arg, console, _state)
        return True

    # Plugins
    if name == "/plugins":
        handle_plugins_command(arg, console, plugins)
        return True

    # Auto-Tama
    if name == "/auto-tama":
        handle_auto_tama_command(arg, console, _state)
        return True

    # Branches
    if name in ("/branch", "/branches", "/switch"):
        handle_branch_command(name, arg, messages, console, _state)
        return True

    # Plugin commands
    for p in plugins:
        if name in p.commands and p.handle_command:
            try:
                p.handle_command(name, arg, messages, console, _state)
                return True
            except Exception:
                pass

    if name in ("/quit", "/exit"):
        raise SystemExit(0)

    if name == "/clear":
        pins = _state.get("pins", [])
        console.clear()
        messages.clear()
        if pins:
            for _msg_num, role, text in pins:
                messages.append((role, text))
            console.print(f"[dim]{len(pins)} pinned message(s) restored.[/]")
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
            console.print(f"[dim]Current model: {config.claude.model or '(default)'}[/]")
        return True

    if name == "/rename":
        if arg:
            _state["session_name"] = arg
            console.print(f"[dim]Session renamed to: {arg}[/]")
        else:
            console.print(f"[dim]Session name: {_state['session_name'] or '(unnamed)'}[/]")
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
        console.print(f"  [bold {c}]/clear[/]            Clear screen (preserves pins)")
        console.print(f"  [bold {c}]/cost[/]             Toggle cost display")
        console.print(f"  [bold {c}]/model[/] [name]     Change or view model")
        console.print(f"  [bold {c}]/rename[/] [name]    Set session display name")
        console.print(f"  [bold {c}]/color[/] [name]     Change accent color")
        console.print(f"  [bold {c}]/theme[/] [name]     Switch color theme")
        console.print(f"  [bold {c}]/search[/] <text>    Search conversation")
        console.print(f"  [bold {c}]/pin[/] [n|list|clear] Pin a response")
        console.print(f"  [bold {c}]/copy[/] [n]         Copy response to clipboard")
        console.print(f"  [bold {c}]/export[/] [md|html|json] Export conversation")
        console.print(f"  [bold {c}]/diff[/] [N M]       Compare responses")
        console.print(f"  [bold {c}]/diff[/] <a> <b>     Diff code between VCS branches")
        console.print(f"  [bold {c}]/bookmark[/] [label] Bookmark position")
        console.print(f"  [bold {c}]/goto[/] <label>     Jump to bookmark")
        console.print(f"  [bold {c}]/template[/]         Prompt templates")
        console.print(f"  [bold {c}]/cache[/]            Toggle response caching")
        console.print(f"  [bold {c}]/branch[/] [label]   Branch conversation")
        console.print(f"  [bold {c}]/branch[/] merge <n> Merge branch into current")
        console.print(f"  [bold {c}]/branch[/] delete <n> Delete a branch")
        console.print(f"  [bold {c}]/switch[/] <label>   Switch branch")
        console.print(f"  [bold {c}]/auto-tama[/] [mode] Auto-Tama: off, advisory, gate")
        console.print(f"  [bold {c}]/plugins[/]          List loaded plugins")
        console.print(f"  [bold {c}]/buddy[/]            Your coding companion")
        console.print(f"  [bold {c}]/setup[/]            Reconfigure plan/budget")
        console.print(f"  [bold {c}]/quit[/]             Exit")
        console.print()
        console.print("  [dim]Tab to autocomplete. \\+Enter for multi-line. Up/Down for history.[/]")
        console.print()
        return True

    return False


def _redraw(messages: list[tuple[str, str]], config: Config) -> None:
    console.clear()
    for role, content in messages:
        if role == "user":
            console.print(f"[bold {_state['color']}]{PROMPT_CHAR}[/] {content}")
        else:
            print_separator(console)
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
    parser.add_argument("--new", action="store_true", help="Start fresh session")
    parser.add_argument(
        "--bypass-permissions", action="store_true",
        help="Bypass permission prompts",
    )
    parser.add_argument(
        "--auto-tama", choices=["off", "advisory", "gate"],
        help="Auto-tama mode (off/advisory/gate)",
    )
    parser.add_argument(
        "--vcs", choices=["auto", "git", "jj"],
        help="VCS backend override (auto/git/jj)",
    )
    parser.add_argument(
        "--teleport", metavar="SESSION_ID",
        help="Resume a specific session (passed as --resume to claude)",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    if args.columns:
        config.layout.columns = args.columns
    if args.model:
        config.claude.model = args.model
    if args.new:
        config.meta.last_session_id = ""
    if args.bypass_permissions:
        config.claude.bypass_permissions = True
    if args.auto_tama:
        config.auto_tama.mode = args.auto_tama
    if args.vcs:
        config.vcs.backend = args.vcs
    if args.teleport:
        config.meta.last_session_id = args.teleport
    return config
