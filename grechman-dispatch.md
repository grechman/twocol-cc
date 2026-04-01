# twocol-cc v2 Dispatch Plan

Mode: SEQUENTIAL
Branch: `feat/v2-implementation`
Total: 24 steps across 6 phases
Source root: `src/twocol/`

---

## Phase 1: Config Expansion

Foundation. No behavioral changes, just data structures and CLI flags.
No dependencies. Must complete before Phases 2 and 3.

### Step 1.1: Expand config.py with new sections

- **Files modified**: `src/twocol/config.py`
- **Dependencies**: none
- **What to do**:
  - Add three new dataclasses: `AutoTamaConfig` (mode, classifier_model, max_denials, max_consecutive_denials, personality_modifiers, warn_burn_rate), `VcsConfig` (backend, branch_prefix), `BuddyConfig` (enabled)
  - Add `bypass_permissions: bool = False` to `ClaudeConfig`
  - Add `persist_sessions: bool = False` to `BehaviorConfig`
  - Wire all new sections into `Config` dataclass, `load_config()`, `_merge()`, and `DEFAULT_CONFIG`
- **Agent must know**: `_merge()` filters TOML dict keys to valid dataclass fields. Follow the existing pattern exactly. `DEFAULT_CONFIG` is a template string that gets written during setup. Existing tests must still pass.
- **Verify**: existing `test_config.py` passes, new config with all sections parses correctly

### Step 1.2: Update config.example.toml

- **Files modified**: `config.example.toml`
- **Dependencies**: step 1.1
- **What to do**:
  - Add `[auto_tama]`, `[vcs]`, `[buddy]` sections with commented-out defaults
  - Keep existing sections unchanged
- **Agent must know**: this is the user-facing example. Comments should explain each field. Match the field names from the dataclasses in step 1.1.
- **Verify**: `python -c "import tomllib; tomllib.loads(open('config.example.toml').read())"` succeeds

### Step 1.3: Expand CLI argument parser

- **Files modified**: `src/twocol/app.py` (only `_parse_args` function)
- **Dependencies**: step 1.1
- **What to do**:
  - Add flags: `--bypass-permissions`, `--auto-tama`, `--vcs`, `--config`, `--teleport`
  - Each flag overrides the corresponding config field
  - `--teleport` stores a session ID value, passed later as `--resume` to claude
- **Agent must know**: only touch `_parse_args()`. Do not modify the main loop or any other function. The flags are parsed into config overrides that get applied after `load_config()`.
- **Verify**: `_parse_args()` with each new flag sets the correct value

---

## Phase 2: VCS Abstraction

