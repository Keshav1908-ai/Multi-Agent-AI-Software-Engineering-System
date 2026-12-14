"""In-process publish/subscribe for live workflow updates (WebSocket fan-out)."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

logger = logging.getLogger(__name__)


class EventBus:
    def __init__(self, queue_size: int = 500):
        self._subscribers: dict[str, set[asyncio.Queue]] = defaultdict(set)
        self._queue_size = queue_size

    def subscribe(self, workflow_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=self._queue_size)
        self._subscribers[workflow_id].add(queue)
        return queue

    def unsubscribe(self, workflow_id: str, queue: asyncio.Queue) -> None:
        subs = self._subscribers.get(workflow_id)
        if subs is not None:
            subs.discard(queue)
            if not subs:
                self._subscribers.pop(workflow_id, None)

    def publish(self, workflow_id: str, message: dict[str, Any]) -> None:
        for queue in list(self._subscribers.get(workflow_id, ())):
            try:
                queue.put_nowait(message)
            except asyncio.QueueFull:
                logger.warning("dropping slow websocket subscriber", extra={"workflow": workflow_id})
                self.unsubscribe(workflow_id, queue)

    def subscriber_count(self, workflow_id: str) -> int:
        return len(self._subscribers.get(workflow_id, ()))
