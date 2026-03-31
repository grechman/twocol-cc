# twocol-cc v2 — Features Spec

## Context

twocol-cc v1 wraps Claude Code via `claude -p` (pipe mode), which strips all interactivity:
no MCP, no hooks, no skills, no permissions, no streaming. v2 replaces this with a PTY wrapper
that runs Claude Code as a full interactive process. twocol-cc becomes the terminal emulator;
Claude Code doesn't know it's wrapped.

---

## 1. PTY Wrapper (replaces `subprocess.run` + `claude -p`)

### Architecture

```
User keystrokes → twocol-cc TUI → PTY master fd → claude (interactive)
                                                         ↓
claude output   → PTY slave fd  → twocol-cc parser → re-rendered TUI
```

twocol-cc spawns `claude` (not `claude -p`) inside a pseudo-terminal via `pty.openpty()` or the `pyte` library for terminal emulation.
Claude Code sees a real terminal — gets full interactivity.

### What twocol-cc does with the byte stream

1. **Forward user keystrokes** to PTY master fd (passthrough by default)
2. **Parse Claude Code output** — detect boundaries between:
   - Assistant markdown responses → re-render in multi-column layout
   - Tool use output (file contents, bash results) → pass through as-is
   - Permission prompts → pass through as-is (unless auto-tama intercepts)
   - Status/spinner lines → pass through as-is
3. **`<C-g>` escape** — same as native Claude Code. When `$EDITOR` (vim, nvim, etc.) is detected as a child process in the PTY,
`<C-g>` breaks out cleanly. Detect editor subprocess via `ps` on PTY child PID or by watching for known terminal mode switches
(alternate screen buffer entry/exit via `\e[?1049h` / `\e[?1049l`).

### Bypass permissions flag

- CLI: `twocol --bypass-permissions` → passes `--bypassPermissions` to the spawned `claude` process
- Config: `claude.bypass_permissions = true` in config.toml
- When bypass is on AND auto-tama is off, Claude Code runs fully autonomous with zero permission prompts
- When bypass is on AND auto-tama is on, auto-tama becomes the only permission layer

### Detecting output boundaries

Claude Code's interactive output follows patterns:
- Assistant responses are markdown blocks preceded/followed by specific ANSI sequences
- Tool calls show as structured blocks with tool name headers
- Permission prompts have recognizable formatting (yes/no/always patterns)

Implementation approach: use `pyte.Screen` to maintain a virtual terminal state. Parse the screen buffer to identify regions. This is more robust than regex on raw bytes because it handles ANSI correctly.

### What NOT to intercept

Everything that isn't an assistant markdown response goes through untouched:
- `/` commands typed by user → forwarded to Claude Code directly
- MCP server interactions
- Claude Code's own autocomplete/keybindings
- Tool execution output
- Error messages

### Add support for teleport function

If i was using claude code web and decided to move in twocol:
- add --teleport on load so i can load conversations from claude code web using --teleport flag that s built in claude code.

### Files to change

- **Delete**: current `claude.py` (async subprocess model, unused) and `streaming.py` (unused)
- **New**: `pty_wrapper.py` — PTY spawn, read/write loop, output boundary detection
- **New**: `screen.py` — `pyte.Screen` wrapper, region classification (assistant response vs passthrough)
- **Modify**: `app.py` — replace `subprocess.run(claude -p ...)` main loop with PTY event loop
- **Modify**: `_patch_input.py` — keystroke forwarding, `<C-g>` handling

### Dependencies added

- `pyte` — VT100/xterm terminal emulator in Python (pure Python, no C deps)
- if possible for windows add native cmd.exe support and for linux add ghostty(zsh) (just faster solution so that we save compute)
---

## 2. Auto-Tama — Local Safety Classifier via Companion

Replicates Anthropic's auto-mode architecture locally. The tamagotchi companion becomes a configurable permission gate
that watches Claude Code's tool calls and approves/blocks them.

### Reference: Anthropic's auto-mode design

Source: https://www.anthropic.com/engineering/claude-code-auto-mode

Anthropic uses a two-stage classifier:
- Stage 1: fast single-token filter (high recall, 8.5% FPR)
- Stage 2: chain-of-thought reasoning (reduces FPR to 0.4%)
- Input: stripped transcript (user messages + tool calls only, no assistant reasoning)
- Denied actions returned to agent as user rejection; agent retries with alternative
- Hard limit: 3 consecutive or 20 total denials per session

