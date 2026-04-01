# twocol-cc v2 Implementation Plan

Total: 6 phases, 24 steps. **All 24 steps complete.**

Branch: `feat/v2-implementation` (9 commits, base: `769cee8`)

---

## Final Summary

### What was built

The v2 implementation delivers four major systems:

1. **VCS abstraction layer** (`vcs.py`) - Git and Jujutsu backends behind a common protocol. Branch commands (`/branch`, `/switch`, `/branches`, `/branch merge`, `/branch delete`) now operate on real VCS branches with session state persisted in `.twocol/sessions/`. Detection auto-selects the available backend.

2. **PTY wrapper** (`pty_wrapper.py`, `screen.py`) - Replaced `subprocess.run(claude -p ...)` with a pseudo-terminal that spawns interactive `claude`. A pyte-based virtual terminal (`ScreenParser`) classifies output regions (assistant response, tool output, permission prompt, status) and extracts clean markdown for the two-column renderer.

3. **Auto-Tama permission system** (`auto_tama.py`, `auto_tama_policy.py`) - Two-stage safety classifier. Stage 1: deterministic policy engine with auto-approve (read-only tools), hard-block (destructive ops like `rm -rf /`, force push to main), and escalation tiers. Stage 2: LLM classifier for ambiguous cases. Three modes: off, advisory (log-only), gate (intercept permission prompts via PTY). Denial counters with fallback to user. Companion personality modifiers affect thresholds.

4. **Integration and polish** - VCS, PTY, and AutoTama wired into `app.py`. Banner shows VCS backend, auto-tama mode, branch name. Linux clipboard support added to `/copy`. Cross-branch `/search --all` searches session files. Context-aware cache keys include branch name and message history. Plugin hooks for `on_branch` and `tama_policy`. Version bumped to 0.2.0.

### Files changed

- **Created**: `vcs.py`, `pty_wrapper.py`, `screen.py`, `auto_tama.py`, `auto_tama_policy.py`, `config.example.toml`
- **Deleted**: `claude.py`, `streaming.py`, `tabs.py`
- **Modified**: `config.py`, `app.py`, `branches.py`, `diff.py`, `buddy.py`, `cache.py`, `plugins.py`, `_patch_commands.py`, `_patch_input.py`, `_patch_banner.py`, `pyproject.toml`

### Commits

```
ac4f8a0 fix: review fixes (relative imports, hard-block rm -rf .)
204cfcc feat(polish): context-aware cache, plugin hooks, version bump, cleanup
6967b30 feat(integration): wire AutoTama, banner status chips, Linux clipboard, cross-branch search
d3b514e feat(auto-tama): add permission handling with policy engine and classifier
add305b feat(pty): replace subprocess.run with PTY wrapper for interactive Claude
8d73df9 feat(vcs): add VCS abstraction layer and rewrite branching system
0a772d3 feat(config): add AutoTama, VCS, Buddy config sections and CLI flags
c962c7d grechman(knowledge): load library context
c3c429a docs: add v2 feature spec
```

### Spec coverage

All 24 steps from the spec were implemented. No steps were skipped or deferred. The review pass (commit `ac4f8a0`) fixed relative import issues in auto_tama modules and tightened the hard-block rule for `rm -rf .` to prevent workspace deletion.

### Known risks (from spec, unchanged)

- PTY wrapper is Unix-only (`pty.openpty()`). Windows needs `winpty`/`conpty` or subprocess fallback.
- Claude Code's terminal output format is undocumented. ScreenParser region classifier may need tuning against future versions.
- pyte may not support all terminal features Claude Code uses.

---

## Phase 1: Config Expansion [COMPLETE]

Foundation work. No behavioral changes, just data structures.

### Step 1.1: Expand config.py with new sections [DONE]
- Add `AutoTamaConfig` dataclass: mode, classifier_model, max_denials, max_consecutive_denials, personality_modifiers, warn_burn_rate
- Add `VcsConfig` dataclass: backend, branch_prefix
- Add `BuddyConfig` dataclass: enabled
- Add `bypass_permissions` field to `ClaudeConfig`
- Add `persist_sessions` field to `BehaviorConfig`
- Wire all new sections into `Config`, `load_config()`, `_merge()`
- Update `DEFAULT_CONFIG` template string
- **Test**: existing `test_config.py` still passes. New test: parse a config.toml with all new sections, verify dataclass fields populated correctly.
- **Files**: `config.py`

