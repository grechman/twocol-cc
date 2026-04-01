"""Extra commands for twocol: /search, /pin, /copy."""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
from pathlib import Path

from rich.console import Console


def _find_linux_clipboard() -> list[str] | None:
    """Find a working clipboard command on Linux.

    Tries Wayland (wl-copy) first, then X11 (xclip, xsel).
    Returns the command list or None if nothing found.
    """
    if shutil.which("wl-copy"):
        return ["wl-copy"]
    if shutil.which("xclip"):
        return ["xclip", "-selection", "clipboard"]
    if shutil.which("xsel"):
        return ["xsel", "--clipboard", "--input"]
    return None

EXTRA_COMMANDS: dict[str, str] = {
    "/search": "Search conversation history",
    "/pin": "Pin a response (survives /clear)",
    "/copy": "Copy response to clipboard",
}


def handle_extra_commands(
    name: str,
    arg: str,
    config: object,
    messages: list[tuple[str, str]],
    console: Console,
    state: dict,
) -> bool:
    """Handle /search, /pin, /copy. Returns True if handled, False otherwise."""
    if name == "/search":
        _cmd_search(arg, messages, console)
        return True
    if name == "/pin":
        _cmd_pin(arg, messages, console, state)
        return True
    if name == "/copy":
        _cmd_copy(arg, messages, console)
        return True
    return False


# ------------------------------------------------------------------
# /search <text>
# ------------------------------------------------------------------

def _cmd_search(query: str, messages: list[tuple[str, str]], console: Console) -> None:
    if not query:
        console.print("[dim]Usage: /search [--all] <text>[/]")
        return

    # Check for --all flag (cross-branch search)
    if query.startswith("--all "):
        actual_query = query[6:].strip()
        if not actual_query:
            console.print("[dim]Usage: /search --all <text>[/]")
            return
        _cmd_search_all_branches(actual_query, console)
        return

    query_lower = query.lower()
    found = False

    for idx, (role, text) in enumerate(messages, start=1):
        pos = text.lower().find(query_lower)
        if pos == -1:
            continue
        found = True
        label = "You" if role == "user" else "Claude"

        # Build a preview window around the match
        match_len = len(query)
        start = max(0, pos - 40)
        end = min(len(text), pos + match_len + 40)
        before = text[start:pos]
        match = text[pos : pos + match_len]
        after = text[pos + match_len : end]

        prefix = "..." if start > 0 else ""
        suffix = "..." if end < len(text) else ""

        console.print(
            f"  [dim]#{idx}[/] [{label}] "
            f"{prefix}{before}[bold yellow]{match}[/]{after}{suffix}"
        )

    if not found:
        console.print("No matches found.")


# ------------------------------------------------------------------
# /pin [n|list|clear]
# ------------------------------------------------------------------

def _cmd_pin(
    arg: str,
    messages: list[tuple[str, str]],
    console: Console,
    state: dict,
) -> list[tuple[int, str, str]]:
    pins: list[tuple[int, str, str]] = state.setdefault("pins", [])

    # /pin list
    if arg.lower() == "list":
        if not pins:
            console.print("[dim]No pinned messages.[/]")
        else:
            for pin_idx, (msg_num, role, text) in enumerate(pins, start=1):
                label = "You" if role == "user" else "Claude"
                preview = text[:80] + ("..." if len(text) > 80 else "")
                console.print(f"  [dim]pin {pin_idx}[/] (msg #{msg_num}) [{label}] {preview}")
        return pins

    # /pin clear
    if arg.lower() == "clear":
        pins.clear()
        console.print("[dim]All pins cleared.[/]")
        return pins

    # /pin <n> or /pin (no arg = last assistant)
    if arg and arg.isdigit():
        n = int(arg)
        if n < 1 or n > len(messages):
            console.print(f"[dim]Invalid message number (1-{len(messages)}).[/]")
            return pins
        role, text = messages[n - 1]
        pins.append((n, role, text))
        label = "You" if role == "user" else "Claude"
        preview = text[:60] + ("..." if len(text) > 60 else "")
        console.print(f"[dim]Pinned msg #{n} [{label}]: {preview}[/]")
        return pins

    if not arg:
        # Pin last assistant response
        for i in range(len(messages) - 1, -1, -1):
            if messages[i][0] == "assistant":
                role, text = messages[i]
                msg_num = i + 1
                pins.append((msg_num, role, text))
                preview = text[:60] + ("..." if len(text) > 60 else "")
                console.print(f"[dim]Pinned msg #{msg_num} [Claude]: {preview}[/]")
                return pins
        console.print("[dim]No assistant messages to pin.[/]")
        return pins

    console.print("[dim]Usage: /pin [n|list|clear][/]")
    return pins


