"""Virtual terminal screen parser and region classifier.

Uses pyte to emulate a VT100/xterm terminal, then classifies screen
regions to distinguish Claude's assistant responses from tool output,
permission prompts, and status lines.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Sequence

import pyte


class RegionType(Enum):
    """Classification of a screen region."""
    ASSISTANT_RESPONSE = auto()
    TOOL_OUTPUT = auto()
    PERMISSION_PROMPT = auto()
    STATUS = auto()
    PASSTHROUGH = auto()


@dataclass
class Region:
    """A classified region of screen output."""
    type: RegionType
    text: str
    start_line: int = 0
    end_line: int = 0


# Patterns used for classification.
_PERMISSION_PATTERNS = [
    re.compile(r"Allow|Deny|always allow", re.IGNORECASE),
    re.compile(r"Do you want to proceed", re.IGNORECASE),
    re.compile(r"\(y\)es.*\(n\)o", re.IGNORECASE),
    re.compile(r"Allow .+ for this session", re.IGNORECASE),
]

_TOOL_PATTERNS = [
    re.compile(r"^(Read|Write|Edit|Bash|Glob|Grep|WebFetch|WebSearch)\(", re.IGNORECASE),
    re.compile(r"^\s*(Reading|Writing|Editing|Running)\s", re.IGNORECASE),
    re.compile(r"^[─━═]{3,}"),  # horizontal rules often delimit tool output
]

_STATUS_PATTERNS = [
    re.compile(r"^\s*[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏◐◑◒◓⣾⣽⣻⢿⡿⣟⣯⣷]"),  # spinner characters
    re.compile(r"Thinking|Processing|Loading", re.IGNORECASE),
    re.compile(r"tokens|cost.*\$", re.IGNORECASE),
]

# Cost line regex: matches lines like "Total cost: $0.1234" or "$0.05 / $5.00"
_COST_REGEX = re.compile(
    r"\$(\d+\.?\d*)\s*/\s*\$(\d+\.?\d*)"
    r"|"
    r"(?:total\s*)?cost[:\s]+\$(\d+\.?\d*)",
    re.IGNORECASE,
)


class ScreenParser:
    """Wraps a pyte virtual terminal for parsing Claude Code output.

    Parameters
    ----------
    rows : int
        Terminal height in rows.
    cols : int
        Terminal width in columns.
    """

    def __init__(self, rows: int = 24, cols: int = 80) -> None:
        self._screen = pyte.Screen(cols, rows)
        self._stream = pyte.Stream(self._screen)
        self._alt_screen = False
        self._raw_chunks: list[bytes] = []
        self._last_response: str | None = None

    def feed(self, data: bytes) -> None:
        """Feed raw bytes into the pyte terminal emulator."""
        self._raw_chunks.append(data)
        # Track alt-screen transitions from raw data.
        text = data.decode("utf-8", errors="replace")
        if "\x1b[?1049h" in text:
            self._alt_screen = True
        if "\x1b[?1049l" in text:
            self._alt_screen = False
        self._stream.feed(text)

    def detect_alt_screen(self) -> bool:
        """Return True if the terminal is currently in alt-screen mode."""
        return self._alt_screen

    def get_screen_text(self) -> list[str]:
        """Return the current screen content as a list of stripped lines."""
        lines = []
        for row in range(self._screen.lines):
            line = self._screen.buffer[row]
            chars = []
            for col in range(self._screen.columns):
                char = line[col]
                chars.append(char.data if char.data else " ")
            lines.append("".join(chars).rstrip())
        return lines

    def classify_output(self) -> list[Region]:
        """Scan the screen buffer and classify regions."""
        lines = self.get_screen_text()
        regions: list[Region] = []
        i = 0

        while i < len(lines):
            line = lines[i]

            if not line.strip():
                i += 1
                continue

            # Check permission prompt.
            if any(p.search(line) for p in _PERMISSION_PATTERNS):
                # Gather the permission block.
                start = i
                block_lines = [line]
                i += 1
                while i < len(lines) and lines[i].strip():
                    block_lines.append(lines[i])
                    i += 1
                regions.append(Region(
                    type=RegionType.PERMISSION_PROMPT,
                    text="\n".join(block_lines),
                    start_line=start,
                    end_line=i - 1,
                ))
                continue

            # Check tool output.
            if any(p.search(line) for p in _TOOL_PATTERNS):
                start = i
                block_lines = [line]
                i += 1
                while i < len(lines) and lines[i].strip():
                    block_lines.append(lines[i])
                    i += 1
                regions.append(Region(
                    type=RegionType.TOOL_OUTPUT,
                    text="\n".join(block_lines),
                    start_line=start,
                    end_line=i - 1,
                ))
                continue

            # Check status lines.
            if any(p.search(line) for p in _STATUS_PATTERNS):
                regions.append(Region(
                    type=RegionType.STATUS,
                    text=line,
                    start_line=i,
                    end_line=i,
                ))
                i += 1
                continue

            # Default: treat as assistant response text.
            start = i
            block_lines = [line]
            i += 1
            while i < len(lines):
                next_line = lines[i]
                if not next_line.strip():
                    # Blank line -- might be paragraph break in response.
                    # Look ahead to see if content continues.
                    if i + 1 < len(lines) and lines[i + 1].strip():
                        # Check if next content is a different region type.
                        peek = lines[i + 1]
                        if (any(p.search(peek) for p in _PERMISSION_PATTERNS)
                                or any(p.search(peek) for p in _TOOL_PATTERNS)
                                or any(p.search(peek) for p in _STATUS_PATTERNS)):
                            break
                        block_lines.append("")
                        i += 1
                        continue
                    break
                # Check if this line starts a new region type.
                if (any(p.search(next_line) for p in _PERMISSION_PATTERNS)
                        or any(p.search(next_line) for p in _TOOL_PATTERNS)
                        or any(p.search(next_line) for p in _STATUS_PATTERNS)):
                    break
                block_lines.append(next_line)
                i += 1

            text = "\n".join(block_lines).strip()
            if text:
                regions.append(Region(
                    type=RegionType.ASSISTANT_RESPONSE,
                    text=text,
                    start_line=start,
                    end_line=i - 1,
                ))
                self._last_response = text

        return regions

    def get_assistant_markdown(self) -> str | None:
        """Extract clean markdown from the most recent assistant response.

        Calls classify_output() and returns the text of the last
        ASSISTANT_RESPONSE region, or None if none found.
        """
        regions = self.classify_output()
        for region in reversed(regions):
            if region.type == RegionType.ASSISTANT_RESPONSE:
                return region.text
        return self._last_response

    def extract_cost(self) -> tuple[float, float] | None:
        """Try to extract cost information from screen content.

        Returns (message_cost, total_cost) or None if not found.
        """
        lines = self.get_screen_text()
        for line in reversed(lines):
            m = _COST_REGEX.search(line)
            if m:
                if m.group(1) and m.group(2):
                    return float(m.group(1)), float(m.group(2))
                if m.group(3):
                    return float(m.group(3)), 0.0
        return None

    def has_permission_prompt(self) -> bool:
        """Return True if a permission prompt is currently visible."""
        regions = self.classify_output()
        return any(r.type == RegionType.PERMISSION_PROMPT for r in regions)

    def reset(self) -> None:
        """Reset the screen state."""
        self._screen.reset()
        self._raw_chunks.clear()
        self._last_response = None
