# twocol-cc Improvement Plan

## What We're Building

**twocol-cc** is a Python terminal wrapper around Claude Code that renders AI responses in newspaper-style two-column layout for better readability on wide/fullscreen terminals. It communicates with Claude Code via `claude -p --output-format json` and renders responses using Rich.

### Current Feature Set
- Two-column newspaper layout (configurable 1/2/3 columns)
- Claude Code-styled markdown rendering (matched from CC source)
- Tab-autocomplete for 130+ slash commands with descriptions
- Syntax highlighting of `/commands` in input (cyan)
- Session resume across launches (`--resume`)
- 5-hour budget tracking with percentage
- Claude Code version update detection
- Full tamagotchi buddy system (18 species, rarity, stats, ASCII art)
- Commands: `/columns`, `/clear`, `/cost`, `/model`, `/rename`, `/color`, `/search`, `/pin`, `/copy`, `/buddy`, `/setup`, `/help`
- `\`+Enter for multi-line input, Alt+Enter, Ctrl+W delete word
- Persistent config at `%APPDATA%/twocol-cc/config.toml`
- First-run setup wizard (plan selection)

### Tech Stack
- Python 3.11+, `rich` (rendering), `prompt_toolkit` (input/completion)
- ~2300 lines across 12 Python files

### Current Architecture Issues
- `widgets/` and `themes/` directories are dead code (from the abandoned Textual approach)
- `_patch_*.py` naming suggests temporary patches rather than proper modules
- `app.py` at 552 lines is getting large (command handling + main loop + UI)
- No tests
- No README

---

## Improvement Plan

### Phase 1: Code Cleanup & Architecture (no user-visible changes)

**1.1 Remove dead code**
- Delete `src/twocol/widgets/` (Textual leftovers, unused)
- Delete `themes/` (Textual CSS, unused)
- Delete `debug_menu.py`
- Delete `_buddy_integration.md`

**1.2 Rename patch files to proper modules**
- `_patch_banner.py` → `banner.py`
- `_patch_commands.py` → `commands.py`
- `_patch_input.py` → `input.py` (or `prompt.py` to avoid stdlib shadow)

**1.3 Extract from app.py**
- Move `_handle_command` and all command logic → `commands.py`
- Move `_discover_commands`, `_CommandCompleter`, `_LOCAL_COMMANDS`, `_BUILTIN_COMMANDS` → `commands.py`
- Move `_check_cc_update` → `config.py` or `updates.py`
- `app.py` should only contain `main()` and the main loop (~150 lines)

**1.4 Add tests**
- Unit tests for `renderer.py` (block parsing, column balancing, two-column output)
- Unit tests for `buddy.py` (PRNG determinism, stat generation, sprite rendering)
- Unit tests for `config.py` (load/save, defaults, meta persistence)
- Integration test: pipe a message through `twocol` and verify output

**1.5 Add README.md**
- Installation, usage, commands reference, config options, screenshots

---

### Phase 2: Visual Polish

**2.1 Response separator**
- Add a subtle dim horizontal line between user message and Claude response
- And between responses when multiple turns are visible

**2.2 Spinner/thinking indicator**
- Current: `console.status("Thinking...")` — shows Rich spinner
- Improvement: show elapsed time alongside spinner: `Thinking... (3.2s)`

**2.3 Token/cost display improvements**
- Show input/output token counts alongside dollar cost
- Show per-message cost AND cumulative session cost
- Format: `↑123 ↓456 tokens | $0.0179 | session: $0.45 / $100 (0.5% of 5h)`

**2.4 Buddy in banner**
- Show full ASCII sprite (not just compact face) in the welcome banner if terminal is wide enough
- Animate idle sequence in the banner (if running in interactive mode)

**2.5 Color theme system**
- `/theme dark` / `/theme light` / `/theme solarized` — switch Rich console styles
- Persist theme choice in config
- Dark: current (default terminal colors)
- Light: light backgrounds, dark text
- Solarized: solarized color palette for code blocks and UI

---

### Phase 3: UX Improvements

**3.1 Streaming output**
- Currently waits for full response then renders
- Show streaming text (single-column) as it arrives, then reflow to two-column on completion
- Use `--output-format stream-json --verbose --include-partial-messages` instead of `--output-format json`
- Requires switching from `subprocess.run` to `asyncio` subprocess with line-by-line reading

**3.2 Conversation export**
- `/export [filename]` — save conversation as markdown
- `/export --html` — save as HTML with two-column CSS rendering
- `/export --json` — save raw messages

**3.3 Conversation bookmarks**
- `/bookmark [label]` — mark current position in conversation
- `/bookmarks` — list all bookmarks
- `/goto <bookmark>` — scroll to (re-display from) a bookmark

**3.4 Smart column auto-detection**
- Automatically choose column count based on terminal width:
  - < 80 cols: 1 column
  - 80-160 cols: 2 columns
  - > 160 cols: 3 columns
- Override with `/columns` or `--columns`

**3.5 Response diffing**
- When Claude edits/rewrites something, highlight what changed vs. the previous version
- Useful for iterative code refining

---

### Phase 4: Advanced Features

**4.1 Conversation branching**
- `/branch` — start a new branch from current point
- `/branches` — list branches
- `/switch <branch>` — switch to a different branch
- Each branch is a separate Claude session that forked from the same history

**4.2 Prompt templates**
- `/template save <name>` — save current prompt as template
- `/template <name>` — fill in a saved template
- Useful for repeated query patterns

**4.3 Response caching**
- Cache responses locally (keyed by hash of prompt + context)
- `/cache on|off` — toggle
- Saves money on repeated queries

**4.4 Plugin system**
- Simple plugin API: Python files in `~/.twocol/plugins/`
- Each plugin can register commands and response processors
- Example: a "translate" plugin that auto-translates responses

**4.5 Multi-session tabs**
- `/tab new` — open a new session tab
- `/tab list` — list tabs
- `/tab <n>` — switch to tab
- Each tab is an independent Claude session
- Display tab indicator in the status bar

---

### Priority Recommendation

| Priority | Phase | Effort | Impact |
|----------|-------|--------|--------|
| **NOW** | 1.1-1.2 Dead code + rename | Low | Clean foundation |
| **NOW** | 2.1-2.3 Visual polish | Low | Feels more polished |
| **NEXT** | 1.3 Extract from app.py | Medium | Maintainability |
| **NEXT** | 3.1 Streaming output | Medium | Major UX improvement |
| **NEXT** | 3.4 Smart auto-columns | Low | Smart default |
| **LATER** | 1.4 Tests | Medium | Reliability |
| **LATER** | 2.5 Themes | Medium | Personalization |
| **LATER** | 3.2-3.3 Export/bookmarks | Medium | Utility |
| **SOMEDAY** | 4.x Advanced features | High | Power user features |
