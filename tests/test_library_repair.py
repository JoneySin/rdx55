"""Exercise the admin menu, record-level retry state and active-file review."""
import asyncio
import io
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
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

import library_maintenance as state
from database import ia_filterdb as db
from web import recycle_routes as recycle
from utils import temp

if (Path(__file__).resolve().parents[1] / "plugins/temp/repair_library_TEMP.py").is_file():
    from plugins.temp import repair_library_TEMP as worker
else:
    worker = None


@unittest.skipIf(worker is None, "Optional repair worker removed")
class RepairTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        mongo = AsyncMongoMockClient()
        self.addCleanup(mongo.close)
        self.addCleanup(state.end_repair)
        self.cols = {name: mongo.library[name] for name in ("primary", "master")}
        self.source, self.master = self.cols.values()
        self.auth = AsyncMock(return_value=("admin", 1))
        for module, key, value in [
            (db, "FILE_COLLECTIONS", self.cols), (worker, "FILE_COLLECTIONS", self.cols),
            (worker, "groups", mongo.library.groups), (worker, "_pause", AsyncMock()),
            (worker, "ADMINS", [1]), (worker, "_menus", {}), (worker, "LOG_CHANNEL", None),
            (recycle, "get_auth", self.auth),
        ]:
            self.enterContext(patch.object(module, key, value))
        app = web.Application()
        app.add_routes(recycle.recycle_routes)
        self.api = TestClient(TestServer(app))
        await self.api.start_server()
        self.addAsyncCleanup(self.api.close)
        self.media = NS(file_id="video", thumbs=[], file_name="Example.mp4")
        self.bot = NS(send_cached_media=AsyncMock(return_value=NS(id=2, media=NS(value="video"), video=self.media)),
                      delete_messages=AsyncMock())
        self.enable_uploads()
        self.media.thumbs = [NS(file_id="fresh-telegram-thumbnail-id")]
        _, indexed, _ = db._prepare_file_fields(self.media, file_id="video")
        self.item = {db.RESOLUTION_POLICY_FIELD: indexed[db.RESOLUTION_POLICY_FIELD],
                     "_id": "video", "file_name": "Example.mp4", "file_type": "video",
                     "file_ref": "private-ref", "thumb_url": "NO_THUMB"}

    async def run_scope(self, scope):
        run = worker.RepairRun(scope=scope, status=NS(edit=AsyncMock()))
        await worker.run_repair(self.bot, run)
        self.assertNotIn("interrupted", run.status.edit.await_args.args[0].lower())
        return run

    def enable_uploads(self):
        self.bot.download_media = AsyncMock(side_effect=lambda *a, **kw: io.BytesIO(b"telegram image"))
        self.bot.send_photo = AsyncMock(return_value=NS(photo=NS(file_id="stored-photo")))

    async def test_legacy_saved_posters_require_no_reads_or_reuploads(self):
        old = {"file_type": "video", "file_name": "Movie.mp4"}
        docs = [{**old, "_id": "preview", "thumb_url": "TG_ID:preview"},
                {**old, "_id": "previous", "_resolution_policy": "repair_or_admin",
                 "thumb_url": "TG_ID:stored"},
                {**old, "_id": "v1", "thumb_url": "TG_ID:permanent", "is_thumb_permanent": True,
                 "meta": {"resolution_probe_v": 1, "w": 1280, "h": 720, "v": db.META_SCHEMA_VERSION}},
                {**old, "_id": "url", "thumb_url": "https://example.org/cover.jpg"}]
        for col in self.cols.values():
            await col.insert_many(docs)
        for doc in docs:
            self.assertEqual(db.resolution_status(doc), "legacy")
            self.assertFalse(worker._needs_resolution(doc))
            self.assertFalse(worker._needs_thumb(doc))
        run = await self.run_scope("new")
        self.assertEqual((run.total, run.pending_resolution, run.scanned), (0, 0, 0))
        self.bot.send_cached_media.assert_not_awaited()
        self.bot.send_photo.assert_not_awaited()
        for doc in docs:
            self.assertEqual(await self.master.find_one({"_id": doc["_id"]}), doc)

    async def test_legacy_missing_posters_and_explicit_probe_failures_still_get_checked(self):
        base = {"file_type": "video", "file_name": "Old.mp4", "meta": {"v": db.META_SCHEMA_VERSION}}
        missing = [None, "", "  ", "NO_THUMB", "TG_ID:", "TG_ID:NO_THUMB"]
        for i, thumb in enumerate(missing):
            doc = {**base, "_id": str(i), "thumb_url": thumb}
            self.assertEqual(db.resolution_status(doc), "pending")
            await self.source.insert_one(doc)
        failed = {**base, "_id": "failed", "thumb_url": "TG_ID:kept", state.RESOLUTION_FAILURE_FIELD: True}
        await self.source.insert_one(failed)
        self.assertEqual(db.resolution_status(failed), "failed")
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})):
            run = await self.run_scope("new")
            self.assertEqual((run.total, run.pending_resolution, run.probed), (len(missing),) * 3)
            run = await self.run_scope("failed")
            self.assertEqual((run.total, run.probed, run.thumbs), (1, 1, 0))
        fixed = await self.source.find_one({"_id": "failed"})
        self.assertEqual(db.resolution_status(fixed), "repair")
        self.assertEqual(fixed["thumb_url"], "TG_ID:kept")

    async def test_saved_poster_never_exempts_failed_or_interrupted_files(self):
        old = {"file_type": "video", "thumb_url": "TG_ID:poster", "_resolution_policy": "repair_or_admin"}
        cases = [{"_id": "interrupted", state.RETRY_FIELD: "running:old"},
                 {"_id": "thumb", state.ERROR_FIELD: {"stage": "Thumbnail upload", "reason": "Timeout"}},
                 {"_id": "resolution", state.RESOLUTION_FAILURE_FIELD: True}]
        for fields in cases:
            doc = {**old, **fields}
            self.assertEqual(db.resolution_status(doc), "failed")
            await self.source.insert_one(doc)
            await self.master.insert_one({**old, "_id": doc["_id"]})
        # A missing thumbnail on a mirror cannot bring a failure into New files.
        await self.master.update_one({"_id": "interrupted"}, {"$unset": {"thumb_url": ""}})
        self.assertEqual((await self.run_scope("new")).total, 0)
        self.bot.send_cached_media.assert_not_awaited()
        listing = await (await self.api.get("/api/failed-files")).json()
        self.assertEqual(listing["total"], 3)
        for item in listing["items"]:
            self.assertTrue(item["failures"])
            mirror = await self.master.find_one({"_id": item["id"]})
            if mirror.get("thumb_url"):
                self.assertEqual(await db.editor_verification_status(mirror, "master"), "failed")
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})):
            run = await self.run_scope("failed")
            self.assertEqual((run.total, run.pending_resolution, run.probed), (3, 3, 3))
        self.assertEqual((await (await self.api.get("/api/failed-files")).json())["total"], 0)

    async def test_existing_file_keeps_eligibility_when_indexed_into_another_source(self):
        self.cols["cloud"] = self.source.database.cloud
        await self.source.insert_one({"_id": "video", "file_type": "video", "thumb_url": "TG_ID:old"})
        with patch.object(db, "unpack_new_file_id", return_value="video"):
            self.assertEqual(await db.save_files_batch([self.media], collection_type="cloud"), (1, 0, 0))
        for col in self.cols.values():
            self.assertEqual(db.resolution_status(await col.find_one({"_id": "video"})), "legacy")
        self.assertEqual((await self.run_scope("new")).total, 0)

    async def test_reindex_preserves_old_eligibility_only_new_insert_needs_probe(self):
        await self.source.insert_one({"_id": "old", "file_type": "video", "thumb_url": "TG_ID:existing"})
        new_media = NS(**{**vars(self.media), "file_id": "new", "mime_type": "video/mp4"})
        with patch.object(db, "unpack_new_file_id", side_effect=lambda fid: fid):
            result = await db.save_files_batch([NS(file_id="old"), new_media])
        self.assertEqual(result, (1, 1, 0))
        for col in self.cols.values():
            old, new = await col.find_one({"_id": "old"}), await col.find_one({"_id": "new"})
            self.assertEqual(db.resolution_status(old), "legacy")
            self.assertEqual(db.resolution_status(new), "pending")
            self.assertTrue(new["thumb_url"].startswith("TG_ID:"))
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})) as probe:
            run = await self.run_scope("new")
            self.assertEqual((run.total, run.pending_resolution, run.probed), (1, 1, 1))
            probe.assert_awaited_once()

    async def test_eleven_indexed_videos_are_eleven_files_and_eleven_permanent_posters(self):
        docs = [{**self.item, "_id": str(i), "thumb_url": "TG_ID:temporary-" + str(i)}
                for i in range(11)]
        for col in self.cols.values():
            await col.insert_many(docs)
        with patch.object(worker, "REPAIR_PAGE_SIZE", 4), \
             patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})):
            run = await self.run_scope("new")
        self.assertEqual((run.total, run.scanned, run.meta, run.probed, run.thumbs), (11, 11, 11, 11, 11))
        self.assertIn("Initially pending: <code>11</code>", run.status.edit.await_args_list[0].args[0])
        self.assertEqual(self.bot.send_cached_media.await_count, 11)
        self.assertEqual(self.bot.send_photo.await_count, 11)
        for col in self.cols.values():
            self.assertEqual(await col.count_documents({"thumb_url": "TG_ID:stored-photo",
                                                        "is_thumb_permanent": True}), 11)
        self.assertEqual((await self.run_scope("new")).total, 0)

    async def test_failed_upload_keeps_preview_and_verified_resolution_for_retry(self):
        for col in self.cols.values():
            await col.insert_one({**self.item, "thumb_url": "TG_ID:indexed"})
        self.bot.send_photo.return_value = None
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})) as probe:
            run = await self.run_scope("new")
            self.assertEqual((run.total, run.probed, run.thumbs, run.errors), (1, 1, 0, 1))
            self.bot.send_photo.assert_awaited_once()
            for col in self.cols.values():
                doc = await col.find_one({})
                self.assertEqual(doc["thumb_url"], "TG_ID:indexed")
                self.assertEqual(doc[state.ERROR_FIELD]["stage"], "Thumbnail upload")
            self.bot.send_photo.return_value = NS(photo=NS(sizes=[NS(file_id="saved")]))
            run = await self.run_scope("failed")
            self.assertEqual((run.total, run.scanned, run.thumbs, run.errors), (1, 1, 1, 0))
            probe.assert_awaited_once()
            for col in self.cols.values():
                self.assertEqual(await col.count_documents(state.FAILED_QUERY), 0)
                self.assertEqual((await col.find_one({}))["thumb_url"], "TG_ID:saved")

    async def test_verified_video_retries_missing_preview_without_reprobing(self):
        self.media.thumbs = []
        current = {"v": db.META_SCHEMA_VERSION, "resolution_probe_v": db.RESOLUTION_PROBE_VERSION}
        for col in self.cols.values():
            await col.insert_one({**self.item, "meta": current})
        with patch.object(worker, "probe_telegram_file", AsyncMock()) as probe, \
             patch.object(worker, "video_thumbnail", AsyncMock(return_value=None)) as frame:
            run = await self.run_scope("new")
            self.assertEqual((run.total, run.scanned, run.errors, run.no_thumb), (1, 1, 1, 1))
            frame.assert_awaited_once()
            listing = await (await self.api.get("/api/failed-files")).json()
            self.assertEqual(listing["total"], 1)
            self.assertEqual(listing["items"][0]["failures"][0]["stage"], "Thumbnail")
            self.assertEqual((await self.run_scope("new")).total, 0)
            frame.return_value = b"frame"
            run = await self.run_scope("failed")
            probe.assert_not_awaited()
            self.assertEqual((run.total, run.scanned, run.thumbs, run.errors), (1, 1, 1, 0))
            self.bot.send_photo.assert_awaited_once()
        self.assertEqual((await (await self.api.get("/api/failed-files")).json())["total"], 0)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for frame extraction")
    async def test_frame_from_real_probe_bytes_without_second_download(self):
        self.media.thumbs = []
        video = await asyncio.to_thread(subprocess.check_output, [
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=8",
            "-t", "1", "-c:v", "mpeg4", "-threads", "1", "-movflags", "frag_keyframe+empty_moov",
            "-f", "mp4", "pipe:1"])
        self.media.file_size = len(video)
        await self.source.insert_one(self.item)
        photos = []

        async def save(**kwargs):
            photos.append(kwargs["photo"].getvalue())
            return NS(photo=NS(file_id="video-frame"))

        self.bot.send_photo.side_effect = save
        with patch("media_probe.fetch_file_range", AsyncMock(return_value=video)) as fetch:
            run = await self.run_scope("new")
            fetch.assert_awaited_once()
        self.assertEqual((run.probed, run.thumbs, run.errors), (1, 1, 0))
        self.assertTrue(photos[0].startswith(b"\xff\xd8"))
        self.assertEqual((await self.source.find_one({}))["thumb_url"], "TG_ID:video-frame")

    async def test_protected_posters_and_master_only_records(self):
        await self.source.insert_one({**self.item, "thumb_url": "TG_ID:preview"})
        await self.master.insert_one({**self.item, "thumb_url": "TG_ID:custom", "thumb_source": "web"})
        for key in ("is_thumb_permanent", "thumb_admin_set"):
            await self.master.insert_one({**self.item, "_id": key, "thumb_url": "TG_ID:poster", key: True})
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})):
            run = await self.run_scope("new")
        self.assertEqual((run.total, run.scanned, run.thumbs, run.kept), (3, 3, 1, 2))
        self.assertEqual((await self.master.find_one({"_id": "video"}))["thumb_url"], "TG_ID:custom")
        self.assertEqual(await self.master.count_documents({"thumb_url": "TG_ID:poster"}), 2)
        self.bot.send_photo.assert_awaited_once()

    async def test_index_hints_and_v1_markers_require_one_repair_manual_quality_does_not(self):
        _, fields, _ = db._prepare_file_fields(self.media, {"w": 320, "h": 180}, file_id="indexed")
        self.assertEqual(fields["meta"]["h"], 180)
        self.assertNotIn("resolution_probe_v", fields["meta"])
        self.assertEqual(db.resolution_status(fields), "pending")
        common = {**fields, "file_type": "video", "is_thumb_permanent": True}
        for col in self.cols.values():
            await col.insert_many([
                {**common, "_id": "indexed"},
                {**common, "_id": "old", "meta": {**fields["meta"], "resolution_probe_v": 1}},
                {**common, "_id": "stale", db.RESOLUTION_MANUAL_FIELD: True, "quality_override": " "},
                {**common, "_id": "admin", "quality_override": "1080p"},
            ])
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})) as probe:
            run = await self.run_scope("new")
            self.assertEqual((run.total, run.pending_resolution, run.probed, probe.await_count), (3, 3, 3, 3))
            self.assertEqual((await self.run_scope("new")).total, 0)
        for col in self.cols.values():
            for fid in ("indexed", "old", "stale"):
                doc = await col.find_one({"_id": fid})
                self.assertEqual(db.resolution_status(doc), "repair")
                self.assertEqual(doc["meta"]["h"], 720)
            admin = await col.find_one({"_id": "admin"})
            self.assertEqual(db.resolution_status(admin), "admin")
            self.assertNotIn("resolution_probe_v", admin["meta"])

    async def test_admin_quality_wins_while_repair_is_reading_video(self):
        async def delayed_probe(*args, **kwargs):
            await self.source.update_one({"_id": "video"}, {"$set": {"quality_override": "4K"}})
            return {"w": 1280, "h": 720}

        await self.source.insert_one({**self.item, "meta": {"w": 640, "h": 360}})
        with patch.object(worker, "probe_telegram_file", side_effect=delayed_probe):
            run = await self.run_scope("new")
        doc = await self.source.find_one({})
        self.assertEqual((run.pending_resolution, run.probed, run.errors), (1, 0, 0))
        self.assertEqual(db.resolution_status(doc), "admin")
        self.assertEqual(doc["quality_override"], "4K")
        self.assertNotIn("resolution_probe_v", doc["meta"])
        self.assertEqual(doc["meta"]["h"], 360)

    async def test_resolution_error_cannot_be_dismissed_as_verified(self):
        await self.source.insert_one({**self.item, state.RESOLUTION_FAILURE_FIELD: True})
        item, = (await (await self.api.get("/api/failed-files")).json())["items"]
        response = await self.api.post("/api/failed-files/resolve", json={
            "id": "video", "revision": item["revision"], "col": "all"})
        self.assertEqual(response.status, 409)
        self.assertEqual(db.resolution_status(await self.source.find_one({})), "failed")

    async def test_poster_repair_does_not_probe_manual_or_verified_files(self):
        await self.source.insert_many([
            {**self.item, "quality_override": "720p"},
            {**self.item, "_id": "checked", "meta": {"resolution_probe_v": db.RESOLUTION_PROBE_VERSION,
                                                      "w": 1920, "h": 1080}},
        ])
        with patch.object(worker, "should_probe_media", return_value=True), \
             patch.object(worker, "probe_telegram_file", AsyncMock()) as probe:
            run = await self.run_scope("new")
            probe.assert_not_awaited()
        self.assertEqual((run.pending_resolution, run.admin_verified, run.already_verified, run.thumbs), (0, 1, 1, 2))
        self.assertEqual((await self.source.find_one({"_id": "checked"}))["meta"]["h"], 1080)

    async def test_web_bin_message_supplies_preview_and_repair_once(self):
        from web import search_api as api
        self.media.mime_type = "video/mp4"
        self.media.duration = 75
        self.bot.send_cached_media.return_value.document = None
        for col in self.cols.values():
            await col.insert_one({**self.item, "thumb_url": ""})
        release = asyncio.Event()

        async def probe(*args, **kwargs):
            await release.wait()
            return {"w": 1280, "h": 720, "duration": 76}

        api.thumb_cache.clear()
        with patch.object(api, "FILE_COLLECTIONS", self.cols), patch.object(temp, "BOT", self.bot, create=True), \
             patch.object(api.db, "add_to_delete_queue", AsyncMock()) as cleanup, \
             patch.object(worker, "probe_telegram_file", AsyncMock(side_effect=probe)) as read:
            try:
                image = await asyncio.wait_for(api._get_or_fetch_thumb("video"), 2)
                self.assertEqual(image, b"telegram image")
                self.assertIn("video", api._preview_repairs)
            finally:
                release.set()
                await asyncio.gather(*api._preview_repairs.values())
            cleanup.assert_awaited_once()
            read.assert_awaited_once()
        self.bot.send_cached_media.assert_awaited_once()
        self.bot.download_media.assert_awaited_once()
        self.bot.send_photo.assert_awaited_once()
        self.bot.delete_messages.assert_not_awaited()
        for col in self.cols.values():
            saved = await col.find_one({})
            self.assertEqual(db.resolution_status(saved), "repair")
            self.assertEqual(saved["duration"], 76)
            self.assertTrue(saved["is_thumb_permanent"])
        self.assertEqual((await self.run_scope("new")).total, 0)
        api.thumb_cache.clear()

    async def test_web_missing_preview_falls_back_to_frame_and_clears_negative_cache(self):
        from web import search_api as api
        self.media.thumbs = []
        await self.source.insert_one(self.item)
        api.thumb_cache.clear()
        with patch.object(api, "FILE_COLLECTIONS", self.cols), patch.object(temp, "BOT", self.bot, create=True), \
             patch.object(api.db, "add_to_delete_queue", AsyncMock()), \
             patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})), \
             patch.object(worker, "video_thumbnail", AsyncMock(return_value=b"jpeg")) as frame:
            self.assertIsNone(await api._get_or_fetch_thumb("video", version="0"))
            await asyncio.gather(*api._preview_repairs.values())
            frame.assert_awaited_once()
            self.assertNotIn("primary:video:0", api.thumb_cache)
            self.assertEqual(await api._get_or_fetch_thumb("video", version="0"), b"telegram image")
        self.bot.send_cached_media.assert_awaited_once()
        self.bot.send_photo.assert_awaited_once()
        api.thumb_cache.clear()

    async def test_direct_preview_needs_no_bin_and_failed_probe_stays_failed(self):
        from web import search_api as api
        await self.source.insert_one({**self.item, "thumb_url": "TG_ID:cached"})
        api.thumb_cache.clear()
        with patch.object(api, "FILE_COLLECTIONS", self.cols), patch.object(temp, "BOT", self.bot, create=True), \
             patch.object(worker, "probe_telegram_file", AsyncMock(return_value={})) as read:
            await api._get_or_fetch_thumb("video", saved_only=True)
            read.assert_not_awaited()
            self.assertFalse(api._preview_repairs)
            self.assertEqual(await api._get_or_fetch_thumb("video"), b"telegram image")
            await asyncio.gather(*api._preview_repairs.values())
            read.assert_awaited_once()
            self.assertEqual(read.await_args.args[1], "private-ref")
        self.bot.send_cached_media.assert_not_awaited()
        saved = await self.source.find_one({})
        self.assertEqual(db.resolution_status(saved), "failed")
        self.assertTrue(saved["is_thumb_permanent"])
        self.assertEqual((await self.run_scope("new")).total, 0)
        api.thumb_cache.clear()

    async def test_admin_menu_does_not_start_work_until_one_valid_choice(self):
        msg = NS(id=5, chat=NS(id=7), edit=AsyncMock())
        command = NS(from_user=NS(id=1), reply=AsyncMock(return_value=msg))
        query = NS(from_user=NS(id=1), message=msg, data="repair_scope:failed", answer=AsyncMock())
        with patch.object(worker, "run_repair", AsyncMock()) as start:
            await worker.repair_library_cmd(self.bot, command)
            start.assert_not_awaited()
            rows = command.reply.await_args.kwargs["reply_markup"].inline_keyboard
            self.assertEqual([r[0].callback_data for r in rows],
                             ["repair_scope:new", "repair_scope:failed", "repair_scope:cancel"])
            query.from_user.id = 2
            await worker.repair_scope(self.bot, query)
            start.assert_not_awaited()
            query.from_user.id = 1
            await worker.repair_scope(self.bot, query)
            await worker.repair_scope(self.bot, query)
            start.assert_awaited_once()
            self.assertEqual(start.await_args.args[1].scope, "failed")
            self.assertIsNone(worker._active_run)
            await worker.repair_library_cmd(self.bot, command)
            query.data = "repair_scope:cancel"
            await worker.repair_scope(self.bot, query)
            start.assert_awaited_once()

    async def test_scope_isolation_and_probe_success_clears_all_copies(self):
        await self.source.insert_many([self.item, {**self.item, "_id": "interrupted", state.RETRY_FIELD: "old"},
                                       {**self.item, "_id": "legacy", state.RESOLUTION_FAILURE_FIELD: True}])
        await self.master.insert_one(self.item.copy())
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={})):
            run = await self.run_scope("new")
            self.assertEqual((run.scanned, run.probe_failed), (1, 1))
            self.assertEqual((await self.run_scope("new")).scanned, 0)
        # Repeated probe failures must not trigger a second Telegram read for Master.
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={})) as probe:
            run = await self.run_scope("failed")
            self.assertEqual((run.scanned, probe.await_count), (3, 3))
        listing = await (await self.api.get("/api/recycle/failed")).json()
        self.assertEqual(listing["total"], 3)
        item = next(i for i in listing["items"] if i["id"] == "video")
        self.assertEqual(item["failures"][0]["copies"], ["primary", "master"])
        self.assertIn("dimensions", item["failures"][0]["reason"])
        self.assertNotIn("private-ref", str(listing))
        await self.source.insert_one({**self.item, "_id": "fresh"})
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})):
            run = await self.run_scope("failed")
            self.assertEqual((run.scanned, run.probed), (3, 3))
        self.assertEqual(await self.source.count_documents(state.FAILED_QUERY), 0)
        self.assertEqual(await self.master.count_documents(state.FAILED_QUERY), 0)
        self.assertEqual(await self.source.count_documents(worker._scope_query("new")), 1)

    async def test_active_claim_and_previously_verified_file(self):
        doc = {**self.item, "thumb_url": "TG_ID:stored", "is_thumb_permanent": True,
               state.RETRY_FIELD: "running:old", state.RESOLUTION_FAILURE_FIELD: True,
               "meta": {"v": db.META_SCHEMA_VERSION, "resolution_probe_v": db.RESOLUTION_PROBE_VERSION}}
        await self.source.insert_one(doc)
        self.assertTrue(state.try_begin_repair("running:old"))
        self.assertFalse(state.try_begin_repair("running:another"))
        response = await self.api.get("/api/recycle/failed")
        self.assertEqual((await response.json())["total"], 0)
        state.end_repair()
        self.assertEqual((await self.run_scope("failed")).scanned, 1)
        self.bot.send_cached_media.assert_not_awaited()
        self.assertEqual(await self.source.count_documents(state.FAILED_QUERY), 0)

    async def test_probe_and_thumbnail_errors_can_coexist(self):
        self.media.thumbs = [NS(file_id="bad")]
        await self.source.insert_one({**self.item, "thumb_url": ""})
        with patch.object(worker, "probe_telegram_file", AsyncMock(side_effect=TimeoutError("sensitive"))):
            run = await self.run_scope("new")
        self.assertEqual((run.errors, run.probe_failed), (1, 1))
        details = state.failure_details(await self.source.find_one({}))
        self.assertEqual([d["stage"] for d in details], ["Resolution", "Thumbnail"])
        self.assertNotIn("sensitive", str(details))
        await self.source.update_one({}, {"$set": {"thumb_admin_set": True, "thumb_url": "TG_ID:1",
                                                   "quality_override": "HD"}})
        await db.reconcile_manual_resolution("video")
        self.assertEqual([d["stage"] for d in state.failure_details(await self.source.find_one({}))], ["Thumbnail"])
        await self.run_scope("failed")
        self.assertEqual(await self.source.count_documents(state.FAILED_QUERY), 0)

    async def test_failed_page_actions_require_admin_and_current_revision(self):
        await self.source.insert_one({**self.item, state.RETRY_FIELD: "first"})
        records = await (await self.api.get("/api/failed-files")).json()
        payload = {"id": "video", "col": "all", "revision": records["items"][0]["revision"]}
        self.auth.return_value = ("user", 2)
        page = await self.api.get("/admin/failed-files", allow_redirects=False)
        self.assertEqual(page.status, 302)
        self.assertEqual((await self.api.get("/api/failed-files")).status, 403)
        for action in ("retry", "resolve", "delete"):
            response = await self.api.post("/api/failed-files/" + action, json=payload)
            self.assertEqual(response.status, 403)
        self.auth.return_value = ("admin", 1)
        await self.source.update_one({}, {"$set": {state.RETRY_FIELD: "later"}})
        for action in ("retry", "resolve", "delete"):
            response = await self.api.post("/api/failed-files/" + action, json=payload)
            self.assertEqual(response.status, 409)
        await self.source.update_one({}, {"$unset": {state.RETRY_FIELD: ""}})
        self.assertEqual((await self.api.post("/api/failed-files/delete", json=payload)).status, 409)
        self.assertEqual(await self.source.count_documents({}), 1)
        self.bot.send_cached_media.assert_not_awaited()

    async def test_web_retry_shares_worker_and_only_repairs_the_selected_file(self):
        await self.source.insert_many([{**self.item, state.RESOLUTION_FAILURE_FIELD: True},
                                      {**self.item, "_id": "other", state.RETRY_FIELD: "old"}])
        rows = (await (await self.api.get("/api/failed-files")).json())["items"]
        item = next(i for i in rows if i["id"] == "video")
        path = "/api/failed-files/retry"
        payload = {"id": "video", "col": "all", "revision": item["revision"]}
        with (patch.object(temp, "BOT", self.bot, create=True), patch.object(temp, "BOT_READY", True),
              patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720}))):
            self.assertTrue(state.try_begin_repair("running:telegram"))
            self.assertEqual((await self.api.post(path, json=payload)).status, 409)
            state.end_repair()
            response = await self.api.post(path, json=payload)
            self.assertEqual(response.status, 200, await response.text())
            self.assertTrue((await response.json())["resolved"])
        self.bot.send_cached_media.assert_awaited_once()
        self.bot.delete_messages.assert_awaited_once()
        rows = (await (await self.api.get("/api/failed-files")).json())["items"]
        self.assertEqual([i["id"] for i in rows], ["other"])

    async def test_source_only_error_admin_review_and_stale_guard(self):
        await self.source.insert_one(self.item)
        self.bot.send_cached_media.side_effect = TimeoutError("private-ref")
        self.assertEqual((await self.run_scope("new")).errors, 1)
        async def page():
            return (await (await self.api.get("/api/recycle/failed?q=Example")).json())["items"]
        item, = await page()
        self.assertEqual(item["collection"], "primary")
        self.assertIn("TimeoutError", item["failures"][0]["reason"])
        payload = {"id": "video", "col": "all", "revision": item["revision"]}
        path = "/api/recycle/resolve-failure"
        self.auth.return_value = ("user", 2)
        self.assertEqual((await self.api.post(path, json=payload)).status, 403)
        self.assertEqual((await self.api.get("/api/recycle/failed")).status, 403)
        self.auth.return_value = ("admin", 1)
        await self.source.update_one({}, {"$set": {state.RETRY_FIELD: "changed"}})
        self.assertEqual((await self.api.post(path, json=payload)).status, 409)
        payload["revision"] = (await page())[0]["revision"]
        self.assertEqual((await self.api.post(path, json=payload)).status, 200)
        self.assertEqual(await page(), [])
        # A review dismisses the Telegram error but cannot verify dimensions.
        self.assertEqual(db.resolution_status(await self.source.find_one({})), "pending")
        self.bot.send_cached_media.side_effect = None
        with patch.object(worker, "probe_telegram_file", AsyncMock(return_value={"w": 1280, "h": 720})):
            run = await self.run_scope("new")
            self.assertEqual((run.scanned, run.probed), (1, 1))
        self.assertEqual((await self.run_scope("failed")).scanned, 0)
        self.assertEqual((await self.source.find_one({}))["file_ref"], "private-ref")
