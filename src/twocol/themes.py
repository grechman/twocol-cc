"""Color theme system for twocol-cc."""

from __future__ import annotations

from rich.style import Style
from rich.theme import Theme


THEME_NAMES: list[str] = ["dark", "light", "solarized"]

THEME_COMMANDS: dict[str, str] = {
    "/theme": "Switch color theme (dark, light, solarized)",
}


# ---------------------------------------------------------------------------
# Theme definitions
# ---------------------------------------------------------------------------

_THEMES: dict[str, dict[str, Style]] = {
    "dark": {
        "markdown.code": Style(color="bright_green", bgcolor="grey11"),
        "markdown.h1": Style(color="bright_cyan", bold=True),
        "markdown.h2": Style(color="bright_cyan", bold=True),
        "markdown.h3": Style(color="cyan", bold=True),
        "markdown.h4": Style(color="cyan"),
        "markdown.link": Style(color="bright_blue", underline=True),
        "markdown.block_quote": Style(color="bright_magenta", italic=True),
        "twocol.inline_code": Style(color="bright_green"),
        "twocol.prompt": Style(color="bright_cyan", bold=True),
    },
    "light": {
        "markdown.code": Style(color="dark_green", bgcolor="grey93"),
        "markdown.h1": Style(color="dark_blue", bold=True),
        "markdown.h2": Style(color="dark_blue", bold=True),
        "markdown.h3": Style(color="blue", bold=True),
        "markdown.h4": Style(color="blue"),
        "markdown.link": Style(color="dark_cyan", underline=True),
        "markdown.block_quote": Style(color="dark_magenta", italic=True),
        "twocol.inline_code": Style(color="dark_green"),
        "twocol.prompt": Style(color="dark_blue", bold=True),
    },
    "solarized": {
        "markdown.code": Style(color="#859900", bgcolor="#002b36"),
        "markdown.h1": Style(color="#268bd2", bold=True),
        "markdown.h2": Style(color="#268bd2", bold=True),
        "markdown.h3": Style(color="#2aa198", bold=True),
        "markdown.h4": Style(color="#2aa198"),
        "markdown.link": Style(color="#6c71c4", underline=True),
        "markdown.block_quote": Style(color="#d33682", italic=True),
        "twocol.inline_code": Style(color="#859900"),
        "twocol.prompt": Style(color="#268bd2", bold=True),
    },
}


def get_theme(name: str) -> Theme:
    """Return a Rich Theme for the given name.

    Falls back to ``dark`` if *name* is not recognised.
    """
    styles = _THEMES.get(name, _THEMES["dark"])
    return Theme(styles)


def handle_theme_command(arg: str, console, state: dict) -> bool:
    """Handle ``/theme <name>``.

    Switches the console theme and stores the choice in *state['theme']*.
    Returns ``True`` if the command was handled, ``False`` otherwise.
    """
    arg = arg.strip().lower()

    if not arg or arg not in THEME_NAMES:
        current = state.get("theme", "dark")
        names = ", ".join(THEME_NAMES)
        console.print(f"[dim]Usage: /theme <{names}>[/]")
        console.print(f"[dim]Current theme: {current}[/]")
        return True

    theme = get_theme(arg)
    # Apply theme styles to the console's style stack
    if hasattr(console, "_theme_stack"):
        console.push_theme(theme)
    else:
        # Fallback: update via the public API
        try:
            console.push_theme(theme)
        except Exception:
            pass

    state["theme"] = arg
    console.print(f"[dim]Theme switched to [bold]{arg}[/bold].[/]")
    return True
