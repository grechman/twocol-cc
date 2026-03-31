"""Smart auto-column detection for twocol-cc."""

AUTO_COLUMNS_HELP = "Auto-detect column count based on terminal width"


def auto_columns(terminal_width: int, min_col_width: int = 30, gutter: int = 4) -> int:
    """Return optimal column count for the given terminal width."""
    if terminal_width > 160:
        n = 3
    elif terminal_width >= 80:
        n = 2
    else:
        return 1
    # Reduce if columns won't fit at minimum width
    while n > 1 and terminal_width < min_col_width * n + gutter * (n - 1):
        n -= 1
    return n


def should_recheck(last_width: int, current_width: int) -> bool:
    """Return True if width changed enough to warrant recalculating columns."""
    return abs(current_width - last_width) >= 20