# ------------------------------------------------------------------
# /copy [n]
# ------------------------------------------------------------------

def _cmd_copy(arg: str, messages: list[tuple[str, str]], console: Console) -> None:
    if arg and arg.isdigit():
        n = int(arg)
        if n < 1 or n > len(messages):
            console.print(f"[dim]Invalid message number (1-{len(messages)}).[/]")
            return
        _role, text = messages[n - 1]
    elif not arg:
        # Copy last assistant response
        text = None
        for i in range(len(messages) - 1, -1, -1):
            if messages[i][0] == "assistant":
                text = messages[i][1]
                break
        if text is None:
            console.print("[dim]No assistant messages to copy.[/]")
            return
    else:
        console.print("[dim]Usage: /copy [n][/]")
        return

    system = platform.system()
    try:
        if system == "Windows":
            subprocess.run(["clip"], input=text, text=True, check=True)
        elif system == "Darwin":
            subprocess.run(["pbcopy"], input=text, text=True, check=True)
        else:
            # Linux: try Wayland, then X11 clipboard tools
            clip_cmd = _find_linux_clipboard()
            if clip_cmd is None:
                console.print(
                    "[red]No clipboard tool found. "
                    "Install wl-copy, xclip, or xsel.[/]"
                )
                return
            subprocess.run(clip_cmd, input=text, text=True, check=True)
        console.print(f"[dim]Copied to clipboard ({len(text)} chars)[/]")
    except FileNotFoundError:
        console.print("[red]Clipboard command not found.[/]")
    except subprocess.CalledProcessError:
        console.print("[red]Failed to copy to clipboard.[/]")


# ------------------------------------------------------------------
# /search --all <text>  (cross-branch search)
# ------------------------------------------------------------------

SESSIONS_DIR = Path(".twocol") / "sessions"


def _cmd_search_all_branches(query: str, console: Console) -> None:
    """Search across all branch session files in .twocol/sessions/."""
    if not SESSIONS_DIR.is_dir():
        console.print("[dim]No session files found (.twocol/sessions/ does not exist).[/]")
        return

    query_lower = query.lower()
    found = False

    for session_file in sorted(SESSIONS_DIR.glob("*.json")):
        branch_name = session_file.stem
        try:
            data = json.loads(session_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue

        messages = data.get("messages", [])
        for idx, entry in enumerate(messages, start=1):
            # Messages are stored as [role, text] lists in JSON
            if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                role, text = entry[0], entry[1]
            else:
                continue

            pos = text.lower().find(query_lower)
            if pos == -1:
                continue
            found = True
            label = "user" if role == "user" else "assistant"

            # Build context window around the match
            match_len = len(query)
            start = max(0, pos - 40)
            end = min(len(text), pos + match_len + 40)
            before = text[start:pos]
            match_text = text[pos : pos + match_len]
            after = text[pos + match_len : end]

            prefix = "..." if start > 0 else ""
            suffix = "..." if end < len(text) else ""

            console.print(
                f"  [bold cyan]\\[{branch_name}][/] "
                f"[dim]msg#{idx}[/] ({label}): "
                f"{prefix}{before}[bold yellow]{match_text}[/]{after}{suffix}"
            )

    if not found:
        console.print("No matches found across branches.")
