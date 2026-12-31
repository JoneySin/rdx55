"""Regression coverage for the paths shared across bot, library and playlist views."""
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

import utils
from database.ia_filterdb import lookup_file_documents
from plugins import filter as bot
from web import playlist_routes as playlists, post_routes, search_api
from web.catalog_search import catalog_page
from web.media_urls import file_thumbnail


class SharedLogicTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = AsyncMongoMockClient().shared
        self.sources = {"primary": self.store.primary, "master": self.store.master}

    async def test_settings_keep_other_fields_and_serialize_toggles(self):
        group = 4242
        utils._settings_cache.clear()
        self.addCleanup(utils._settings_cache.clear)
        await self.store.groups.insert_one({"id": group, "settings": {"caption": "Keep", "auto_delete": False}})
        with patch.object(utils.db, "groups", self.store.groups):
            with patch.object(utils.db, "get_settings", wraps=utils.db.get_settings) as read:
                await asyncio.gather(*(utils.get_settings(group) for _ in range(12)))
                self.assertEqual(read.await_count, 1)
            first = await utils.save_group_settings(group, "auto_delete")
            self.assertTrue(first["auto_delete"])
            await asyncio.gather(utils.save_group_settings(group, "auto_delete"),
                                 utils.save_group_settings(group, "search_enabled", False))
            settings = await utils.get_settings(str(group))
            self.assertFalse(settings["auto_delete"])
            self.assertFalse(settings["search_enabled"])
            self.assertEqual(settings["caption"], "Keep")
            self.assertEqual(settings, await utils.db.get_settings(group))
            with self.assertRaises(ValueError):
                await utils.save_group_settings(group, "other", True)

    async def test_invalid_search_command_preserves_setting(self):
        message = SimpleNamespace(chat=SimpleNamespace(id=1), from_user=SimpleNamespace(id=2),
                                  command=["search", "oops"], reply=AsyncMock())
        with patch.object(bot, "is_check_admin", AsyncMock(return_value=True)), \
                patch.object(bot, "save_group_settings", AsyncMock()) as save:
            await bot.search_toggle(None, message)
            save.assert_not_awaited()
            self.assertIn("Usage", message.reply.await_args.args[0])

    async def test_group_panel_guards_unauthorized_actions(self):
        message = SimpleNamespace(chat=SimpleNamespace(id=42), from_user=None, delete=AsyncMock())
        query = SimpleNamespace(from_user=SimpleNamespace(id=2), message=message, answer=AsyncMock())
        with patch.object(bot, "is_check_admin", AsyncMock(return_value=False)) as check:
            await bot.group_settings_panel(None, message)
            check.assert_not_awaited()
            self.assertFalse(await bot.is_valid_search(message))
            await bot.close_admin_panel(None, query)
            check.assert_awaited_once_with(None, 42, 2)
            message.delete.assert_not_awaited()
            check.return_value = True
            await bot.close_admin_panel(None, query)
            message.delete.assert_awaited_once()

    async def test_disabling_auto_delete_cancels_previous_page_timer(self):
        client = SimpleNamespace(delete_messages=AsyncMock())
        message = SimpleNamespace(chat=SimpleNamespace(id=1), id=91, edit_text=AsyncMock())
        query = SimpleNamespace(message=message, from_user=SimpleNamespace(id=2))
        await bot.start_auto_delete_timer(client, 1, 91, 30)
        task = bot.ACTIVE_DELETE_TASKS["1_91"]
        with patch.object(bot, "get_filter_ui", return_value=("page two", None)):
            await bot._edit_results(client, query, "Movie", [], 1, "All", 10, "1-91", "",
                                    {"auto_delete": False})
        await asyncio.sleep(0)
        self.assertTrue(task.done())
        self.assertNotIn("1_91", bot.ACTIVE_DELETE_TASKS)
        client.delete_messages.assert_not_awaited()

    async def test_file_lookup_precedence_visibility_and_cover(self):
        await self.store.primary.insert_many([{"_id": "a", "file_name": "source"},
                                              {"_id": "b", "file_name": "hidden"}])
        await self.store.master.insert_one({"_id": "a", "file_name": "visible", "thumb_revision": "new / 1"})
        first = await lookup_file_documents(["a", "a", "b"], self.sources)
        self.assertEqual(first["a"]["file_name"], "source")
        with patch.object(search_api, "FILE_COLLECTIONS", self.sources):
            visible = await playlists._file_docs(["a", "b"])
            self.assertEqual(list(visible), ["a"])
            self.assertEqual(visible["a"]["file_name"], "visible")
            with patch.object(playlists, "_file_docs", wraps=playlists._file_docs) as find:
                covers = await playlists._playlist_covers([{"_id": "one", "file_ids": ["a"]},
                                                           {"_id": "two", "file_ids": ["b", "a"]}])
                self.assertEqual(find.await_count, 1)
            self.assertEqual(covers["one"], covers["two"])
            self.assertEqual(covers["one"], file_thumbnail(visible["a"]))
            self.assertIn("new%20%2F%201", covers["one"])

    async def test_post_and_player_use_group_quality_override(self):
        await self.store.master.insert_many([{"_id": "a", "file_name": "Movie 720p"},
                                              {"_id": "b", "file_name": "Movie 480p"}])
        group = {"_id": "12", "name": "Movie", "file_ids": ["a", "b"], "group_type": "quality",
                 "quality_labels": [{"id": "b", "label": "1080p"}]}
        await self.store.groups.insert_one(group)
        with patch.object(search_api, "FILE_COLLECTIONS", self.sources), \
                patch.object(search_api, "groups", self.store.groups), \
                patch.object(search_api, "get_files_by_ids", AsyncMock(return_value=await self.store.master.find().to_list(None))):
            snapshot = await post_routes._post_group_snapshot(group)
            player = await search_api._switches_for("b")
        for rows in [snapshot["videos"], player["items"]]:
            self.assertEqual([(v["file_id"], v["label"]) for v in rows], [("a", "720p"), ("b", "1080p")])

    async def test_post_falls_back_when_selected_cover_is_unavailable(self):
        await self.store.master.insert_many([{"_id": "a", "thumb_url": "NO_THUMB"},
                                              {"_id": "b", "thumb_url": "TG_ID:poster"}])
        group = {"_id": "1", "name": "Film", "file_ids": ["a", "b"],
                 "thumb_fid": "a", "thumb_col": "master"}
        with patch.object(search_api, "FILE_COLLECTIONS", self.sources):
            snapshot = await post_routes._post_group_snapshot(group)
        self.assertEqual(snapshot["group"]["cover"], "TG_ID:poster")

    async def test_catalog_fetches_only_card_fields(self):
        await self.store.posts.insert_one({"title": "Movie", "videos": ["x"] * 500, "description": "Body"})
        cards, _ = await catalog_page(self.store.posts, {}, kind="post")
        self.assertEqual(set(cards[0]), {"title", "_id"})

    async def test_playlist_version_blocks_stale_edits_and_deleted_file_fallback(self):
        app = web.Application()
        app.add_routes(playlists.playlist_routes)
        await self.store.master.insert_many([{"_id": "a"}, {"_id": "b"}])
        await self.store.primary.insert_one({"_id": "hidden"})
        oid = (await self.store.lists.insert_one({"name": "List", "file_ids": [], "version": 1})).inserted_id
        url = f"/api/playlists/{oid}"
        with patch.object(playlists, "playlists", self.store.lists), \
                patch.object(search_api, "FILE_COLLECTIONS", self.sources), \
                patch.object(search_api, "get_user_role", AsyncMock(return_value=("admin", 1))) as auth:
            async with TestClient(TestServer(app)) as client:
                self.assertEqual((await client.delete(url, json={"version": True})).status, 400)
                self.assertEqual((await client.patch(url, json={"version": 1, "action": "add", "file_id": "hidden"})).status, 404)
                edits = await asyncio.gather(*(client.patch(url, json={"version": 1, "action": "add", "file_id": fid})
                                               for fid in ["a", "b"]))
                self.assertEqual(sorted(r.status for r in edits), [200, 409])
                self.assertEqual((await client.delete(url, json={"version": 1})).status, 409)
                doc = await self.store.lists.find_one({"_id": oid})
                self.assertEqual((len(doc["file_ids"]), doc["version"]), (1, 2))
                auth.return_value = (None, None)
                self.assertEqual((await client.get(url)).status, 403)
