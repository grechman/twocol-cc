"""VCS abstraction layer for twocol-cc.

Provides a unified interface for Git and Jujutsu operations,
primarily used by the branching system to create/switch/merge
VCS branches alongside conversation sessions.
"""

from __future__ import annotations

import shutil
import subprocess
from abc import ABC, abstractmethod

from .config import Config


class VcsBackend(ABC):
    """Abstract base class for version control backends.

    All branch names are automatically prefixed with the configured
    branch_prefix (default: "twocol").
    """

    def __init__(self, prefix: str = "twocol") -> None:
        self.prefix = prefix

    def _prefixed(self, name: str) -> str:
        """Return the full branch name with prefix."""
        return f"{self.prefix}/{name}"

    @abstractmethod
    def create_branch(self, name: str) -> None:
        """Create a new branch and switch to it."""

    @abstractmethod
    def switch_branch(self, name: str) -> None:
        """Switch to an existing branch."""

    @abstractmethod
    def delete_branch(self, name: str) -> None:
        """Delete a branch."""

    @abstractmethod
    def merge_branch(self, name: str) -> None:
        """Merge a branch into the current branch."""

    @abstractmethod
    def list_branches(self) -> list[str]:
        """List all branches managed by twocol (without prefix)."""

    @abstractmethod
    def diff_branches(self, a: str, b: str) -> str:
        """Return a unified diff between two branches."""

    @abstractmethod
    def current_branch(self) -> str:
        """Return the name of the current branch (without prefix)."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this VCS backend is usable in the current directory."""


def _run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    """Run a subprocess command, capturing output."""
    return subprocess.run(
        cmd, capture_output=True, text=True, check=check,
    )


# ------------------------------------------------------------------
# Git backend
# ------------------------------------------------------------------


class GitBackend(VcsBackend):
    """Git-based VCS backend using subprocess calls."""

    def _has_changes(self) -> bool:
        """Check if the working tree has uncommitted changes."""
        result = _run(["git", "status", "--porcelain"], check=False)
        return bool(result.stdout.strip())

    def _stash_if_dirty(self) -> bool:
        """Stash changes if the working tree is dirty. Returns True if stashed."""
        if self._has_changes():
            _run(["git", "stash", "push", "-m", "twocol-auto-stash"])
            return True
        return False

    def _stash_pop(self) -> None:
        """Pop stash, ignoring errors if the stash is empty."""
        _run(["git", "stash", "pop"], check=False)

    def create_branch(self, name: str) -> None:
        full = self._prefixed(name)
        stashed = self._stash_if_dirty()
        _run(["git", "checkout", "-b", full])
        if stashed:
            self._stash_pop()

    def switch_branch(self, name: str) -> None:
        full = self._prefixed(name)
        stashed = self._stash_if_dirty()
        _run(["git", "checkout", full])
        if stashed:
            self._stash_pop()

    def delete_branch(self, name: str) -> None:
        full = self._prefixed(name)
        _run(["git", "branch", "-d", full])

    def merge_branch(self, name: str) -> None:
        full = self._prefixed(name)
        _run(["git", "merge", full])

    def list_branches(self) -> list[str]:
        result = _run(
            ["git", "branch", "--list", f"{self.prefix}/*"], check=False,
        )
        branches = []
        for line in result.stdout.splitlines():
            # git branch output has leading whitespace and possibly "* " marker
            branch = line.strip().lstrip("* ")
            if branch and branch.startswith(f"{self.prefix}/"):
                # Strip prefix to return bare name
                branches.append(branch[len(self.prefix) + 1 :])
        return branches

    def diff_branches(self, a: str, b: str) -> str:
        full_a = self._prefixed(a)
        full_b = self._prefixed(b)
        result = _run(["git", "diff", f"{full_a}..{full_b}"], check=False)
        return result.stdout

    def current_branch(self) -> str:
        result = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
        branch = result.stdout.strip()
        if branch.startswith(f"{self.prefix}/"):
            return branch[len(self.prefix) + 1 :]
        return branch

    def is_available(self) -> bool:
        try:
            result = _run(
                ["git", "rev-parse", "--is-inside-work-tree"], check=False,
            )
            return result.returncode == 0
        except FileNotFoundError:
            return False


# ------------------------------------------------------------------
# Jujutsu backend
# ------------------------------------------------------------------


class JujutsuBackend(VcsBackend):
    """Jujutsu (jj) based VCS backend using subprocess calls."""

    def create_branch(self, name: str) -> None:
        full = self._prefixed(name)
        _run(["jj", "new"])
        _run(["jj", "bookmark", "set", full])

    def switch_branch(self, name: str) -> None:
        full = self._prefixed(name)
        _run(["jj", "edit", full])

    def delete_branch(self, name: str) -> None:
        full = self._prefixed(name)
        _run(["jj", "bookmark", "delete", full])

    def merge_branch(self, name: str) -> None:
        full = self._prefixed(name)
        _run(["jj", "squash", "--from", full])

    def list_branches(self) -> list[str]:
        result = _run(
            ["jj", "log", "-r", f'bookmarks(glob:"{self.prefix}/*")'],
            check=False,
        )
        # Parse bookmark names from jj log output
        branches = []
        for line in result.stdout.splitlines():
            # jj log lines contain bookmark names; extract those matching our prefix
            for word in line.split():
                if word.startswith(f"{self.prefix}/"):
                    bare = word[len(self.prefix) + 1 :]
                    # Strip trailing punctuation jj might add
                    bare = bare.rstrip("|,;:")
                    if bare and bare not in branches:
                        branches.append(bare)
        return branches

    def diff_branches(self, a: str, b: str) -> str:
        full_a = self._prefixed(a)
        full_b = self._prefixed(b)
        result = _run(
            ["jj", "diff", "--from", full_a, "--to", full_b], check=False,
        )
        return result.stdout

    def current_branch(self) -> str:
        result = _run(
            ["jj", "log", "-r", "@", "--no-graph", "-T", "bookmarks"],
            check=False,
        )
        bookmark = result.stdout.strip()
        if bookmark.startswith(f"{self.prefix}/"):
            return bookmark[len(self.prefix) + 1 :]
        return bookmark

    def is_available(self) -> bool:
        try:
            result = _run(["jj", "root"], check=False)
            return result.returncode == 0
        except FileNotFoundError:
            return False


# ------------------------------------------------------------------
# Detection / factory
# ------------------------------------------------------------------


def detect_vcs(config: Config) -> VcsBackend | None:
    """Detect the available VCS backend.

    Priority:
    1. If config.vcs.backend is "git" or "jj", use that explicitly.
    2. If "auto" (default): try jj first, then git.
    3. Return None if neither is available.
    """
    prefix = config.vcs.branch_prefix
    backend = config.vcs.backend

    if backend == "jj":
        jj = JujutsuBackend(prefix=prefix)
        if jj.is_available():
            return jj
        return None

    if backend == "git":
        git = GitBackend(prefix=prefix)
        if git.is_available():
            return git
        return None

    # Auto-detect: prefer jj over git
    if shutil.which("jj"):
        jj = JujutsuBackend(prefix=prefix)
        if jj.is_available():
            return jj

    if shutil.which("git"):
        git = GitBackend(prefix=prefix)
        if git.is_available():
            return git

    return None