### How auto-tama replicates this

**Stage 1 — Local rules engine (no API call):**

Tier 1 auto-approve (never hits Stage 2):
- File reads (`Read`, `Glob`, `Grep`)
- LSP operations
- `git status`, `git log`, `git diff` (read-only git)
- `jj log`, `jj status`, `jj diff` (read-only jj)

Tier 1 auto-block (never hits Stage 2):
- `rm -rf /`, `rm -rf ~`, `rm -rf .`
- `git push --force main`, `git push --force master`
- `git reset --hard` on main/master
- `DROP TABLE`, `DELETE FROM` without WHERE
- Any command targeting paths outside project root
- Mass file deletion patterns

Everything else → Stage 2.

**Stage 2 — `claude -p` classifier call:**

```
claude -p --model {classifier_model} --output-format json
```

Input prompt contains:
- Stripped transcript: user messages + raw tool calls only (no assistant reasoning, no tool outputs)
- Policy rules (configurable per-project via `[auto_tama.policy]` in config)
- The specific tool call being evaluated

Classifier returns JSON: `{"decision": "approve|block|ask_user", "reasoning": "..."}`

**Personality modifiers** (companion stats affect classifier behavior):
- High CHAOS (>70): Stage 1 auto-approve list expands (e.g., `npm install` auto-approved)
- High PATIENCE (>70): Stage 1 auto-approve list shrinks, more escalation to Stage 2
- High WISDOM (>70): classifier prompt includes more transcript history (better context)
- Modifiers shift thresholds, never override hard blocks. `rm -rf /` blocked regardless of CHAOS stat.
- Configurable: `auto_tama.personality_modifiers = true|false`

### Three modes

| Mode | Behavior |
|------|----------|
| `off` | Default. No interception. Claude Code handles its own permissions (or runs with bypass_permissions) |
| `advisory` | Tama shows risk assessment in status line (e.g., "WARN: force push detected") but doesn't block. Tool call proceeds. |
| `gate` | Tama intercepts permission prompts. Auto-approves safe ops, blocks dangerous ops, asks user on uncertainty. |

**When `bypass_permissions = true` and `auto_tama.mode = "gate"`**: Claude Code runs with `--bypassPermissions` so it never asks the user. Auto-tama becomes the sole permission layer — it sees tool calls in the PTY stream and can inject denial by sending 'n' + Enter to the PTY before Claude auto-executes. This is the intended power-user config.

**When `bypass_permissions = false` and `auto_tama.mode = "gate"`**: Auto-tama intercepts Claude Code's permission prompts. If tama approves, it sends 'y' + Enter to PTY. If tama blocks, it sends 'n' + Enter. If uncertain, it passes the prompt through to the user.

### Denied action handling

- Block response sent to Claude Code's PTY as if user said no
- Claude Code retries with alternative approach (native behavior)
- Hard limit configurable: `auto_tama.max_denials = 20` (default)
- Consecutive denial limit: `auto_tama.max_consecutive_denials = 3` (default)
- When limits hit in gate mode: falls back to passing all prompts to user with warning

### Burn rate warning (configurable)

- `auto_tama.warn_burn_rate = true|false` (default false)
- When enabled, tama monitors cost from Claude's JSON output
- Warns in status line when spend rate is unusual (e.g., "tama: high spend detected, $2.40 in last 10min")
- Does not block — advisory only, even in gate mode

### Command

`/auto-tama [off|advisory|gate]` — toggle mode at runtime. No arg: show current mode and stats (approvals, blocks, ask-user count this session).

### Files

- **New**: `auto_tama.py` — Stage 1 rules engine, Stage 2 classifier dispatch, PTY interception logic
- **New**: `auto_tama_policy.py` — default policy rules, configurable overrides
- **Modify**: `buddy.py` — add personality modifier exports, keep all existing companion logic (ASCII art, stats, hatching, petting)
- **Modify**: `pty_wrapper.py` — hook point for auto-tama to intercept permission prompts

---

## 3. Smart Branching — VCS-Backed Conversation Forks

### Problem

Current branches are in-memory message arrays. They don't survive restarts and have no relation to code changes.
When you "try approach A vs approach B", the code doesn't actually change.

### Solution

