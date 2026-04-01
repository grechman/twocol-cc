# Changelog

---

## [0.2.0] - 2026-04-02

Big architecture change. twocol no longer calls `claude -p` in a subprocess loop. It spawns an interactive `claude` process inside a pseudo-terminal and parses the output with a virtual terminal emulator. Three new subsystems on top of that: Auto-Tama (permission handling), VCS-backed branching, and various smaller fixes.

### PTY wrapper

The old approach was `subprocess.run(claude, -p, --output-format, json)` -- synchronous, non-interactive, one shot per turn. That meant no MCP servers, no hooks, no skills, no permission prompts. Just pipe mode.

Now twocol spawns `claude` (without `-p`) inside a PTY via `pty.fork()`. A `pyte.Screen`-backed parser classifies what Claude writes into regions: assistant responses, tool output, permission prompts, status lines, and everything else. Assistant responses get pulled out as clean markdown and re-rendered through the two-column pipeline. Everything else passes through to your terminal as-is.

When Claude opens an editor (vim, nano), twocol detects the alt-screen escape sequence and switches to raw passthrough. `Ctrl+G` is forwarded correctly.

New files: `pty_wrapper.py`, `screen.py`. Removed: `claude.py` and `streaming.py` (both were async subprocess wrappers that were never wired into the main loop anyway).

Unix only. `pty.openpty()` doesn't exist on Windows. Claude Code's terminal output format is undocumented, so the region classifier may need tuning if their output changes.

### Auto-Tama

Permission system with two stages.

Stage 1 is a deterministic policy engine. `Read`, `Glob`, `Grep`, `LSP`, and read-only git/jj commands are auto-approved. `rm -rf /`, `rm -rf .`, force push to main/master, and `DROP TABLE` without WHERE are hard-blocked. These hard blocks can't be overridden by config, plugins, or companion personality. Everything else escalates to Stage 2.

Stage 2 calls `claude -p` (yes, the old pipe mode -- it's fine for single-shot classification) with the tool call and recent conversation context. It returns approve, block, or ask_user.

Three modes:

| Mode | What happens |
|------|--------------|
| `off` | You handle all permission prompts yourself (default) |
| `advisory` | Auto-Tama evaluates and logs, but never blocks |
| `gate` | Auto-Tama intercepts prompts via PTY and answers them |

If your buddy companion is active and `personality_modifiers = true`, its stats shift Stage 1 thresholds. CHAOS makes it more permissive, PATIENCE makes it more conservative, WISDOM feeds more history to the classifier. Hard blocks don't care about any of this.

After 3 consecutive denials or 20 total in a session, Auto-Tama stops trying and asks you directly.

New files: `auto_tama.py`, `auto_tama_policy.py`. Command: `/auto-tama [off|advisory|gate]`.

### VCS-backed branching

Conversation branches now create real VCS branches instead of storing copies in memory. `/branch experiment` runs `git checkout -b twocol/experiment` (or `jj new` + `jj bookmark set` if you're using Jujutsu). `/switch` checks out the branch and restores conversation state from a JSON file in `.twocol/sessions/`.

Merge, delete, list, and diff all work through the VCS backend. Auto-detection prefers jj over git, overridable with `--vcs git` or `[vcs] backend = "git"` in config. If neither is available, branch commands refuse to run with a warning.

New file: `vcs.py` (VcsBackend protocol, GitBackend, JujutsuBackend, `detect_vcs()` factory). Removed: `tabs.py` -- multi-session tabs are replaced by VCS branches.

### Config

Three new sections in config.toml:

```toml
[auto_tama]
mode = "off"                    # off | advisory | gate
classifier_model = "sonnet"     # model for Stage 2 calls
max_denials = 20                # total denial limit per session
max_consecutive_denials = 3     # consecutive denial limit
personality_modifiers = true    # let buddy stats influence thresholds
warn_burn_rate = true           # warn about classifier costs

[vcs]
backend = "auto"                # auto | git | jj
branch_prefix = "twocol"       # prefix for branch names

[buddy]
enabled = true                  # show companion in banner
```

New fields in existing sections: `bypass_permissions` in `[claude]`, `persist_sessions` in `[behavior]`.

### New CLI flags

- `--auto-tama [off|advisory|gate]`
- `--vcs [auto|git|jj]`
- `--bypass-permissions`
- `--teleport <session-id>` (resume a specific Claude session)

### Other changes

`/search --all <text>` searches through all `.twocol/sessions/*.json` files across branches. Results show which branch each match came from.

`/diff <branch1> <branch2>` shows the code diff between two VCS branches. The existing `/diff [N M]` for comparing assistant responses still works when the args are integers.

`/copy` now works on Linux -- tries `wl-copy` (Wayland), then `xclip`, then `xsel`.

Cache keys changed from `SHA256(prompt)` to `SHA256(prompt + last_3_message_hashes + branch_name)`. Same prompt on different branches hits different cache entries. Cache is disabled when auto-tama is in gate mode since responses depend on what tama decides.

Two new plugin hooks: `on_branch(event, branch_name, vcs_backend)` for branch lifecycle events, and `tama_policy()` for custom approve/block regex patterns.

Startup banner now shows VCS backend, auto-tama mode, and current branch.

Dependencies: added `pyte>=0.8` and `markdown-it-py>=3.0` (the latter was already imported by renderer.py but missing from pyproject.toml).

---

## [0.1.0] - 2026-03-31

Initial release.

- Two-column newspaper layout (1, 2, or 3 columns)
- Claude Code-styled markdown rendering
- Tab-autocomplete for slash commands
- Tamagotchi buddy system (18 species, 5 rarity tiers)
- Session resume and cost tracking
- Export to Markdown, HTML, JSON
- Bookmarks, prompt templates, response diffing, response caching
- Color themes (dark, light, solarized)
- Plugin system
- Conversation branching (in-memory)
- Multi-session tabs
