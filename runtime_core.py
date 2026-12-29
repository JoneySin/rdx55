"""Async jobs shared by the bot and the HTTP services."""
import asyncio
from collections.abc import Awaitable, Callable, Hashable
from typing import TypeVar

T = TypeVar("T")


class SharedJobs:
    """Run one producer per key. A disconnected waiter cannot cancel other readers."""

    def __init__(self):
        self._pending = {}

    def __len__(self):
        return len(self._pending)

    async def join(self, key: Hashable, produce: Callable[[], Awaitable[T]]) -> tuple[T, bool]:
        task = self._pending.get(key)
        owner = task is None or task.done()
        if owner:
            task = asyncio.create_task(produce())
            self._pending[key] = task

            def release(done):
                if self._pending.get(key) is done:
                    del self._pending[key]
                # All consumers may have left before the producer failed.
                if not done.cancelled():
                    done.exception()

            task.add_done_callback(release)
        return await asyncio.shield(task), owner

    async def read(self, key: Hashable, produce: Callable[[], Awaitable[T]]) -> T:
        value, _ = await self.join(key, produce)
        return value

    async def close(self):
        await cancel_tasks(*tuple(self._pending.values()))


async def cancel_tasks(*tasks):
    pending = [task for task in tasks if task is not None]
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