### Step 1.2: Update config.example.toml [DONE]
- Add all new sections with comments matching the spec (auto_tama, vcs, buddy)
- Keep existing sections unchanged
- **Test**: `tomllib.loads()` on the example file succeeds, all keys parse
- **Files**: `config.example.toml`

### Step 1.3: Expand CLI argument parser [DONE]
- Add `--bypass-permissions`, `--auto-tama`, `--vcs`, `--config`, `--teleport` flags to `_parse_args()`
- Each flag overrides the corresponding config field
- `--teleport` stores the value for later use by the PTY wrapper (passes `--resume` to claude)
- **Test**: `_parse_args()` with each new flag sets the correct config field
- **Files**: `app.py` (only the `_parse_args` function)

---

## Phase 2: VCS Abstraction [COMPLETE]

Build the VCS layer first so branching can be tested before the PTY rewrite.

### Step 2.1: Create vcs.py with abstract interface [DONE]
- Define `VcsBackend` protocol/ABC with methods: `create_branch(name)`, `switch_branch(name)`, `delete_branch(name)`, `merge_branch(name)`, `list_branches()`, `diff_branches(a, b)`, `current_branch()`, `is_available() -> bool`
- All methods take/return strings (branch names are prefixed with `config.vcs.branch_prefix`)
- **Test**: protocol can be instantiated by a mock. Interface contract documented.
- **Files**: new `vcs.py`

### Step 2.2: Implement GitBackend in vcs.py [DONE]
- `git stash` + `git checkout -b twocol/<name>` for create
- `git stash` + `git checkout twocol/<name>` + `git stash pop` for switch
- `git branch -d twocol/<name>` for delete
- `git merge twocol/<name>` for merge
- `git branch --list 'twocol/*'` for list
- `git diff a..b` for diff
- `is_available()`: checks `git rev-parse --is-inside-work-tree`
- All subprocess calls use `subprocess.run` with `capture_output=True`, raise on failure
- **Test**: mock subprocess calls, verify correct git commands are constructed. Integration test in a temp git repo: create branch, list, switch, delete.
- **Files**: `vcs.py`

### Step 2.3: Implement JujutsuBackend in vcs.py [DONE]
- `jj new` + `jj bookmark set twocol/<name>` for create
- `jj edit twocol/<name>` for switch
- `jj bookmark delete twocol/<name>` for delete
- `jj squash --from twocol/<name>` for merge
- `jj log -r 'bookmarks(glob:"twocol/*")'` for list
- `jj diff --from a --to b` for diff
- `is_available()`: checks `jj root` succeeds
- **Test**: mock subprocess calls. Integration test only if jj is installed.
- **Files**: `vcs.py`

### Step 2.4: Add VCS detection and factory function [DONE]
- `detect_vcs(config) -> VcsBackend | None`: tries jj first, then git, respects `config.vcs.backend` override
- Returns None if neither available (branching disabled)
- **Test**: mock shutil.which and subprocess to test detection priority, override behavior
- **Files**: `vcs.py`

### Step 2.5: Rewrite branches.py to use VCS backend [DONE]
- Replace in-memory dict with VCS operations + session file persistence
- Session files stored in `.twocol/sessions/{branch-name}.json` (gitignored)
- `/branch <name>`: calls `vcs.create_branch(name)`, saves current conversation to session JSON, clears messages
- `/switch <name>`: calls `vcs.switch_branch(name)`, loads conversation from session JSON
- `/branches`: calls `vcs.list_branches()`, shows branch list with message counts from session files
- `/branch merge <name>`: calls `vcs.merge_branch(name)`, combines conversation histories chronologically
- `/branch delete <name>`: calls `vcs.delete_branch(name)`, removes session file
- Ensure `.twocol/` dir is created on first use, add `.twocol/` to `.gitignore` if not present
- Graceful fallback: if no VCS available, print warning and refuse branch commands
- **Test**: unit test with mock VcsBackend. Integration test: create branch in temp git repo, verify session file created, switch back, verify messages restored.
- **Files**: `branches.py` (rewrite)

### Step 2.6: Add VCS code diff to diff.py [DONE]
- `/diff <branch1> <branch2>` detected by checking if args are not integers
- Calls `vcs.diff_branches(branch1, branch2)`, renders output with existing Rich coloring
- Existing `/diff [N M]` (integer args) behavior unchanged
- **Test**: mock VcsBackend.diff_branches, verify output formatting
- **Files**: `diff.py`

