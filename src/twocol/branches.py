"""Conversation branching for twocol-cc.

Save the current conversation as a named branch, list branches,
and switch between them.  Backed by a real VCS when available,
with session state persisted to .twocol/sessions/ JSON files.

Messages are list[tuple[str, str]] -- ("user"/"assistant", text).
"""

from __future__ import annotations

import copy
import json
from datetime import datetime
from pathlib import Path

from .plugins import notify_branch_event
from .vcs import VcsBackend

BRANCH_COMMANDS: dict[str, str] = {
    "/branch": "Branch conversation (or: /branch merge|delete <name>)",
    "/branches": "List branches",
    "/switch": "Switch branch",
}

SESSIONS_DIR = Path(".twocol") / "sessions"

_auto_counter = 0


def _next_auto_label() -> str:
    global _auto_counter
    _auto_counter += 1
    return f"branch-{_auto_counter}"


def _session_path(name: str) -> Path:
    return SESSIONS_DIR / f"{name}.json"


def _ensure_sessions_dir() -> None:
    """Create .twocol/sessions/ and add .twocol/ to .gitignore if needed."""
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    gitignore = Path(".gitignore")
    marker = ".twocol/"
    if gitignore.is_file():
        content = gitignore.read_text(encoding="utf-8")
        if marker not in content:
            with gitignore.open("a", encoding="utf-8") as f:
                if not content.endswith("\n"):
                    f.write("\n")
                f.write(f"{marker}\n")
    else:
        gitignore.write_text(f"{marker}\n", encoding="utf-8")


def _save_session(name: str, messages: list, session_id: str | None) -> None:
    """Save conversation state to a session JSON file."""
    _ensure_sessions_dir()
    data = {
        "messages": messages,
        "session_id": session_id or "",
        "created": datetime.now().isoformat(),
    }
    _session_path(name).write_text(
        json.dumps(data, indent=2), encoding="utf-8",
    )


