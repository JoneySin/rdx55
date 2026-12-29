import logging
import asyncio
import signal
import os
import time
import math
from typing import Union, AsyncGenerator
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

try:
    import uvloop
    asyncio.set_event_loop_policy(uvloop.EventLoopPolicy())
except ImportError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.StreamHandler()]
)
_pyro_level = getattr(logging, os.environ.get("PYROGRAM_LOG_LEVEL", "WARNING").upper(),
                      logging.WARNING)
logging.getLogger('pyrogram').setLevel(_pyro_level)
logging.getLogger('aiohttp.access').setLevel(logging.WARNING)
logging.getLogger('aiohttp.server').setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

from aiohttp import web
from media_queue import MediaQueue
from pyrogram.raw.functions.messages import SendMedia, SendMultiMedia
from pyrogram import Client, types, filters, StopPropagation, idle
from pyrogram.errors import (
    FloodWait, BadMsgNotification, InternalServerError, ServiceUnavailable,
    AuthKeyUnregistered, AuthKeyInvalid, AuthKeyDuplicated, SessionRevoked, SessionExpired,
)
from pyrogram.handlers import MessageHandler, CallbackQueryHandler
from pyrogram.storage import SQLiteStorage
from pathlib import Path
from runtime_core import cancel_tasks
from web import create_app
from web.search_api import start_group_scan, stop_group_scan
from web.stream_routes import is_message_streaming, STREAM_IDLE_GRACE
from info import (
    API_ID, API_HASH, BOT_TOKEN, PORT, ADMINS, is_bot_admin,
    LOG_CHANNEL, BIN_CHANNEL, TIME_ZONE, STARTUP_GROUP_SCAN,
    PROXY, SESSION_STRING, SESSION_DIR, AUTH_RETRY_ATTEMPTS, AUTH_RETRY_DELAY
)
from utils import temp
from database.users_chats_db import db
from database.ia_filterdb import client as media_client, ensure_indexes, sync_master_collection, master_needs_backfill
from plugins.commands import ACCESS_DENIED, load_send_all_setting, load_search_mode
from bot_commands import sync_command_menu
from stream_security import init_secret


async def admin_message_guard(client, message):
    user = getattr(message, "from_user", None)
    if user and is_bot_admin(user.id, ADMINS):
        return
    # Only /start needs a visible reply; silently ignore other unsolicited input.
    if await (filters.command("start") & filters.incoming)(client, message):
        try:
            await message.reply(ACCESS_DENIED)
        except Exception:
            logger.warning("Could not send access-denied reply", exc_info=True)
    raise StopPropagation


async def admin_callback_guard(client, query):
    user = getattr(query, "from_user", None)
    if user and is_bot_admin(user.id, ADMINS):
        return
    try:
        await query.answer(ACCESS_DENIED, show_alert=True)
    except Exception:
        logger.warning("Could not answer unauthorized callback", exc_info=True)
    raise StopPropagation


async def ban_check_middleware(client, message):
    uid = message.from_user.id if message.from_user else None
    cid = message.chat.id if message.chat else None
    if (uid and int(uid) in temp.BANNED_USERS) or (cid and int(cid) in temp.BANNED_CHATS):
        # Banned non-admins should receive the same /start response while all
        # other banned traffic remains blocked as before.
        if uid and not is_bot_admin(uid, ADMINS) and await (filters.command("start") & filters.incoming)(client, message):
            try:
                await message.reply(ACCESS_DENIED)
            except Exception:
                logger.warning("Could not send access-denied reply", exc_info=True)
        raise StopPropagation


async def ban_check_callback(client, query):
    user = getattr(query.from_user, "id", None)
    chat = getattr(getattr(query.message, "chat", None), "id", None)
    if user in temp.BANNED_USERS or chat in temp.BANNED_CHATS:
        try:
            await query.answer("Access denied.", show_alert=True)
        except Exception:
            logger.warning("Cannot reply to banned user", exc_info=True)
        raise StopPropagation


