"""Prompt input configuration: keybindings, toolbar, wrapping completions.

Supports two modes when a PTY wrapper is active:
- **command mode** (default): prompt_toolkit handles input; /commands are
  intercepted locally, regular text is sent to the PTY.
- **passthrough mode**: raw keystrokes are forwarded directly to the PTY
  master fd.  Activated when Claude enters an interactive sub-process
  (e.g. editor in alt-screen mode).
"""

from __future__ import annotations

import textwrap

from prompt_toolkit import PromptSession
from prompt_toolkit.application import get_app
from prompt_toolkit.data_structures import Point
from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import ANSI, StyleAndTextTuples, to_formatted_text
from prompt_toolkit.history import FileHistory
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout.menus import CompletionsMenu, CompletionsMenuControl
from prompt_toolkit.lexers import Lexer
from prompt_toolkit.utils import get_cwidth


class _WrappingCompletionsMenuControl(CompletionsMenuControl):
    """Subclass that wraps the focused item's description across lines.
    Inherits preferred_width, mouse_handler, etc. from the real control."""

    def preferred_height(
        self, width, max_available_height, wrap_lines, get_line_prefix
    ):
        cs = get_app().current_buffer.complete_state
        if not cs:
            return 0
        base = len(cs.completions)
        # Add extra lines for the focused item's wrapped description
        index = cs.complete_index
        if index is not None and 0 <= index < len(cs.completions):
            meta = cs.completions[index].display_meta_text
            if meta:
                menu_w = self._get_menu_width(width, cs)
                desc_w = max(width - menu_w - 2, 10)
                extra = max(0, len(textwrap.wrap(str(meta), desc_w)) - 1)
                return base + extra
        return base

    def create_content(self, width: int, height: int):
        cs = get_app().current_buffer.complete_state
        if not cs or not cs.completions:
            return super().create_content(width, height)

        completions = cs.completions
        index = cs.complete_index

        menu_w = self._get_menu_width(width, cs)
        meta_w = width - menu_w
        if meta_w < 10:
            return super().create_content(width, height)

        lines: list[StyleAndTextTuples] = []
        focus_line = 0

        for i, comp in enumerate(completions):
            focused = i == index

            # Command name column (reuse parent's logic style)
            display = comp.display_text
            pad = menu_w - get_cwidth(display)
            if focused:
                cmd_style = "class:completion-menu.completion.current"
                meta_style = "class:completion-menu.meta.completion.current"
            else:
                cmd_style = "class:completion-menu.completion"
                meta_style = "class:completion-menu.meta.completion"

            cmd_frags: StyleAndTextTuples = [
                (cmd_style, " %s" % display),
                (cmd_style, " " * max(0, pad - 1)),
            ]

            meta_text = str(comp.display_meta_text) if comp.display_meta else ""

            if focused and meta_text:
                focus_line = len(lines)
                desc_w = meta_w - 2
                wrapped = textwrap.wrap(meta_text, desc_w) if desc_w > 5 else [meta_text]
                # First line: command + first part of description
                first = wrapped[0] if wrapped else ""
                line_pad = " " * max(0, meta_w - 1 - get_cwidth(first))
                lines.append(
                    cmd_frags + [(meta_style, " " + first + line_pad)]
                )
                # Continuation lines
                indent = " " * menu_w
                for wl in wrapped[1:]:
                    wl_pad = " " * max(0, meta_w - 1 - get_cwidth(wl))
                    lines.append([(meta_style, indent + " " + wl + wl_pad)])
            else:
                # Single line, truncate if needed
                if get_cwidth(meta_text) > meta_w - 2:
                    meta_text = meta_text[: meta_w - 5] + "..."
                mpad = " " * max(0, meta_w - 1 - get_cwidth(meta_text))
                lines.append(
                    cmd_frags + [(meta_style, " " + meta_text + mpad)]
                )

        from prompt_toolkit.layout.controls import UIContent

        return UIContent(
            get_line=lambda i: lines[i] if i < len(lines) else [],
            line_count=len(lines),
            cursor_position=Point(x=0, y=focus_line),
        )


