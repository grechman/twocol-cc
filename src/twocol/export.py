"""Conversation export for twocol-cc (Markdown, HTML, JSON)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

EXPORT_COMMANDS = {"/export": "Export conversation (md, html, json)"}


def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def _export_md(messages: list[tuple[str, str]]) -> str:
    lines: list[str] = ["# Conversation Export\n"]
    for role, text in messages:
        label = "User" if role == "user" else "Assistant"
        lines.append(f"## {label}\n\n{text}\n")
    return "\n".join(lines)


def _export_html(messages: list[tuple[str, str]]) -> str:
    parts: list[str] = [
        "<!DOCTYPE html>",
        "<html lang=\"en\">",
        "<head>",
        "<meta charset=\"utf-8\">",
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
        "<title>Conversation Export</title>",
        "<style>",
        "  body {",
        "    max-width: 960px;",
        "    margin: 2rem auto;",
        "    font-family: system-ui, sans-serif;",
        "    line-height: 1.6;",
        "    color: #222;",
        "    column-count: 2;",
        "    column-gap: 2rem;",
        "  }",
        "  h1 {",
        "    column-span: all;",
        "    text-align: center;",
        "    border-bottom: 2px solid #ccc;",
        "    padding-bottom: 0.5rem;",
        "  }",
        "  .message {",
        "    break-inside: avoid;",
        "    margin-bottom: 1.5rem;",
        "  }",
        "  .role {",
        "    font-weight: bold;",
        "    margin-bottom: 0.25rem;",
        "  }",
        "  .role.user { color: #0057b7; }",
        "  .role.assistant { color: #6b21a8; }",
        "  pre {",
        "    column-span: all;",
        "    background: #f5f5f5;",
        "    padding: 1rem;",
        "    overflow-x: auto;",
        "    border-radius: 4px;",
        "  }",
        "  code { font-family: Consolas, monospace; }",
        "</style>",
        "</head>",
        "<body>",
        "<h1>Conversation Export</h1>",
    ]

    for role, text in messages:
        label = "User" if role == "user" else "Assistant"
        escaped = (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )
        parts.append(f'<div class="message">')
        parts.append(f'  <div class="role {role}">{label}</div>')
        parts.append(f"  <p>{escaped}</p>")
        parts.append("</div>")

    parts.append("</body>")
    parts.append("</html>")
    return "\n".join(parts)


def _export_json(messages: list[tuple[str, str]]) -> str:
    records = [{"role": role, "content": text} for role, text in messages]
    return json.dumps(records, indent=2, ensure_ascii=False)


def handle_export_command(
    arg: str,
    messages: list[tuple[str, str]],
    console,
) -> bool:
    """Handle /export [md|html|json]. Returns True if command was handled."""
    fmt = arg.strip().lower() if arg else "md"
    if not fmt:
        fmt = "md"

    ts = _timestamp()
    n = len(messages)

    if fmt == "md":
        filename = f"twocol-export-{ts}.md"
        content = _export_md(messages)
    elif fmt == "html":
        filename = f"twocol-export-{ts}.html"
        content = _export_html(messages)
    elif fmt == "json":
        filename = f"twocol-export-{ts}.json"
        content = _export_json(messages)
    else:
        console.print(f"[red]Unknown export format: {fmt}[/red]")
        console.print("Usage: /export [md|html|json]")
        return True

    Path(filename).write_text(content, encoding="utf-8")
    console.print(f"Exported to {filename} ({n} messages)")
    return True
