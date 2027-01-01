"""Coalesce identical in-flight operations on the application event loop."""
import asyncio


def shared_task(pending, key, operation, *args):
    """Return a task and whether this caller started it. Keep no finished results."""
    task = pending.get(key)
    if task is not None and not task.done():
        return task, False

    task = asyncio.create_task(operation(*args))
    pending[key] = task

    def finished(done):
        # A new request may already have replaced this completed task.
        if pending.get(key) is done:
            pending.pop(key, None)
        if not done.cancelled():
            done.exception()

    task.add_done_callback(finished)
    return task, True


async def shared_read(pending, key, operation, *args, cancel_when_idle=False):
    """Keep shared work alive for other readers, dropping abandoned prefetches."""
    task, _ = shared_task(pending, key, operation, *args)
    if not cancel_when_idle:
        return await asyncio.shield(task)
    task.readers = getattr(task, "readers", 0) + 1
    try:
        return await asyncio.shield(task)
    finally:
        task.readers -= 1
        if not task.readers and not task.done():
            if pending.get(key) is task:
                pending.pop(key)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
