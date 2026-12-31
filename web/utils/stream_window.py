"""Portable implementation of the bounded native Telegram stream window."""

from collections import deque
import time
from lru import LRU


class Stream:
    def __init__(self, offset, first, last, parts, size, window):
        if not (
            0 < size <= 1048576
            and 0 <= first < size
            and 0 < last <= size
            and parts > 0
            and window > 0
            and (parts > 1 or first < last)
            and 0 <= offset <= offset + (parts - 1) * size < 2**64
        ):
            raise ValueError("Invalid Telegram stream bounds")
        self.pending = deque()
        self.offset, self.size = offset, size
        self.first, self.last = first, last
        self.parts, self.window = parts, min(window, 32)
        self.issued = self.delivered = 0
        self.waiting = False

    def fill(self, submit):
        while self.issued < self.parts and len(self.pending) < self.window:
            self.pending.append(submit(self.offset + self.issued * self.size, self.size))
            self.issued += 1

    def take(self):
        if self.waiting:
            raise RuntimeError("Read already pending")
        if self.pending:
            self.waiting = True
            return self.pending.popleft()

    def accept(self, data):
        if not self.waiting:
            raise RuntimeError("Unsolicited read")
        self.waiting = False
        start = self.first if not self.delivered else 0
        end = self.last if self.delivered + 1 == self.parts else self.size
        if not end <= len(data) <= self.size:
            raise RuntimeError("Incomplete stream chunk")
        self.delivered += 1
        return data[start:end]

    def close(self):
        self.issued = self.parts
        tasks = list(self.pending)
        self.pending.clear()
        for task in tasks:
            task.cancel()
        return tasks


class ReadPool:
    """Share requests between overlapping range readers on one event loop."""

    def __init__(self):
        self.blocks = LRU(8)
        self.active = {}

    def clear(self):
        self.blocks.clear()

    def __len__(self):
        return len(self.active)

    def acquire(self, owner, offset, size, submit):
        key = (id(owner), offset, size)
        cached = self.blocks.get(key)
        if cached and cached[0] > time.monotonic():
            return cached[2], None
        if key not in self.active:
            self.active[key] = [submit(), 0, owner]
        entry = self.active[key]
        entry[1] += 1
        return None, entry[0]

    def release(self, owner, offset, size, data):
        key = (id(owner), offset, size)
        entry = self.active[key]
        if data is not None and len(data) == size <= 1048576:
            self.blocks[key] = (time.monotonic() + 15, owner, data)
        entry[1] -= 1
        if entry[1]:
            return False
        del self.active[key]
        return True


class FetchPolicy:
    def __init__(self):
        self.deadline = 0.0

    def remaining(self, now):
        return max(0.0, self.deadline - now)

    def retry(self, now, attempt, invoke, flood):
        if flood is not None:
            self.deadline = max(self.deadline, now + flood + 0.5)
            if flood > 20:
                return None
        if attempt >= (2 if invoke else 4):
            return None
        return 0.0 if flood is not None else 0.4 * attempt
