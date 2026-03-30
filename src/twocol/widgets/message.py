from __future__ import annotations

from rich.console import RenderableType
from rich.markdown import Markdown
from rich.text import Text
from textual.containers import ScrollableContainer
from textual.widgets import Static


class MessageView(ScrollableContainer):
    """Scrollable conversation history."""

    DEFAULT_CSS = """
    MessageView {
        height: 1fr;
        overflow-y: auto;
        padding: 1 2;
    }
    .user-msg {
        margin: 1 0 0 0;
        background: $primary-background;
        padding: 0 1;
    }
    .assistant-msg {
        margin: 1 0 0 0;
    }
    .tool-status {
        color: $text-muted;
        text-style: italic;
        margin: 0 0 0 1;
    }
    .streaming {
        margin: 1 0 0 0;
        color: $text;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self._streaming_widget: Static | None = None

    def add_user_message(self, text: str) -> None:
        label = Text.assemble(("You: ", "bold cyan"), text)
        widget = Static(label, classes="user-msg")
        self.mount(widget)
        self.scroll_end(animate=False)

    def update_streaming(self, partial_text: str) -> None:
        rendered = Markdown(partial_text)
        if self._streaming_widget is None:
            self._streaming_widget = Static(rendered, classes="streaming")
            self.mount(self._streaming_widget)
        else:
            self._streaming_widget.update(rendered)
        self.scroll_end(animate=False)

    def show_tool_status(self, tool_name: str) -> None:
        widget = Static(Text(f"  Using {tool_name}..."), classes="tool-status")
        self.mount(widget)
        self.scroll_end(animate=False)

    def finalize_response(self, renderable: RenderableType, cost: float) -> None:
        if self._streaming_widget is not None:
            self._streaming_widget.remove()
            self._streaming_widget = None
        msg = Static(renderable, classes="assistant-msg")
        self.mount(msg)
        if cost > 0:
            cost_label = Static(
                Text(f"  ${cost:.4f}", style="dim"), classes="tool-status"
            )
            self.mount(cost_label)
        self.scroll_end(animate=False)
