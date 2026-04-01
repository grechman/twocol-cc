"""Replacement banner for twocol-cc."""

from __future__ import annotations

import os
import random

import rich.box
from rich.panel import Panel
from rich.text import Text


_TIPS = [
    "Tab to autocomplete commands",
    "/columns to toggle column layout",
    "/color to change accent color",
    "/search to find in conversation",
    "/copy to copy last response to clipboard",
    "Ctrl+C to cancel, /quit to exit",
    "/cost to toggle cost display",
    "/model to switch models",
    "/setup to reconfigure your plan",
    "Up/Down arrow for command history",
]


def print_banner(version: str, config, state: dict, console) -> None:
    """Print the startup banner panel to *console*.

    Parameters
    ----------
    version : str
        Claude Code version string (e.g. ``"2.1.86"``).
    config : Config
        The loaded ``Config`` object.
    state : dict
        Mutable runtime state with keys ``color``, ``ansi``, ``session_name``.
    console : rich.console.Console
        Rich console to print to.
    """
    color = state["color"]
    cwd = os.getcwd()

    # --- line 1: star + title ---
    title = Text()
    title.append("  \u2733 ", style=f"bold {color}")
    title.append("Claude Code", style="bold white")
    if version:
        title.append(f" {version}")
    title.append(" (two-column mode)", style="dim")

    # --- line 3: info chips ---
    model = config.claude.model or "default"
    cols = config.layout.columns
    budget = config.behavior.five_hour_budget_usd

    chips: list[str] = [f"model: {model}", f"{cols}-col"]

    if budget > 0:
        chips.append(f"${budget:.2f}/5h")

    # VCS backend chip
    vcs = state.get("vcs_backend")
    if vcs is not None:
        vcs_type = type(vcs).__name__
        if "Git" in vcs_type:
            chips.append("vcs: git")
        elif "Jujutsu" in vcs_type:
            chips.append("vcs: jj")
        else:
            chips.append(f"vcs: {vcs_type}")
    else:
        chips.append("vcs: none")

    # Auto-Tama mode chip
    tama = state.get("auto_tama")
    if tama is not None:
        tama_mode = getattr(tama, "mode", "off")
        if tama_mode != "off":
            chips.append(f"tama: {tama_mode}")

    # Bypass-permissions chip
    if getattr(config.claude, "bypass_permissions", False):
        chips.append("bypass-perms")

    # Current branch chip (only if on a non-default branch)
    if vcs is not None:
        try:
            current = vcs.current_branch()
            if current and current not in ("main", "master", "trunk", ""):
                chips.append(f"branch: {current}")
        except Exception:
            pass

    if state.get("session_name"):
        chips.append(f"session: {state['session_name']}")

    companion = state.get("companion")
    if companion:
        try:
            from .buddy import render_compact, RARITY_STARS, RARITY_COLORS
            face = render_compact(companion)
            name = getattr(companion, "name", "")
            species = getattr(companion, "species", "")
            rarity = getattr(companion, "rarity", "common")
            shiny = getattr(companion, "shiny", False)
            stars = RARITY_STARS.get(rarity, "")
            label = f"{face} {name}" if name else face
            if shiny:
                label += " [bold yellow]SHINY[/bold yellow]"
            chips.append(label)
        except Exception:
            pass

    info_line = "  " + "  |  ".join(chips)

    # --- resumed indicator ---
    resumed = state.get("resumed", False)

    # --- line 6: random tip ---
    tip = random.choice(_TIPS)

    # --- assemble body ---
    body = Text()
    body.append_text(title)
    body.append("\n\n")
    body.append(info_line, style="dim")
    body.append("\n")
    body.append(f"  cwd: {cwd}", style="dim")
    if resumed:
        body.append("\n")
        body.append("  Resuming previous session", style="dim green")
        body.append("  (use --new for fresh start)", style="dim")
    body.append("\n\n")
    body.append(f"  Tip: {tip}", style="dim italic")

    console.print()
    console.print(
        Panel(
            body,
            box=rich.box.ROUNDED,
            border_style=color,
            expand=False,
            padding=(0, 1),
        )
    )
    console.print()
