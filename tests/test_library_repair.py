"""Exercise the admin menu, record-level retry state and active-file review."""
import os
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
        self.item = {"_id": "video", "file_name": "Example.mp4", "file_type": "video",
                     "file_ref": "private-ref", "thumb_url": "NO_THUMB"}

    async def run_scope(self, scope):
        run = worker.RepairRun(scope=scope, status=NS(edit=AsyncMock()))
        await worker.run_repair(self.bot, run)
        self.assertNotIn("interrupted", run.status.edit.await_args.args[0].lower())
        return run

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
        doc = {**self.item, state.RETRY_FIELD: "running:old", state.RESOLUTION_FAILURE_FIELD: True,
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
        self.assertEqual((await self.run_scope("new")).scanned, 0)
        self.assertEqual((await self.run_scope("failed")).scanned, 0)
        self.assertEqual((await self.source.find_one({}))["file_ref"], "private-ref")
