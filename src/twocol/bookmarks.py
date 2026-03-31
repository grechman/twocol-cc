"""Conversation bookmarks for twocol-cc.

Save, list, and jump to positions in a conversation.
Messages are list[tuple[str, str]] — ("user"/"assistant", text).
"""

from datetime import datetime

BOOKMARK_COMMANDS = {
    "/bookmark": "Bookmark current position",
    "/bookmarks": "List bookmarks",
    "/goto": "Jump to bookmark",
}

_auto_counter = 0


def _next_auto_label() -> str:
    global _auto_counter
    _auto_counter += 1
    return f"mark-{_auto_counter}"


def _find_bookmark(state: dict, label: str) -> dict | None:
    for bm in state.get("bookmarks", []):
        if bm["label"] == label:
            return bm
    return None


def _preview(messages: list, index: int, max_len: int = 60) -> str:
    if index < 0 or index >= len(messages):
        return "(no message)"
    role, text = messages[index]
    snippet = text.replace("\n", " ").strip()
    if len(snippet) > max_len:
        snippet = snippet[: max_len - 3] + "..."
    return f"[{role}] {snippet}"


def handle_bookmark_command(
    name: str,
    arg: str,
    messages: list,
    console,
    state: dict,
) -> bool:
    """Handle a bookmark command.

    Args:
        name: The command name (e.g. "/bookmark").
        arg: The argument string (stripped). May be empty.
        messages: The conversation messages as list[tuple[str, str]].
        console: A Rich Console (or any object with a ``print`` method).
        state: Mutable session state dict. Bookmarks are stored under
            ``state["bookmarks"]`` and goto results under
            ``state["goto_messages"]``.

    Returns:
        True if the command was handled, False otherwise.
    """
    state.setdefault("bookmarks", [])

    if name == "/bookmark":
        label = arg.strip() if arg and arg.strip() else _next_auto_label()
        index = len(messages) - 1 if messages else 0

        existing = _find_bookmark(state, label)
        if existing is not None:
            existing["index"] = index
            existing["timestamp"] = datetime.now().isoformat()
            console.print(f"Updated bookmark '{label}' at message {index}.")
        else:
            state["bookmarks"].append(
                {
                    "label": label,
                    "index": index,
                    "timestamp": datetime.now().isoformat(),
                }
            )
            console.print(f"Bookmarked position {index} as '{label}'.")
        return True

    if name == "/bookmarks":
        bookmarks = state["bookmarks"]
        if not bookmarks:
            console.print("No bookmarks saved.")
            return True
        console.print(f"Bookmarks ({len(bookmarks)}):")
        for bm in bookmarks:
            preview = _preview(messages, bm["index"])
            console.print(f"  {bm['label']}  [index {bm['index']}]  {preview}")
        return True

    if name == "/goto":
        label = arg.strip() if arg else ""
        if not label:
            console.print("Usage: /goto <label>")
            return True
        bm = _find_bookmark(state, label)
        if bm is None:
            console.print(f"Bookmark '{label}' not found.")
            return True
        idx = bm["index"]
        state["goto_messages"] = messages[idx:]
        console.print(
            f"Jumping to bookmark '{label}' (message {idx}). "
            f"Replaying {len(state['goto_messages'])} message(s)."
        )
        return True

    return False