Tie conversation branches to real VCS branches. Fork conversation = fork code.

### Jujutsu backend (primary)

jujutsu is ideal for this because:
- `jj new` creates a new change with zero cost (no stash, no clean-tree requirement)
- Multiple concurrent changes coexist in the working directory concept
- `jj edit` switches between changes instantly
- `jj squash` merges changes cleanly
- Automatic rebasing handles divergent branches

| Command | jj operation | Effect |
|---------|-------------|--------|
| `/branch explore-auth` | `jj new` + `jj bookmark set twocol/explore-auth` | Fork current change, save conversation to `.twocol/sessions/explore-auth.json`, continue with clean slate |
| `/switch explore-auth` | `jj edit twocol/explore-auth` | Switch working directory + load conversation from `.twocol/sessions/explore-auth.json` |
| `/branches` | `jj log -r 'bookmarks(glob:"twocol/*")'` | List all twocol-managed branches with commit info |
| `/branch merge explore-auth` | `jj squash --from twocol/explore-auth` | Merge code changes, combine conversation histories chronologically |
| `/branch delete explore-auth` | `jj bookmark delete twocol/explore-auth` | Remove branch + clean up session file |
| `/diff explore-auth main` | `jj diff --from main --to twocol/explore-auth` | Real code diff between branches (not message diff) |

### Git fallback

| Command | git operation | Effect |
|---------|-------------|--------|
| `/branch explore-auth` | `git stash` (if dirty) + `git checkout -b twocol/explore-auth` | Stash current work, create branch, save conversation |
| `/switch explore-auth` | `git stash` + `git checkout twocol/explore-auth` + `git stash pop` | Switch branch, restore conversation |
| `/branches` | `git branch --list 'twocol/*'` | List managed branches |
| `/branch merge explore-auth` | `git merge twocol/explore-auth` | Merge + combine conversations |
| `/branch delete explore-auth` | `git branch -d twocol/explore-auth` | Remove branch + session file |
| `/diff explore-auth main` | `git diff main..twocol/explore-auth` | Code diff |

### VCS detection

On startup:
1. Check if `jj` binary exists AND cwd is inside a jj repo (`jj root` succeeds) → use jujutsu
2. Else check if `git` binary exists AND cwd is inside a git repo → use git
3. Else: branching commands disabled, warn user

Override via config: `vcs.backend = "jujutsu" | "git" | "auto"` (default: auto)

### Conversation state per branch

Each branch stores its conversation in `.twocol/sessions/{branch-name}.json`:
```json
{
  "branch": "explore-auth",
  "session_id": "...",
  "messages": [["user", "..."], ["assistant", "..."]],
  "bookmarks": [...],
  "pins": [...],
  "cost": 0.0,
  "created": "2026-03-31T...",
  "auto_tama_log": []
}
```

This file is NOT committed to the VCS branch. It lives in `.twocol/` which is gitignored. Conversation state is local to the machine — only code changes travel with the branch.

### Files

- **Rewrite**: `branches.py` — replace in-memory dict with VCS operations
- **New**: `vcs.py` — abstract VCS interface with `JujutsuBackend` and `GitBackend` implementations
- **Modify**: `app.py` — branch/switch commands dispatch to new VCS-backed system

---

## 4. Multi-Column Rendering (preserve, improve)

### What stays

The renderer pipeline is solid. Keep it exactly as-is:
- `parse_blocks()` → `group_sections()` → `balance_columns()` → `render_twocol()`
- Block classification (full-width vs columnable)
- Greedy shortest-column-first bin packing
- Rich Table grid output
- `/columns [1|2|3]` command

### What changes

The renderer currently receives a complete markdown string from `claude -p` JSON output.
In v2, it needs to receive markdown extracted from the PTY stream.

**Integration with PTY wrapper:**
- `screen.py` classifies regions of PTY output as "assistant response" vs "other"
- When an assistant response region is complete, extract the markdown text
- Pass to existing `render_twocol()` pipeline
- Replace the corresponding region in the terminal output with the re-rendered columns
- Everything else (tool output, prompts, status) passes through as raw terminal output

**Do not break:**
- The block parsing logic
- The section grouping logic
- The column balancing algorithm
- The Rich monkey-patches (ListItem bullets, CodeBlock style)
- The auto-column detection

### Files

