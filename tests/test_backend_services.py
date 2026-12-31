"""Cross-layer checks for isolated engines, ordered pages and concurrent reads."""

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from database.search import SearchRepository
from database.statistics import db_count_documents
from hybrid import core


class RepositoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_cross_source_page_preserves_order_and_reads_only_intersections(self):
        calls = []
        ready = asyncio.Event()

        async def read(col, offset, size):
            calls.append((col, offset, size))
            if len(calls) == 2:
                ready.set()
            await asyncio.wait_for(ready.wait(), 1)
            return [col] * size

        repo = SearchRepository({"primary": "P", "cloud": "C", "archive": "A"}, SimpleNamespace(read=read))
        counts = {"primary": 4, "cloud": 8, "archive": 2}
        output = {}
        result = await repo.counted(3, 4, counts, output)
        self.assertEqual(result, (["P", "C", "C", "C"], 7, 14, "All"))
        self.assertCountEqual(calls, [("P", 3, 1), ("C", 0, 3)])
        self.assertEqual(counts, output)

    async def test_cache_does_not_survive_concurrent_indexing(self):
        def collection(n):
            return SimpleNamespace(
                estimated_document_count=AsyncMock(return_value=n), count_documents=AsyncMock(return_value=n)
            )

        store = SimpleNamespace(
            primary=collection(3),
            cloud=collection(2),
            archive=collection(1),
            _stats_cache=None,
            _recent_generation=1,
            SAVED_THUMBNAIL="saved",
            _master_col=lambda: collection(6),
        )

        async def change():
            store._recent_generation += 1
            return 3

        store.primary.estimated_document_count.side_effect = change
        result = await db_count_documents(store)
        self.assertEqual((result["total"], result["master"], result["total_thumb"]), (6, 6, 6))
        self.assertIsNone(store._stats_cache)


class WindowTests(unittest.TestCase):
    def engines(self):
        from web.utils import stream_window

        return [stream_window, core] if core else [stream_window]

    def test_seek_cancels_every_speculative_read(self):
        for engine in self.engines():
            window = engine.Stream(2**33, 1, 3, 100000, 4, 2)
            submit = Mock(side_effect=lambda offset, size: Mock())
            window.fill(submit)
            self.assertEqual(submit.call_count, 2)
            window.take()
            self.assertEqual(window.accept(b"abcd"), b"bcd")
            window.fill(submit)
            tasks = window.close()
            self.assertEqual(len(tasks), 2)
            for task in tasks:
                task.cancel.assert_called_once()
            window.fill(submit)
            self.assertIsNone(window.take())
            self.assertEqual(submit.call_count, 3)

    def test_rejects_short_read_in_middle(self):
        for engine in self.engines():
            window = engine.Stream(0, 0, 1, 3, 4, 1)
            window.fill(Mock())
            window.take()
            with self.assertRaises(RuntimeError):
                window.accept(b"x")

    def test_cache_is_scoped_to_authorized_file_object(self):
        for engine in self.engines():
            pool = engine.ReadPool()
            a, b = object(), object()
            task = object()
            submit = Mock(return_value=task)
            self.assertEqual(pool.acquire(a, 0, 4, submit), (None, task))
            pool.release(a, 0, 4, b"test")
            self.assertEqual(pool.acquire(a, 0, 4, submit), (b"test", None))
            self.assertEqual(pool.acquire(b, 0, 4, submit), (None, task))
            pool.release(b, 0, 4, None)
            self.assertEqual(submit.call_count, 2)
            self.assertEqual(len(pool), 0)

    def test_concurrent_flood_deadlines_never_shorten(self):
        for engine in self.engines():
            policy = engine.FetchPolicy()
            self.assertEqual(policy.retry(10, 1, True, 12), 0)
            self.assertEqual(policy.retry(11, 1, True, 1), 0)
            self.assertEqual(policy.remaining(12), 10.5)
            self.assertIsNone(policy.retry(12, 2, True, None))
            self.assertIsNone(policy.retry(12, 1, False, 22))
            self.assertEqual(policy.remaining(12), 22.5)
            self.assertEqual(policy.retry(40, 1, False, None), 0.4)
            self.assertIsNone(policy.retry(40, 4, False, None))
