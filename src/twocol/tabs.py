"""Multi-session tabs for twocol-cc.

Create, list, switch, and close independent conversation tabs.
Each tab stores its own messages, session_id, and total_cost.
"""

from __future__ import annotations

import uuid

TAB_COMMANDS = {"/tab": "Manage session tabs (new, list, switch, close)"}


def init_tabs(state: dict) -> None:
    """Initialize the tabs system if not already present.

    Creates a default "Tab 0" entry and sets the active tab index to 0.
    Existing messages, session_id, and total_cost in *state* are adopted
    by the initial tab so nothing is lost.
    """
    if "tabs" in state:
        return
    state["tabs"] = [
        {
            "name": "Tab 0",
            "messages": state.get("messages", []),
            "session_id": state.get("session_id"),
            "total_cost": state.get("total_cost", 0.0),
        }
    ]
    state["active_tab"] = 0


def _save_current_tab(state: dict) -> None:
    """Persist live state into the active tab's slot."""
    idx = state["active_tab"]
    tab = state["tabs"][idx]
    tab["messages"] = state.get("messages", [])
    tab["session_id"] = state.get("session_id")
    tab["total_cost"] = state.get("total_cost", 0.0)


def _load_tab(state: dict, idx: int) -> None:
    """Set ``state["switch_to"]`` so the caller can apply the new tab's data."""
    tab = state["tabs"][idx]
    state["active_tab"] = idx
    state["switch_to"] = {
        "messages": tab["messages"],
        "session_id": tab["session_id"],
        "total_cost": tab["total_cost"],
    }


def _parse_index(text: str, tab_count: int) -> int | None:
    """Return a valid 0-based tab index from *text*, or None."""
    try:
        n = int(text)
    except (ValueError, TypeError):
        return None
    if 0 <= n < tab_count:
        return n
    return None


def handle_tab_command(arg: str, console, state: dict) -> bool:
    """Handle ``/tab`` and its sub-commands.

    Args:
        arg: Everything after ``/tab `` (stripped). May be empty.
        console: A Rich Console (or any object with a ``print`` method).
        state: Mutable session state dict.

    Returns:
        True — the command is always handled.
    """
    init_tabs(state)

    parts = arg.strip().split(None, 1) if arg else []
    sub = parts[0] if parts else ""
    rest = parts[1].strip() if len(parts) > 1 else ""

    # --- /tab (no args) — current tab info ---
    if not sub:
        idx = state["active_tab"]
        tab = state["tabs"][idx]
        console.print(
            f"Active tab {idx}: \"{tab['name']}\" "
            f"({len(tab['messages'])} messages, "
            f"cost ${tab['total_cost']:.4f})"
        )
        return True

    # --- /tab new [name] ---
    if sub == "new":
        _save_current_tab(state)
        new_idx = len(state["tabs"])
        name = rest if rest else f"Tab {new_idx}"
        state["tabs"].append(
            {
                "name": name,
                "messages": [],
                "session_id": str(uuid.uuid4()),
                "total_cost": 0.0,
            }
        )
        _load_tab(state, new_idx)
        console.print(f"Created tab {new_idx}: \"{name}\"")
        return True

    # --- /tab list ---
    if sub == "list":
        active = state["active_tab"]
        console.print(f"Tabs ({len(state['tabs'])}):")
        for i, tab in enumerate(state["tabs"]):
            marker = " *" if i == active else ""
            console.print(
                f"  [{i}] {tab['name']}  "
                f"({len(tab['messages'])} msgs, "
                f"${tab['total_cost']:.4f}){marker}"
            )
        return True

    # --- /tab switch <n> or /tab <n> ---
    if sub == "switch":
        target = rest
    else:
        target = sub

    idx = _parse_index(target, len(state["tabs"]))
    if idx is not None:
        if idx == state["active_tab"]:
            console.print(f"Already on tab {idx}.")
            return True
        _save_current_tab(state)
        _load_tab(state, idx)
        tab = state["tabs"][idx]
        console.print(
            f"Switched to tab {idx}: \"{tab['name']}\" "
            f"({len(tab['messages'])} messages)"
        )
        return True

    # --- /tab close [n] ---
    if sub == "close":
        if len(state["tabs"]) <= 1:
            console.print("Cannot close the last tab.")
            return True
        close_idx = (
            _parse_index(rest, len(state["tabs"]))
            if rest
            else state["active_tab"]
        )
        if close_idx is None:
            console.print(f"Invalid tab index: {rest}")
            return True

        closed_name = state["tabs"][close_idx]["name"]
        state["tabs"].pop(close_idx)

        # Adjust active_tab after removal.
        active = state["active_tab"]
        if close_idx == active:
            new_active = min(close_idx, len(state["tabs"]) - 1)
            _load_tab(state, new_active)
        elif close_idx < active:
            state["active_tab"] = active - 1

        console.print(f"Closed tab \"{closed_name}\".")
        return True

    # Unknown sub-command — show help.
    console.print(
        "Usage: /tab [new [name] | list | switch <n> | close [n]]"
    )
    return True