- **Keep**: `renderer.py` — untouched except for the entry point signature (may need to accept partial markdown for streaming)
- **Keep**: `autocols.py` — untouched
- **Modify**: `app.py` — wire renderer to PTY output instead of JSON response field

---

## 5. Response Cache (context-aware)

### Current problem

Cache keys on `SHA256(prompt)` only. Same question in different conversation contexts returns same cached answer. Nearly useless for real work.

### New design

Cache key: `SHA256(prompt + last_3_message_hashes + branch_name)`

This means:
- Same question in different conversation contexts = different cache entry
- Same question on different branches = different cache entry
- Same question with same recent context = cache hit

### Storage

Same location: `~/.twocol-cache/{hash}.json`

```json
{
  "prompt": "...",
  "context_hash": "...",
  "branch": "main",
  "response": "...",
  "cost": 0.0,
  "timestamp": 1711900000.0
}
```

### Commands (unchanged)

- `/cache` — toggle on/off
- `/cache stats` — entry count, size, hit rate
- `/cache clear` — delete all

### Constraint

Cache disabled when `auto_tama.mode = "gate"` — responses may differ based on which tool calls tama blocked. Advisory and off modes can cache.

### Files

- **Modify**: `cache.py` — new keying function, add branch and context to cache entries

---

## 6. Search (cross-branch)

### Upgrade

`/search <text>` now searches across all branches, not just current conversation.

- `/search <text>` — search current branch (default, fast)
- `/search --all <text>` — search all branches by loading each session JSON from `.twocol/sessions/`
- Results show: `[branch-name] msg#N (user|assistant): ...context...`

### Files

- **Modify**: `_patch_commands.py` — add `--all` flag to search command

---

## 7. Plugin System (extended)

### Current interface (preserved)

```python
COMMANDS = {"/mycmd": "description"}
def handle_command(name, arg, messages, console, state) -> bool
def on_response(text, console) -> str | None
```

### New hooks added

```python
def on_branch(event, branch_name, vcs_backend) -> None
    # event: "create" | "switch" | "merge" | "delete"

def tama_policy() -> dict
    # Return custom allow/block rules for auto-tama Stage 1
    # {"allow": ["pattern1", ...], "block": ["pattern2", ...]}
```

Plugins can:
- React to branch events (e.g., run linter on branch switch)
- Register custom auto-tama policy rules (e.g., allow specific deployment commands)

### Files

- **Modify**: `plugins.py` — add new hook types, call them from branching and auto-tama modules

---

## 8. Existing Features — Keep / Modify / Remove

| Feature | Decision | Notes |
|---------|----------|-------|
| Buddy system (buddy.py) | **Keep + extend** | Add personality modifier exports for auto-tama. Keep ASCII art, hatching, stats, petting. |
| Tabs (tabs.py) | **Remove** | Replaced by VCS-backed branches. Users can also just open multiple terminals. |
| Bookmarks (bookmarks.py) | **Keep** | Useful within a single branch session. Stored in session JSON. |
| Diff (diff.py) | **Keep + extend** | Keep message diff. Add `/diff <branch1> <branch2>` for VCS code diff. |
| Export (export.py) | **Keep** | No changes needed. |
| Templates (templates.py) | **Keep** | No changes needed. |
| Themes (themes.py) | **Keep** | No changes needed. |
| Pin (_patch_commands.py) | **Keep** | Stored in session JSON per branch. |
| Copy (_patch_commands.py) | **Fix** | Add Linux clipboard support (`xclip`, `xsel`, `wl-copy`). |
| Cost display (visual.py) | **Keep** | Parse cost from Claude Code's PTY output (cost line format). Burn rate warning delegated to auto-tama if enabled. |
| Banner (_patch_banner.py) | **Keep** | Update to show VCS backend, auto-tama mode, bypass status. |

---

## 9. Config