async def process_expired_delete_tasks(bot):
    cursor = await db.get_expired_delete_tasks()

    async for task in cursor:
        chat_id = task["chat_id"]
        message_id = task["message_id"]

        if chat_id == BIN_CHANNEL and is_message_streaming(message_id):
            await db.add_to_delete_queue(chat_id, message_id, STREAM_IDLE_GRACE)
            continue

        try:
            await bot.delete_messages(chat_id, message_id)
        except FloodWait as fw:
            logger.warning(f"auto_delete FloodWait {fw.value}s")
            await asyncio.sleep(fw.value)
            break
        except Exception as tg_err:
            d_at = task.get("delete_at")
            if isinstance(d_at, datetime):
                # PyMongo may return naive UTC or timezone-aware datetimes.
                deadline = d_at.replace(tzinfo=timezone.utc) if d_at.utcoffset() is None else d_at.astimezone(timezone.utc)
                too_old = (datetime.now(timezone.utc) - deadline).total_seconds() > 86400
            else:
                too_old = False
            if not too_old:
                logger.warning(f"auto_delete failed in {chat_id}/{message_id}, will retry: {tg_err}")
                continue
            logger.error(f"auto_delete giving up on {chat_id}/{message_id}: {tg_err}")

        await db.remove_from_delete_queue(chat_id, message_id)


async def auto_delete_worker(bot):
    while True:
        try:
            await process_expired_delete_tasks(bot)
        except Exception as e:
            logger.error(f"Error in auto_delete_worker loop: {e}")

        await asyncio.sleep(15)

# Space out indexing batches across consecutive jobs in this process. Telegram
# does not publish a fixed limit, so this reduces load rather than guaranteeing
# that FloodWait will never occur.
def _index_request_interval():
    try:
        value = float(os.environ.get("INDEX_REQUEST_INTERVAL", "4"))
        if not math.isfinite(value) or not 0.1 <= value <= 60:
            raise ValueError
        return value
    except ValueError:
        logger.warning("Invalid INDEX_REQUEST_INTERVAL; using 4 seconds")
        return 4.0


INDEX_REQUEST_INTERVAL = _index_request_interval()
INDEX_FETCH_SIZE = 100


async def _pace_index_requests(client):
    loop = asyncio.get_running_loop()
    last = getattr(client, "_index_last_request_at", None)
    if last is not None:
        while not temp.CANCEL:
            delay = INDEX_REQUEST_INTERVAL - (loop.time() - last)
            if delay <= 0:
                break
            # Check cancellation regularly instead of waiting the full interval.
            await asyncio.sleep(min(delay, 1.0))
    client._index_last_request_at = loop.time()


