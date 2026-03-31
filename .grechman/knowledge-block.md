# Knowledge Block — twocol-cc

## Architecture Summary

### Module Map (22 source files)

| Module | Role | Lines |
|--------|------|-------|
| `app.py` | Main loop, command dispatch, subprocess orchestration | ~678 |
| `renderer.py` | Markdown→two-column pipeline (parse→group→balance→render) | ~237 |
| `config.py` | TOML config loading, dataclass models, setup wizard | ~203 |
| `claude.py` | Stream event types + async `ClaudeProcess` wrapper | ~155 |
| `streaming.py` | One-shot streaming query (async subprocess, token printing) | ~232 |
| `_patch_input.py` | prompt-toolkit session, keybindings, toolbar, completion menu | ~202 |
| `_patch_banner.py` | Startup banner panel with tips | ~115 |
| `_patch_commands.py` | /search, /pin, /copy commands | ~173 |
| `buddy.py` | Tamagotchi companion: deterministic PRNG, sprites, stats | ~540 |
| `branches.py` | Conversation branching (save/list/switch) | ~117 |
| `tabs.py` | Multi-session tabs | ~176 |
| `bookmarks.py` | Conversation bookmarks + /goto | ~113 |
| `cache.py` | SHA-256 based response caching to ~/.twocol-cache | ~105 |
| `plugins.py` | Plugin loader from ~/.twocol-plugins/*.py | ~94 |
| `themes.py` | Color theme system (dark/light/solarized) | ~95 |
| `templates.py` | Prompt template save/load from ~/.twocol-templates | ~74 |
| `export.py` | Conversation export (md/html/json) | ~124 |
| `diff.py` | Unified diff between assistant responses | ~125 |
| `visual.py` | TimedStatus spinner, cost formatting, separator | ~103 |
| `autocols.py` | Auto-detect column count from terminal width | ~22 |
| `__main__.py` | Entry: `from twocol.app import main; main()` | 3 |
| `__init__.py` | Empty | 1 |

---

## 1. app.py Main Loop

### Flow
1. **Startup**: `needs_setup()` → `run_setup()` or `_parse_args()` → `load_config()`
2. **Session resume**: reads `config.meta.last_session_id`, hydrates companion from meta
3. **Auto-columns**: `auto_columns(console.width)` if config says 2
4. **Plugin load**: `load_plugins()` from `~/.twocol-plugins/`
5. **Tab init**: `init_tabs(_state)`
6. **Claude binary**: `shutil.which("claude")`, version check, banner print
7. **Command discovery**: built-in + `~/.claude/commands/*.md` + `~/.claude/skills/*/SKILL.md` + `.claude/commands/` + `.claude/skills/`
8. **Prompt session**: `create_prompt_session()` with `_CommandCompleter`, toolbar
9. **Main loop** (`while True`):
   - Read input via `prompt_with_continuation()` (backslash continuation)
   - Split lines, route `/commands` to `_handle_command()`
   - Handle tab/branch switches via `state["switch_to"]`
   - Handle bookmark goto via `state["goto_messages"]`
   - Check cache if enabled
   - **Build subprocess command**: `[claude, -p, --output-format, json, ...]`
   - **Run**: `subprocess.run(cmd, capture_output=True, ...)` inside `TimedStatus`
   - **Parse**: `_parse_result(stdout)` → JSON → `(result_text, cost, session_id)`
   - Save session_id to meta, cache response
   - Run plugin `on_response` hooks
   - **Render**: `render_twocol(clean, console.width, config.layout, code_theme)`
   - Print cost line if enabled

### Key Design Decisions
- **Synchronous subprocess.run**: no streaming in the main flow (streaming.py exists but is NOT wired into app.py)
- **`-p` flag** (print mode): single-shot, non-interactive Claude
- **`--output-format json`**: structured output with `result`, `total_cost_usd`, `session_id`
- **`--resume <session_id>`**: maintains conversation continuity across turns
- **Messages stored as `list[tuple[str, str]]`** — `("user"|"assistant", text)`

### State Management
- `_state` dict: global mutable state (color, ansi, session_name, pins, companion, tabs, branches, bookmarks, cache stats)
- `messages` list: conversation history (user/assistant tuples)
- `config` object: Config dataclass, mutated in-place for runtime changes

---

## 2. renderer.py Pipeline

### Pipeline: `render_twocol(md_text, total_width, config, code_theme)`

**Step 1 — `parse_blocks(md_text)`**:
- Uses `markdown-it-py` (`MarkdownIt`) to tokenize markdown
- Maps tokens to block types via `_TOKEN_TO_TYPE`: heading, paragraph, code/fence, list, blockquote, table, hr
- Handles nesting (open/close pairs) and self-contained tokens (fence, hr)
- Extracts source text by line range from original markdown
- Sets `columnable=False` for types in `_FULL_WIDTH_DEFAULT`: heading, code, fence, table, hr
- Returns `list[Block]` where `Block(source, block_type, columnable)`

**Step 2 — `group_sections(blocks, full_width_types)`**:
- Groups consecutive `columnable=True` blocks into `ColumnSection`
- Each non-columnable block becomes a `FullWidthSection`
- Returns `list[Section]` (union type: `FullWidthSection | ColumnSection`)

**Step 3 — `balance_columns(blocks, col_width, n_cols, code_theme)`**:
- Greedy shortest-column-first bin packing
- Measures each block's rendered height via `_measure_height()` (renders to hidden Console, counts newlines)
- Returns `list[list[Block]]` — one list per column

**Step 4 — Render**:
- Full-width sections: `Markdown(block.source, code_theme=code_theme)`
- Column sections: `Table.grid(expand=True)` with `n_cols` columns, ratio=1
- Each column: combined markdown blocks joined by `\n\n`
- Falls back to single column if `col_width < min_column_width` or `n_cols <= 1`
- Returns `Group(*parts)` if multiple parts, else single renderable

### Monkey Patches (module-level)
- `ListItem.render_bullet` → uses `" - "` instead of `"•"` (Claude Code style)
- `CodeBlock.style = "none"` → removes border from code blocks

### Unlisted Dependency
- `markdown-it-py` is imported but NOT in `pyproject.toml` dependencies

---

## 3. config.py

### Config Model (5 dataclasses)
```
Config
├── claude: ClaudeConfig (model, permission_mode, allowed_tools, extra_args)
├── layout: LayoutConfig (columns, gutter_width, min_column_width, full_width_types)
├── theme: ThemeConfig (name, code_theme)
├── behavior: BehaviorConfig (stream_single_column, show_cost, five_hour_budget_usd)
├── meta: MetaConfig (last_cc_version, last_session_id, companion_name/personality/hatched_at)
└── _config_path: Path | None
```

### Load Order
1. Explicit `--config` path
2. `./config.toml` (local)
3. `~/.config/twocol-cc/config.toml` (or `%APPDATA%/twocol-cc/`)

### Merge Strategy
- `_merge(dc_class, data)`: filters TOML dict keys to only valid dataclass field names
- Missing keys get dataclass defaults

### save_meta()
- Regex-replaces the `[meta]` section in the TOML file
- Only saves meta fields, preserves everything else

### needs_setup()
- Returns True if no config.toml exists at `./config.toml` or `~/.config/twocol-cc/config.toml`

---

## 4. Support Modules

### branches.py
- `state["branches"]`: `dict[str, dict]` mapping label → `{messages, session_id, created}`
- `/branch [label]`: deep-copies messages, clears conversation, saves branch
- `/switch <label>`: sets `state["switch_to"]` with deep-copied messages + session_id
- app.py main loop checks `state.pop("switch_to")` to apply branch switch

### buddy.py
- Deterministic companion from username: `_fnv1a(user_id + SALT)` → `_mulberry32(seed)` PRNG
- Rolls: rarity (weighted), species (18 types), eye, hat, shiny (1%), stats (5 stats with peak/dump)
- ASCII sprites (5-line art per species, `{E}` eye placeholder)
- Compact faces for narrow terminals
- Persisted via `config.meta.companion_name/personality/hatched_at`

### plugins.py
- Scans `~/.twocol-plugins/*.py`
- Each module exposes: `COMMANDS` dict, `handle_command()`, `on_response()`
- `on_response` is a post-processor hook — can modify assistant text before rendering

### cache.py
- SHA-256 of prompt text → JSON file in `~/.twocol-cache/`
- Stores: prompt, response, cost, timestamp
- `session_id` passed but NOT used in cache key (only prompt matters)
- Toggle: `state["cache_enabled"]`, tracks hits/misses

---

## 5. Patch Modules

### _patch_commands.py
- `/search <text>`: case-insensitive search across messages, shows context window around match
- `/pin [n|list|clear]`: pins messages to survive `/clear`, stored in `state["pins"]`
- `/copy [n]`: copies to clipboard via `pbcopy` (macOS) or `clip` (Windows)

### _patch_input.py
- `create_prompt_session()`: FileHistory, _CommandCompleter, keybindings (Esc+Enter=newline, Ctrl-W=delete-word)
- `_WrappingCompletionsMenuControl`: custom completion menu that wraps long descriptions
- `_CommandHighlighter`: lexer that colors `/commands` cyan as you type
- `prompt_with_continuation()`: backslash at EOL triggers continuation prompt (`...`)
- `bottom_toolbar_factory()`: shows model, columns, color, session name

### _patch_banner.py
- Prints Rich Panel with: title, version, model, columns, budget, companion face, cwd, resume indicator, random tip

---

## 6. Additional Modules

### claude.py
- `ClaudeProcess`: async subprocess manager for `--input-format stream-json` + `--output-format stream-json`
- Event types: `InitEvent`, `TextDelta`, `ToolUseStart`, `TurnComplete` (union as `StreamEvent`)
- `_parse_event()`: JSON → StreamEvent (duplicated in streaming.py)
- **NOT used by app.py** — this is infrastructure for a future streaming mode

### streaming.py
- `run_streaming_query()`: sync wrapper around async streaming
- Builds stream command by replacing `--output-format json` with `stream-json --verbose --include-partial-messages`
- Prints tokens char-by-char to stdout, tracks line count
- On `TurnComplete`: erases all printed lines with ANSI cursor-up + clear
- **NOT used by app.py** — dead code / future feature

### autocols.py
- `auto_columns(width)`: >160→3, >=80→2, <80→1, with min-width validation
- `should_recheck(last, current)`: True if width changed by >=20

### visual.py
- `TimedStatus`: context manager wrapping `console.status()` with background thread updating elapsed time every 0.5s
- `format_cost_line()`: builds dim Rich markup string with cost/budget info
- `print_separator()`: prints `Rule(style="dim")`

### themes.py
- 3 themes: dark, light, solarized (Rich Style dicts)
- `handle_theme_command()`: calls `console.push_theme()`

### bookmarks.py / diff.py / export.py / tabs.py / templates.py
- All follow same pattern: `COMMANDS` dict + `handle_*_command()` function
- Bookmarks: index-based position markers, `/goto` sets `state["goto_messages"]`
- Diff: unified diff between assistant responses via `difflib`
- Export: md/html/json to current directory
- Tabs: multiple independent conversations with switch via `state["switch_to"]`
- Templates: save/load prompt text from `~/.twocol-templates/*.txt`

---

## 7. Import Graph

```
__main__.py
  └── app.py
        ├── _patch_banner.py
        │     └── buddy.py (render_compact, RARITY_STARS, RARITY_COLORS)
        ├── _patch_commands.py (standalone)
        ├── _patch_input.py (standalone, uses prompt_toolkit)
        ├── autocols.py (standalone)
        ├── bookmarks.py (standalone)
        ├── branches.py (standalone)
        ├── buddy.py (standalone)
        ├── cache.py (standalone)
        ├── config.py (standalone)
        ├── diff.py (standalone)
        ├── export.py (standalone)
        ├── plugins.py (standalone)
        ├── renderer.py
        │     └── config.py (LayoutConfig)
        ├── tabs.py (standalone)
        ├── templates.py (standalone)
        ├── themes.py (standalone)
        └── visual.py (standalone)

  NOT imported by app.py:
    ├── claude.py
    │     └── config.py (ClaudeConfig)
    └── streaming.py
          └── claude.py (event types)
```

### Dependency graph properties
- **Hub-and-spoke**: app.py imports everything, most modules are leaf nodes
- **Two orphan modules**: claude.py and streaming.py are not reachable from the main flow
- **Single shared dependency**: config.py is imported by app.py, renderer.py, and claude.py
- **No circular imports**

---

## 8. Libraries

### Declared (pyproject.toml)
- `rich>=14.0` — terminal rendering (Console, Markdown, Table, Panel, etc.)
- `prompt-toolkit>=3.0` — input handling (PromptSession, keybindings, completion)

### Undeclared but imported
- `markdown-it-py` — used by renderer.py for markdown tokenization (likely pulled in transitively by rich)

### Standard library (notable usage)
- `subprocess` — claude CLI invocation
- `asyncio` — streaming.py and claude.py (not used in main flow)
- `threading` — TimedStatus background timer
- `tomllib` — config file parsing (Python 3.11+)
- `difflib` — response diffing
- `hashlib` — cache key generation
- `importlib.util` — plugin loading

---

## 9. Critical Observations for v2 Implementation

1. **No streaming in main flow**: app.py uses synchronous `subprocess.run`. streaming.py and claude.py exist but are disconnected. The v2 spec likely needs to wire these in.

2. **Messages are plain tuples**: `list[tuple[str, str]]` with no metadata (timestamps, costs, token counts). Multiple modules depend on this shape.

3. **State is a flat dict**: `_state` is module-level mutable dict. Branches, tabs, bookmarks, pins, companion all hang off it with string keys. No validation.

4. **Config mutated at runtime**: `config.layout.columns`, `config.claude.model`, `config.behavior.show_cost` are changed in-place during the session.

5. **Duplicated `_parse_event()`**: identical function in both claude.py and streaming.py.

6. **`session_id` not used in cache key**: cache is prompt-only, meaning same prompt in different sessions returns same cached response (potentially stale context).

7. **Plugin `on_response` can mutate text**: plugins can transform the response before it's stored in messages.

8. **`markdown-it-py` undeclared**: renderer.py imports it directly but pyproject.toml doesn't list it.

9. **No error recovery in main loop**: if `subprocess.run` fails, error is printed and loop continues. No retry, no fallback.

10. **`save_meta()` uses regex replacement**: fragile TOML mutation via regex instead of proper TOML writer.
