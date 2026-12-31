"""Exercise real paging and HTTP range paths without contacting external services."""
import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

for key, value in {
    "API_ID": "1", "API_HASH": "test", "BOT_TOKEN": "1:test", "ADMINS": "1",
    "LOG_CHANNEL": "-1001", "BIN_CHANNEL": "-1002",
    "DATABASE_URL": "mongodb://localhost:27017", "URL": "https://example.com",
}.items():
    os.environ.setdefault(key, value)

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from mongomock_motor import AsyncMongoMockClient
from pyrogram.file_id import FileId, FileType
from pymongo.errors import OperationFailure

import stream_security
from database import ia_filterdb as db
from web import search_api as api, stream_routes as routes
from web.utils.custom_dl import TGCustomYield


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_numbers_are_batched_and_ordered(self):
        groups = AsyncMongoMockClient().library.groups
        await groups.insert_many([{"_id": "7"}, {"_id": "alpha", "num": 8}, {"_id": "8"}])
        db.invalidate_group_tag_cache()
        self.addCleanup(db.invalidate_group_tag_cache)
        with patch.object(db, "groups", groups), patch.object(groups, "find", wraps=groups.find) as read:
            self.assertEqual(await db.group_tag_gids("#8, #7; #8 #9"), ["alpha", "7"])
            self.assertEqual(read.call_count, 1)
            self.assertEqual(await db.group_tag_gids("#8, #7; #8 #9"), ["alpha", "7"])
            self.assertEqual(read.call_count, 1)

    async def test_missing_text_index_preserves_tag_and_group_filters(self):
        col = AsyncMongoMockClient().library.Primary
        await col.insert_many([{"_id": "a", "file_name": "Sample", "group_id": "1"},
                               {"_id": "b", "file_name": "Other", "group_id": "2"},
                               {"_id": "c", "file_name": "Sample"}])
        find = col.find

        def unavailable(query, projection):
            if "$text" in str(query):
                raise OperationFailure("missing text index", code=27)
            return find(query, projection)

        with patch.object(col, "find", side_effect=unavailable), \
                patch.object(db, "group_tag_gids", AsyncMock(return_value=["2"])):
            docs, count = await db._search(col, "Sample", db._build_regex("Sample"), 0, 20,
                                           grouped_only=True)
            self.assertEqual([d["_id"] for d in docs], ["b", "a"])
            self.assertEqual(count, 2)

    async def test_invalidated_tag_lookup_cannot_repopulate_cache(self):
        async def rows():
            db.invalidate_group_tag_cache()
            yield {"_id": "42"}
        with patch.object(db, "groups", SimpleNamespace(find=lambda *_: rows())):
            self.assertEqual(await db.group_tag_gids("#42"), ["42"])
        self.assertFalse(db._GROUP_TAG_CACHE)

    async def test_identical_reads_share_work_until_library_changes(self):
        ready = asyncio.Event()
        release = asyncio.Event()

        async def lookup(*args):
            ready.set()
            await release.wait()
            return [], ""

        with patch.object(api, "_fetch_page", side_effect=lookup) as read:
            def request():
                return asyncio.create_task(api._shared_file_page("Example", "all", 0, 21))
            readers = [request() for _ in range(10)]
            await ready.wait()
            self.assertEqual(read.await_count, 1)
            readers[0].cancel()
            db.invalidate_recent()
            readers.append(request())
            release.set()
            results = await asyncio.gather(*readers, return_exceptions=True)
            self.assertIsInstance(results[0], asyncio.CancelledError)
            self.assertEqual(results[1:], [([], "")] * 10)
            self.assertEqual(read.await_count, 2)
            self.assertFalse(api._file_reads)


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.props = FileId(file_type=FileType.DOCUMENT, dc_id=2, media_id=5, access_hash=21)
        self.reader = TGCustomYield()
        self.addCleanup(TGCustomYield._recent_chunks.clear)
        self.addCleanup(TGCustomYield._session_locks.clear)

    async def test_warming_session_is_not_used_before_authorization(self):
        ready = asyncio.Event()
        release = asyncio.Event()
        session = object()

        async def connect(dc, is_media):
            bot.media_sessions[dc] = session
            ready.set()
            await release.wait()
            return session

        bot = SimpleNamespace(media_sessions={}, get_session=connect)
        warm = asyncio.create_task(self.reader.generate_media_session(bot, self.props))
        await ready.wait()
        download = asyncio.create_task(self.reader.generate_media_session(bot, self.props))
        await asyncio.sleep(0)
        self.assertFalse(download.done())
        release.set()
        self.assertEqual(await asyncio.gather(warm, download), [session, session])

    async def test_failed_warmup_is_retried_instead_of_returning_broken_session(self):
        failed = SimpleNamespace(stop=AsyncMock())

        async def connect(dc, is_media):
            bot.media_sessions[dc] = failed
            raise ConnectionError("offline")

        bot = SimpleNamespace(media_sessions={}, get_session=connect)
        with self.assertRaises(ConnectionError):
            await self.reader.generate_media_session(bot, self.props)
        failed.stop.assert_awaited_once()
        self.assertFalse(bot.media_sessions)
        ready = object()
        bot.get_session = AsyncMock(return_value=ready)
        self.assertIs(await self.reader.generate_media_session(bot, self.props), ready)

    async def test_chunk_sharing_cancellation_and_retry(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def fetch(*args):
            started.set()
            await release.wait()
            return b"data"

        with patch.object(self.reader, "_get_chunk", side_effect=fetch) as read:
            def request(offset=0):
                return asyncio.create_task(self.reader._read_chunk(self.props, None, None, offset, 4))
            a, b = request(), request()
            await started.wait()
            a.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await a
            release.set()
            self.assertEqual(await b, b"data")
            self.assertEqual(await request(), b"data")
            self.assertEqual(read.await_count, 1)
            release.clear()
            started.clear()
            c = request(4)
            await started.wait()
            c.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await c
            self.assertFalse(self.reader._chunk_reads)
            release.set()
            self.assertEqual(await request(4), b"data")
            self.assertEqual(read.await_count, 3)

    async def test_large_file_ranges_content_and_cleanup(self):
        size = 5 * 1024**3 + 511
        info = SimpleNamespace(file_size=size, file_name="video.mp4", mime_type="video/mp4",
                               file_id_obj=self.props)
        pattern = bytes(range(251))

        def data(start, length):
            shift = start % len(pattern)
            return (pattern * (length // len(pattern) + 2))[shift:shift + length]

        async def fetch(ms, loc, offset, limit):
            self.assertEqual(offset % limit, 0)
            self.assertLessEqual(limit, 1024**2)
            return data(offset, min(limit, size - offset))

        app = web.Application()
        app.add_routes(routes.routes)
        url = "/download/72?" + stream_security.sign_params(72, 60)
        with patch.object(routes, "get_media_info", AsyncMock(return_value=info)), \
                patch.object(routes, "_schedule_trim"), \
                patch.object(TGCustomYield, "generate_media_session", AsyncMock()), \
                patch.object(TGCustomYield, "_get_chunk", side_effect=fetch) as read:
            async with TestClient(TestServer(app)) as client:
                for header in ("bytes=--2", "bytes=-0", "bytes=8-3", f"bytes={size}-", "bytes=bad"):
                    response = await client.get(url, headers={"Range": header})
                    self.assertEqual(response.status, 416)
                self.assertEqual(read.await_count, 0)
                for start, end in [(0, 1), (4095, 4097), (2**32 - 33, 2**32 + 2**20 + 55),
                                   (size - 2000, size - 1)]:
                    header = "bytes=-2000" if end == size - 1 else f"Bytes={start}-{end}"
                    response = await client.get(url, headers={"Range": header})
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.headers["Content-Range"], f"bytes {start}-{end}/{size}")
                    self.assertEqual(await response.read(), data(start, end - start + 1))
            self.assertFalse(self.reader._chunk_reads)
            self.assertFalse(routes._ACTIVE_BY_IP)
            self.assertFalse(routes._ACTIVE_STREAMS)
