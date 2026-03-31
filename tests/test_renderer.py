"""Unit tests for twocol.renderer."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from rich.console import Group
from rich.markdown import Markdown
from rich.table import Table
from rich.text import Text

from twocol.config import LayoutConfig
from twocol.renderer import (
    Block,
    ColumnSection,
    FullWidthSection,
    balance_columns,
    group_sections,
    parse_blocks,
    render_twocol,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

MIXED_MD = """\
# Main Title

First paragraph of text that goes on for a bit.

Second paragraph with more detail.

```python
def hello():
    print("world")
```

- item one
- item two
- item three
"""


@pytest.fixture
def default_layout() -> LayoutConfig:
    return LayoutConfig(
        columns=2,
        gutter_width=4,
        min_column_width=30,
        full_width_types=["code", "table", "heading"],
    )


# ---------------------------------------------------------------------------
# parse_blocks
# ---------------------------------------------------------------------------


class TestParseBlocks:
    """Tests for parse_blocks — markdown to Block list."""

    def test_heading(self):
        blocks = parse_blocks("# Hello")
        assert len(blocks) == 1
        assert blocks[0].block_type == "heading"
        assert blocks[0].columnable is False
        assert "Hello" in blocks[0].source

    def test_paragraph(self):
        blocks = parse_blocks("Just a paragraph.")
        assert len(blocks) == 1
        assert blocks[0].block_type == "paragraph"
        assert blocks[0].columnable is True

    def test_fenced_code_block(self):
        md = "```python\nprint('hi')\n```"
        blocks = parse_blocks(md)
        assert len(blocks) == 1
        assert blocks[0].block_type == "code"
        assert blocks[0].columnable is False

    def test_unordered_list(self):
        md = "- alpha\n- beta\n- gamma"
        blocks = parse_blocks(md)
        assert len(blocks) == 1
        assert blocks[0].block_type == "list"
        assert blocks[0].columnable is True

    def test_ordered_list(self):
        md = "1. first\n2. second\n3. third"
        blocks = parse_blocks(md)
        assert len(blocks) == 1
        assert blocks[0].block_type == "list"
        assert blocks[0].columnable is True

    def test_multiple_blocks(self):
        md = "# Title\n\nA paragraph.\n\n```\ncode\n```"
        blocks = parse_blocks(md)
        types = [b.block_type for b in blocks]
        assert types == ["heading", "paragraph", "code"]

    def test_empty_input(self):
        blocks = parse_blocks("")
        assert blocks == []

    def test_columnable_classification(self):
        """Heading, code, table, hr, fence are NOT columnable; paragraph, list, blockquote ARE."""
        md = (
            "# Heading\n\n"
            "A paragraph.\n\n"
            "```\ncode\n```\n\n"
            "- list item\n"
        )
        blocks = parse_blocks(md)
        expected = {
            "heading": False,
            "paragraph": True,
            "code": False,
            "list": True,
        }
        for block in blocks:
            assert block.columnable == expected[block.block_type], (
                f"{block.block_type} should have columnable={expected[block.block_type]}"
            )

    def test_blockquote(self):
        md = "> This is a quote"
        blocks = parse_blocks(md)
        assert len(blocks) == 1
        assert blocks[0].block_type == "blockquote"
        assert blocks[0].columnable is True

    def test_hr(self):
        md = "---"
        blocks = parse_blocks(md)
        assert len(blocks) == 1
        assert blocks[0].block_type == "hr"
        assert blocks[0].columnable is False


# ---------------------------------------------------------------------------
# group_sections
# ---------------------------------------------------------------------------


class TestGroupSections:
    """Tests for group_sections — Block list to Section list."""

    def test_all_full_width(self):
        blocks = [
            Block(source="# H1", block_type="heading", columnable=False),
            Block(source="```x```", block_type="code", columnable=False),
        ]
        sections = group_sections(blocks)
        assert len(sections) == 2
        assert all(isinstance(s, FullWidthSection) for s in sections)

    def test_all_columnable(self):
        blocks = [
            Block(source="para 1", block_type="paragraph", columnable=True),
            Block(source="para 2", block_type="paragraph", columnable=True),
            Block(source="- list", block_type="list", columnable=True),
        ]
        sections = group_sections(blocks)
        assert len(sections) == 1
        assert isinstance(sections[0], ColumnSection)
        assert len(sections[0].blocks) == 3

    def test_mixed_creates_alternating_sections(self):
        blocks = [
            Block(source="# Title", block_type="heading", columnable=False),
            Block(source="para 1", block_type="paragraph", columnable=True),
            Block(source="para 2", block_type="paragraph", columnable=True),
            Block(source="```code```", block_type="code", columnable=False),
            Block(source="para 3", block_type="paragraph", columnable=True),
        ]
        sections = group_sections(blocks)
        assert len(sections) == 4
        assert isinstance(sections[0], FullWidthSection)  # heading
        assert isinstance(sections[1], ColumnSection)  # para 1 + para 2
        assert isinstance(sections[2], FullWidthSection)  # code
        assert isinstance(sections[3], ColumnSection)  # para 3

    def test_empty_blocks(self):
        sections = group_sections([])
        assert sections == []

    def test_custom_full_width_types(self):
        """When custom full_width_types are given, they override defaults."""
        blocks = [
            Block(source="para", block_type="paragraph", columnable=True),
            Block(source="- list", block_type="list", columnable=True),
        ]
        # Make "list" full-width via custom set — but note columnable is already True,
        # so group_sections checks block_type membership OR not columnable.
        sections = group_sections(blocks, full_width_types={"list"})
        assert len(sections) == 2
        assert isinstance(sections[0], ColumnSection)  # para
        assert isinstance(sections[1], FullWidthSection)  # list (in fw set)

    def test_consecutive_full_width_are_separate(self):
        blocks = [
            Block(source="# H1", block_type="heading", columnable=False),
            Block(source="# H2", block_type="heading", columnable=False),
        ]
        sections = group_sections(blocks)
        assert len(sections) == 2
        assert all(isinstance(s, FullWidthSection) for s in sections)


# ---------------------------------------------------------------------------
# balance_columns
# ---------------------------------------------------------------------------


class TestBalanceColumns:
    """Tests for balance_columns — distribute blocks across columns."""

    def test_single_block_goes_to_first_column(self):
        blocks = [Block(source="Hello", block_type="paragraph", columnable=True)]
        with patch("twocol.renderer._measure_height", return_value=3):
            cols = balance_columns(blocks, col_width=40, n_cols=2, code_theme="monokai")
        assert len(cols) == 2
        assert len(cols[0]) == 1
        assert len(cols[1]) == 0

    def test_two_equal_blocks_spread_across_columns(self):
        blocks = [
            Block(source="A", block_type="paragraph", columnable=True),
            Block(source="B", block_type="paragraph", columnable=True),
        ]
        with patch("twocol.renderer._measure_height", return_value=5):
            cols = balance_columns(blocks, col_width=40, n_cols=2, code_theme="monokai")
        assert len(cols[0]) == 1
        assert len(cols[1]) == 1

    def test_uneven_heights_balances_to_shortest(self):
        blocks = [
            Block(source="Tall", block_type="paragraph", columnable=True),
            Block(source="Short", block_type="paragraph", columnable=True),
            Block(source="Med", block_type="paragraph", columnable=True),
        ]
        heights = iter([10, 2, 5])
        with patch("twocol.renderer._measure_height", side_effect=heights):
            cols = balance_columns(blocks, col_width=40, n_cols=2, code_theme="monokai")
        # Tall(10) -> col0. Short(2) -> col1 (shorter). Med(5) -> col1 (height=2 vs 10).
        assert cols[0] == [blocks[0]]
        assert cols[1] == [blocks[1], blocks[2]]

    def test_three_columns(self):
        blocks = [
            Block(source="A", block_type="paragraph", columnable=True),
            Block(source="B", block_type="paragraph", columnable=True),
            Block(source="C", block_type="paragraph", columnable=True),
        ]
        with patch("twocol.renderer._measure_height", return_value=4):
            cols = balance_columns(blocks, col_width=30, n_cols=3, code_theme="monokai")
        assert len(cols) == 3
        assert all(len(c) == 1 for c in cols)

    def test_empty_blocks(self):
        with patch("twocol.renderer._measure_height", return_value=1):
            cols = balance_columns([], col_width=40, n_cols=2, code_theme="monokai")
        assert cols == [[], []]


# ---------------------------------------------------------------------------
# render_twocol
# ---------------------------------------------------------------------------


class TestRenderTwocol:
    """Tests for render_twocol — the top-level render function."""

    def test_empty_input_returns_text(self, default_layout):
        result = render_twocol("", total_width=120, config=default_layout)
        assert isinstance(result, Text)

    def test_whitespace_only_returns_text(self, default_layout):
        result = render_twocol("   \n\n  ", total_width=120, config=default_layout)
        assert isinstance(result, Text)

    def test_single_column_fallback_narrow_width(self, default_layout):
        """Width < min_column_width * 2 + gutter should fall back to single Markdown."""
        # min_column_width=30, gutter=4 => need at least 64
        result = render_twocol("Hello world", total_width=50, config=default_layout)
        assert isinstance(result, Markdown)

    def test_single_column_when_columns_is_1(self, default_layout):
        """columns=1 should always return Markdown."""
        cfg = LayoutConfig(columns=1, gutter_width=4, min_column_width=30)
        result = render_twocol("Hello world", total_width=120, config=cfg)
        assert isinstance(result, Markdown)

    def test_column_section_produces_table_grid(self, default_layout):
        """Columnable content should produce a Table (grid) in the output."""
        md = "Para one.\n\nPara two.\n\nPara three."
        result = render_twocol(md, total_width=120, config=default_layout)
        # All paragraphs are columnable, so the result should be a Table grid.
        assert isinstance(result, Table)

    def test_full_width_section_returns_markdown(self, default_layout):
        """A single heading (full-width) should produce Markdown."""
        result = render_twocol("# Just a heading", total_width=120, config=default_layout)
        assert isinstance(result, Markdown)

    def test_mixed_content_returns_group(self, default_layout):
        """Mixed full-width + columnable content should produce a Group."""
        result = render_twocol(MIXED_MD, total_width=120, config=default_layout)
        assert isinstance(result, Group)

    def test_group_contains_table_for_column_sections(self, default_layout):
        """Verify Group renderables include Table grids for column sections."""
        result = render_twocol(MIXED_MD, total_width=120, config=default_layout)
        assert isinstance(result, Group)
        # Group stores renderables in _renderables
        renderables = list(result._renderables)
        table_count = sum(1 for r in renderables if isinstance(r, Table))
        markdown_count = sum(1 for r in renderables if isinstance(r, Markdown))
        # MIXED_MD: heading(fw) + [para, para](col) + code(fw) + [list](col)
        # Expect at least 1 Table and at least 1 Markdown
        assert table_count >= 1, f"Expected at least 1 Table, got {table_count}"
        assert markdown_count >= 1, f"Expected at least 1 Markdown, got {markdown_count}"


# ---------------------------------------------------------------------------
# Mixed content integration
# ---------------------------------------------------------------------------


class TestMixedContent:
    """Integration tests with mixed markdown content."""

    def test_parse_mixed_markdown(self):
        """Heading + paragraphs + code block + list parsed correctly."""
        blocks = parse_blocks(MIXED_MD)
        types = [b.block_type for b in blocks]
        assert "heading" in types
        assert "paragraph" in types
        assert "code" in types
        assert "list" in types

    def test_mixed_sections_structure(self):
        blocks = parse_blocks(MIXED_MD)
        sections = group_sections(blocks)
        # heading -> FullWidth, paragraphs -> Column, code -> FullWidth, list -> Column
        fw_count = sum(1 for s in sections if isinstance(s, FullWidthSection))
        col_count = sum(1 for s in sections if isinstance(s, ColumnSection))
        assert fw_count >= 2, "Heading and code should each be FullWidthSection"
        assert col_count >= 1, "Paragraphs should form a ColumnSection"

    def test_mixed_render_wide_produces_group(self, default_layout):
        result = render_twocol(MIXED_MD, total_width=120, config=default_layout)
        assert isinstance(result, Group)

    def test_mixed_render_narrow_produces_markdown(self, default_layout):
        result = render_twocol(MIXED_MD, total_width=40, config=default_layout)
        assert isinstance(result, Markdown)

    def test_only_paragraphs_produce_single_table(self, default_layout):
        md = "First para.\n\nSecond para.\n\nThird para."
        result = render_twocol(md, total_width=120, config=default_layout)
        # All columnable, single ColumnSection -> single Table
        assert isinstance(result, Table)

    def test_heading_between_paragraphs(self, default_layout):
        md = "Para one.\n\n## Mid Heading\n\nPara two."
        result = render_twocol(md, total_width=120, config=default_layout)
        # para(col) + heading(fw) + para(col) = 3 sections -> Group
        assert isinstance(result, Group)