Build the VCS layer. Can run in parallel with Phase 3 (but we're sequential, so it goes first).
Depends on Phase 1 for config fields.

### Step 2.1: Create vcs.py with abstract interface

- **Files created**: `src/twocol/vcs.py`
- **Dependencies**: phase 1 complete
- **What to do**:
  - Define `VcsBackend` protocol/ABC with methods: `create_branch(name)`, `switch_branch(name)`, `delete_branch(name)`, `merge_branch(name)`, `list_branches()`, `diff_branches(a, b)`, `current_branch()`, `is_available() -> bool`
  - All branch names are prefixed with `config.vcs.branch_prefix` (default `twocol/`)
  - Define `Region` or other shared types if needed
- **Agent must know**: this is interface-only. No implementation yet. Use `typing.Protocol` or `abc.ABC`. Methods take/return strings.
- **Verify**: a mock can instantiate the protocol without errors

### Step 2.2: Implement GitBackend in vcs.py

- **Files modified**: `src/twocol/vcs.py`
- **Dependencies**: step 2.1
- **What to do**:
  - `create_branch`: `git stash` + `git checkout -b twocol/<name>`
  - `switch_branch`: `git stash` + `git checkout twocol/<name>` + `git stash pop`
  - `delete_branch`: `git branch -d twocol/<name>`
  - `merge_branch`: `git merge twocol/<name>`
  - `list_branches`: `git branch --list 'twocol/*'`
  - `diff_branches`: `git diff a..b`
  - `is_available()`: `git rev-parse --is-inside-work-tree`
  - All subprocess calls: `subprocess.run` with `capture_output=True`, raise on failure
- **Agent must know**: the branch prefix comes from `config.vcs.branch_prefix`. Handle the case where stash is empty (no changes to stash). `git stash pop` can fail if there was nothing stashed.
- **Verify**: mock subprocess calls, verify correct git commands constructed. Integration test in temp git repo if feasible.

### Step 2.3: Implement JujutsuBackend in vcs.py

- **Files modified**: `src/twocol/vcs.py`
- **Dependencies**: step 2.1
- **What to do**:
  - `create_branch`: `jj new` + `jj bookmark set twocol/<name>`
  - `switch_branch`: `jj edit twocol/<name>`
  - `delete_branch`: `jj bookmark delete twocol/<name>`
  - `merge_branch`: `jj squash --from twocol/<name>`
  - `list_branches`: `jj log -r 'bookmarks(glob:"twocol/*")'`
  - `diff_branches`: `jj diff --from a --to b`
  - `is_available()`: `jj root` succeeds
- **Agent must know**: jj may not be installed. Integration tests only if jj is on PATH. Mock tests are sufficient.
- **Verify**: mock subprocess calls verify correct jj commands

### Step 2.4: Add VCS detection and factory function

- **Files modified**: `src/twocol/vcs.py`
- **Dependencies**: steps 2.2, 2.3
- **What to do**:
  - `detect_vcs(config) -> VcsBackend | None`: tries jj first (if available), then git, respects `config.vcs.backend` override
  - Returns None if neither available
- **Agent must know**: use `shutil.which()` to check for binaries. The config override (`config.vcs.backend`) can be "git", "jj", or "auto" (default). When "auto", prefer jj over git.
- **Verify**: mock `shutil.which` and subprocess to test detection priority and override behavior

### Step 2.5: Rewrite branches.py to use VCS backend

- **Files modified**: `src/twocol/branches.py`
- **Dependencies**: step 2.4
- **What to do**:
  - Replace in-memory dict with VCS operations + session file persistence
  - Session files in `.twocol/sessions/{branch-name}.json` (gitignored)
  - `/branch <name>`: calls `vcs.create_branch(name)`, saves conversation to session JSON, clears messages
  - `/switch <name>`: calls `vcs.switch_branch(name)`, loads conversation from session JSON
  - `/branches`: calls `vcs.list_branches()`, shows branch list with message counts
  - `/branch merge <name>`: calls `vcs.merge_branch(name)`, combines conversations chronologically
  - `/branch delete <name>`: calls `vcs.delete_branch(name)`, removes session file
  - Create `.twocol/` dir on first use, add to `.gitignore` if not present
  - Graceful fallback: if no VCS available, print warning and refuse branch commands
- **Agent must know**: the current branches.py uses `state["branches"]` as an in-memory dict. The rewrite replaces this with real VCS calls. The `state["switch_to"]` pattern must be preserved because app.py's main loop checks it. Session JSON stores `{messages, session_id, created}`.
- **Verify**: unit test with mock VcsBackend. Integration test in temp git repo.

### Step 2.6: Add VCS code diff to diff.py

- **Files modified**: `src/twocol/diff.py`
- **Dependencies**: step 2.4
- **What to do**:
  - `/diff <branch1> <branch2>`: detect non-integer args, call `vcs.diff_branches(branch1, branch2)`, render with existing Rich coloring
  - Existing `/diff [N M]` (integer args) behavior unchanged
- **Agent must know**: diff.py already handles integer-based diffs between assistant responses. The new path is only triggered when args are not integers. The VCS backend instance needs to be accessible (passed via state or imported).
- **Verify**: mock VcsBackend.diff_branches, verify output formatting. Existing integer diff tests still pass.

---

## Phase 3: PTY Wrapper

The big architectural change. Replace `subprocess.run(claude -p ...)` with PTY-based interactive session.
Depends on Phase 1 for config. Independent of Phase 2.

### Step 3.1: Create pty_wrapper.py

- **Files created**: `src/twocol/pty_wrapper.py`
- **Dependencies**: phase 1 complete
- **What to do**:
  - `PtyWrapper` class: spawns `claude` (not `claude -p`) inside a pseudo-terminal
  - Constructor: claude binary path, args list (model, bypass-permissions, resume/teleport, extra_args)
  - `start()`: forks process via `pty.fork()`, sets up master fd
  - `write(data: bytes)`: writes to master fd
  - `read() -> bytes`: non-blocking read from master fd using `select.select()` with timeout
  - `stop()`: SIGTERM then SIGKILL child, close fds
  - `alive` property: check child process status
  - `run_loop(on_output: Callable[[bytes], None])`: read loop
- **Agent must know**: `pty.fork()` is Unix-only. No Windows support in this step. The child process is the `claude` binary in interactive mode (no `-p` flag). Use `os.read()` and `os.write()` on the master fd. Handle `OSError` on read when child exits.
- **Verify**: spawn a simple program (like `cat`) via PtyWrapper, verify write/read roundtrip. Test stop() cleans up.

### Step 3.2: Create screen.py

- **Files created**: `src/twocol/screen.py`
- **Files modified**: `pyproject.toml` (add `pyte` dependency)
- **Dependencies**: none (can start anytime after phase 1)
- **What to do**:
  - `ScreenParser` class wrapping `pyte.Screen` + `pyte.Stream`
  - `feed(data: bytes)`: feeds raw bytes into pyte stream
  - `classify_output() -> list[Region]`: scans screen buffer, classifies regions into: `ASSISTANT_RESPONSE`, `TOOL_OUTPUT`, `PERMISSION_PROMPT`, `STATUS`, `PASSTHROUGH`
  - `get_assistant_markdown() -> str | None`: extracts clean markdown from most recent assistant response
  - `detect_alt_screen() -> bool`: tracks `\e[?1049h` / `\e[?1049l`
  - Define `Region` dataclass and `RegionType` enum
- **Agent must know**: Claude Code's output format is undocumented. Permission prompts contain "Allow" / "Deny" / "always allow" text. Assistant responses are preceded by specific formatting. This will need iterative tuning. Start with conservative pattern matching. `pyte` must be added to `pyproject.toml` dependencies.
- **Verify**: feed known byte sequences into ScreenParser, verify region classification. Test alt-screen detection.

### Step 3.3: Rewrite app.py main loop to use PTY

- **Files modified**: `src/twocol/app.py`
- **Dependencies**: steps 3.1, 3.2
- **What to do**:
  - Replace the `while True` loop that calls `subprocess.run(claude -p ...)` with PTY event loop
  - New flow: start PtyWrapper -> forward keystrokes to PTY -> read output -> feed to ScreenParser -> on complete assistant response, extract markdown, run through `render_twocol()`, display
  - Everything else (non-assistant output): pass through to terminal as-is
  - Keep all `/command` handling, intercepted before reaching PTY
  - Remove `subprocess.run` call, `_parse_result()`, `TimedStatus` (Claude handles its own spinner)
  - Session management: `--resume` and `--teleport` flags passed to claude at spawn time
  - Cost parsing: regex on PTY stream for Claude Code's cost output line
- **Agent must know**: this is the biggest single change. The current main loop (lines ~400-678 of app.py) builds a subprocess command, runs it synchronously, parses JSON output, and renders. The new loop is event-driven: PTY output arrives continuously, ScreenParser classifies it, and rendering happens when a complete response is detected. All existing `/commands` still need to work. The `messages` list and `state` dict patterns must be preserved. `_handle_command()` stays, `_parse_args()` stays, startup code stays. The subprocess invocation and result parsing is what gets replaced.
- **Verify**: integration test with mock PTY. Commands still work. Renderer is called for assistant responses.

### Step 3.4: Update _patch_input.py for PTY keystroke forwarding

- **Files modified**: `src/twocol/_patch_input.py`
- **Dependencies**: step 3.3
- **What to do**:
  - Two modes: "command mode" (prompt_toolkit, for `/commands`) and "passthrough mode" (raw keys to PTY master fd)
  - When PTY is active, keystrokes go to PTY instead of building a prompt string
  - `<C-g>` handling: when alt-screen detected (editor subprocess), send raw to PTY. Otherwise handle locally.
  - Keep prompt_toolkit session for twocol's own `/command` input
- **Agent must know**: currently `_patch_input.py` creates a `PromptSession` that collects full user input and returns it to app.py's main loop. With PTY, we need a mode where individual keystrokes are forwarded to the PTY fd in real time. The switch between modes needs to be clean. Prompt_toolkit's raw input handling or a separate terminal mode may be needed.
- **Verify**: keystrokes forwarded in passthrough mode. `/commands` intercepted in command mode.

### Step 3.5: Delete obsolete files

- **Files deleted**: `src/twocol/claude.py`, `src/twocol/streaming.py`, `src/twocol/tabs.py`
- **Files modified**: `src/twocol/app.py` (remove imports of deleted modules)
- **Dependencies**: step 3.3
- **What to do**:
  - Delete `claude.py` (replaced by pty_wrapper.py)
  - Delete `streaming.py` (replaced by PTY stream)
  - Delete `tabs.py` (replaced by VCS-backed branches)
  - Remove `tabs.py` imports from `app.py`: `TAB_COMMANDS`, `handle_tab_command`, `init_tabs`
  - Remove `/tab` from `_LOCAL_COMMANDS`, `_BUILTIN_COMMANDS`, help text
- **Agent must know**: `claude.py` and `streaming.py` are NOT imported by `app.py` currently (they're dead code). `tabs.py` IS imported and wired in. The `/tab` command removal must be clean: remove from command dicts, help text, and the handler dispatch in `_handle_command()`.
- **Verify**: `python -c "import twocol"` succeeds. All remaining tests pass. No import errors.

---

## Phase 4: Auto-Tama

Permission interception layer. Requires PTY wrapper (Phase 3) for permission prompt detection.

### Step 4.1: Create auto_tama_policy.py

- **Files created**: `src/twocol/auto_tama_policy.py`
- **Dependencies**: phase 3 complete
- **What to do**:
  - `PolicyEngine` class with `check(tool_call: str) -> "approve" | "block" | "escalate"`
  - Tier 1 auto-approve: Read, Glob, Grep, LSP, read-only git/jj commands
  - Tier 1 auto-block: `rm -rf /`, force push main/master, `DROP TABLE` without WHERE
  - Everything else: "escalate" (goes to Stage 2 classifier)
  - Configurable via config allow/block pattern lists
  - Plugin hook point: `tama_policy()` from plugins can add custom rules
- **Agent must know**: this is a rules engine only, no ML/LLM calls. Pattern matching on tool call strings. The approve/block lists should be configurable but have sensible defaults. Hard blocks must never be overridable.
- **Verify**: `rm -rf /` always blocked. `Read` always approved. Unknown commands escalate.

### Step 4.2: Create auto_tama.py

- **Files created**: `src/twocol/auto_tama.py`
- **Dependencies**: steps 4.1, 3.2 (ScreenParser for permission detection)
- **What to do**:
  - `AutoTama` class with mode (off/advisory/gate), denial counters, session log
  - Stage 2: calls `claude -p --model {classifier_model} --output-format json` with transcript + rules + tool call, parses JSON response
  - `evaluate(tool_call: str, transcript: list) -> "approve" | "block" | "ask_user"`
  - Denial tracking: consecutive count, total count, fallback to user when limits hit
  - `advisory` mode: logs risk assessment, never blocks
  - `gate` mode: intercepts permission prompts in PTY stream, sends 'y'/'n' + Enter
  - Burn rate warning: optional cost monitoring
  - `/auto-tama [off|advisory|gate]` command handler
- **Agent must know**: Stage 2 uses `claude -p` (pipe mode) intentionally. This is a simple single-shot classifier call, not an interactive session. The PTY interception works by: ScreenParser detects a `PERMISSION_PROMPT` region -> AutoTama evaluates -> writes 'y\n' or 'n\n' to the PTY master fd. The classifier model defaults to something cheap (e.g., haiku).
- **Verify**: unit test Stage 1 + Stage 2 pipeline with mocked classifier. Test denial limits. Test mode switching.

### Step 4.3: Add personality modifiers from buddy.py

- **Files modified**: `src/twocol/buddy.py`, `src/twocol/auto_tama.py`
- **Dependencies**: step 4.2
- **What to do**:
  - Export companion stats (CHAOS, PATIENCE, WISDOM) as a dict from buddy.py: `get_personality_modifiers(companion) -> dict[str, int]`
  - AutoTama uses these to adjust Stage 1 thresholds: high CHAOS expands auto-approve, high PATIENCE contracts it, high WISDOM adds more transcript context
  - Modifiers never override hard blocks
  - Controlled by `config.auto_tama.personality_modifiers` toggle
- **Agent must know**: buddy.py has a deterministic PRNG that generates stats. The companion is stored in `config.meta`. The personality modifier system is opt-in (config toggle). Hard blocks are sacred and must never be affected by any modifier.
- **Verify**: modifier calculations correct. Hard blocks unaffected by any stat combination.

---

## Phase 5: Integration

Wire everything together. Depends on Phases 2, 3, and 4.

### Step 5.1: Wire VCS + PTY + AutoTama into app.py

- **Files modified**: `src/twocol/app.py`
- **Dependencies**: phases 2, 3, 4 complete
- **What to do**:
  - On startup: `detect_vcs(config)` -> store in state
  - On startup: initialize `AutoTama(config)` -> store in state
  - On startup: spawn `PtyWrapper` instead of finding `claude -p` path
  - Pass VCS backend to branch command handler
  - Pass AutoTama to PTY output processing (permission interception)
  - Wire ScreenParser output to renderer pipeline
  - Update `/help`: remove `/tab`, add `/auto-tama`, update `/branch` descriptions, add `/diff <branch1> <branch2>`
- **Agent must know**: app.py already has the PTY rewrite from step 3.3. This step adds the VCS and AutoTama layers on top. The key integration points are: (1) branch commands now call VCS backend, (2) permission prompts are intercepted by AutoTama before reaching the user, (3) ScreenParser feeds the renderer. State dict gets new keys: `vcs_backend`, `auto_tama`.
- **Verify**: full integration test: start app (mocked PTY), run `/branch`, run `/auto-tama gate`, verify wiring.

### Step 5.2: Update _patch_banner.py with new status info

- **Files modified**: `src/twocol/_patch_banner.py`
- **Dependencies**: step 5.1
- **What to do**:
  - Show VCS backend type (git/jj/none) in info chips
  - Show auto-tama mode (off/advisory/gate) in info chips
  - Show bypass-permissions status if enabled
  - Show current branch name if on non-default branch
- **Agent must know**: the banner uses Rich Panel with info chips. Follow the existing style. The VCS backend and AutoTama instances are accessible via state or config.
- **Verify**: `print_banner` with various config combinations shows expected chips

### Step 5.3: Fix Linux clipboard in _patch_commands.py

- **Files modified**: `src/twocol/_patch_commands.py`
- **Dependencies**: none (can be done anytime in phase 5)
- **What to do**:
  - `/copy` currently only supports Windows (clip) and macOS (pbcopy)
  - Add Linux: try `wl-copy` (Wayland), then `xclip -selection clipboard` (X11), then `xsel --clipboard` (X11 fallback)
  - Detection at command time, not startup
- **Agent must know**: check `_patch_commands.py` for the current clipboard implementation. It likely uses `sys.platform` checks. Add a Linux branch that tries clipboard tools in order via `shutil.which()`.
- **Verify**: mock subprocess to verify correct clipboard tool called per platform

### Step 5.4: Add cross-branch search

- **Files modified**: `src/twocol/_patch_commands.py`
- **Dependencies**: step 2.5 (session files must exist)
- **What to do**:
  - `/search --all <text>`: loads each `.twocol/sessions/*.json`, searches messages
  - Results show `[branch-name] msg#N (user|assistant): ...context...`
  - `/search <text>` (no flag): unchanged, searches current conversation only
- **Agent must know**: session files are JSON with `{messages, session_id, created}` structure (from step 2.5). The existing `/search` command is in `_patch_commands.py`. Add the `--all` flag handling without breaking existing behavior.
- **Verify**: create temp session files, verify cross-branch search finds matches with correct branch labels

---

## Phase 6: Polish

Non-critical improvements. Depends on Phase 5.

### Step 6.1: Context-aware response cache

- **Files modified**: `src/twocol/cache.py`
- **Dependencies**: phase 5 complete
- **What to do**:
  - Change cache key from `SHA256(prompt)` to `SHA256(prompt + last_3_message_hashes + branch_name)`
  - Add branch name and context hash to cache entries
  - Disable cache when `auto_tama.mode == "gate"` (responses may differ based on tama decisions)
- **Agent must know**: current cache.py uses `hashlib.sha256(prompt.encode()).hexdigest()` as the key. The new key incorporates conversation context (last 3 messages) and branch name to avoid stale cross-context cache hits. This was flagged as a known issue in the codebase analysis.
- **Verify**: same prompt with different context produces different cache keys. Cache disabled in gate mode.

### Step 6.2: Plugin system - new hooks

- **Files modified**: `src/twocol/plugins.py`, `src/twocol/branches.py`, `src/twocol/auto_tama_policy.py`
- **Dependencies**: phases 2 and 4 complete
- **What to do**:
  - Add `on_branch(event, branch_name, vcs_backend)` hook type
  - Add `tama_policy()` hook type returning custom allow/block rules
  - Update `Plugin` dataclass with new optional callbacks
  - Call hooks from branches.py and auto_tama_policy.py
- **Agent must know**: existing plugin system scans `~/.twocol-plugins/*.py`. Modules expose `COMMANDS`, `handle_command()`, `on_response()`. New hooks follow the same pattern. The hook call sites are in branches.py (after branch operations) and auto_tama_policy.py (during rule evaluation).
- **Verify**: test plugin with both hooks, verify called at right times

### Step 6.3: Update pyproject.toml

- **Files modified**: `pyproject.toml`
- **Dependencies**: step 3.2 (pyte should already be added there, but verify)
- **What to do**:
  - Ensure `pyte` is in dependencies
  - Bump version to `0.2.0`
  - Add `markdown-it-py` to dependencies (currently undeclared but imported by renderer.py)
  - Update description if needed
- **Agent must know**: `markdown-it-py` is an unlisted dependency (pulled transitively by rich but imported directly by renderer.py). Making it explicit is the right call. `pyte` should already be in deps from step 3.2 but verify.
- **Verify**: `pip install -e .` succeeds

### Step 6.4: Final cleanup and smoke test

- **Files modified**: all (as needed)
- **Dependencies**: all previous steps
- **What to do**:
  - Run all tests, fix failures
  - Verify all imports resolve (no references to deleted claude.py, streaming.py, tabs.py)
  - Verify config.example.toml matches all implemented features
  - Manual smoke test: launch twocol, send a prompt, verify two-column rendering works through PTY, verify `/branch` creates a real git branch, verify `/auto-tama` command works
- **Agent must know**: this is a verification step, not a feature step. The goal is to catch anything that slipped through. Check for: broken imports, missing test updates, config mismatches, dead code from the old subprocess flow.
- **Verify**: all tests pass. `python -c "import twocol"` works. Manual smoke test passes.

---

## Execution Notes

1. **Highest risk**: Phase 3 (PTY wrapper). Claude Code's output format is undocumented. ScreenParser will need iterative tuning against real output samples. Budget extra time here.

2. **Windows**: `pty.fork()` is Unix-only. Windows support is deferred. Consider keeping `subprocess.run` as a fallback path on Windows, but don't implement it now.

3. **Step 3.3 is the hardest single step**: it rewrites the core of app.py. The agent must understand the current main loop structure (lines ~400-678) and the state management patterns before touching it.

4. **Dead code removal (step 3.5) must come AFTER step 3.3**: don't delete files that are still imported. Verify imports are clean before deleting.

5. **Auto-tama Stage 2 uses `claude -p` intentionally**: this is a simple classifier call. Pipe mode is fine for single-shot queries even after we move the main flow to PTY.

6. **Session files (.twocol/sessions/)**: must be gitignored. Created by branches.py (step 2.5), consumed by cross-branch search (step 5.4) and cache (step 6.1).

7. **`pyte` dependency**: added in step 3.2 to pyproject.toml. Verified again in step 6.3.
