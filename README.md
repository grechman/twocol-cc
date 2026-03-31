# twocol-cc

A Python terminal wrapper around Claude Code that renders AI responses in newspaper-style two-column layout for better readability on wide and fullscreen terminals.

```
+-------------------------------+----+-------------------------------+
|  Claude Code responses flow   |    |  continuation of the same     |
|  into balanced columns like   |    |  response, balanced by        |
|  a newspaper article. Code    |    |  measured line height.         |
|  blocks, headings, and tables |    |                               |
|  span full width.             |    |  Paragraphs and lists are     |
|                               |    |  distributed across columns.  |
+-------------------------------+----+-------------------------------+
|                                                                    |
|  ```python                                                         |
|  # Code blocks always span full width                              |
|  def example():                                                    |
|      return "readable"                                             |
|  ```                                                               |
+--------------------------------------------------------------------+
```

## Features

- Two-column newspaper layout with 1, 2, or 3 column modes
- Claude Code-styled markdown rendering (matching headings, bullets, code blocks, blockquotes)
- Tab-autocomplete for 130+ slash commands (local commands, Claude Code built-ins, user skills)
- Tamagotchi buddy system with 18 species, 5 rarity tiers, deterministic generation
- Session resume, cost tracking against plan budget, Claude Code version detection
- Export conversations to Markdown, HTML, or JSON
- Bookmarks, conversation branching, prompt templates
- Response diffing, response caching, clipboard copy
- Color themes (dark, light, solarized)
- Plugin system for custom commands and response hooks

## Installation

Requires Python 3.11+ and Claude Code (`claude` on PATH).

```
cd C:\emae\sandbox\twocol-cc
pip install -e .
twocol
```

First run prompts for your Claude plan (Pro, Max 5x, Max 20x, or API key) and creates a config file with your 5-hour budget.

### CLI flags

```
twocol                     # Normal start (resumes last session)
twocol --new               # Force a fresh session
twocol --columns 3         # Start in 3-column mode
twocol --model claude-...  # Override model
twocol --config path.toml  # Use a specific config file
```

## Commands

### Navigation

| Command | Description |
|---------|-------------|
| `/search <text>` | Search conversation history with highlighted matches |
| `/bookmark [label]` | Bookmark current position in conversation |
| `/bookmarks` | List all bookmarks |
| `/goto <label>` | Jump to a bookmarked position |
| `/branch [label]` | Save conversation as a named branch and start fresh |
| `/branches` | List all branches |
| `/switch <label>` | Switch to a saved branch |

### Display

| Command | Description |
|---------|-------------|
| `/columns [1\|2\|3]` | Toggle or set column count |
| `/clear` | Clear screen and history (preserves pinned messages) |
| `/color [name]` | Change accent color (red, green, blue, cyan, magenta, etc.) |
| `/theme [dark\|light\|solarized]` | Switch color theme |
| `/diff [N M]` | Compare two assistant responses (defaults to last two) |

### Session

| Command | Description |
|---------|-------------|
| `/cost` | Toggle cost display (shows per-message and session totals) |
| `/model [name]` | Change or view the current model |
| `/rename [name]` | Set a session display name |
| `/setup` | Re-run first-time setup (plan, budget) |
| `/export [md\|html\|json]` | Export conversation to file |
| `/cache [stats\|clear]` | Toggle response caching, view stats, or clear cache |

### Companion

| Command | Description |
|---------|-------------|
| `/buddy` | Hatch or show your tamagotchi companion |
| `/buddy pet` | Pet your companion |
| `/buddy stats` | Show full stat card with bar charts |
| `/buddy mute` | Toggle companion visibility |

### Utility

| Command | Description |
|---------|-------------|
| `/pin [n\|list\|clear]` | Pin a response (survives `/clear`) |
| `/copy [n]` | Copy a response to clipboard |
| `/template save <name> <text>` | Save a prompt template |
| `/template list` | List saved templates |
| `/template <name>` | Use a saved template |
| `/plugins` | List loaded plugins |
| `/help` | Show available commands |
| `/quit` or `/exit` | Exit twocol |

Claude Code built-in commands (`/compact`, `/resume`, `/vim`, `/config`, `/permissions`, `/mcp`, `/doctor`, etc.) are also available via tab-autocomplete. Slash commands from `~/.claude/commands/` and `~/.claude/skills/` are discovered automatically.

