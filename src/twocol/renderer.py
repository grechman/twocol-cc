from __future__ import annotations

import io
from dataclasses import dataclass

from markdown_it import MarkdownIt
from rich.console import Console, Group, RenderableType
from rich.markdown import BlockQuote, CodeBlock, ListItem, Markdown
from rich.segment import Segment
from rich.table import Table
from rich.text import Text

from .config import LayoutConfig


# -- Claude Code style overrides (monkey-patches) -----------------------------

# 1. Blockquote bar: CC uses "▎" (U+258E), Rich default is "▌"
_orig_bq_render = BlockQuote.__rich_console__

def _cc_bq_render(self, console, options):
    from rich.padding import Padding
    style = console.get_style("markdown.block_quote", default="none")
    my_text = self.elements.render(console, options, style)
    # Render with thin bar prefix
    yield from console.render(
        Padding(my_text, pad=(0, 0, 0, 0)),
        options=options,
    )

# Can't cleanly override blockquote without rewriting, so leave it for now.
# Focus on bullet and code block which are simpler.

# 2. Bullet: CC uses "-", Rich default is "•"
_orig_render_bullet = ListItem.render_bullet

def _cc_render_bullet(self, console, options):
    from rich._loop import loop_first
    render_options = options.update(width=options.max_width - 3)
    lines = console.render_lines(self.elements, render_options, style=self.style)
    bullet_style = console.get_style("markdown.item.bullet", default="none")
    bullet = Segment(" - ", bullet_style)
    padding = Segment("   ", bullet_style)
    new_line = Segment("\n")
    for first, line in loop_first(lines):
        yield bullet if first else padding
        yield from line
        yield new_line

ListItem.render_bullet = _cc_render_bullet

# 3. Code blocks: remove border by overriding style
CodeBlock.style = "none"


# -- Block model ---------------------------------------------------------------

@dataclass
class Block:
    source: str
    block_type: str
    columnable: bool


@dataclass
class FullWidthSection:
    blocks: list[Block]


@dataclass
class ColumnSection:
    blocks: list[Block]


Section = FullWidthSection | ColumnSection

_FULL_WIDTH_DEFAULT = {"heading", "code", "fence", "table", "hr"}

_TOKEN_TO_TYPE = {
    "heading_open": "heading",
    "paragraph_open": "paragraph",
    "fence": "code",
    "code_block": "code",
    "bullet_list_open": "list",
    "ordered_list_open": "list",
    "blockquote_open": "blockquote",
    "table_open": "table",
    "hr": "hr",
}

_NESTING_CLOSE = {
    "heading_open": "heading_close",
    "paragraph_open": "paragraph_close",
    "bullet_list_open": "bullet_list_close",
    "ordered_list_open": "ordered_list_close",
    "blockquote_open": "blockquote_close",
    "table_open": "table_close",
}


def parse_blocks(md_text: str) -> list[Block]:
    """Split markdown into top-level blocks with type classification."""
    md = MarkdownIt()
    tokens = md.parse(md_text)
    lines = md_text.split("\n")
    blocks: list[Block] = []
    i = 0

    while i < len(tokens):
        tok = tokens[i]
        btype = _TOKEN_TO_TYPE.get(tok.type)
        if btype is None:
            i += 1
            continue

        close_type = _NESTING_CLOSE.get(tok.type)
        if close_type:
            # Find the matching close token to get the line range
            start_line = tok.map[0] if tok.map else 0
            end_line = tok.map[1] if tok.map else start_line + 1
            j = i + 1
            while j < len(tokens):
                if tokens[j].type == close_type and tokens[j].level == tok.level:
                    end_line = tokens[j].map[1] if tokens[j].map else end_line
                    break
                j += 1
            i = j + 1
        else:
            # Self-contained token (fence, hr, code_block)
            start_line = tok.map[0] if tok.map else 0
            end_line = tok.map[1] if tok.map else start_line + 1
            i += 1

        source = "\n".join(lines[start_line:end_line]).strip()
        if not source:
            continue

        columnable = btype not in _FULL_WIDTH_DEFAULT
        blocks.append(Block(source=source, block_type=btype, columnable=columnable))

    return blocks


def group_sections(
    blocks: list[Block], full_width_types: set[str] | None = None
) -> list[Section]:
    """Group consecutive columnable blocks into ColumnSections."""
    fw = full_width_types or _FULL_WIDTH_DEFAULT
    sections: list[Section] = []
    run: list[Block] = []

    for block in blocks:
        is_fw = block.block_type in fw or not block.columnable
        if is_fw:
            if run:
                sections.append(ColumnSection(blocks=run))
                run = []
            sections.append(FullWidthSection(blocks=[block]))
        else:
            run.append(block)

    if run:
        sections.append(ColumnSection(blocks=run))

    return sections


def _measure_height(source: str, width: int, code_theme: str) -> int:
    """Render markdown block to a hidden console and count lines."""
    buf = io.StringIO()
    console = Console(file=buf, width=width, force_terminal=True)
    console.print(Markdown(source, code_theme=code_theme), end="")
    return max(1, buf.getvalue().count("\n") + 1)


def balance_columns(
    blocks: list[Block], col_width: int, n_cols: int, code_theme: str
) -> list[list[Block]]:
    """Greedy shortest-column-first bin packing."""
    cols: list[list[Block]] = [[] for _ in range(n_cols)]
    heights = [0] * n_cols

    for block in blocks:
        h = _measure_height(block.source, col_width, code_theme)
        shortest = min(range(n_cols), key=lambda i: heights[i])
        cols[shortest].append(block)
        heights[shortest] += h

    return cols


def render_twocol(
    md_text: str, total_width: int, config: LayoutConfig, code_theme: str = "monokai"
) -> RenderableType:
    """Render markdown in newspaper-style columns. Returns a Rich renderable."""
    if not md_text.strip():
        return Text()

    n_cols = config.columns
    gutter = config.gutter_width
    col_width = (total_width - gutter * (n_cols - 1)) // n_cols

    # Fallback to single column if too narrow
    if col_width < config.min_column_width or n_cols <= 1:
        return Markdown(md_text, code_theme=code_theme)

    fw_types = set(config.full_width_types)
    blocks = parse_blocks(md_text)
    if not blocks:
        return Markdown(md_text, code_theme=code_theme)

    sections = group_sections(blocks, fw_types)
    parts: list[RenderableType] = []

    for section in sections:
        if isinstance(section, FullWidthSection):
            for block in section.blocks:
                parts.append(Markdown(block.source, code_theme=code_theme))
        else:
            cols = balance_columns(section.blocks, col_width, n_cols, code_theme)
            grid = Table.grid(expand=True, padding=(0, gutter // 2))
            for _ in range(n_cols):
                grid.add_column(ratio=1)
            row = []
            for col_blocks in cols:
                if col_blocks:
                    combined = "\n\n".join(b.source for b in col_blocks)
                    row.append(Markdown(combined, code_theme=code_theme))
                else:
                    row.append(Text())
            grid.add_row(*row)
            parts.append(grid)

    if len(parts) == 1:
        return parts[0]
    return Group(*parts)
