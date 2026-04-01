"""Response caching for twocol-cc to save money on repeated queries."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

CACHE_COMMANDS = {"/cache": "Toggle response caching"}

CACHE_DIR = Path.home() / ".twocol-cache"


def cache_key(
    prompt: str,
    session_id: str | None,
    *,
    messages: list[tuple[str, str]] | None = None,
    branch_name: str = "",
) -> str:
    """Return a SHA-256 hex digest incorporating prompt, recent context, and branch.

    The key is ``SHA256(prompt + last_3_message_hashes + branch_name)`` so that
    the same prompt in different conversational contexts or branches produces
    different cache entries.
    """
    parts = [prompt]

    # Include hashes of the last 3 messages for context awareness.
    if messages:
        for _role, text in messages[-3:]:
            parts.append(hashlib.sha256(text.encode("utf-8")).hexdigest())

    if branch_name:
        parts.append(branch_name)

    combined = "\0".join(parts)
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


def _entry_path(
    prompt: str,
    session_id: str | None,
    *,
    messages: list[tuple[str, str]] | None = None,
    branch_name: str = "",
) -> Path:
    """Return the JSON file path for a given prompt + context."""
    key = cache_key(prompt, session_id, messages=messages, branch_name=branch_name)
    return CACHE_DIR / f"{key}.json"


def is_cache_disabled(state: dict) -> bool:
    """Return True if caching should be skipped.

    Cache is disabled when ``auto_tama.mode == "gate"`` because responses may
    differ depending on tama decisions for identical prompts.
    """
    tama = state.get("auto_tama")
    if tama is not None and getattr(tama, "mode", "off") == "gate":
        return True
    return False


def get_cached(
    prompt: str,
    session_id: str | None,
    *,
    messages: list[tuple[str, str]] | None = None,
    branch_name: str = "",
) -> tuple[str, float] | None:
    """Return (response_text, cost) if a cached entry exists, else None."""
    path = _entry_path(prompt, session_id, messages=messages, branch_name=branch_name)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return (data["response"], data["cost"])
    except (json.JSONDecodeError, KeyError, OSError):
        return None


def set_cached(
    prompt: str,
    session_id: str | None,
    response: str,
    cost: float,
    *,
    messages: list[tuple[str, str]] | None = None,
    branch_name: str = "",
) -> None:
    """Write a cache entry as a JSON file."""
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "prompt": prompt,
        "response": response,
        "cost": cost,
        "branch": branch_name,
        "context_hash": cache_key(prompt, session_id, messages=messages, branch_name=branch_name),
        "timestamp": time.time(),
    }
    path = _entry_path(prompt, session_id, messages=messages, branch_name=branch_name)
    path.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")


def _cache_stats() -> tuple[int, float]:
    """Return (entry_count, total_size_bytes) for the cache directory."""
    if not CACHE_DIR.is_dir():
        return 0, 0.0
    files = list(CACHE_DIR.glob("*.json"))
    total = sum(f.stat().st_size for f in files)
    return len(files), total


def handle_cache_command(arg: str, console, state: dict) -> bool:
    """Handle /cache subcommands. Returns True if command was handled."""
    sub = arg.strip().lower() if arg else ""

    # Ensure tracking keys exist
    state.setdefault("cache_enabled", False)
    state.setdefault("cache_hits", 0)
    state.setdefault("cache_misses", 0)

    if sub == "clear":
        if CACHE_DIR.is_dir():
            count = 0
            for f in CACHE_DIR.glob("*.json"):
                f.unlink()
                count += 1
            console.print(f"Cleared {count} cached entries.")
        else:
            console.print("Cache is empty.")
        return True

    if sub == "stats":
        hits = state["cache_hits"]
        misses = state["cache_misses"]
        total_reqs = hits + misses
        rate = (hits / total_reqs * 100) if total_reqs > 0 else 0.0
        entries, size = _cache_stats()
        if size < 1024:
            size_str = f"{size:.0f} B"
        elif size < 1024 * 1024:
            size_str = f"{size / 1024:.1f} KB"
        else:
            size_str = f"{size / (1024 * 1024):.1f} MB"
        console.print(f"Cache entries: {entries} ({size_str})")
        console.print(f"Hits: {hits}  Misses: {misses}  Hit rate: {rate:.1f}%")
        return True

    # Default: toggle
    state["cache_enabled"] = not state["cache_enabled"]
    status = "ON" if state["cache_enabled"] else "OFF"
    console.print(f"Response caching: [bold]{status}[/bold]")
    return True
