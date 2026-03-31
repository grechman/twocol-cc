"""Visual polish utilities for twocol-cc."""

from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import TYPE_CHECKING

from rich.rule import Rule

if TYPE_CHECKING:
    from rich.console import Console


def print_separator(console: Console) -> None:
    """Print a subtle dim horizontal rule between messages."""
    console.print(Rule(style="dim"))


def format_cost_line(
    cost: float,
    total_cost: float,
    budget: float,
    input_tokens: int = 0,
    output_tokens: int = 0,
) -> str:
    """Format the cost display line as a Rich markup string.

    Returns a dim-styled string with token counts (if provided),
    per-message cost, session total, and budget info.
    """
    parts: list[str] = []

    if input_tokens or output_tokens:
        parts.append(f"\u2191{input_tokens} \u2193{output_tokens} tokens")

    parts.append(f"${cost:.4f}")

    if budget > 0:
        pct = (total_cost / budget) * 100 if budget else 0
        hours = budget / 20  # rough estimate: $20/h baseline
        parts.append(f"session: ${total_cost:.2f} / ${budget:.2f} ({pct:.1f}% of {hours:.0f}h)")
    else:
        parts.append(f"session: ${total_cost:.2f}")

    return f"[dim]  {'  |  '.join(parts)}[/dim]"


def format_thinking_status(elapsed_seconds: float) -> str:
    """Return a status string with elapsed time for use with console.status()."""
    return f"Thinking... ({elapsed_seconds:.1f}s)"


class TimedStatus:
    """Context manager that wraps console.status() with an auto-updating elapsed timer.

    Usage::

        with TimedStatus(console) as ts:
            # ... long operation ...

    A background thread updates the status text every 0.5s.
    """

    def __init__(self, console: Console, spinner: str = "dots") -> None:
        self._console = console
        self._spinner = spinner
        self._start: float = 0.0
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._status = None  # rich.status.Status

    def __enter__(self) -> TimedStatus:
        self._start = time.monotonic()
        self._status = self._console.status(
            format_thinking_status(0.0),
            spinner=self._spinner,
        )
        self._status.__enter__()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._updater, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:  # noqa: ANN001
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self._status is not None:
            self._status.__exit__(exc_type, exc_val, exc_tb)

    @property
    def elapsed(self) -> float:
        """Seconds elapsed since entering the context."""
        return time.monotonic() - self._start

    def _updater(self) -> None:
        while not self._stop_event.is_set():
            if self._status is not None:
                self._status.update(format_thinking_status(self.elapsed))
            self._stop_event.wait(0.5)
