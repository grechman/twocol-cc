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

## Safety and Transparency

**This project is fully open-source. You can read every line of code yourself.**

- **No telemetry, no analytics, no phone-home.** Zero network calls beyond the `claude` CLI you already have installed.
- **No data leaves your machine.** All conversations, config, cache, and history stay in local files.
- **No API keys stored.** twocol uses your existing Claude Code subscription via `claude -p`. It never touches your credentials.
- **No hidden behavior.** The entire codebase is ~5,000 lines of Python. Audit it in an afternoon.
- **Plugins run with your permissions.** If you install plugins from `~/.twocol-plugins/`, they execute as your user. Only install plugins you trust (same as any pip package or VS Code extension).
- **Cache is plaintext.** When `/cache` is enabled, prompts and responses are stored as JSON in `~/.twocol-cache/`. Delete the directory anytime.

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
- 200 tests

## Installation

Requires Python 3.11+ and Claude Code (`claude` on PATH). Works on Windows (cmd, Windows Terminal, PowerShell), macOS, and Linux.

```
git clone https://github.com/dyed-eye/twocol-cc.git
cd twocol-cc
pip install -e .
twocol
```

First run prompts for your Claude plan (Pro, Max 5x, Max 20x, or API key) and creates a config file at `%APPDATA%/twocol-cc/config.toml`.

To configure manually, copy the example:
```
cp config.example.toml config.toml
```

### CLI flags

```
twocol                     # Normal start (resumes last session)
twocol --new               # Force a fresh session
twocol --columns 3         # Start in 3-column mode
twocol --model sonnet      # Override model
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
| `/tab [new\|list\|N\|close]` | Manage session tabs |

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

Claude Code slash commands and skills from `~/.claude/commands/` and `~/.claude/skills/` are discovered automatically and available via tab-autocomplete.

## Configuration

twocol-cc looks for `config.toml` in this order:

1. Path passed via `--config`
2. `./config.toml` (current directory)
3. `%APPDATA%\twocol-cc\config.toml` on Windows, `~/.config/twocol-cc/config.toml` elsewhere

See `config.example.toml` for all options with defaults.

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| `Enter` | Submit input |
| `\` + `Enter` | Continue input on next line |
| `Alt+Enter` | Insert a literal newline |
| `Ctrl+W` | Delete the previous word |
| `Tab` | Autocomplete slash commands |
| `Up` / `Down` | Navigate command history |

## Buddy System

twocol-cc includes a tamagotchi-style coding companion. Your buddy is deterministically generated from your OS username -- you always get the same one.

**18 species:** duck, goose, blob, cat, dragon, octopus, owl, penguin, turtle, snail, ghost, axolotl, capybara, cactus, robot, rabbit, mushroom, chonk

**5 rarity tiers:** Common (60%), Uncommon (25%), Rare (10%), Epic (4%), Legendary (1%)

**5 stats:** DEBUGGING, PATIENCE, CHAOS, WISDOM, SNARK -- plus a 1% chance of SHINY variant.

Type `/buddy` to hatch. `/buddy stats` for the stat card. `/buddy pet` for hearts.

## Plugin Development

Plugins are Python files in `~/.twocol-plugins/`. Each `.py` file is auto-loaded at startup.

```python
# ~/.twocol-plugins/my_plugin.py

COMMANDS = {"/mycommand": "Description of my command"}

def handle_command(name, arg, messages, console, state):
    if name == "/mycommand":
        console.print(f"Hello! Arg: {arg}")
        return True
    return False

def on_response(text, console):
    """Post-process responses. Return modified text or None."""
    return None
```

**Security note:** Plugins run with your full user permissions. Only install plugins you trust.

## Running Tests

```
pip install pytest
py -m pytest tests/ -v
```

## License

MIT -- see [LICENSE](LICENSE).
