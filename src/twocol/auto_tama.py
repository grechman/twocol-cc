"""Auto-Tama: automated permission handling for Claude Code.

Stage 1 (PolicyEngine) handles deterministic approve/block/escalate.
Stage 2 (classifier) uses a cheap Claude model for ambiguous cases.
Modes: off, advisory (log-only), gate (intercept permission prompts).
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from twocol.auto_tama_policy import PolicyEngine

if TYPE_CHECKING:
    from twocol.config import AutoTamaConfig

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Session log entry
# ---------------------------------------------------------------------------

@dataclass
class TamaLogEntry:
    """A single Auto-Tama evaluation record."""
    timestamp: float
    tool_call: str
    stage1_result: str
    stage2_result: str | None = None
    final_decision: str = ""
    risk_note: str = ""


# ---------------------------------------------------------------------------
# Classifier prompt
# ---------------------------------------------------------------------------

_CLASSIFIER_PROMPT = """\
You are a security classifier for an AI coding assistant. Evaluate whether
the following tool call is safe to auto-approve.

RULES:
- Read-only operations (viewing files, searching, listing) are SAFE.
- Write operations to project files are USUALLY SAFE.
- Destructive operations (deleting files, force pushing, dropping tables) are UNSAFE.
- Operations outside the project directory are RISKY.
- Network operations that could leak data are RISKY.

TOOL CALL:
{tool_call}

RECENT CONTEXT (last {context_size} messages):
{context}