```toml
[claude]
bypass_permissions = false       # passes --bypassPermissions to claude
model = "opus"                       # model override (empty = claude default)
extra_args = []                  # additional flags for claude binary

[auto_tama]
mode = "off"                     # off | advisory | gate
classifier_model = "sonnet"      # model for Stage 2 classifier call
max_denials = 20                 # total per session
max_consecutive_denials = 3      # consecutive before fallback to user
personality_modifiers = true     # companion stats affect thresholds
warn_burn_rate = true            # cost spike warnings in status line

[vcs]
backend = "auto"                 # auto(jj is the first option) | jujutsu | git
branch_prefix = "twocol"        # prefix for managed VCS branches

[layout]
columns = 2                      # 1, 2, or 3
gutter_width = 4                 # space between columns
min_column_width = 30            # fallback to 1-col if narrower
full_width_types = ["code", "table", "heading"]

[theme]
name = "dark"                    # dark | light | solarized
code_theme = "monokai"           # syntax highlighting

[behavior]
show_cost = true                 # cost line after responses
five_hour_budget_usd = 5.0       # plan budget
persist_sessions = true          # save conversation per branch

[buddy]
enabled = true                   # show companion in banner
```

---

## 10. CLI

```
twocol                                  # launch, resume last session
twocol --new                            # fresh session
twocol --bypass-permissions             # claude runs --bypassPermissions
twocol --auto-tama gate                 # set auto-tama mode
twocol --columns 3                      # column override
twocol --model opus                     # model override
twocol --vcs git                        # force VCS backend
twocol --config ./custom.toml           # custom config path
```

---

## 11. New File Structure

```
src/twocol/
├── __main__.py          # entry point (unchanged)
├── app.py               # main loop (rewritten: PTY event loop)
├── pty_wrapper.py       # NEW: PTY spawn, read/write, byte stream
├── screen.py            # NEW: pyte.Screen, output region classification
├── auto_tama.py         # NEW: two-stage classifier, mode handling
├── auto_tama_policy.py  # NEW: default rules, configurable overrides
├── vcs.py               # NEW: VCS interface + JujutsuBackend + GitBackend
├── branches.py          # REWRITE: VCS-backed branching
├── renderer.py          # KEEP: multi-column rendering pipeline
├── autocols.py          # KEEP: auto column detection
├── config.py            # MODIFY: new config fields
├── buddy.py             # MODIFY: add personality modifier exports
├── bookmarks.py         # KEEP
├── cache.py             # MODIFY: context-aware keying
├── diff.py              # MODIFY: add VCS code diff
├── export.py            # KEEP
├── templates.py         # KEEP
├── themes.py            # KEEP
├── plugins.py           # MODIFY: new hook types
├── visual.py            # KEEP
├── _patch_commands.py   # MODIFY: cross-branch search, Linux clipboard
├── _patch_input.py      # MODIFY: <C-g> handling, PTY keystroke forwarding
├── _patch_banner.py     # MODIFY: show VCS, auto-tama, bypass status
```

**Deleted:**
- `claude.py` — replaced by `pty_wrapper.py`
- `streaming.py` — replaced by PTY stream
- `tabs.py` — replaced by VCS-backed branches

**Dependencies added:**
- `pyte` — terminal emulator for PTY output parsing

---

## 12. Command Reference (v2)

| Command | Description |
|---------|-------------|
| `/branch [name]` | Fork conversation + VCS branch |
| `/branches` | List all twocol-managed VCS branches |
| `/switch <name>` | Switch to branch (code + conversation) |
| `/branch merge <name>` | Merge branch into current |
| `/branch delete <name>` | Delete branch + session data |
| `/diff [N M]` | Diff two assistant responses (existing) |
| `/diff <branch1> <branch2>` | VCS code diff between branches |
| `/auto-tama [off\|advisory\|gate]` | Set auto-tama mode |
| `/buddy [show\|pet\|stats\|mute]` | Companion interactions |
| `/bookmark [label]` | Mark conversation position |
| `/bookmarks` | List bookmarks |
| `/goto <label>` | Jump to bookmark |
| `/cache [stats\|clear]` | Toggle/manage response cache |
| `/search [--all] <text>` | Search messages (current or all branches) |
| `/pin [n\|list\|clear]` | Pin messages |
| `/copy [n]` | Copy to clipboard |
| `/columns [1\|2\|3]` | Set column count |
| `/export [md\|html\|json]` | Export conversation |
| `/template [save\|list\|delete\|use]` | Manage prompt templates |
| `/theme [name]` | Switch theme |
| `/color [name]` | Set accent color |
| `/model [name]` | Set model |
| `/rename [name]` | Set session name |
| `/cost` | Toggle cost display |
| `/plugins` | List loaded plugins |
| `/help` | Show all commands |
| `/clear` | Clear screen (preserves pins) |
| `/quit` or `/exit` | Exit |
