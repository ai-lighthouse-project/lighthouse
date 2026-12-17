"""A live preview of the visible text in a Claude Code or Codex model response."""

import asyncio
import json
import logging
from typing import Awaitable, Callable, Optional

from lighthouse.agents.model.message_types import unmarked
from .message_markers import could_be

INTERVAL = 0.10
LIMIT = 128 * 1024


class LiveText:
    """Read the model’s SSE lines and batch the latest visible text item.

    A slow publisher never delays the harness. Complete reply parts go through the usual recorder.
    """

    def __init__(self, publish: Callable[[Optional[dict]], Awaitable[None]]):
        self.publish = publish
        self.pending = b""
        self.answer: Optional[str] = None
        self.slot: Optional[int] = None
        self.text = ""
        self.sent = False
        self.published: Optional[dict] = None
        self.task: Optional[asyncio.Task] = None

    def feed(self, chunk: bytes) -> None:
        lines = (self.pending + chunk).split(b"\n")
        self.pending = lines.pop()
        if len(self.pending) > LIMIT:
            self.pending = b""
        for line in lines:
            if not line.startswith(b"data:"):
                continue
            try:
                event = json.loads(line[5:])
            except ValueError:
                continue
            if isinstance(event, dict):
                self.event(event)

    def event(self, event: dict) -> None:
        kind = event.get("type")
        if kind in ("message_start", "response.created"):
            message = event.get("message" if kind == "message_start" else "response")
            if isinstance(message, dict) and isinstance(message.get("id"), str):
                self.answer = message["id"]
        elif kind == "content_block_start":
            block = event.get("content_block")
            if isinstance(block, dict) and block.get("type") == "text":
                self.append(event.get("index"), block.get("text"))
        elif kind == "content_block_delta":
            delta = event.get("delta")
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                self.append(event.get("index"), delta.get("text"))
        elif kind == "response.output_text.delta":
            self.append(event.get("output_index"), event.get("delta"))

    def append(self, slot, text) -> None:
        if self.answer is None or type(slot) is not int or not isinstance(text, str) or not text:
            return
        if slot != self.slot:
            self.slot, self.text = slot, ""
        if len(self.text) >= LIMIT:
            return
        self.text = (self.text + text)[:LIMIT]
        if self.task is None and self.snapshot()["text"].strip():
            self.task = asyncio.create_task(self.flush())

    def snapshot(self) -> dict:
        message_type, text = unmarked(self.text)
        if message_type is None and could_be(self.text):
            text = ""
        return {"part": f"{self.answer}:{self.slot}", "text": text, "message_type": message_type}

    async def flush(self) -> None:
        try:
            if self.sent:
                await asyncio.sleep(INTERVAL)
            current = self.snapshot()
            self.sent = True
            await self.publish(current)
            self.published = current
        except Exception:  # A lost preview must never break a model response.
            logging.getLogger(__name__).debug("Could not send a live reply update", exc_info=True)
        finally:
            self.task = None
        latest = self.snapshot()
        if current != latest and latest["text"].strip():
            self.task = asyncio.create_task(self.flush())

    async def close(self, saved: Optional[int]) -> None:
        task = self.task
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if self.sent:
            await self.publish({**self.published, "saved": saved} if saved and self.published else None)
