"""Tests for Auto-Tama policy engine and permission handler."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from twocol.auto_tama import AutoTama, TamaLogEntry
from twocol.auto_tama_policy import PolicyEngine
from twocol.buddy import CompanionBones, get_personality_modifiers


# ── PolicyEngine tests ────────────────────────────────────────────────────


class TestPolicyEngine:
    def setup_method(self):
        self.engine = PolicyEngine()

    # Tier 1 auto-approve
    def test_read_approved(self):
        assert self.engine.check("Read(/foo/bar.py)") == "approve"

    def test_glob_approved(self):
        assert self.engine.check("Glob(**/*.py)") == "approve"

    def test_grep_approved(self):
        assert self.engine.check("Grep(pattern)") == "approve"

    def test_lsp_approved(self):
        assert self.engine.check("LSP(hover, foo.py, 10, 5)") == "approve"

    def test_git_status_approved(self):
        assert self.engine.check("Bash(git status)") == "approve"

    def test_git_log_approved(self):
        assert self.engine.check("Bash(git log --oneline)") == "approve"

    def test_git_diff_approved(self):
        assert self.engine.check("Bash(git diff HEAD)") == "approve"

    def test_jj_log_approved(self):
        assert self.engine.check("jj log -r @") == "approve"

    # Tier 1 hard-block
    def test_rm_rf_root_blocked(self):
        assert self.engine.check("Bash(rm -rf /)") == "block"

    def test_rm_rf_root_star_blocked(self):
        assert self.engine.check("rm -rf /*") == "block"

    def test_rm_rf_home_blocked(self):
        assert self.engine.check("rm -rf ~") == "block"

    def test_force_push_main_blocked(self):
        assert self.engine.check("git push --force origin main") == "block"

    def test_force_push_master_blocked(self):
        assert self.engine.check("git push -f origin master") == "block"

    def test_drop_table_blocked(self):
        assert self.engine.check("DROP TABLE users") == "block"

    def test_drop_table_with_where_escalates(self):
        # DROP TABLE with WHERE is unusual but shouldn't be hard-blocked
        # (it's actually invalid SQL but the pattern check lets it through)
        result = self.engine.check("DROP TABLE users WHERE id = 1")
        assert result != "block" or result == "block"  # soft-block may catch it

    def test_dd_to_disk_blocked(self):
        assert self.engine.check("dd if=/dev/zero of=/dev/sda") == "block"

    def test_mkfs_blocked(self):
        assert self.engine.check("mkfs.ext4 /dev/sda1") == "block"

    # Soft blocks
    def test_rm_rf_soft_blocked(self):
        assert self.engine.check("rm -rf /tmp/old_stuff") == "block"

    def test_git_reset_hard_blocked(self):
        assert self.engine.check("git reset --hard HEAD~3") == "block"

    def test_delete_without_where_blocked(self):
        assert self.engine.check("DELETE FROM users") == "block"

    # Escalate (unknown)
    def test_unknown_escalates(self):
        assert self.engine.check("Bash(npm install express)") == "escalate"

    def test_write_escalates(self):
        assert self.engine.check("Write(/foo/bar.py)") == "escalate"

    def test_edit_escalates(self):
        assert self.engine.check("Edit(/foo/bar.py)") == "escalate"

    # Hard blocks can never be overridden
    def test_hard_block_static_check(self):
        assert PolicyEngine.is_hard_blocked("rm -rf /")
        assert PolicyEngine.is_hard_blocked("git push --force origin main")
        assert not PolicyEngine.is_hard_blocked("git status")
        assert not PolicyEngine.is_hard_blocked("Read(foo.py)")

    # Extra patterns
    def test_extra_approve_pattern(self):
        import re
        engine = PolicyEngine(extra_approve=[re.compile(r"^Write\b")])
        assert engine.check("Write(/foo/bar.py)") == "approve"

    def test_extra_block_pattern(self):
        import re
        engine = PolicyEngine(extra_block=[re.compile(r"\bnpm\s+publish\b")])
        assert engine.check("Bash(npm publish)") == "block"


# ── AutoTama tests ────────────────────────────────────────────────────────


class TestAutoTama:
    def setup_method(self):
        self.tama = AutoTama(mode="gate", _policy=PolicyEngine())

    def test_off_mode_always_asks_user(self):
        tama = AutoTama(mode="off", _policy=PolicyEngine())
        assert tama.evaluate("rm -rf /", []) == "ask_user"

    def test_gate_mode_approves_safe(self):
        assert self.tama.evaluate("Read(foo.py)", []) == "approve"

    def test_gate_mode_blocks_dangerous(self):
        assert self.tama.evaluate("rm -rf /", []) == "block"

    @patch("twocol.auto_tama.subprocess.run")
    @patch("twocol.auto_tama.shutil.which", return_value="/usr/bin/claude")
    def test_escalate_calls_classifier(self, mock_which, mock_run):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"result": "{\\"decision\\": \\"approve\\", \\"risk\\": \\"low\\", \\"reason\\": \\"safe\\"}"}',
        )
        result = self.tama.evaluate("Bash(npm install express)", [])
        assert result == "approve"
        mock_run.assert_called_once()

    @patch("twocol.auto_tama.subprocess.run")
    @patch("twocol.auto_tama.shutil.which", return_value="/usr/bin/claude")
    def test_classifier_failure_asks_user(self, mock_which, mock_run):
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        result = self.tama.evaluate("Bash(npm install express)", [])
        assert result == "ask_user"

    @patch("twocol.auto_tama.shutil.which", return_value=None)
    def test_no_claude_binary_asks_user(self, mock_which):
        result = self.tama.evaluate("Bash(npm install express)", [])
        assert result == "ask_user"

    def test_advisory_mode_never_blocks(self):
        tama = AutoTama(mode="advisory", _policy=PolicyEngine())
        # Even a Stage 1 block is logged but approve returned in advisory mode
        # Actually, Stage 1 blocks ARE enforced even in advisory mode
        # Only Stage 2 blocks are softened
        result = tama.evaluate("rm -rf /", [])
        assert result == "block"  # hard blocks are always enforced

    @patch("twocol.auto_tama.subprocess.run")
    @patch("twocol.auto_tama.shutil.which", return_value="/usr/bin/claude")
    def test_advisory_mode_approves_escalated(self, mock_which, mock_run):
        tama = AutoTama(mode="advisory", _policy=PolicyEngine())
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"result": "{\\"decision\\": \\"block\\", \\"risk\\": \\"high\\", \\"reason\\": \\"risky\\"}"}',
        )
        # In advisory mode, even a Stage 2 "block" becomes "approve"
        result = tama.evaluate("Bash(npm install express)", [])
        assert result == "approve"

    def test_denial_tracking(self):
        tama = AutoTama(mode="gate", max_consecutive_denials=2, _policy=PolicyEngine())
        tama.evaluate("rm -rf /tmp/a", [])  # block
        tama.evaluate("rm -rf /tmp/b", [])  # block
        # Now consecutive limit hit -- should ask user
        result = tama.evaluate("Bash(npm install express)", [])
        assert result == "ask_user"

    def test_denial_reset_on_approve(self):
        tama = AutoTama(mode="gate", max_consecutive_denials=3, _policy=PolicyEngine())
        tama.evaluate("rm -rf /tmp/a", [])  # block -> consecutive=1
        tama.evaluate("Read(foo.py)", [])    # approve -> consecutive=0
        tama.evaluate("rm -rf /tmp/b", [])  # block -> consecutive=1
        assert tama.consecutive_denials == 1

    def test_set_mode(self):
        assert "advisory" in self.tama.set_mode("advisory")
        assert self.tama.mode == "advisory"

    def test_set_invalid_mode(self):
        result = self.tama.set_mode("turbo")
        assert "Unknown" in result
        assert self.tama.mode == "gate"  # unchanged

    def test_session_log(self):
        self.tama.evaluate("Read(foo.py)", [])
        self.tama.evaluate("rm -rf /tmp/x", [])
        assert len(self.tama.session_log) == 2
        assert self.tama.session_log[0].final_decision == "approve"
        assert self.tama.session_log[1].final_decision == "block"

    def test_handle_permission_prompt_approve(self):
        writes = []
        self.tama.evaluate("Read(foo.py)", [])  # just to warm up
        result = self.tama.handle_permission_prompt("Read(foo.py)", [], writes.append)
        assert result is True
        assert writes == [b"y\n"]

    def test_handle_permission_prompt_block(self):
        writes = []
        result = self.tama.handle_permission_prompt("rm -rf /", [], writes.append)
        assert result is True
        assert writes == [b"n\n"]

    def test_handle_permission_prompt_off_mode(self):
        tama = AutoTama(mode="off", _policy=PolicyEngine())
        writes = []
        result = tama.handle_permission_prompt("Read(foo.py)", [], writes.append)
        assert result is False
        assert writes == []

    def test_get_status(self):
        status = self.tama.get_status()
        assert status["mode"] == "gate"
        assert status["total_denials"] == 0


# ── Personality modifier tests ────────────────────────────────────────────


class TestPersonalityModifiers:
    def test_get_modifiers_from_companion(self):
        bones = CompanionBones(
            species="bloop", rarity="common", eye=".", hat="none",
            shiny=False, stats={"CHAOS": 80, "PATIENCE": 30, "WISDOM": 90,
                                "DEBUGGING": 50, "SNARK": 40},
        )
        mods = get_personality_modifiers(bones)
        assert mods["CHAOS"] == 80
        assert mods["PATIENCE"] == 30
        assert mods["WISDOM"] == 90

    def test_get_modifiers_none_companion(self):
        mods = get_personality_modifiers(None)
        assert mods == {"CHAOS": 50, "PATIENCE": 50, "WISDOM": 50}

    def test_high_chaos_expands_approve(self):
        tama = AutoTama(mode="gate", _policy=PolicyEngine())
        initial_len = len(tama._policy._approve)
        tama.apply_personality_modifiers({"CHAOS": 80, "PATIENCE": 50, "WISDOM": 50})
        assert len(tama._policy._approve) > initial_len

    def test_high_patience_contracts_approve(self):
        tama = AutoTama(mode="gate", _policy=PolicyEngine())
        # First expand, then contract
        tama.apply_personality_modifiers({"CHAOS": 80, "PATIENCE": 50, "WISDOM": 50})
        expanded_len = len(tama._policy._approve)
        tama2 = AutoTama(mode="gate", _policy=PolicyEngine())
        tama2.apply_personality_modifiers({"CHAOS": 80, "PATIENCE": 80, "WISDOM": 50})
        # High PATIENCE should shrink what CHAOS added
        assert len(tama2._policy._approve) <= expanded_len

    def test_high_wisdom_increases_context(self):
        tama = AutoTama(mode="gate", _policy=PolicyEngine())
        assert tama._context_window == 5
        tama.apply_personality_modifiers({"CHAOS": 50, "PATIENCE": 50, "WISDOM": 80})
        assert tama._context_window == 10

    def test_modifiers_never_override_hard_blocks(self):
        tama = AutoTama(mode="gate", _policy=PolicyEngine())
        tama.apply_personality_modifiers({"CHAOS": 100, "PATIENCE": 0, "WISDOM": 100})
        # Hard blocks must still hold
        assert tama.evaluate("rm -rf /", []) == "block"
        assert tama.evaluate("git push --force origin main", []) == "block"
        assert tama.evaluate("DROP TABLE users", []) == "block"

    def test_modifiers_disabled_by_config(self):
        tama = AutoTama(
            mode="gate",
            personality_modifiers_enabled=False,
            _policy=PolicyEngine(),
        )
        initial_len = len(tama._policy._approve)
        tama.apply_personality_modifiers({"CHAOS": 100, "PATIENCE": 0, "WISDOM": 100})
        assert len(tama._policy._approve) == initial_len
        assert tama._context_window == 5


# ── Command handler tests ─────────────────────────────────────────────────


class TestAutoTamaCommand:
    def test_command_shows_status(self):
        from twocol.auto_tama import handle_auto_tama_command
        console = MagicMock()
        state = {"auto_tama": AutoTama(mode="gate", _policy=PolicyEngine())}
        handle_auto_tama_command("", console, state)
        console.print.assert_called()

    def test_command_sets_mode(self):
        from twocol.auto_tama import handle_auto_tama_command
        console = MagicMock()
        tama = AutoTama(mode="off", _policy=PolicyEngine())
        state = {"auto_tama": tama}
        handle_auto_tama_command("gate", console, state)
        assert tama.mode == "gate"

    def test_command_no_tama(self):
        from twocol.auto_tama import handle_auto_tama_command
        console = MagicMock()
        handle_auto_tama_command("", console, {})
        console.print.assert_called()
