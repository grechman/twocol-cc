# twocol-cc

A Python terminal wrapper around Claude Code that renders AI responses in newspaper-style columns for better readability on wide terminals.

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

v0.2 runs Claude Code interactively through a pseudo-terminal instead of pipe mode. This means MCP servers, hooks, skills, and permission prompts all work normally -- twocol just sits on top and reformats the output.

## Safety and transparency

Open-source. No tricks.

- **No telemetry.** Zero network calls beyond the `claude` CLI you already have installed.
- **No data leaves your machine.** Conversations, config, cache, and history are local files.
- **No API keys stored.** twocol uses your existing Claude Code subscription.
- **No hidden behavior.** About 5,000 lines of Python. Read them.
- **Plugins run as you.** Only install plugins from `~/.twocol-plugins/` that you trust.
- **Cache is plaintext JSON** in `~/.twocol-cache/`. Delete the directory anytime.

## Features

Column layout with 1, 2, or 3 columns. Code blocks, tables, and headings span the full width. The markdown renderer matches Claude Code's own styling.

Since v0.2, twocol spawns `claude` inside a pseudo-terminal (not `claude -p` pipe mode). MCP servers, hooks, skills, permission prompts -- they all work. When Claude opens an editor like vim, twocol detects the alt-screen switch and passes keystrokes through raw.

Auto-Tama handles permission prompts for you. Deterministic rules auto-approve reads and hard-block `rm -rf /` and force-pushing main. Ambiguous cases go to a separate Claude instance that looks at conversation context. Three modes: `off` (you answer everything), `advisory` (it logs what it would do), `gate` (it actually intercepts). Your tamagotchi companion's personality stats shift the thresholds.

Conversation branches are backed by real VCS operations. `/branch experiment` creates a `twocol/experiment` branch in your Git or Jujutsu repo. Session state is saved as JSON in `.twocol/sessions/`. You can search across branches, diff them, merge them.

Tab-autocomplete covers 130+ slash commands. There's a tamagotchi buddy system with 18 species and 5 rarity tiers. Sessions resume automatically. Cost tracking, export to Markdown/HTML/JSON, bookmarks, prompt templates, response diffing, context-aware caching, color themes, plugin system.

## Installation

Requires Python 3.11+ and Claude Code (`claude` on PATH). macOS and Linux only -- the PTY wrapper needs Unix pseudo-terminals.

```
git clone https://github.com/dyed-eye/twocol-cc.git
cd twocol-cc
pip install -e .
twocol
```

First run prompts for your Claude plan (Pro, Max 5x, Max 20x, or API key) and creates `~/.config/twocol-cc/config.toml`.

To configure manually:
```
cp config.example.toml config.toml
```

### CLI flags

```
twocol                          # Normal start (resumes last session)
twocol --new                    # Force a fresh session
twocol --columns 3              # Start in 3-column mode
twocol --model sonnet           # Override model
twocol --config path.toml       # Use a specific config file
twocol --auto-tama gate         # Start with auto-tama in gate mode
twocol --vcs git                # Force Git backend (skip Jujutsu detection)
twocol --bypass-permissions     # Pass --bypass-permissions to Claude
twocol --teleport <session-id>  # Resume a specific Claude session
```

## Commands

### Navigation

| Command | Description |
|---------|-------------|
| `/search <text>` | Search conversation history |
| `/search --all <text>` | Search across all branches |
| `/bookmark [label]` | Bookmark current position |
| `/bookmarks` | List all bookmarks |
| `/goto <label>` | Jump to a bookmarked position |
| `/branch [label]` | Fork conversation into a VCS branch |
| `/branches` | List all branches with message counts |
| `/switch <label>` | Switch to a different branch |
| `/branch merge <name>` | Merge a branch into the current conversation |
| `/branch delete <name>` | Delete a branch |

### Display

| Command | Description |
|---------|-------------|
| `/columns [1\|2\|3]` | Toggle or set column count |
| `/clear` | Clear screen and history (preserves pinned messages) |
| `/color [name]` | Change accent color |
| `/theme [dark\|light\|solarized]` | Switch color theme |
| `/diff [N M]` | Compare two assistant responses (defaults to last two) |
| `/diff <branch1> <branch2>` | Show VCS code diff between branches |

### Session

