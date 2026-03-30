from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from dataclasses import dataclass
from typing import AsyncIterator

from .config import ClaudeConfig


# -- Stream event types -------------------------------------------------------

@dataclass
class InitEvent:
    session_id: str
    model: str


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolUseStart:
    tool_name: str


@dataclass
class TurnComplete:
    result_text: str
    cost_usd: float
    duration_ms: int


StreamEvent = InitEvent | TextDelta | ToolUseStart | TurnComplete


# -- Subprocess manager --------------------------------------------------------

class ClaudeProcess:
    def __init__(self, config: ClaudeConfig) -> None:
        self.config = config
        self.session_id: str = str(uuid.uuid4())
        self._proc: asyncio.subprocess.Process | None = None
        self._started = False

    async def start(self) -> None:
        claude_bin = shutil.which("claude")
        if not claude_bin:
            raise FileNotFoundError("'claude' not found on PATH")

        cmd = [
            claude_bin, "-p",
            "--verbose",
            "--output-format", "stream-json",
            "--input-format", "stream-json",
            "--include-partial-messages",
            "--session-id", self.session_id,
        ]
        if self.config.model:
            cmd.extend(["--model", self.config.model])
        if self.config.permission_mode != "default":
            cmd.extend(["--permission-mode", self.config.permission_mode])
        for tool in self.config.allowed_tools:
            cmd.extend(["--allowedTools", tool])
        cmd.extend(self.config.extra_args)

        self._proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._started = True

    async def send_message(self, text: str) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("Claude process not started")
        payload = json.dumps({
            "type": "user",
            "message": {"role": "user", "content": text},
        })
        self._proc.stdin.write((payload + "\n").encode())
        await self._proc.stdin.drain()

    async def stream_events(self) -> AsyncIterator[StreamEvent]:
        if not self._proc or not self._proc.stdout:
            raise RuntimeError("Claude process not started")

        while True:
            line = await self._proc.stdout.readline()
            if not line:
                break
            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue

            evt = _parse_event(data)
            if evt is not None:
                yield evt
                if isinstance(evt, TurnComplete):
                    break

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def stop(self) -> None:
        if self._proc:
            if self._proc.stdin and not self._proc.stdin.is_closing():
                self._proc.stdin.close()
            try:
                self._proc.terminate()
                await asyncio.wait_for(self._proc.wait(), timeout=5)
            except (ProcessLookupError, asyncio.TimeoutError):
                self._proc.kill()
            self._proc = None


def _parse_event(data: dict) -> StreamEvent | None:
    msg_type = data.get("type")

    if msg_type == "system" and data.get("subtype") == "init":
        return InitEvent(
            session_id=data.get("session_id", ""),
            model=data.get("model", ""),
        )

    if msg_type == "stream_event":
        event = data.get("event", {})
        etype = event.get("type")

        if etype == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                return TextDelta(text=delta.get("text", ""))

        if etype == "content_block_start":
            block = event.get("content_block", {})
            if block.get("type") == "tool_use":
                return ToolUseStart(tool_name=block.get("name", "unknown"))

    if msg_type == "result":
        return TurnComplete(
            result_text=data.get("result", ""),
            cost_usd=data.get("total_cost_usd", 0.0),
            duration_ms=data.get("duration_ms", 0),
        )

    return None