---

## Phase 3: PTY Wrapper [COMPLETE]

The big architectural change. Replace `subprocess.run(claude -p ...)` with a PTY-based interactive session.

### Step 3.1: Create pty_wrapper.py - PTY spawn and I/O loop [DONE]
- `PtyWrapper` class: spawns `claude` (not `claude -p`) inside a pseudo-terminal via `pty.openpty()` + `os.fork()` (or `pty.fork()`)
- Constructor takes: claude binary path, args list (model, bypass-permissions, resume/teleport, extra_args)
- `start()`: forks process, sets up master/slave fds
- `write(data: bytes)`: writes to master fd (user keystrokes)
- `read() -> bytes`: non-blocking read from master fd (claude output), uses `select.select()` with timeout
- `stop()`: SIGTERM then SIGKILL child, close fds
- `alive` property: check child process status
- Event loop method `run_loop(on_output: Callable[[bytes], None])`: async-friendly read loop
- **Test**: spawn a simple program (like `cat` or `echo`) via PtyWrapper, verify write/read roundtrip works. Test stop() cleans up properly.
- **Files**: new `pty_wrapper.py`

### Step 3.2: Create screen.py - pyte virtual terminal + region classifier [DONE]
- `ScreenParser` class wrapping `pyte.Screen` + `pyte.Stream`
- `feed(data: bytes)`: feeds raw bytes into pyte stream
- `classify_output() -> list[Region]`: scans screen buffer, classifies regions:
  - `RegionType.ASSISTANT_RESPONSE`: markdown content from Claude's assistant responses
  - `RegionType.TOOL_OUTPUT`: tool use blocks (file contents, bash results)
  - `RegionType.PERMISSION_PROMPT`: yes/no/always permission requests
  - `RegionType.STATUS`: spinner, status lines
  - `RegionType.PASSTHROUGH`: everything else
- Detection strategy: look for ANSI patterns in pyte screen. Permission prompts have recognizable "Allow" / "Deny" / "always allow" text patterns. Assistant responses preceded by specific formatting.
- `get_assistant_markdown() -> str | None`: extracts clean markdown text from the most recent assistant response region
- `detect_alt_screen() -> bool`: tracks `\e[?1049h` / `\e[?1049l` for editor detection
- Add `pyte` to `pyproject.toml` dependencies
- **Test**: feed known Claude Code output bytes (captured samples) into ScreenParser, verify region classification. Test alt-screen detection with escape sequences.
- **Files**: new `screen.py`, modify `pyproject.toml`

### Step 3.3: Rewrite app.py main loop to use PTY [DONE]
- Replace the `while True` loop that calls `subprocess.run(claude -p ...)` with PTY event loop
- New flow:
  1. Start `PtyWrapper` with claude binary
  2. Forward user keystrokes to PTY (via prompt_toolkit key bindings or raw terminal input)
  3. Read PTY output continuously, feed to `ScreenParser`
  4. When ScreenParser detects a complete assistant response: extract markdown, run through `render_twocol()`, display re-rendered columns
  5. Everything else: pass through to terminal as-is
- Keep all existing command handling (`/columns`, `/help`, etc.) - these are intercepted before reaching the PTY
- Remove `subprocess.run` call, remove `_parse_result()`, remove `TimedStatus` (Claude handles its own spinner)
- Session management: `--resume` and `--teleport` flags passed to claude at spawn time
- Cost parsing: extract from Claude Code's output line (regex on PTY stream)
- **Test**: integration test with mock PTY (or real claude if available). Verify commands still work. Verify renderer is called for assistant responses.
- **Files**: `app.py` (major rewrite)

### Step 3.4: Update _patch_input.py for PTY keystroke forwarding [DONE]
- When PTY is active, keystrokes go to PTY master fd instead of building a prompt string
- `<C-g>` handling: when alt-screen is detected (editor subprocess), send raw `<C-g>` to PTY. Otherwise handle locally.
- Keep prompt_toolkit session for twocol's own `/command` input mode
- Two modes: "command mode" (prompt_toolkit, for `/commands`) and "passthrough mode" (raw keys to PTY)
- **Test**: verify keystrokes are forwarded to PTY in passthrough mode. Verify `/commands` are intercepted in command mode.
- **Files**: `_patch_input.py`