Respond with JSON only:
{{"decision": "approve" | "block" | "ask_user", "risk": "low" | "medium" | "high", "reason": "brief explanation"}}
"""


# ---------------------------------------------------------------------------
# AutoTama
# ---------------------------------------------------------------------------

@dataclass
class AutoTama:
    """Auto-Tama permission handler.

    Parameters
    ----------
    config : AutoTamaConfig
        Configuration from ``[auto_tama]`` config section.
    policy : PolicyEngine | None
        Stage 1 policy engine. Created with defaults if not provided.
    """

    mode: str = "off"  # off | advisory | gate
    classifier_model: str = "sonnet"
    max_denials: int = 20
    max_consecutive_denials: int = 3
    personality_modifiers_enabled: bool = True
    warn_burn_rate: bool = True

    # Runtime state
    total_denials: int = field(default=0, repr=False)
    consecutive_denials: int = field(default=0, repr=False)
    session_log: list[TamaLogEntry] = field(default_factory=list, repr=False)
    _policy: PolicyEngine = field(default_factory=PolicyEngine, repr=False)
    _context_window: int = field(default=5, repr=False)
    _total_cost: float = field(default=0.0, repr=False)

    @classmethod
    def from_config(cls, config: AutoTamaConfig, policy: PolicyEngine | None = None) -> AutoTama:
        """Create an AutoTama instance from config."""
        return cls(
            mode=config.mode,
            classifier_model=config.classifier_model,
            max_denials=config.max_denials,
            max_consecutive_denials=config.max_consecutive_denials,
            personality_modifiers_enabled=config.personality_modifiers,
            warn_burn_rate=config.warn_burn_rate,
            _policy=policy or PolicyEngine(),
        )

    # -- Public API --------------------------------------------------------

    def evaluate(self, tool_call: str, transcript: list[tuple[str, str]]) -> str:
        """Evaluate a tool call and return a decision.

        Parameters
        ----------
        tool_call : str
            The tool call string (e.g. "Bash(rm -rf /tmp/old)").
        transcript : list[tuple[str, str]]
            Recent conversation history as ``(role, text)`` tuples.

        Returns
        -------
        str
            ``"approve"``, ``"block"``, or ``"ask_user"``.
        """
        if self.mode == "off":
            return "ask_user"

        # Check denial limits -- fall back to user if exceeded.
        if self._denial_limit_hit():
            log.info("Auto-Tama: denial limit reached, deferring to user")
            return "ask_user"

        # Stage 1: rules engine.
        stage1 = self._policy.check(tool_call)

        entry = TamaLogEntry(
            timestamp=time.time(),
            tool_call=tool_call,
            stage1_result=stage1,
        )

        if stage1 == "approve":
            entry.final_decision = "approve"
            self._record(entry, approved=True)
            return "approve"

        if stage1 == "block":
            entry.final_decision = "block"
            self._record(entry, approved=False)
            return "block"

        # Stage 2: classifier (only for "escalate").
        stage2 = self._classify(tool_call, transcript)
        entry.stage2_result = stage2.get("decision", "ask_user")
        entry.risk_note = stage2.get("reason", "")

        decision = entry.stage2_result
        if decision not in ("approve", "block", "ask_user"):
            decision = "ask_user"

        # In advisory mode, log but never block.
        if self.mode == "advisory":
            entry.final_decision = decision
            self._record(entry, approved=True)
            log.info(
                "Auto-Tama [advisory]: %s -> %s (risk: %s, reason: %s)",
                tool_call[:80], decision,
                stage2.get("risk", "?"), entry.risk_note,
            )
            return "approve"

        # Gate mode: enforce the decision.
        entry.final_decision = decision
        self._record(entry, approved=(decision == "approve"))
        return decision

    def handle_permission_prompt(
        self,
        tool_call: str,
        transcript: list[tuple[str, str]],
        pty_write: Any,
    ) -> bool:
        """Evaluate a permission prompt and respond via PTY.

        Called by the PTY output loop when ScreenParser detects a
        PERMISSION_PROMPT region.

        Parameters
        ----------
        tool_call : str
            Extracted tool call from the permission prompt text.
        transcript : list[tuple[str, str]]
            Current conversation history.
        pty_write : callable
            Function to write bytes to the PTY master fd.

        Returns
        -------
        bool
            True if Auto-Tama handled the prompt (sent y/n),
            False if the user should handle it.
        """
        if self.mode != "gate":
            return False

        decision = self.evaluate(tool_call, transcript)

        if decision == "approve":
            pty_write(b"y\n")
            return True
        elif decision == "block":
            pty_write(b"n\n")
            return True
        else:
            # ask_user -- don't intercept
            return False

    def set_mode(self, mode: str) -> str:
        """Set the Auto-Tama mode.

        Returns the new mode string for display.
        """
        if mode not in ("off", "advisory", "gate"):
            return f"Unknown mode: {mode}. Use off, advisory, or gate."
        self.mode = mode
        self.consecutive_denials = 0
        return f"Auto-Tama mode: {mode}"

    def apply_personality_modifiers(self, modifiers: dict[str, int]) -> None:
        """Apply companion personality modifiers to policy thresholds.

        Parameters
        ----------
        modifiers : dict[str, int]
            Keys: CHAOS, PATIENCE, WISDOM with integer values 0-100.
        """
        if not self.personality_modifiers_enabled:
            return

        chaos = modifiers.get("CHAOS", 50)
        patience = modifiers.get("PATIENCE", 50)
        wisdom = modifiers.get("WISDOM", 50)

        # High CHAOS (>70): expand auto-approve list with more patterns
        if chaos > 70:
            extra_approvals = [
                re.compile(r"^Write\b", re.IGNORECASE),
                re.compile(r"^Edit\b", re.IGNORECASE),
                re.compile(r"^Bash\b.*\b(echo|cat|ls|pwd|which|env|uname)\b"),
                re.compile(r"\bgit\s+(add|commit|stash)\b"),
            ]
            self._policy.expand_approve_list(extra_approvals)

        # High PATIENCE (>70): shrink auto-approve list (more escalation)
        if patience > 70:
            # Remove any dynamic expansions
            self._policy.shrink_approve_list(4)

        # High WISDOM (>70): include more transcript history
        if wisdom > 70:
            self._context_window = 10

    @property
    def policy(self) -> PolicyEngine:
        """Access the underlying policy engine."""
        return self._policy

    def get_status(self) -> dict[str, Any]:
        """Return current Auto-Tama status for display."""
        return {
            "mode": self.mode,
            "total_denials": self.total_denials,
            "consecutive_denials": self.consecutive_denials,
            "log_entries": len(self.session_log),
            "classifier_cost": self._total_cost,
        }

    # -- Internals ---------------------------------------------------------

    def _denial_limit_hit(self) -> bool:
        """Check if denial limits have been exceeded."""
        if self.consecutive_denials >= self.max_consecutive_denials:
            return True
        if self.total_denials >= self.max_denials:
            return True
        return False

    def _record(self, entry: TamaLogEntry, *, approved: bool) -> None:
        """Record an evaluation and update denial counters."""
        self.session_log.append(entry)
        if approved:
            self.consecutive_denials = 0
        else:
            self.consecutive_denials += 1
            self.total_denials += 1

    def _classify(self, tool_call: str, transcript: list[tuple[str, str]]) -> dict[str, str]:
        """Stage 2: call a cheap Claude model to classify the tool call.

        Uses ``claude -p`` (pipe mode) for a single-shot classification.
        Returns parsed JSON dict or a fallback ``ask_user`` decision.
        """
        claude_bin = shutil.which("claude")
        if not claude_bin:
            return {"decision": "ask_user", "risk": "unknown", "reason": "claude binary not found"}

        # Build context from recent transcript.
        context_lines = []
        for role, text in transcript[-self._context_window:]:
            # Truncate long messages for the classifier.
            snippet = text[:300] + "..." if len(text) > 300 else text
            context_lines.append(f"[{role}]: {snippet}")
        context = "\n".join(context_lines) if context_lines else "(no context)"

        prompt = _CLASSIFIER_PROMPT.format(
            tool_call=tool_call,
            context_size=self._context_window,
            context=context,
        )

        cmd = [
            claude_bin, "-p",
            "--model", self.classifier_model,
            "--output-format", "json",
        ]

        try:
            result = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode != 0:
                return {"decision": "ask_user", "risk": "unknown", "reason": "classifier failed"}

            # Parse the JSON response. Claude's -p --output-format json wraps
            # the response in {"result": "...", ...}.
            outer = json.loads(result.stdout)
            raw_text = outer.get("result", result.stdout)

            # Extract JSON from the result text (might have markdown fences).
            json_match = re.search(r"\{[^}]+\}", raw_text)
            if json_match:
                parsed = json.loads(json_match.group())
                return {
                    "decision": parsed.get("decision", "ask_user"),
                    "risk": parsed.get("risk", "unknown"),
                    "reason": parsed.get("reason", ""),
                }

            return {"decision": "ask_user", "risk": "unknown", "reason": "unparseable classifier output"}

        except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as exc:
            log.debug("Auto-Tama classifier error: %s", exc)
            return {"decision": "ask_user", "risk": "unknown", "reason": str(exc)}


# ---------------------------------------------------------------------------
# Command handler
# ---------------------------------------------------------------------------

TAMA_COMMANDS: dict[str, str] = {
    "/auto-tama": "Set Auto-Tama mode: off, advisory, gate",
}


def handle_auto_tama_command(
    arg: str,
    console: Any,
    state: dict[str, Any],
) -> bool:
    """Handle ``/auto-tama [off|advisory|gate]``."""
    tama: AutoTama | None = state.get("auto_tama")
    if tama is None:
        console.print("[dim]Auto-Tama is not initialized.[/dim]")
        return True

    sub = arg.strip().lower()

    if not sub:
        # Show status.
        status = tama.get_status()
        console.print(f"[bold]Auto-Tama[/bold]: {status['mode']}")
        console.print(f"  Denials: {status['total_denials']} total, {status['consecutive_denials']} consecutive")
        console.print(f"  Log entries: {status['log_entries']}")
        return True

    if sub in ("off", "advisory", "gate"):
        msg = tama.set_mode(sub)
        console.print(f"[bold]{msg}[/bold]")
        return True

    console.print("[dim]Usage: /auto-tama [off|advisory|gate][/dim]")
    return True