## Configuration

twocol-cc looks for `config.toml` in this order:

1. Path passed via `--config`
2. `./config.toml` (current directory)
3. `%APPDATA%\twocol-cc\config.toml` on Windows, `~/.config/twocol-cc/config.toml` elsewhere

### All options with defaults

```toml
[claude]
model = ""                   # Claude model name (empty = default)
permission_mode = "default"  # Claude Code permission mode
allowed_tools = []           # Explicitly allowed tools
extra_args = []              # Extra CLI args passed to claude

[layout]
columns = 2                  # Column count: 1, 2, or 3
gutter_width = 4             # Space between columns (characters)
min_column_width = 30        # Falls back to single column below this
full_width_types = ["code", "table", "heading"]  # Block types that span all columns

[theme]
code_theme = "monokai"       # Pygments theme for syntax highlighting

[behavior]
stream_single_column = true  # Use single column while streaming
show_cost = true             # Show cost after each response
five_hour_budget_usd = 5.0   # Your 5h budget: Pro=5.0, Max5x=25.0, Max20x=100.0

[meta]
last_cc_version = ""         # Auto-tracked: last seen Claude Code version
last_session_id = ""         # Auto-tracked: session ID for resume
companion_name = ""          # Auto-tracked: buddy name
companion_personality = ""   # Auto-tracked: buddy personality
companion_hatched_at = ""    # Auto-tracked: buddy hatch timestamp
```

The `[meta]` section is managed automatically. Manual edits are fine but will be overwritten by the app on session changes.

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `Enter` | Submit input |
| `\` + `Enter` | Continue input on next line (backslash continuation) |
| `Alt+Enter` (or `Esc` then `Enter`) | Insert a literal newline for multi-line input |
| `Ctrl+W` | Delete the previous word |
| `Tab` | Autocomplete slash commands |
| `Up` / `Down` | Navigate command history |
| `Ctrl+C` | Cancel current input |

## Buddy System

twocol-cc includes a tamagotchi-style coding companion. Your buddy is deterministically generated from your OS username, so you always get the same one.

### Species (18)

duck, goose, blob, cat, dragon, octopus, owl, penguin, turtle, snail, ghost, axolotl, capybara, cactus, robot, rabbit, mushroom, chonk

### Rarity tiers

| Rarity | Weight | Star rating | Stat floor |
|--------|--------|-------------|------------|
| Common | 60% | 1 star | 5 |
| Uncommon | 25% | 2 stars | 15 |
| Rare | 10% | 3 stars | 25 |
| Epic | 4% | 4 stars | 35 |
| Legendary | 1% | 5 stars | 50 |

### Stats

Each buddy has five stats: DEBUGGING, PATIENCE, CHAOS, WISDOM, SNARK. Higher rarity means a higher stat floor. One stat is boosted (peak) and one is reduced (dump). There is also a 1% chance of the SHINY variant.

Companions also receive a random hat (crown, tophat, propeller, halo, wizard, beanie, tinyduck -- common rarity always gets none), eye style, auto-generated name, and personality trait. All traits are persisted across sessions in `config.toml`.

Type `/buddy` to hatch your companion for the first time. Use `/buddy stats` for the full stat card with bar charts, `/buddy pet` to interact, and `/buddy mute` to toggle visibility.

## Plugin Development

Plugins are Python files placed in `~/.twocol-plugins/`. Each `.py` file in that directory is auto-loaded at startup.

A plugin module can define any combination of:

```python
# ~/.twocol-plugins/my_plugin.py

# Commands this plugin registers (shown in tab-autocomplete)
COMMANDS: dict[str, str] = {
    "/mycommand": "Description of my command",
}

def handle_command(name: str, arg: str, messages: list, console, state: dict) -> bool:
    """Handle a slash command. Return True if handled, False to pass through."""
    if name == "/mycommand":
        console.print(f"Hello from my plugin! Arg: {arg}")
        return True
    return False

def on_response(text: str, console) -> str | None:
    """Called after each assistant response. Return modified text or None."""
    return None
```

- `COMMANDS` -- dict mapping command names to descriptions
- `handle_command(name, arg, messages, console, state)` -- called when a registered command is invoked; return `True` if handled
- `on_response(text, console)` -- called after each assistant response; return modified text or `None` to leave unchanged

Use `/plugins` to list loaded plugins and their commands.

## License

MIT