| Command | Description |
|---------|-------------|
| `/cost` | Toggle cost display |
| `/model [name]` | Change or view the current model |
| `/rename [name]` | Set a session display name |
| `/setup` | Re-run first-time setup |
| `/export [md\|html\|json]` | Export conversation to file |
| `/cache [stats\|clear]` | Toggle caching, view stats, or clear |
| `/auto-tama [off\|advisory\|gate]` | Set auto-tama mode |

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

Claude Code slash commands and skills from `~/.claude/commands/` and `~/.claude/skills/` are auto-discovered and tab-completable.

## Configuration

twocol-cc looks for `config.toml` in this order:

1. Path passed via `--config`
2. `./config.toml` (current directory)
3. `~/.config/twocol-cc/config.toml` (or `%APPDATA%\twocol-cc\` on Windows)

See `config.example.toml` for all options. The sections:

| Section | Controls |
|---------|----------|
| `[claude]` | Model, bypass permissions, extra CLI args |
| `[layout]` | Column count, gutter width, min column width, full-width block types |
| `[theme]` | Code block syntax theme |
| `[behavior]` | Cost display, session persistence, budget |
| `[auto_tama]` | Mode, classifier model, denial limits, personality modifiers, burn rate warnings |
| `[vcs]` | Backend preference (auto/git/jj), branch name prefix |
| `[buddy]` | Enable/disable the companion |

## Keyboard shortcuts

| Key | Action |
|-----|--------|
| `Enter` | Submit input |
| `\` + `Enter` | Continue input on next line |
| `Alt+Enter` | Insert a literal newline |
| `Ctrl+W` | Delete the previous word |
| `Ctrl+G` | Forward to PTY (useful in alt-screen editors) |
| `Tab` | Autocomplete slash commands |
| `Up` / `Down` | Navigate command history |

## Auto-Tama

Three modes:

**off** -- All permission prompts go to you directly. This is the default.

**advisory** -- Auto-Tama evaluates every prompt and logs what it would do, but never actually blocks anything. Good for building trust before you flip the switch.

**gate** -- Auto-Tama intercepts permission prompts and answers them. Read-only operations (file reads, glob, grep, LSP) get auto-approved. Destructive operations (`rm -rf`, force push, `DROP TABLE`) are hard-blocked no matter what. Everything in between goes through the Stage 2 LLM classifier, which looks at the conversation context before deciding.

Your buddy companion's personality stats shift the thresholds when `personality_modifiers = true` in config. CHAOS makes it more permissive, PATIENCE makes it more conservative, WISDOM feeds more history to the classifier. Hard blocks are immune to all of this.

After 3 consecutive denials or 20 total, Auto-Tama gives up and asks you directly.

## Buddy system

Tamagotchi-style coding companion, deterministically generated from your OS username. You always get the same one.

18 species (duck, goose, blob, cat, dragon, octopus, owl, penguin, turtle, snail, ghost, axolotl, capybara, cactus, robot, rabbit, mushroom, chonk), 5 rarity tiers (Common 60%, Uncommon 25%, Rare 10%, Epic 4%, Legendary 1%), 5 stats (DEBUGGING, PATIENCE, CHAOS, WISDOM, SNARK), and a 1% chance of being SHINY.

When Auto-Tama is in gate mode, three of those stats actually matter. `/buddy stats` shows how your companion affects the safety classifier.

## Plugin development

Plugins are Python files in `~/.twocol-plugins/`. Auto-loaded at startup.

```python
# ~/.twocol-plugins/my_plugin.py

COMMANDS = {"/mycommand": "Description of my command"}

def handle_command(name, arg, messages, console, state):
    if name == "/mycommand":
        console.print(f"Hello! Arg: {arg}")
        return True
    return False

def on_response(text, console):
    """Post-process assistant responses. Return modified text or None."""
    return None

def on_branch(event, branch_name, vcs_backend):
    """Called on branch create/switch/merge/delete."""
    pass

def tama_policy():
    """Return custom auto-tama rules as {'approve': [...], 'block': [...]} regex lists."""
    return {"approve": [r"^npm test$"], "block": []}
```

All callbacks are optional. Define what you need.

Plugins run with your user permissions. Only install ones you trust.

## Running tests

```
pip install pytest
pytest tests/ -v
```

## License

MIT -- see [LICENSE](LICENSE).
