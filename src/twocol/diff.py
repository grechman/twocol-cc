"""Response diffing for twocol-cc: compare assistant responses side-by-side."""

from __future__ import annotations

import difflib

from rich.console import Console

DIFF_COMMANDS: dict[str, str] = {
    "/diff": "Compare last two responses",
}


def handle_diff_command(
    arg: str,
    messages: list[tuple[str, str]],
    console: Console,
) -> bool:
    """Handle /diff [N M]. Returns True if handled."""
    # Collect assistant messages with their 1-based indices (within assistant-only list)
    assistant_msgs: list[str] = [
        text for role, text in messages if role == "assistant"
    ]

    if arg.strip():
        return _diff_by_index(arg, assistant_msgs, console)
    return _diff_last_two(assistant_msgs, console)


# ------------------------------------------------------------------
# /diff  (no args) — compare last two assistant responses
# ------------------------------------------------------------------

def _diff_last_two(assistant_msgs: list[str], console: Console) -> bool:
    if len(assistant_msgs) < 2:
        console.print("[dim]Need at least 2 assistant responses to diff.[/]")
        return True

    a_idx = len(assistant_msgs) - 1  # 1-indexed for display
    b_idx = len(assistant_msgs)
    _show_diff(
        assistant_msgs[-2],
        assistant_msgs[-1],
        a_idx,
        b_idx,
        console,
    )
    return True


# ------------------------------------------------------------------
# /diff N M — compare assistant response #N with #M
# ------------------------------------------------------------------

def _diff_by_index(arg: str, assistant_msgs: list[str], console: Console) -> bool:
    parts = arg.split()
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        console.print("[dim]Usage: /diff [N M]  (1-indexed assistant message numbers)[/]")
        return True

    n, m = int(parts[0]), int(parts[1])
    total = len(assistant_msgs)

    if total == 0:
        console.print("[dim]No assistant messages to diff.[/]")
        return True

    for label, val in (("N", n), ("M", m)):
        if val < 1 or val > total:
            console.print(f"[dim]{label}={val} out of range (1-{total}).[/]")
            return True

    if n == m:
        console.print("[dim]N and M are the same — nothing to diff.[/]")
        return True

    _show_diff(assistant_msgs[n - 1], assistant_msgs[m - 1], n, m, console)
    return True


# ------------------------------------------------------------------
# Unified diff rendering with Rich colors
# ------------------------------------------------------------------

def _show_diff(
    text_a: str,
    text_b: str,
    label_a: int,
    label_b: int,
    console: Console,
) -> None:
    lines_a = text_a.splitlines(keepends=True)
    lines_b = text_b.splitlines(keepends=True)

    diff = difflib.unified_diff(
        lines_a,
        lines_b,
        fromfile=f"response #{label_a}",
        tofile=f"response #{label_b}",
        lineterm="",
    )

    has_output = False
    for line in diff:
        has_output = True
        stripped = line.rstrip("\n")
        if stripped.startswith("+++") or stripped.startswith("---"):
            console.print(f"[bold]{_escape(stripped)}[/]")
        elif stripped.startswith("@@"):
            console.print(f"[cyan]{_escape(stripped)}[/]")
        elif stripped.startswith("+"):
            console.print(f"[green]{_escape(stripped)}[/]")
        elif stripped.startswith("-"):
            console.print(f"[red]{_escape(stripped)}[/]")
        else:
            console.print(f"[dim]{_escape(stripped)}[/]")

    if not has_output:
        console.print("[dim]Responses are identical.[/]")


def _escape(text: str) -> str:
    """Escape Rich markup characters in diff content."""
    return text.replace("[", "\\[")
