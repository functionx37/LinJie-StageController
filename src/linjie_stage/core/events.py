"""界面只依赖这里的事件，不依赖 NoneBot 或 QQ SDK。"""

import asyncio
import time
from contextlib import contextmanager
from uuid import uuid4


class EventHub:
    def __init__(self, queue_size: int = 256):
        self.instance_id = uuid4().hex
        self.sequence = 0
        self.queue_size = queue_size
        self._subscribers: set[asyncio.Queue] = set()

    def envelope(self, event_type: str, payload: dict) -> dict:
        return {
            "version": 1,
            "instance_id": self.instance_id,
            "sequence": self.sequence,
            "type": event_type,
            "timestamp": int(time.time() * 1000),
            "payload": payload,
        }

    def publish(self, event_type: str, payload: dict) -> None:
        self.sequence += 1
        event = self.envelope(event_type, payload)
        for queue in tuple(self._subscribers):
            if queue.full():
                # 不丢掉关键开奖事件后继续发送旧数据；要求慢消费者重新取完整快照。
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(None)
                self._subscribers.discard(queue)
            else:
                queue.put_nowait(event)

    @contextmanager
    def subscribe(self):
        queue = asyncio.Queue(maxsize=self.queue_size)
        self._subscribers.add(queue)
        try:
            yield queue
        finally:
            self._subscribers.discard(queue)
