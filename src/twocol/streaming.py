"""Streaming Claude output for twocol-cc.

Provides a streaming alternative to the subprocess.run + --output-format json
approach used in app.py.  During streaming, tokens are printed to the console
in a single column as they arrive.  Once the turn is complete the streamed text
is erased (ANSI cursor-up + clear) and the caller renders the final result in
the normal two-column layout.
"""

from __future__ import annotations

import asyncio
import json
import sys
from typing import AsyncIterator

from .claude import InitEvent, TextDelta, ToolUseStart, TurnComplete, StreamEvent


# ---------------------------------------------------------------------------
# Low-level async stream
# ---------------------------------------------------------------------------

async def stream_response(cmd: list[str]) -> AsyncIterator[StreamEvent]:
    """Run a claude subprocess with stream-json flags and yield events.

    *cmd* should already contain ``--output-format stream-json``,
    ``--verbose``, and ``--include-partial-messages``.
    """
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        stdin=asyncio.subprocess.DEVNULL,
    )

    assert proc.stdout is not None  # for type-checker

    while True:
        line = await proc.stdout.readline()
        if not line:
            break
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue

        evt = _parse_event(data)
        if evt is not None:
            yield evt
            if isinstance(evt, TurnComplete):
                break

    # Ensure the subprocess is cleaned up
    try:
        proc.terminate()
    except ProcessLookupError:
        pass
    await proc.wait()


# ---------------------------------------------------------------------------
# Event parser (mirrors claude._parse_event but kept local so the module
# stays self-contained if the caller prefers not to import from .claude)
# ---------------------------------------------------------------------------

def _parse_event(data: dict) -> StreamEvent | None:
    msg_type = data.get("type")

    if msg_type == "system" and data.get("subtype") == "init":
        return InitEvent(
            session_id=data.get("session_id", ""),
            model=data.get("model", ""),
        )

    if msg_type == "stream_event":
        event = data.get("event", {})
        etype = event.get("type")

        if etype == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                return TextDelta(text=delta.get("text", ""))

        if etype == "content_block_start":
            block = event.get("content_block", {})
            if block.get("type") == "tool_use":
                return ToolUseStart(tool_name=block.get("name", "unknown"))

    if msg_type == "result":
        return TurnComplete(
            result_text=data.get("result", ""),
            cost_usd=data.get("total_cost_usd", 0.0),
            duration_ms=data.get("duration_ms", 0),
        )

    return None


# ---------------------------------------------------------------------------
# Synchronous wrapper
# ---------------------------------------------------------------------------

def run_streaming_query(
    cmd_base: list[str],
    text: str,
    console,  # rich.console.Console
    config,   # twocol.config.Config
) -> tuple[str, float, str]:
    """Run a streaming Claude query, printing tokens as they arrive.

    Parameters
    ----------
    cmd_base : list[str]
        The base command list (claude binary path + common flags such as
        ``--resume``, ``--model``, ``--permission-mode``, etc.).  This
        function replaces ``--output-format json`` with the stream-json
        variant and appends the prompt *text*.
    text : str
        The user's prompt text.
    console : rich.console.Console
        Used only for width information (streaming itself bypasses Rich to
        avoid buffering).
    config : twocol.config.Config
        Application configuration.

    Returns
    -------
    tuple[str, float, str]
        ``(result_text, cost_usd, session_id)`` -- identical shape to what
        ``app._parse_result`` returns so the caller can drop this in as a
        replacement.
    """
    # Build the streaming command by swapping output-format flags
    cmd = _build_stream_cmd(cmd_base, text)

    loop = asyncio.new_event_loop()
    try:
        result_text, cost, session_id = loop.run_until_complete(
            _run_stream(cmd, console)
        )
    finally:
        loop.close()

    return result_text, cost, session_id


# ---------------------------------------------------------------------------
# Internals
# ---------------------------------------------------------------------------

def _build_stream_cmd(cmd_base: list[str], text: str) -> list[str]:
    """Replace ``--output-format json`` with stream-json flags."""
    cmd: list[str] = []
    skip_next = False
    for i, arg in enumerate(cmd_base):
        if skip_next:
            skip_next = False
            continue
        if arg == "--output-format":
            # Skip this flag and its value; we'll add our own
            skip_next = True
            continue
        cmd.append(arg)

    cmd.extend([
        "--output-format", "stream-json",
        "--verbose",
        "--include-partial-messages",
    ])
    cmd.append(text)
    return cmd


async def _run_stream(
    cmd: list[str],
    console,
) -> tuple[str, float, str]:
    """Async core: stream events, print tokens, clear on completion."""
    result_text = ""
    cost = 0.0
    session_id = ""
    lines_printed = 0
    current_col = 0
    terminal_width = console.width or 80

    async for evt in stream_response(cmd):
        if isinstance(evt, InitEvent):
            session_id = evt.session_id

        elif isinstance(evt, TextDelta):
            fragment = evt.text
            # Write the fragment character-by-character to track line count
            for ch in fragment:
                if ch == "\n":
                    sys.stdout.write("\n")
                    lines_printed += 1
                    current_col = 0
                else:
                    sys.stdout.write(ch)
                    current_col += 1
                    # Account for terminal wrapping
                    if current_col >= terminal_width:
                        lines_printed += 1
                        current_col = 0
            sys.stdout.flush()

        elif isinstance(evt, ToolUseStart):
            # Show tool invocation hint while streaming
            hint = f"\n[tool: {evt.tool_name}]\n"
            sys.stdout.write(hint)
            sys.stdout.flush()
            lines_printed += 2
            current_col = 0

        elif isinstance(evt, TurnComplete):
            result_text = evt.result_text
            cost = evt.cost_usd

    # Account for the last partial line (if cursor isn't at column 0)
    if current_col > 0:
        lines_printed += 1

    # Clear all the lines we printed during streaming using ANSI escapes:
    #   \033[{n}A  = move cursor up n lines
    #   \033[J     = clear from cursor to end of screen
    if lines_printed > 0:
        sys.stdout.write(f"\033[{lines_printed}A\033[J")
        sys.stdout.flush()

    return result_text, cost, session_id
