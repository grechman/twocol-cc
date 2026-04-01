"""PTY wrapper for spawning Claude Code in a pseudo-terminal.

Spawns `claude` (interactive mode, NOT `claude -p`) inside a PTY so that
twocol can read its full terminal output, detect permission prompts,
and forward keystrokes.
"""

from __future__ import annotations

import errno
import os
import pty
import select
import signal
import sys
from typing import Callable


class PtyWrapper:
    """Spawn a process inside a pseudo-terminal and provide read/write access.

    Parameters
    ----------
    cmd : list[str]
        Command to execute (e.g. ``["claude", "--model", "sonnet"]``).
    env : dict[str, str] | None
        Optional environment overrides. Merged with ``os.environ``.
    """

    def __init__(self, cmd: list[str], env: dict[str, str] | None = None) -> None:
        self._cmd = cmd
        self._env = env
        self._master_fd: int | None = None
        self._child_pid: int | None = None

    def start(self) -> None:
        """Fork the process inside a PTY."""
        pid, fd = pty.fork()

        if pid == 0:
            # Child process -- exec the command.
            env = dict(os.environ)
            if self._env:
                env.update(self._env)
            # Force a sensible TERM so Claude Code renders properly.
            env.setdefault("TERM", "xterm-256color")
            try:
                os.execvpe(self._cmd[0], self._cmd, env)
            except Exception:
                os._exit(127)
        else:
            # Parent process.
            self._child_pid = pid
            self._master_fd = fd

    def write(self, data: bytes) -> None:
        """Write raw bytes to the PTY master fd (i.e. send keystrokes)."""
        if self._master_fd is None:
            raise RuntimeError("PTY not started")
        os.write(self._master_fd, data)

    def read(self, timeout: float = 0.05, bufsize: int = 65536) -> bytes:
        """Non-blocking read from PTY master fd.

        Returns empty bytes if nothing available within *timeout* seconds.
        """
        if self._master_fd is None:
            raise RuntimeError("PTY not started")
        try:
            ready, _, _ = select.select([self._master_fd], [], [], timeout)
        except (ValueError, OSError):
            return b""
        if not ready:
            return b""
        try:
            return os.read(self._master_fd, bufsize)
        except OSError as exc:
            if exc.errno in (errno.EIO, errno.EBADF):
                # PTY closed (child exited).
                return b""
            raise

    def stop(self) -> None:
        """Terminate the child process and close the PTY."""
        if self._child_pid is not None:
            try:
                os.kill(self._child_pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            else:
                # Give it a moment then force-kill.
                try:
                    pid, status = os.waitpid(self._child_pid, os.WNOHANG)
                    if pid == 0:
                        os.kill(self._child_pid, signal.SIGKILL)
                        os.waitpid(self._child_pid, 0)
                except (ProcessLookupError, ChildProcessError):
                    pass
            self._child_pid = None

        if self._master_fd is not None:
            try:
                os.close(self._master_fd)
            except OSError:
                pass
            self._master_fd = None

    @property
    def alive(self) -> bool:
        """True if the child process is still running."""
        if self._child_pid is None:
            return False
        try:
            pid, status = os.waitpid(self._child_pid, os.WNOHANG)
            if pid == 0:
                return True
            # Child exited.
            self._child_pid = None
            return False
        except ChildProcessError:
            self._child_pid = None
            return False

    @property
    def master_fd(self) -> int | None:
        """The master file descriptor, or None if not started."""
        return self._master_fd

    def run_loop(self, on_output: Callable[[bytes], None]) -> None:
        """Read loop: continuously reads PTY output and calls *on_output*.

        Blocks until the child process exits or the PTY is closed.
        """
        while self.alive:
            data = self.read(timeout=0.05)
            if data:
                on_output(data)
        # Drain any remaining output after child exits.
        while True:
            data = self.read(timeout=0.01)
            if not data:
                break
            on_output(data)


def build_claude_cmd(
    claude_bin: str,
    *,
    model: str = "",
    bypass_permissions: bool = False,
    resume: str = "",
    extra_args: list[str] | None = None,
) -> list[str]:
    """Build the command list for spawning interactive Claude Code.

    This spawns ``claude`` (NOT ``claude -p``), so it runs as an interactive
    terminal application inside the PTY.
    """
    cmd = [claude_bin]
    if model:
        cmd.extend(["--model", model])
    if bypass_permissions:
        cmd.append("--dangerously-skip-permissions")
    if resume:
        cmd.extend(["--resume", resume])
    if extra_args:
        cmd.extend(extra_args)
    return cmd
