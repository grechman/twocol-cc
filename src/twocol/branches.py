"""Conversation branching for twocol-cc.

Save the current conversation as a named branch, list branches,
and switch between them.  Messages are list[tuple[str, str]] --
("user"/"assistant", text).
"""

from __future__ import annotations

import copy
from datetime import datetime

BRANCH_COMMANDS: dict[str, str] = {
    "/branch": "Branch conversation",
    "/branches": "List branches",
    "/switch": "Switch branch",
}

_auto_counter = 0


def _next_auto_label() -> str:
    global _auto_counter
    _auto_counter += 1
    return f"branch-{_auto_counter}"


def _preview(messages: list, max_len: int = 60) -> str:
    """Return a short preview of the last message in *messages*."""
    if not messages:
        return "(empty)"
    role, text = messages[-1]
    snippet = text.replace("\n", " ").strip()
    if len(snippet) > max_len:
        snippet = snippet[: max_len - 3] + "..."
    return f"[{role}] {snippet}"


def handle_branch_command(
    name: str,
    arg: str,
    messages: list,
    console,
    state: dict,
) -> bool:
    """Handle a branch command.

    Args:
        name: The command name (e.g. "/branch").
        arg: The argument string (stripped). May be empty.
        messages: The live conversation messages list[tuple[str, str]].
        console: A Rich Console (or any object with a ``print`` method).
        state: Mutable session state dict.
            ``state["branches"]`` stores ``dict[str, dict]`` mapping
            label -> ``{"messages": [...], "session_id": "..."}``.
            ``state["switch_to"]`` is set by ``/switch`` with keys
            ``messages`` and ``session_id`` so the caller can restore them.

    Returns:
        True if the command was handled, False otherwise.
    """
    state.setdefault("branches", {})

    if name == "/branch":
        label = arg.strip() if arg and arg.strip() else _next_auto_label()

        if label in state["branches"]:
            console.print(f"Branch '{label}' already exists. Choose another name.")
            return True

        session_id = state.get("session_id")
        state["branches"][label] = {
            "messages": copy.deepcopy(messages),
            "session_id": session_id,
            "created": datetime.now().isoformat(),
        }
        msg_count = len(messages)
        console.print(
            f"Branched as '{label}' ({msg_count} message(s) saved). "
            f"Conversation continues fresh."
        )
        messages.clear()
        return True

    if name == "/branches":
        branches = state["branches"]
        if not branches:
            console.print("No branches saved.")
            return True
        console.print(f"Branches ({len(branches)}):")
        for label, data in branches.items():
            msgs = data["messages"]
            count = len(msgs)
            preview = _preview(msgs)
            console.print(f"  {label}  [{count} msg]  {preview}")
        return True

    if name == "/switch":
        label = arg.strip() if arg else ""
        if not label:
            console.print("Usage: /switch <label>")
            return True
        branches = state["branches"]
        if label not in branches:
            console.print(f"Branch '{label}' not found.")
            return True
        data = branches[label]
        state["switch_to"] = {
            "messages": copy.deepcopy(data["messages"]),
            "session_id": data.get("session_id"),
        }
        count = len(data["messages"])
        console.print(f"Switched to branch '{label}' ({count} message(s) restored).")
        return True

    return False
