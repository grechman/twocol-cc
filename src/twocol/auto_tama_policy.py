"""Auto-Tama Stage 1: Rules-based policy engine.

Classifies tool calls into approve/block/escalate using pattern matching.
Hard blocks (destructive operations) can never be overridden.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from twocol.plugins import Plugin

# ---------------------------------------------------------------------------
# Default rule sets
# ---------------------------------------------------------------------------

# Tier 1 auto-approve: safe, read-only operations
_DEFAULT_APPROVE_PATTERNS: list[re.Pattern[str]] = [
    # Claude Code read-only tools
    re.compile(r"^Read\b", re.IGNORECASE),
    re.compile(r"^Glob\b", re.IGNORECASE),
    re.compile(r"^Grep\b", re.IGNORECASE),
    re.compile(r"^LSP\b", re.IGNORECASE),
    re.compile(r"^WebSearch\b", re.IGNORECASE),
    re.compile(r"^WebFetch\b", re.IGNORECASE),
    # Read-only git commands
    re.compile(r"\bgit\s+(status|log|diff|show|branch\s+--list|tag\s+-l|remote\s+-v|rev-parse)\b"),
    re.compile(r"\bgit\s+stash\s+list\b"),
    # Read-only jj commands
    re.compile(r"\bjj\s+(log|diff|show|status|bookmark\s+list)\b"),
]

# Tier 1 hard-block: destructive operations that must NEVER be auto-approved.
# These cannot be overridden by personality modifiers or config.
_HARD_BLOCK_PATTERNS: list[re.Pattern[str]] = [
    # rm -rf / or rm -rf /*
    re.compile(r"\brm\s+(-\w*r\w*f\w*|-\w*f\w*r\w*)\s+/\s*$"),
    re.compile(r"\brm\s+(-\w*r\w*f\w*|-\w*f\w*r\w*)\s+/\*"),
    re.compile(r"\brm\s+(-\w*r\w*f\w*|-\w*f\w*r\w*)\s+~\s*$"),
    re.compile(r"\brm\s+(-\w*r\w*f\w*|-\w*f\w*r\w*)\s+~/"),
    # Force push to main/master
    re.compile(r"\bgit\s+push\s+.*--force.*\b(main|master)\b"),
    re.compile(r"\bgit\s+push\s+.*-f\s.*\b(main|master)\b"),
    re.compile(r"\bgit\s+push\s+-f\s+\w+\s+(main|master)\b"),
    # DROP TABLE without WHERE (SQL injection risk)
    re.compile(r"\bDROP\s+TABLE\b(?!.*\bWHERE\b)", re.IGNORECASE),
    # dd to disk devices
    re.compile(r"\bdd\s+.*of=/dev/(sd|nvme|vd|hd)"),
    # chmod/chown recursive on root
    re.compile(r"\b(chmod|chown)\s+.*-R\s+/\s*$"),
    # mkfs on any device
    re.compile(r"\bmkfs\b"),
]

# Tier 1 soft-block: dangerous but overridable via config.
_DEFAULT_BLOCK_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\brm\s+-rf\b"),  # rm -rf anything (except / which is hard-blocked)
    re.compile(r"\bgit\s+reset\s+--hard\b"),
    re.compile(r"\bgit\s+clean\s+-fd\b"),
    re.compile(r"\bgit\s+checkout\s+--\s+\.\s*$"),
    re.compile(r"\bDROP\s+DATABASE\b", re.IGNORECASE),
    re.compile(r"\bTRUNCATE\s+TABLE\b", re.IGNORECASE),
    re.compile(r"\bDELETE\s+FROM\b(?!.*\bWHERE\b)", re.IGNORECASE),
]


# ---------------------------------------------------------------------------
# Policy engine
# ---------------------------------------------------------------------------

@dataclass
class PolicyEngine:
    """Stage 1 rules engine for Auto-Tama.

    Checks a tool call string against approve/block/escalate tiers.
    Hard blocks can never be overridden. Soft approve/block lists
    are configurable.

    Parameters
    ----------
    extra_approve : list[str]
        Additional regex patterns to auto-approve.
    extra_block : list[str]
        Additional regex patterns to block.
    plugins : list[Plugin]
        Loaded plugins that may contribute ``tama_policy()`` hooks.
    """

    extra_approve: list[re.Pattern[str]] = field(default_factory=list)
    extra_block: list[re.Pattern[str]] = field(default_factory=list)
    _plugin_approve: list[re.Pattern[str]] = field(default_factory=list, repr=False)
    _plugin_block: list[re.Pattern[str]] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        # Build combined lists once at init.
        self._approve = list(_DEFAULT_APPROVE_PATTERNS) + list(self.extra_approve)
        self._block = list(_DEFAULT_BLOCK_PATTERNS) + list(self.extra_block)

    # -- public API --------------------------------------------------------

    def check(self, tool_call: str) -> str:
        """Evaluate a tool call string.

        Returns
        -------
        str
            ``"approve"`` if the call matches auto-approve rules,
            ``"block"`` if it matches block rules,
            ``"escalate"`` otherwise (goes to Stage 2 classifier).
        """
        # Hard blocks first -- these are never overridden.
        if self._matches_hard_block(tool_call):
            return "block"

        # Plugin rules (processed before config rules so plugins can
        # tighten policy even if config is permissive).
        if self._plugin_block and any(p.search(tool_call) for p in self._plugin_block):
            return "block"
        if self._plugin_approve and any(p.search(tool_call) for p in self._plugin_approve):
            return "approve"

        # Soft blocks (configurable).
        if any(p.search(tool_call) for p in self._block):
            return "block"

        # Auto-approve (configurable).
        if any(p.search(tool_call) for p in self._approve):
            return "approve"

        return "escalate"

    def load_plugin_rules(self, plugins: list[Plugin]) -> None:
        """Load custom allow/block rules from plugins.

        Each plugin may expose a ``tama_policy()`` function that returns
        ``{"approve": [...], "block": [...]}`` where each list contains
        regex pattern strings.
        """
        for plugin in plugins:
            policy_fn = getattr(plugin, "tama_policy", None)
            if policy_fn is None:
                # Check if the underlying module has tama_policy
                module = getattr(plugin, "_module", None)
                if module:
                    policy_fn = getattr(module, "tama_policy", None)
            if policy_fn is None:
                continue
            try:
                rules = policy_fn()
                if not isinstance(rules, dict):
                    continue
                for pat_str in rules.get("approve", []):
                    self._plugin_approve.append(re.compile(pat_str))
                    self._approve.append(re.compile(pat_str))
                for pat_str in rules.get("block", []):
                    self._plugin_block.append(re.compile(pat_str))
                    self._block.append(re.compile(pat_str))
            except Exception:  # noqa: BLE001
                pass  # bad plugin must not crash the engine

    def expand_approve_list(self, patterns: list[re.Pattern[str]]) -> None:
        """Dynamically expand the auto-approve list (e.g. from personality modifiers)."""
        self._approve.extend(patterns)

    def shrink_approve_list(self, count: int) -> None:
        """Remove the last ``count`` patterns from the auto-approve list.

        Only removes patterns beyond the default + config set.
        """
        base_len = len(_DEFAULT_APPROVE_PATTERNS) + len(self.extra_approve)
        removable = len(self._approve) - base_len
        to_remove = min(count, removable)
        if to_remove > 0:
            self._approve = self._approve[:-to_remove]

    # -- internals ---------------------------------------------------------

    @staticmethod
    def _matches_hard_block(tool_call: str) -> bool:
        return any(p.search(tool_call) for p in _HARD_BLOCK_PATTERNS)

    @staticmethod
    def is_hard_blocked(tool_call: str) -> bool:
        """Public check for hard blocks (used to verify modifiers don't override)."""
        return any(p.search(tool_call) for p in _HARD_BLOCK_PATTERNS)
