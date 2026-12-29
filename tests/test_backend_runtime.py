import os
import unittest
from unittest.mock import AsyncMock

for key, value in {
    'API_ID': '1', 'API_HASH': 'test', 'BOT_TOKEN': '1:test', 'ADMINS': '1',
    'LOG_CHANNEL': '-1001', 'BIN_CHANNEL': '-1002',
    'DATABASE_URL': 'mongodb://localhost:27017', 'URL': 'https://example.com',
}.items():
    os.environ.setdefault(key, value)

import asyncio
from runtime_core import SharedJobs
from web import create_app
from web.transfer import ByteRange, transmit


class BackendTests(unittest.IsolatedAsyncioTestCase):
    async def test_disconnect_leaves_other_reader(self):
        jobs = SharedJobs()
        event = asyncio.Event()
        fetch = AsyncMock(side_effect=event.wait)
        first, second = [asyncio.create_task(jobs.read('a', fetch)) for _ in range(2)]
        await asyncio.sleep(0)
        first.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await first
        event.set()
        self.assertTrue(await second)
        fetch.assert_awaited_once()
        self.assertEqual(len(jobs), 0)

    async def test_retry_failed_read(self):
        jobs = SharedJobs()
        fetch = AsyncMock(side_effect=[ValueError, 42])
        with self.assertRaises(ValueError):
            await jobs.read(1, fetch)
        self.assertEqual(await jobs.read(1, fetch), 42)

    async def test_shutdown(self):
        jobs = SharedJobs()
        waiter = asyncio.create_task(jobs.read(1, asyncio.Event().wait))
        await asyncio.sleep(0)
        await jobs.close()
        with self.assertRaises(asyncio.CancelledError):
            await waiter
        self.assertFalse(jobs)

    def test_large_seek(self):
        size = 5 << 30
        for start, end in [(0, 1), (1048567, 1048593), (2**32+97, 2**32+3145861), (size-5000, size-1)]:
            span = ByteRange.parse(f'bytes={start}-{end}', size)
            base, skip, last, count, block = span.chunks()
            self.assertEqual(base + skip, start)
            self.assertEqual(base + (count-1)*block + last, end+1)
        self.assertEqual(ByteRange.parse('bytes=-5000', size), span)
        self.assertIsNone(ByteRange.parse(f'bytes={size}-', size))

    async def test_length_guard(self):
        async def body():
            yield b'abc'
        for expected in (2, 4):
            response = AsyncMock()
            with self.assertRaises(RuntimeError):
                await transmit(response, body(), expected)
            response.write_eof.assert_not_called()

    def test_independent_apps(self):
        apps = [create_app(), create_app()]
        self.assertIsNot(apps[0].router, apps[1].router)
        routes = [[(r.method, r.resource.canonical) for r in app.router.routes()] for app in apps]
        self.assertEqual(*routes)
