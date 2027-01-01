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
from pyrogram.errors import FileReferenceExpired
from pyrogram.file_id import FileId, FileType
from pymongo.errors import OperationFailure

import stream_security
from info import positive_setting
from database import ia_filterdb as db
from web import search_api as api, stream_routes as routes
from web.utils import media_info, render_template
from web.utils.custom_dl import TGCustomYield, range_blocks


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_letter_titles_and_exhausted_pages(self):
        store = AsyncMongoMockClient().library
        await store.Master.insert_many([{"_id": "a", "file_name": "Up.2009"},
                                        {"_id": "b", "file_name": "Uptown"}])
        await store.groups.insert_one({"_id": "1", "name": "Up (2009)"})
        api._invalidate_search_caches()
        self.addCleanup(api._invalidate_search_caches)
        with (patch.object(db, "groups", store.groups), patch.object(api, "groups", store.groups),
              patch.object(db, "actors", store.actors), patch.dict(db.FILE_COLLECTIONS, master=store.Master)):
            docs, _, total, _ = await db.get_search_results(" Up ", 10, collection_type="master")
            self.assertEqual(([d["_id"] for d in docs], total), (["a"], 1))
            docs, _, total, _ = await db.get_search_results("Up", 10, offset=10, collection_type="master")
            self.assertEqual((docs, total), ([], 1))
            groups, _ = await api._group_records_page("Up", 0, 10)
            self.assertEqual([g["_id"] for g in groups], ["1"])
            with self.assertRaises(ValueError):
                await db.preview_source_delete("Up", "all")

    async def test_group_aliases_and_literal_hits_share_an_ordered_plan(self):
        store = AsyncMongoMockClient().library
        await store.groups.insert_many([{"_id": "a", "name": "Alias Movie", "created_at": 1},
                                        {"_id": "b", "actors": ["Alex"], "created_at": 2}])
        await store.actors.insert_one({"name": "Alex", "tags": ["Alias", "Nickname"]})
        api._invalidate_search_caches()
        self.addCleanup(api._invalidate_search_caches)
        with (patch.object(db, "groups", store.groups), patch.object(api, "groups", store.groups),
              patch.object(db, "actors", store.actors), patch.object(store.groups, "find", wraps=store.groups.find) as read):
            first = []
            plan = await api._group_records_query("Alias", first, 1)
            self.assertFalse(first)
            for n, expected in enumerate(("b", "a")):
                rows, more = await api._group_records_page("Alias", n, 1)
                self.assertEqual(([d["_id"] for d in rows], more), ([expected], n == 0))
            before = read.call_count
            self.assertIs(await api._group_records_query("alias"), plan)
            self.assertEqual(read.call_count, before)
            self.assertEqual((await api._group_records_query("Nickname"))[0], {"_id": {"$in": ["b"]}})
            await store.actors.delete_many({})
            db.invalidate_group_tag_cache()
            rows, more = await api._group_records_page("Alias", 0, 1)
            self.assertEqual(([d["_id"] for d in rows], more), (["a"], False))

    async def test_only_unknown_group_members_need_a_presence_read(self):
        groups = AsyncMongoMockClient().library.groups
        await groups.insert_many([{"file_ids": ["a", "b", "c"]}, {"file_ids": ["d", "e"]}])
        with (patch.object(api, "groups", groups),
              patch.object(db, "lookup_file_documents", AsyncMock(return_value={})) as lookup):
            self.assertEqual(await api._saved_member_ids(["a", "b"]), {"a", "b", "c"})
            lookup.assert_not_awaited()
            self.assertEqual(await api._saved_member_ids(["d"]), set())
            self.assertEqual(lookup.await_args.args[0], {"e"})

    def test_invalidation_evicts_only_the_changed_file_and_its_revisions(self):
        self.addCleanup(api.thumb_cache.clear)
        api.thumb_cache.clear()
        for key in ("primary:f1", "master:f1:v2", "cloud:f1:v3", "primary:f10:v1", "g:f1:v1"):
            api.thumb_cache[key] = "NO_THUMB"
        api._invalidate_file_caches("f1")
        self.assertEqual(set(api.thumb_cache.keys()), {"primary:f10:v1", "g:f1:v1"})

    def test_incomplete_metadata_and_reserved_characters(self):
        card, = api._build_results_list([{"_id": "a", "file_name": None, "file_size": "?", "file_ref": "x+y&z"}], "tg")
        self.assertEqual(card["name"], "Unknown File")
        self.assertEqual(card["watch"], "/setup_stream?file_id=x%2By%26z&mode=watch")

    async def test_group_cursor_merges_concurrent_searches_without_loading_all_variants(self):
        store = AsyncMongoMockClient().library
        await store.groups.insert_many([{"_id": "g1", "name": "Example", "files": [{"id": "a"}]},
                                        {"_id": "g2", "group_type": "series", "file_ids": ["b", "c"]}])
        api._invalidate_search_caches()
        self.addCleanup(api._invalidate_search_caches)
        files = AsyncMock(return_value=([{"group_id": "g2"}, {"group_id": "g1"}], "", 2, "All"))
        with (patch.object(db, "groups", store.groups), patch.object(db, "actors", store.actors),
              patch.object(api, "get_search_results", files)):
            hits = await asyncio.gather(*(api._group_hits("Example") for _ in range(5)))
            self.assertEqual(hits, [[{"_id": "g1"}, {"_id": "g2", "group_type": "series"}]] * 5)
            files.assert_awaited_once()
            self.assertFalse(api._group_reads)
            self.assertEqual((await db.get_groups_by_ids(["g2"]))[0]["file_ids"], ["b", "c"])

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

    async def test_simultaneous_group_lookups_share_reads_and_return_independent_lists(self):
        groups = AsyncMongoMockClient().library.groups
        await groups.insert_one({"_id": "7"})
        db.invalidate_group_tag_cache()
        self.addCleanup(db.invalidate_group_tag_cache)
        with patch.object(db, "groups", groups), patch.object(groups, "find", wraps=groups.find) as find:
            matches = await asyncio.gather(*(db.group_tag_gids("#7") for _ in range(8)))
            self.assertEqual(find.call_count, 1)
            matches[0].clear()
            self.assertEqual(matches[1:], [["7"]] * 7)
            self.assertEqual(await db.group_tag_gids("#7"), ["7"])
        self.assertFalse(db._group_tag_reads)

    async def test_short_bot_search_has_exact_count_without_another_read(self):
        col = AsyncMongoMockClient().library.Master
        await col.insert_many([{"_id": str(i), "file_name": "Movie"} for i in range(3)])
        with (patch.object(db, "group_tag_gids", AsyncMock(return_value=[])),
              patch.object(db, "build_query_filter", return_value=({"file_name": "Movie"}, False)),
              patch.object(col, "count_documents", wraps=col.count_documents) as count):
            self.assertEqual((await db._search(col, "Movie", None, 0, 4))[1], 3)
            self.assertEqual((await db._search(col, "Movie", None, 2, 2))[1], 3)
            count.assert_not_awaited()
            self.assertEqual((await db._search(col, "Movie", None, 0, 2))[1], 3)
            count.assert_awaited_once()

    async def test_missing_index_fallback_is_identical_for_web_and_bot(self):
        col = AsyncMongoMockClient().library.Master
        await col.insert_many([{"_id": "a", "file_name": "Film"},
                               {"_id": "b", "file_name": "Other", "group_id": "9"}])
        find = col.find

        def without_index(query, projection):
            if "$text" in str(query):
                raise OperationFailure("index not ready", code=27)
            return find(query, projection)

        with (patch.object(db, "group_tag_gids", AsyncMock(return_value=["9"])),
              patch.object(col, "find", side_effect=without_index),
              patch.dict(api.FILE_COLLECTIONS, master=col),
              patch.dict(db.FILE_COLLECTIONS, master=col)):
            web_rows, nxt = await api._ordered_file_page("Film", "all", 0, 24)
            bot_rows, bot_nxt, count, _ = await db.get_search_results("Film", 24, collection_type="all")
            self.assertEqual([d["_id"] for d in web_rows], ["b", "a"])
            self.assertEqual((web_rows, nxt, count), (bot_rows, bot_nxt, 2))

    async def test_outages_do_not_retry_as_collection_scans(self):
        col = AsyncMongoMockClient().library.Master
        with (patch.object(db, "group_tag_gids", AsyncMock(return_value=[])),
              patch.dict(api.FILE_COLLECTIONS, master=col),
              patch.object(col, "find", side_effect=OperationFailure("offline", code=91)) as read):
            with self.assertRaises(OperationFailure):
                await api._ordered_file_page("Film", "all", 0, 24)
            read.assert_called_once()

    async def test_later_pages_share_only_simultaneous_reads(self):
        with patch.object(api, "_collection_results_page", AsyncMock(return_value=([], ""))) as build:
            args = ("Film", "all", "g1_cursor", 24, "tg", False)
            await asyncio.gather(*(api._catalog_page(*args) for _ in range(8)))
            self.assertEqual(build.await_count, 1)
            await api._catalog_page(*args)
            self.assertEqual(build.await_count, 2)
            self.assertFalse(api._master_pending)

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

    def test_stream_limits_survive_bad_overrides_and_bound_prefetch(self):
        for override, expected in (("", 2), ("invalid", 2), ("-1", 1), ("4", 4), ("5000", 8)):
            with patch.dict(os.environ, STREAM_PREFETCH=override):
                self.assertEqual(positive_setting("STREAM_PREFETCH", 2, maximum=8), expected)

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

    async def test_seek_joins_a_covering_read_even_when_first_reader_disconnects(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def fetch(*args):
            started.set()
            await release.wait()
            return b"A" * 4096 + b"B" * 4096

        read = self.reader._read_chunk
        with patch.object(self.reader, "_get_chunk", side_effect=fetch) as download:
            owner = asyncio.create_task(read(self.props, None, None, 0, 8192, 8192))
            await started.wait()
            seek = asyncio.create_task(read(self.props, None, None, 4096, 4096, 8192))
            await asyncio.sleep(0)
            owner.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await owner
            release.set()
            self.assertEqual(await seek, b"B" * 4096)
            download.assert_awaited_once()
            self.assertFalse(self.reader._chunk_reads)

    def test_variable_blocks_cover_seeks_exactly_and_never_cross_a_mib(self):
        mib = 1024**2
        for start in (0, 1, 4095, mib // 2 + 1, mib - 2, 2**32 + 3):
            for length in (1, 2, 4095, 4096, mib - 1, mib, 3 * mib + 1):
                pos = start
                for offset, limit, begin, end in range_blocks(start, length):
                    self.assertEqual(offset % limit, 0)
                    self.assertEqual(mib % limit, 0)
                    self.assertTrue(4096 <= limit <= mib)
                    self.assertEqual(offset + begin, pos)
                    self.assertTrue(0 <= begin < end <= limit)
                    pos = offset + end
                self.assertEqual(pos, start + length)
        blocks = list(range_blocks(0, 3 * mib + 1))
        self.assertEqual([b[1] for b in blocks[:4]], [mib // 4, mib // 4, mib // 2, mib])
        self.assertEqual(blocks[-1][1], 4096)
        self.assertEqual(list(range_blocks(mib - 2, 10))[0][1], 4096)

    async def test_nested_seek_and_eof_reuse_only_complete_blocks(self):
        read = self.reader._read_chunk
        data = bytes(range(256)) * 32
        with patch.object(self.reader, "_get_chunk", AsyncMock(side_effect=[data, b"end", b"a", b"b"])) as fetch:
            await read(self.props, None, None, 0, 8192, 8195)
            self.assertEqual(await read(self.props, None, None, 4096, 4096, 8195), data[4096:])
            await read(self.props, None, None, 8192, 8192, 8195)
            self.assertEqual(await read(self.props, None, None, 8192, 4096, 8195), b"end")
            self.assertEqual(fetch.await_count, 2)
            other = FileId(file_type=FileType.DOCUMENT, dc_id=2, media_id=5, access_hash=22)
            self.assertEqual(await read(other, None, None, 0, 4096, 8195), b"a")
            self.assertEqual(await read(other, None, None, 0, 4096, 8195), b"b")
            self.assertEqual(fetch.await_count, 4)

    async def test_setup_coalesces_references_without_reusing_stale_metadata(self):
        bot = AsyncMock()
        bot.send_cached_media.return_value.id = 79
        with (patch.object(api.temp, "BOT", bot), patch.object(api, "prime_media_info"),
              patch.object(api, "_stream_reference", AsyncMock(return_value="ref")) as resolve,
              patch.object(api.db, "track_video_play", AsyncMock()) as play,
              patch.object(api.db, "add_to_delete_queue", AsyncMock())):
            urls = await asyncio.gather(*(api._tunnel_stream("file", "inline") for _ in range(8)))
            self.assertEqual(len(set(urls)), 1)
            self.assertEqual(play.await_count, 8)
            resolve.assert_awaited_once()
            bot.send_cached_media.assert_awaited_once()
            resolve.return_value = "changed"
            await api._tunnel_stream("file", "inline")
            self.assertEqual(bot.send_cached_media.await_count, 2)
        self.assertFalse(api._stream_lookups)

    async def test_expired_reference_resumes_after_last_delivered_byte(self):
        size = 1024**2 + 7
        def info(reference):
            props = FileId(file_type=FileType.DOCUMENT, dc_id=2, media_id=5, access_hash=21,
                           file_reference=reference)
            return SimpleNamespace(file_size=size, file_name="movie.mp4", file_id_obj=props,
                                   mime_type="application/octet-stream", is_video=False)
        old, new = info(b"old"), info(b"new")
        first = 512 * 1024
        data = bytes(range(251)) * (size // 251 + 1)
        reads = []

        async def fetch(ms, loc, offset, limit):
            reads.append((loc.file_reference, offset))
            if loc.file_reference == b"old" and offset:
                raise FileReferenceExpired()
            return data[offset:min(size, offset + limit)]

        app = web.Application()
        app.add_routes(routes.routes)
        with (patch.object(routes, "get_media_info", AsyncMock(side_effect=[old, new])) as lookup,
              patch.object(routes, "_schedule_trim"),
              patch.object(TGCustomYield, "generate_media_session", AsyncMock()),
              patch.object(TGCustomYield, "_get_chunk", side_effect=fetch)):
            async with TestClient(TestServer(app)) as client:
                response = await client.get("/download/74?" + stream_security.sign_params(74, 60))
                self.assertEqual(response.status, 200)
                self.assertEqual(response.headers["Content-Type"], "video/mp4")
                self.assertEqual(await response.read(), data[:size])
            self.assertEqual(lookup.await_count, 2)
            self.assertIn((b"new", first), reads)
            self.assertNotIn((b"new", 0), reads)
            self.assertFalse(self.reader._chunk_reads)

    async def test_video_documents_use_same_mime_in_watch_and_download(self):
        info = SimpleNamespace(file_name="film.mp4", mime_type="application/octet-stream", is_video=False)
        with patch.object(render_template, "get_media_info", AsyncMock(return_value=info)):
            watch = await render_template.media_watch(73)
        self.assertIn("inlinePlayerVideo", watch)
        self.assertEqual(media_info.media_mime(info), "video/mp4")

    async def test_watch_notices_share_theme_and_never_start_the_player(self):
        document = SimpleNamespace(file_name="notes.pdf", mime_type="application/pdf", is_video=False)
        with patch.object(render_template, "get_media_info", AsyncMock(side_effect=[None, document])):
            missing = await render_template.media_watch(73)
            unsupported = await render_template.media_watch(74, "e=1&s=test", public=True)
        self.assertIn("File not found", missing)
        self.assertNotIn("Download Direct", missing)
        self.assertIn("share/download/74?e=1&amp;s=test", unsupported)
        for page in (missing, unsupported):
            self.assertIn('class="watch-notice"', page)
            self.assertIn('toggleThemeFixed', page)
            self.assertNotIn('inlinePlayerInitWatch(', page)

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