### Step 3.5: Delete obsolete files [DONE]
- Delete `claude.py` (async subprocess model, replaced by pty_wrapper.py)
- Delete `streaming.py` (unused streaming events, replaced by PTY stream)
- Delete `tabs.py` (replaced by VCS-backed branches)
- Remove `tabs.py` imports from `app.py` (`TAB_COMMANDS`, `handle_tab_command`, `init_tabs`)
- Remove `/tab` from `_LOCAL_COMMANDS`, `_BUILTIN_COMMANDS`, help text
- **Test**: `python -c "import twocol"` succeeds. All remaining tests pass. No import errors.
- **Files**: delete `claude.py`, `streaming.py`, `tabs.py`; modify `app.py`

---

## Phase 4: Auto-Tama [COMPLETE]

Permission interception layer. Requires PTY wrapper to be functional.

### Step 4.1: Create auto_tama_policy.py - Stage 1 rules engine [DONE]
- `PolicyEngine` class with `check(tool_call: str) -> "approve" | "block" | "escalate"`
- Tier 1 auto-approve list: Read, Glob, Grep, LSP, read-only git/jj commands
- Tier 1 auto-block list: `rm -rf /`, force push main/master, `DROP TABLE` without WHERE, etc.
- Everything else returns "escalate" (goes to Stage 2)
- Configurable via `[auto_tama.policy]` in config (allow/block pattern lists)
- Plugin hook: `tama_policy()` from plugins can add custom allow/block rules
- **Test**: unit test each tier. Verify `rm -rf /` always blocked. Verify `Read` always approved. Verify unknown commands escalate.
- **Files**: new `auto_tama_policy.py`

### Step 4.2: Create auto_tama.py - Stage 2 classifier + mode handling [DONE]
- `AutoTama` class with mode (off/advisory/gate), denial counters, session log
- Stage 2: calls `claude -p --model {classifier_model} --output-format json` with stripped transcript + policy rules + tool call. Parses JSON response.
- `evaluate(tool_call: str, transcript: list) -> "approve" | "block" | "ask_user"`
- Denial tracking: consecutive count, total count, fallback to user when limits hit
- `advisory` mode: logs risk assessment, never blocks
- `gate` mode: intercepts permission prompts in PTY stream
- PTY interception: when a permission prompt is detected by ScreenParser, AutoTama evaluates and sends 'y'/'n' + Enter to PTY
- Burn rate warning: optional cost monitoring, advisory-only warnings in status line
- `/auto-tama [off|advisory|gate]` command handler
- **Test**: unit test Stage 1 + Stage 2 pipeline with mocked classifier call. Test denial limits. Test mode switching.
- **Files**: new `auto_tama.py`

### Step 4.3: Add personality modifiers from buddy.py [DONE]
- Export companion stats (CHAOS, PATIENCE, WISDOM) as a dict from buddy.py
- `get_personality_modifiers(companion) -> dict[str, int]`
- AutoTama uses these to adjust Stage 1 thresholds:
  - High CHAOS (>70): expand auto-approve list
  - High PATIENCE (>70): shrink auto-approve list, more escalation
  - High WISDOM (>70): include more transcript history in classifier prompt
- Modifiers never override hard blocks
- Controlled by `config.auto_tama.personality_modifiers` toggle
- **Test**: verify modifier calculations. Verify hard blocks unaffected by any stat combo.
- **Files**: `buddy.py` (add export function), `auto_tama.py` (consume modifiers)

---

## Phase 5: Integration [COMPLETE]

Wire everything together in app.py. This is where it all comes together.

### Step 5.1: Wire VCS + PTY + AutoTama into app.py [DONE]
- On startup: detect VCS backend, store in state
- On startup: initialize AutoTama with config, store in state
- On startup: spawn PtyWrapper instead of finding `claude -p` path
- Pass VCS backend to branch command handler
- Pass AutoTama to PTY output processing (permission interception)
- Wire ScreenParser output to renderer pipeline
- Update `/help` text: remove `/tab`, add `/auto-tama`, update `/branch` descriptions, add `/diff <branch1> <branch2>`
- **Test**: full integration test: start app (mocked PTY), run a `/branch`, run `/auto-tama gate`, verify wiring. Manual smoke test with real claude.
- **Files**: `app.py`

