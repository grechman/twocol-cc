from __future__ import annotations

from textual.reactive import reactive
from textual.widgets import Static


class StatusBar(Static):
    """Shows model name, session cost, and streaming state."""

    DEFAULT_CSS = """
    StatusBar {
        dock: bottom;
        height: 1;
        background: $primary-background;
        color: $text-muted;
        padding: 0 2;
    }
    """

    model: reactive[str] = reactive("...")
    total_cost: reactive[float] = reactive(0.0)
    is_streaming: reactive[bool] = reactive(False)

    def render(self) -> str:
        stream = " [streaming]" if self.is_streaming else ""
        return f" {self.model}  |  ${self.total_cost:.4f}{stream}"