class _CommandHighlighter(Lexer):
    """Highlights /commands in blue as you type."""

    def __init__(self, commands: dict[str, str]) -> None:
        self.commands = commands

    def lex_document(self, document: Document):
        def get_line(lineno: int) -> StyleAndTextTuples:
            line = document.lines[lineno]
            if line.startswith("/"):
                cmd = line.split()[0]
                if cmd.lower() in self.commands:
                    cmd_len = len(cmd)
                    return [
                        ("ansicyan bold", line[:cmd_len]),
                        ("", line[cmd_len:]),
                    ]
            return [("", line)]
        return get_line


def create_prompt_session(completer, history_path: str, config, state: dict, commands: dict[str, str] | None = None):
    """Create a PromptSession, swap completion renderer for wrapping version.

    When ``state["pty"]`` is set and ``state["screen"]`` reports alt-screen,
    Ctrl-G is forwarded raw to the PTY instead of being handled locally.
    """
    kb = KeyBindings()

    @kb.add("escape", "enter")
    def _newline(event):
        event.current_buffer.insert_text("\n")

    @kb.add("c-w", eager=True)
    def _delete_word(event):
        buf = event.current_buffer
        pos = buf.document.find_previous_word_beginning(count=1)
        if pos:
            buf.delete_before_cursor(count=-pos)

    @kb.add("c-g", eager=True)
    def _ctrl_g(event):
        """Forward C-g to PTY when alt-screen is active, otherwise ignore."""
        pty = state.get("pty")
        screen = state.get("screen")
        if pty and screen and screen.detect_alt_screen():
            pty.write(b"\x07")  # C-g = BEL
        # Otherwise do nothing (no local C-g action defined).

    try:
        lexer = _CommandHighlighter(commands) if commands else None
        session = PromptSession(
            history=FileHistory(history_path),
            completer=completer,
            key_bindings=kb,
            lexer=lexer,
            multiline=False,
            wrap_lines=True,
        )

        # Swap the rendering control inside the existing CompletionsMenu
        # Layout: HSplit > FloatContainer(children[0]) > floats > CompletionsMenu > Window > CompletionsMenuControl
        float_container = session.layout.container.children[0]
        for f in float_container.floats:
            widget = getattr(f, "content", None)
            if isinstance(widget, CompletionsMenu):
                # CompletionsMenu is a Window wrapping another Window wrapping the Control
                inner_window = widget.content
                if hasattr(inner_window, "content"):
                    inner_window.content = _WrappingCompletionsMenuControl()
                break

        return session
    except Exception:
        return None


def prompt_with_continuation(session, prompt_ansi: str, toolbar) -> str:
    """Prompt with \\-continuation support."""
    text = session.prompt(ANSI(prompt_ansi), bottom_toolbar=toolbar)
    while text.endswith("\\"):
        text = text[:-1] + "\n" + session.prompt(
            ANSI("  \x1b[90m...\x1b[0m "), bottom_toolbar=toolbar
        )
    return text


def bottom_toolbar_factory(config, state: dict, commands: dict[str, str]):
    """Toolbar: status info only."""

    def _toolbar():
        model = config.claude.model or "default"
        name = state.get("session_name", "")
        cols = config.layout.columns
        color = state["color"]
        parts = [f"model: {model}", f"{cols}-col", f"color: {color}"]
        if name:
            parts.insert(1, f"session: {name}")
        # Show PTY status.
        pty = state.get("pty")
        if pty and hasattr(pty, "alive") and pty.alive:
            parts.append("pty: active")
        return [("bg:#1a1a1a #888888", " " + " | ".join(parts) + " ")]

    return _toolbar


def get_prompt_ansi(state: dict) -> str:
    return f"\x1b[1;{state['ansi']}m\u276f\x1b[0m "