class Bot(Client):
    async def invoke(self, query, retries=None, timeout=None, sleep_threshold=None, **kwargs):
        invoke = super().invoke
        if not isinstance(query, (SendMedia, SendMultiMedia)):
            return await invoke(query, retries, timeout, sleep_threshold, **kwargs)
        peer = query.peer
        key = (type(peer), getattr(peer, "channel_id", None) or getattr(peer, "chat_id", None)
               or getattr(peer, "user_id", None))
        # Handle short waits centrally instead of sleeping inside each RPC.
        return await self.media_queue.send(
            key, lambda: invoke(query, retries, timeout, 0, **kwargs),
            max_wait=15 if sleep_threshold is None else sleep_threshold)

    def __init__(self):
        self.media_queue = MediaQueue()
        has_persistent_dir = bool(SESSION_DIR or os.path.isdir("/data"))
        session_dir = SESSION_DIR or ("/data" if os.path.isdir("/data") else ".")
        use_mongo_session = not SESSION_STRING and not has_persistent_dir
        if has_persistent_dir:
            try:
                os.makedirs(session_dir, exist_ok=True)
            except OSError as e:
                logger.error(f"SESSION_DIR is not writable ({session_dir}): {e}")
                raise
        if SESSION_STRING:
            logger.info("📁 Telegram session: using SESSION_STRING")
        elif has_persistent_dir:
            session_file = os.path.join(session_dir, "Auto_Filter_Bot.session")
            logger.info("📁 Telegram session directory: %s (existing session: %s)",
                        session_dir, os.path.exists(session_file))
        else:
            logger.info("📁 Telegram session: using MongoDB persistence (no /data volume needed)")
        super().__init__(
            name="Auto_Filter_Bot",
            api_id=API_ID,
            api_hash=API_HASH,
            bot_token=BOT_TOKEN,
            plugins={"root": "plugins"},
            workdir=session_dir,
            proxy=PROXY or None,
            session_string=SESSION_STRING or None,
            in_memory=True if use_mongo_session else None,
        )
        # Install before connecting so no plugin can process an update first.
        self.add_handler(MessageHandler(admin_message_guard), group=-2)
        self.add_handler(CallbackQueryHandler(admin_callback_guard), group=-2)
        self._use_mongo_session = use_mongo_session
        self._runner = None
        self._delete_task = None
        self._command_menu_task = None

    async def _start_web(self):
        if getattr(self, "_runner", None):
            return
        temp.START_TIME = time.time()
        self._runner = web.AppRunner(create_app(), access_log=None)
        await self._runner.setup()
        await web.TCPSite(self._runner, "0.0.0.0", PORT).start()
        logger.info(f"🌐 Web Server & Mini App Stream Live on Port {PORT}")

    async def _start_telegram(self):
        fast_attempts = max(1, AUTH_RETRY_ATTEMPTS)
        configured_plugins = getattr(self, "plugins", None)
        use_mongo = getattr(self, "_use_mongo_session", False)
        loaded_from_db = False
        if use_mongo:
            saved_session = await db.get_bot_session(BOT_TOKEN)
            if saved_session:
                try:
                    self.session_string = saved_session
                    self.storage = SQLiteStorage(
                        self.name, workdir=self.workdir, session_string=saved_session, in_memory=True
                    )
                    loaded_from_db = True
                    logger.info("📁 Loaded saved Telegram session from MongoDB")
                except Exception as e:
                    logger.warning(f"Saved Telegram session invalid, generating fresh session: {e}")
                    self.session_string = None
                    self.storage = SQLiteStorage(self.name, workdir=self.workdir, in_memory=True)
                    await db.delete_bot_session(BOT_TOKEN)

        attempt = 0
        while True:
            attempt += 1
            if attempt > 1:
                groups = getattr(getattr(self, "dispatcher", None), "groups", {}) or {}
                handlers_loaded = any(group >= 0 and handlers for group, handlers in groups.items())
                self.plugins = None if handlers_loaded else configured_plugins
            try:
                await super().start()
                if use_mongo and not loaded_from_db:
                    try:
                        exported = await self.export_session_string()
                        if await db.save_bot_session(BOT_TOKEN, exported):
                            logger.info("💾 Saved Telegram session to MongoDB for future restarts")
                    except Exception as e:
                        logger.warning(f"Could not export/save Telegram session: {e}")
                temp.BOT = self
                temp.BOT_READY = True
                logger.info("✅ Telegram client connected; media APIs are live")
                return
            except (AuthKeyUnregistered, AuthKeyInvalid, AuthKeyDuplicated, SessionRevoked, SessionExpired) as e:
                if not (use_mongo and loaded_from_db):
                    raise
                logger.warning(f"Saved MongoDB Telegram session expired/rejected ({e}); creating a fresh session")
                loaded_from_db = False
                self.session_string = None
                self.storage = SQLiteStorage(self.name, workdir=self.workdir, in_memory=True)
                await db.delete_bot_session(BOT_TOKEN)
            except FloodWait as e:
                wait = max(30, int(getattr(e, "value", 0) or 0))
                logger.error(
                    "Telegram FloodWait during startup: waiting %ss before retry %s. "
                    "Web is still up; do not redeploy repeatedly.", wait, attempt,
                )
                await asyncio.sleep(wait)
            except (TimeoutError, OSError, BadMsgNotification, InternalServerError, ServiceUnavailable) as e:
                detail = str(e) or repr(e)
                delay = max(5, AUTH_RETRY_DELAY * attempt) if attempt < fast_attempts else 300
                logger.error(
                    "Telegram authorization attempt %s failed: %s. "
                    "This is a Telegram/network failure; web stays healthy and "
                    "will retry in %ss. Do not redeploy repeatedly.",
                    attempt, detail, delay,
                )
                await asyncio.sleep(delay)
            finally:
                self.plugins = configured_plugins

    async def _load_policy(self):
        users, chats = await db.get_banned()
        temp.BANNED_USERS = set(map(int, users))
        temp.BANNED_CHATS = set(map(int, chats))
        if not getattr(self, "_policy_registered", False):
            self.add_handler(MessageHandler(ban_check_middleware), group=-1)
            self.add_handler(CallbackQueryHandler(ban_check_callback), group=-1)
            self._policy_registered = True

    async def _restore_settings(self):
        for load in (load_send_all_setting, load_search_mode):
            try:
                await load()
            except Exception:
                logger.exception("Could not restore bot setting")

    async def _announce(self, me):
        now = datetime.now(ZoneInfo(TIME_ZONE))
        message = (f"<b>Bot Restarted!</b>\n<blockquote>Date: {now:%d %B %Y}\n"
                   f"Time: {now:%I:%M:%S %p}\nTimezone: {TIME_ZONE}</blockquote>")
        restart = Path("restart.txt")
        if restart.is_file():
            try:
                chat, mid = map(int, restart.read_text().split())
                await self.edit_message_text(chat_id=chat, message_id=mid, text=message)
            except Exception:
                logger.exception("Failed to update restart message")
            finally:
                restart.unlink(missing_ok=True)

        async def send(chat, text):
            try:
                try:
                    await self.send_message(chat, text)
                except FloodWait as wait:
                    await asyncio.sleep(wait.value)
                    await self.send_message(chat, text)
            except Exception:
                logger.warning("Startup notification failed", exc_info=True)

        await asyncio.gather(*(send(admin, message) for admin in ADMINS))
        if LOG_CHANNEL:
            await send(LOG_CHANNEL, f"<b>{me.mention} ready · {TIME_ZONE}</b>")

    async def _sync_library(self):
        try:
            await sync_master_collection()
        except Exception:
            logger.exception("Startup backfill failed")
        if STARTUP_GROUP_SCAN and not self._stopped:
            start_group_scan()

    async def start(self):
        self._stopped = False
        self._shutdown_task = None
        # Load access rules before connecting a client that can receive updates.
        async with asyncio.TaskGroup() as startup:
            indexes = startup.create_task(ensure_indexes())
            startup.create_task(db._ensure_indexes())
            startup.create_task(self._load_policy())
            startup.create_task(self._restore_settings())
        if indexes.result():
            logger.warning("Database indexes unavailable: %s", indexes.result())
        await init_secret()
        await self._start_web()
        await self._start_telegram()
        self._command_menu_task = asyncio.create_task(sync_command_menu(self))
        self._delete_task = asyncio.create_task(auto_delete_worker(self))
        me = await self.get_me()
        temp.U_NAME = me.username
        try:
            backfill = await master_needs_backfill()
        except Exception:
            logger.exception("Backfill check failed")
            backfill = False
        if backfill:
            self._master_sync_task = asyncio.create_task(self._sync_library())
        elif STARTUP_GROUP_SCAN:
            start_group_scan()
        self._announcement_task = asyncio.create_task(self._announce(me))
        logger.info("Telegram and HTTP services ready")

    async def stop(self, *args):
        if getattr(self, "_shutdown_task", None) is None:
            self._shutdown_task = asyncio.create_task(self._shutdown())
        await asyncio.shield(self._shutdown_task)

    async def _shutdown(self):
        self._stopped = True
        temp.BOT_READY = False
        try:
            if self._runner:
                await self._runner.cleanup()
                self._runner = None
        finally:
            from web.search_api import stop_backend_jobs
            await stop_backend_jobs()
            names = ("_announcement_task", "_master_sync_task", "_delete_task", "_command_menu_task")
            await cancel_tasks(*(getattr(self, key, None) for key in names))
            for key in names:
                setattr(self, key, None)
            try:
                await stop_group_scan()
            finally:
                if temp.BOT is self:
                    temp.BOT = None
                if getattr(self, "is_connected", False):
                    await super().stop()

    async def iter_messages(self, chat_id: Union[int, str], limit: int, offset: int = 0) -> AsyncGenerator["types.Message", None]:
        current = offset
        waits = 0
        while current < limit:
            if temp.CANCEL:
                return
            diff = min(INDEX_FETCH_SIZE, limit - current)
            try:
                await _pace_index_requests(self)
                if temp.CANCEL:
                    return
                # Reply chains are not needed for indexing and trigger extra API calls.
                messages = await self.get_messages(chat_id, list(range(current + 1, current + diff + 1)), replies=0)
                # Leave a gap after the response too, including after Telegram's
                # internal FloodWait sleep, before starting the next batch.
                self._index_last_request_at = asyncio.get_running_loop().time()
                waits = 0
            except FloodWait as exc:
                if waits >= 3:
                    raise
                waits += 1
                logger.warning("Index fetch paused for %ss at offset %s", exc.value, current)
                for _ in range(int(exc.value) + 1):
                    if temp.CANCEL:
                        return
                    await asyncio.sleep(1)
                continue
            except Exception:
                logger.exception("Error fetching indexing messages")
                raise
            for message in messages:
                if message is not None:
                    yield message
            current += diff

async def main():
    bot = Bot()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, lambda: asyncio.create_task(bot.stop()))
        except NotImplementedError:
            pass

    try:
        await bot.start()
        await idle()
    finally:
        try:
            await bot.stop()
        finally:
            clients = {id(pool): pool for pool in (media_client, db.client)}
            await asyncio.gather(*(pool.close() for pool in clients.values()))

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Process Interrupted Externally.")