def _load_session(name: str) -> dict | None:
    """Load a session JSON file. Returns None if not found."""
    path = _session_path(name)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _delete_session(name: str) -> None:
    """Remove the session file for a branch."""
    path = _session_path(name)
    if path.is_file():
        path.unlink()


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
            ``state["vcs_backend"]``: VcsBackend instance or None.
            ``state["switch_to"]`` is set by ``/switch`` with keys
            ``messages`` and ``session_id`` so the caller can restore them.

    Returns:
        True if the command was handled, False otherwise.
    """
    vcs: VcsBackend | None = state.get("vcs_backend")

    if name == "/branch":
        parts = arg.strip().split(None, 1) if arg else []

        # /branch merge <name>
        if len(parts) >= 2 and parts[0] == "merge":
            return _handle_merge(parts[1], messages, console, state, vcs)

        # /branch delete <name>
        if len(parts) >= 2 and parts[0] == "delete":
            return _handle_delete(parts[1], console, state, vcs)

        # /branch [label] -- create a new branch
        label = parts[0] if parts else _next_auto_label()
        return _handle_create(label, messages, console, state, vcs)

    if name == "/branches":
        return _handle_list(console, vcs)

    if name == "/switch":
        label = arg.strip() if arg else ""
        if not label:
            console.print("Usage: /switch <name>")
            return True
        return _handle_switch(label, messages, console, state, vcs)

    return False


# ------------------------------------------------------------------
# Sub-handlers
# ------------------------------------------------------------------


def _handle_create(
    label: str,
    messages: list,
    console,
    state: dict,
    vcs: VcsBackend | None,
) -> bool:
    """Create a new branch, save conversation, clear messages."""
    if vcs is None:
        console.print(
            "[yellow]No VCS backend available. "
            "Branch commands require git or jj.[/]"
        )
        return True

    # Check if branch already exists
    existing = vcs.list_branches()
    if label in existing:
        console.print(f"Branch '{label}' already exists. Choose another name.")
        return True

    # Save current conversation to session file
    session_id = state.get("session_id")
    _save_session(label, list(messages), session_id)

    # Create VCS branch
    try:
        vcs.create_branch(label)
    except Exception as e:
        console.print(f"[red]VCS error creating branch: {e}[/]")
        _delete_session(label)
        return True

    msg_count = len(messages)
    console.print(
        f"Branched as '{label}' ({msg_count} message(s) saved). "
        f"Conversation continues fresh."
    )
    messages.clear()
    notify_branch_event(state.get("plugins", []), "create", label, vcs)
    return True


def _handle_list(console, vcs: VcsBackend | None) -> bool:
    """List all twocol branches."""
    if vcs is None:
        console.print(
            "[yellow]No VCS backend available. "
            "Branch commands require git or jj.[/]"
        )
        return True

    branches = vcs.list_branches()
    if not branches:
        console.print("No branches saved.")
        return True

    console.print(f"Branches ({len(branches)}):")
    for label in branches:
        session = _load_session(label)
        if session:
            msgs = session["messages"]
            count = len(msgs)
            preview = _preview(msgs)
        else:
            count = 0
            preview = "(no session data)"
        console.print(f"  {label}  [{count} msg]  {preview}")
    return True


def _handle_switch(
    label: str,
    messages: list,
    console,
    state: dict,
    vcs: VcsBackend | None,
) -> bool:
    """Switch to an existing branch."""
    if vcs is None:
        console.print(
            "[yellow]No VCS backend available. "
            "Branch commands require git or jj.[/]"
        )
        return True

    existing = vcs.list_branches()
    if label not in existing:
        console.print(f"Branch '{label}' not found.")
        return True

    # Save current conversation before switching
    current = vcs.current_branch()
    if current:
        session_id = state.get("session_id")
        _save_session(current, list(messages), session_id)

    # Switch VCS branch
    try:
        vcs.switch_branch(label)
    except Exception as e:
        console.print(f"[red]VCS error switching branch: {e}[/]")
        return True

    # Load conversation from session file
    session = _load_session(label)
    if session:
        state["switch_to"] = {
            "messages": copy.deepcopy(session["messages"]),
            "session_id": session.get("session_id"),
        }
        count = len(session["messages"])
    else:
        state["switch_to"] = {"messages": [], "session_id": None}
        count = 0

    console.print(f"Switched to branch '{label}' ({count} message(s) restored).")
    notify_branch_event(state.get("plugins", []), "switch", label, vcs)
    return True


def _handle_merge(
    label: str,
    messages: list,
    console,
    state: dict,
    vcs: VcsBackend | None,
) -> bool:
    """Merge a branch into the current branch."""
    if vcs is None:
        console.print(
            "[yellow]No VCS backend available. "
            "Branch commands require git or jj.[/]"
        )
        return True

    existing = vcs.list_branches()
    if label not in existing:
        console.print(f"Branch '{label}' not found.")
        return True

    # Merge VCS branch
    try:
        vcs.merge_branch(label)
    except Exception as e:
        console.print(f"[red]VCS error merging branch: {e}[/]")
        return True

    # Merge conversation histories chronologically
    session = _load_session(label)
    if session:
        merged = list(messages) + session["messages"]
        messages.clear()
        messages.extend(merged)
        count = len(merged)
    else:
        count = len(messages)

    console.print(f"Merged '{label}' into current branch ({count} total messages).")
    notify_branch_event(state.get("plugins", []), "merge", label, vcs)
    return True


def _handle_delete(
    label: str,
    console,
    state: dict,
    vcs: VcsBackend | None,
) -> bool:
    """Delete a branch and its session file."""
    if vcs is None:
        console.print(
            "[yellow]No VCS backend available. "
            "Branch commands require git or jj.[/]"
        )
        return True

    existing = vcs.list_branches()
    if label not in existing:
        console.print(f"Branch '{label}' not found.")
        return True

    try:
        vcs.delete_branch(label)
    except Exception as e:
        console.print(f"[red]VCS error deleting branch: {e}[/]")
        return True

    _delete_session(label)
    console.print(f"Deleted branch '{label}'.")
    notify_branch_event(state.get("plugins", []), "delete", label, vcs)
    return True