### Step 5.2: Update _patch_banner.py with new status info [DONE]
- Show VCS backend type (git/jj/none) in info chips
- Show auto-tama mode (off/advisory/gate) in info chips
- Show bypass-permissions status if enabled
- Show current branch name if on a non-default branch
- **Test**: call print_banner with various config combinations, verify output contains expected chips
- **Files**: `_patch_banner.py`

### Step 5.3: Fix Linux clipboard in _patch_commands.py [DONE]
- `/copy` currently only supports Windows (clip) and macOS (pbcopy)
- Add Linux support: try `wl-copy` (Wayland), then `xclip -selection clipboard` (X11), then `xsel --clipboard` (X11 fallback)
- Detection order: check which clipboard tool is available at command time
- **Test**: mock subprocess to verify correct clipboard tool is called per platform
- **Files**: `_patch_commands.py`

### Step 5.4: Add cross-branch search [DONE]
- `/search --all <text>`: loads each `.twocol/sessions/*.json`, searches messages in each
- Results show `[branch-name] msg#N (user|assistant): ...context...`
- `/search <text>` (no flag): unchanged, searches current conversation only
- **Test**: create temp session files, verify cross-branch search finds matches with correct branch labels
- **Files**: `_patch_commands.py`

---

## Phase 6: Polish [COMPLETE]

Non-critical improvements. Can be done in any order.

### Step 6.1: Context-aware response cache [DONE]
- Change cache key from `SHA256(prompt)` to `SHA256(prompt + last_3_message_hashes + branch_name)`
- Add branch name and context hash to cache entries
- Disable cache when `auto_tama.mode == "gate"` (responses may differ based on tama decisions)
- **Test**: same prompt with different context produces different cache keys. Same prompt+context hits cache. Cache disabled in gate mode.
- **Files**: `cache.py`

### Step 6.2: Plugin system - new hooks [DONE]
- Add `on_branch(event, branch_name, vcs_backend)` hook type: called on branch create/switch/merge/delete
- Add `tama_policy()` hook type: returns custom allow/block rules dict
- Update `Plugin` dataclass with new optional callbacks
- Call hooks from branches.py and auto_tama_policy.py
- **Test**: create a test plugin with both hooks, verify they're called at the right times
- **Files**: `plugins.py`, `branches.py`, `auto_tama_policy.py`

### Step 6.3: Update pyproject.toml [DONE]
- Add `pyte` to dependencies
- Bump version to `0.2.0`
- Update description if needed
- **Test**: `pip install -e .` succeeds with new dependencies
- **Files**: `pyproject.toml`

### Step 6.4: Final cleanup and smoke test [DONE]
- Run all tests, fix any failures
- Verify all imports resolve (no references to deleted files)
- Manual smoke test: launch twocol, send a prompt, verify two-column rendering works through PTY, verify `/branch` creates a real git branch, verify `/auto-tama` command works
- Verify config.example.toml matches all implemented features
- **Files**: all

---

## Dependency Graph

```
Phase 1 (Config) ─────────────────────────────────────────────┐
                                                              │
Phase 2 (VCS) ──── depends on Phase 1 config fields ──────────┤
                                                              │
Phase 3 (PTY) ──── independent of Phase 2, depends on Phase 1 ┤
                                                              │
Phase 4 (Auto-Tama) ── depends on Phase 3 (PTY interception) ─┤
                                                              │
Phase 5 (Integration) ── depends on Phases 2, 3, 4 ───────────┤
                                                              │
Phase 6 (Polish) ── depends on Phase 5 ───────────────────────┘
```

Note: Phases 2 and 3 can be worked in parallel since they don't depend on each other.

## Risk Notes

- **PTY wrapper (Phase 3)** is the highest-risk item. Claude Code's output format is undocumented and may change between versions. The ScreenParser region classifier will need iterative tuning against real output samples.
- **Auto-tama Stage 2** calls `claude -p` which is the old pipe mode we're moving away from. This is intentional: the classifier is a simple single-shot call, not an interactive session. Pipe mode is fine for this.
- **Windows support**: `pty.openpty()` is Unix-only. Windows will need `winpty` or `conpty` via a different code path. Consider deferring Windows PTY to a later version and keeping `subprocess.run` as fallback on Windows.
- **pyte accuracy**: pyte emulates VT100/xterm but Claude Code may use terminal features pyte doesn't support. Monitor for rendering artifacts.
