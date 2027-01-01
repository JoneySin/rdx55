import re
import secrets
from types import SimpleNamespace
from database.index_queue import IndexStore, QueueUnavailable
import html
import time
import asyncio
import logging
from collections import deque
from pyrogram import Client, ContinuePropagation, filters, enums
from pyrogram.errors import FloodWait
from input_waiter import wait_for_user_message
from info import ADMINS, LOG_CHANNEL
from database.ia_filterdb import db, save_files_batch
from keyboards import ui_button, ui_keyboard
from utils import temp, get_readable_time
from Script import script

logger = logging.getLogger(__name__)
lock = asyncio.Lock()
INDEX_QUEUE = deque()
_ACTIVE_MSG_KEY = None
_ACTIVE_JOB_KEY = None


def is_indexing_active():
    return _active is not None or lock.locked()


def _msg_key(msg):
    chat_id = getattr(getattr(msg, "chat", None), "id", None)
    msg_id = getattr(msg, "id", None)
    return (chat_id, msg_id) if (chat_id is not None and msg_id is not None) else None


# Do not let an unresponsive status update hold up the queue indefinitely.
STATUS_IO_TIMEOUT = 15


async def _safe_edit(msg, bot, text, reply_markup=None):
    # Pass None when clearing the keyboard rather than sending an empty inline
    # markup. The latter can be rejected, including by the fallback send.
    kwargs = {"reply_markup": reply_markup}
    for attempt in range(2):
        try:
            await asyncio.wait_for(msg.edit(text, **kwargs), timeout=STATUS_IO_TIMEOUT)
            return msg
        except FloodWait as e:
            logger.warning("Index status edit rate-limited for %ss", e.value)
            if attempt == 0:
                await asyncio.sleep(min(e.value, STATUS_IO_TIMEOUT))
                continue
        except Exception as e:
            if "MESSAGE_NOT_MODIFIED" in str(e).upper():
                return msg
            logger.warning("Index status edit failed (attempt %s/2): %s: %s", attempt + 1, type(e).__name__, e)
            if attempt == 0:
                await asyncio.sleep(1)
                continue

    # Avoid leaving an apparently active Cancel button on a stale progress card.
    try:
        await asyncio.wait_for(msg.edit_reply_markup(reply_markup=None), timeout=STATUS_IO_TIMEOUT)
    except Exception as e:
        if "MESSAGE_NOT_MODIFIED" not in str(e).upper():
            logger.warning("Could not clear stale index controls: %s: %s", type(e).__name__, e)
    chat_target = getattr(getattr(msg, "chat", None), "id", None)
    if chat_target is not None and bot is not None:
        try:
            fallback = await asyncio.wait_for(bot.send_message(chat_target, text, **kwargs),
                                              timeout=STATUS_IO_TIMEOUT)
            if fallback is not None:
                return fallback
        except Exception as e:
            logger.error("Could not deliver index status to the admin: %s: %s", type(e).__name__, e)
    else:
        logger.error("Could not deliver index status: missing chat or bot")
    return msg


def collection_picker_markup(chat, lst_msg_id, skip):
    return ui_keyboard([
        [
            ui_button('✅ PRIMARY', callback_data=f'index#start#{chat}#{lst_msg_id}#{skip}#primary'),
            ui_button('📂 CLOUD', callback_data=f'index#start#{chat}#{lst_msg_id}#{skip}#cloud')
        ],
        [
            ui_button('📦 ARCHIVES', callback_data=f'index#start#{chat}#{lst_msg_id}#{skip}#archive')
        ],
        [
            ui_button('❌ CANCEL', callback_data='close_data')
        ]
    ])

async def show_collection_picker(query, chat, lst_msg_id, skip):
    await query.message.edit(
        "🗂️ <b>Select Collection to Index:</b>\n"
        f"⏭️ Skip: <code>{skip}</code>\n\n"
        "• <b>PRIMARY</b> - Main database\n"
        "• <b>CLOUD</b> - Cloud storage\n"
        "• <b>ARCHIVES</b> - Archive storage",
        reply_markup=collection_picker_markup(chat, lst_msg_id, skip)
    )

def index_status_text(collection_type, time_taken, current, saved, duplicate,
                      deleted, no_media, unsupported, errors, badfiles):
    return (
        f"📚 <b>{collection_type.upper()}</b>  ·  ⏱ {time_taken}\n\n"
        f"📨 Messages checked: <code>{current:,}</code>\n"
        f"💾 Files saved: <code>{saved:,}</code>\n"
        f"🔁 Duplicates: <code>{duplicate:,}</code>\n\n"
        f"<b>Skipped messages</b>\n"
        f"🗑 Deleted: <code>{deleted:,}</code>\n"
        f"💬 No Media: <code>{no_media:,}</code>\n"
        f"📎 Unsupported: <code>{unsupported:,}</code>\n"
        f"📏 Below size limit: <code>{badfiles:,}</code>\n\n"
        + (f"⚠️ Errors: <code>{errors:,}</code>" if errors else "✅ No errors")
    )


_store = None
_active = None
_runner = None
_changes = asyncio.Lock()


class StatusCard:
    """Reopen Telegram controls by ID without fetching the message history."""
    def __init__(self, bot, chat_id, message_id):
        self.bot = bot
        self.chat = SimpleNamespace(id=chat_id)
        self.id = message_id

    async def edit(self, text, **kwargs):
        return await self.bot.edit_message_text(self.chat.id, self.id, text, **kwargs)

    edit_text = edit

    async def edit_reply_markup(self, **kwargs):
        return await self.bot.edit_message_reply_markup(self.chat.id, self.id, **kwargs)


def _activate(job):
    global _active, _ACTIVE_MSG_KEY, _ACTIVE_JOB_KEY
    _active = job
    temp.CANCEL = False
    _ACTIVE_MSG_KEY = _msg_key(job["msg"]) if job else None
    _ACTIVE_JOB_KEY = tuple(str(job[k]) for k in ("chat", "lst_msg_id", "skip")) if job else None


async def _restore(bot, store):
    global _store, _runner
    jobs = await store.claim()
    if jobs is None:
        return False
    for job in jobs:
        job["msg"] = StatusCard(bot, *job["status"])
        job["announced"] = asyncio.Event()
        job["announced"].set()
        INDEX_QUEUE.append(job)
    _store = store
    if INDEX_QUEUE:
        _activate(INDEX_QUEUE.popleft())
        _runner = asyncio.create_task(_drain(bot, store, resumed=True))
    return True


async def _detach():
    global _store, _runner
    async with _changes:
        _store = None
    if _runner:
        _runner.cancel()
        await asyncio.gather(_runner, return_exceptions=True)
        _runner = None
    INDEX_QUEUE.clear()
    _activate(None)


async def monitor_queue(bot, bot_id):
    store = IndexStore(db["IndexQueue"], bot_id)
    try:
        while True:
            try:
                if await _restore(bot, store):
                    while not store.failed:
                        await asyncio.sleep(8)
                        async with asyncio.timeout(10):
                            await store.renew()
            except Exception:
                logger.exception("Index queue unavailable; retrying recovery")
            await _detach()
            await asyncio.sleep(2)
    finally:
        await _detach()
        try:
            async with asyncio.timeout(5):
                await store.release()
        except Exception:
            logger.warning("Index lease will expire automatically", exc_info=True)


async def _ack(query, *args, **kwargs):
    try:
        async with asyncio.timeout(STATUS_IO_TIMEOUT):
            await query.answer(*args, **kwargs)
    except Exception:
        logger.debug("Index callback already expired", exc_info=True)


async def _drain(bot, store, query=None, resumed=False):
    global _ACTIVE_MSG_KEY
    try:
        while _active and not store.failed:
            job = _active
            if query:
                await _ack(query)
                prefix = ""
                query = None
            elif resumed:
                prefix = f"▶️ Resuming after message {job.get('cursor', job['skip'])}\n"
                resumed = False
            else:
                prefix = "▶️ <b>Queue turn reached!</b>\n"
            await job["announced"].wait()
            chat, last, skip, collection = (job[k] for k in ("chat", "lst_msg_id", "skip", "collection"))
            msg = await _safe_edit(
                job["msg"], bot, prefix + f"Starting Indexing to <b>{collection.upper()}</b> collection...\n"
                "Telegram may temporarily pause requests; indexing will continue after the wait.",
                reply_markup=ui_keyboard([[ui_button(
                    'CANCEL', callback_data=f'index#cancel#{chat}#{last}#{skip}')]]))
            if msg is not job["msg"] and _msg_key(msg):
                async with _changes:
                    _ACTIVE_MSG_KEY = _msg_key(msg)
                    if not job.get("cancelled"):
                        await store.write({"$set": {"jobs.0.status": list(_ACTIVE_MSG_KEY)}})
            try:
                await index_files_to_db(last, chat, msg, bot, skip, collection)
            except QueueUnavailable:
                raise
            except Exception:
                logger.exception("Indexing job raised unexpectedly")
            async with _changes:
                if not job.get("cancelled"):
                    await store.remove(job["id"])
                _activate(INDEX_QUEUE.popleft() if INDEX_QUEUE else None)
    except Exception:
        store.failed = True
        logger.exception("Index worker stopped; recovery required")


async def _change_queue(bot, query, parts):
    global _runner
    action = parts[1]
    key = _msg_key(query.message)
    async with _changes:
        if not _store or _store.failed or key is None:
            raise QueueUnavailable
        if action == "cancel":
            target = (parts[2], str(int(parts[3])), str(int(parts[4])))
            if target != _ACTIVE_JOB_KEY or key != _ACTIVE_MSG_KEY:
                return "stale", None
            await _store.remove(_active["id"])
            _active["cancelled"] = True
            temp.CANCEL = True
            return "cancel", None
        if action == "qdel":
            for job in INDEX_QUEUE:
                if job["id"] == int(parts[2]) and key == _msg_key(job["msg"]):
                    await _store.remove(job["id"])
                    INDEX_QUEUE.remove(job)
                    return "removed", job
            return "missing", None

        try:
            chat = int(parts[2])
        except ValueError:
            chat = parts[2].lower()
        spec = dict(chat=chat, lst_msg_id=int(parts[3]), skip=int(parts[4]), collection=parts[5])
        for other in (_active, *INDEX_QUEUE):
            if other and (key == tuple(other["status"]) or key == _msg_key(other["msg"])
                          or all(other[k] == v for k, v in spec.items())):
                return "duplicate", None
        job = dict(spec, id=secrets.randbits(62), status=list(key))
        await _store.write({"$push": {"jobs": job}})
        job.update(msg=query.message, announced=asyncio.Event())
        if _active:
            INDEX_QUEUE.append(job)
            return "queued", job
        job["announced"].set()
        _activate(job)
        _runner = asyncio.create_task(_drain(bot, _store, query))
        return "started", _runner


async def _handle_queue(bot, query, parts):
    try:
        result, item = await _change_queue(bot, query, parts)
    except QueueUnavailable:
        return await _ack(query, "Index queue is recovering. Please retry shortly.", show_alert=True)
    if result == "started":
        # The worker is owned by the queue, independent of the callback.
        try:
            return await asyncio.shield(item)
        except asyncio.CancelledError:
            if not item.cancelled():
                raise
    elif result == "queued":
        try:
            pos = len(INDEX_QUEUE)
            await _ack(query)
            btn = ui_button('❌ Remove from Queue', callback_data=f'index#qdel#{item["id"]}')
            async with asyncio.timeout(STATUS_IO_TIMEOUT):
                await query.message.edit(
                    f"⏳ <b>Added to Indexing Queue (#{pos})</b>\n\n"
                    f"📚 Collection: <code>{item['collection'].upper()}</code>\n"
                    f"📨 Target Messages: <code>{item['lst_msg_id']}</code> (Skip: <code>{item['skip']}</code>)\n\n"
                    "It will start automatically once the current index finishes.",
                    reply_markup=ui_keyboard([[btn]]))
        except Exception:
            logger.warning("Could not announce queued index job", exc_info=True)
        finally:
            item["announced"].set()
    elif result == "removed":
        await _ack(query)
        await item["announced"].wait()
        await _safe_edit(query.message, bot, "🗑 <b>Removed from Indexing Queue.</b>")
    else:
        notice = {
            "duplicate": "This indexing request is already active or queued.",
            "missing": "This job is already running or finished.",
            "stale": "This indexing job is no longer active.",
            "cancel": "Cancelling this indexing job...",
        }
        await _ack(query, notice[result], show_alert=False)
        if result == "stale" and _msg_key(query.message) != _ACTIVE_MSG_KEY:
            await _safe_edit(query.message, bot, "ℹ️ This indexing job is no longer active.")


@Client.on_callback_query(filters.regex(r'^index#'))
async def index_files(bot, query):
    if not query.from_user or query.from_user.id not in ADMINS:
        return await query.answer('❌ Admin access required.', show_alert=True)
    data_parts = query.data.split('#')
    if len(data_parts) < 2 or data_parts[1] not in ('yes', 'ask_skip', 'start', 'cancel', 'qdel'):
        return await query.answer('❌ Invalid indexing request.', show_alert=True)
    ident = data_parts[1]
    expected = {'yes': 5, 'ask_skip': 4, 'start': 6, 'cancel': 5, 'qdel': 3}
    if ident in expected:
        try:
            if len(data_parts) != expected[ident] or not data_parts[2]:
                raise ValueError
            if ident == 'qdel':
                int(data_parts[2])
            else:
                last = int(data_parts[3])
                if not 0 < last <= 2**31 - 1:
                    raise ValueError
                if ident in ('yes', 'start', 'cancel') and not 0 <= int(data_parts[4]) <= last:
                    raise ValueError
                if ident == 'start' and data_parts[5] not in ('primary', 'cloud', 'archive'):
                    raise ValueError
        except ValueError:
            return await query.answer('❌ Invalid indexing request.', show_alert=True)
    if ident not in ('start', 'cancel', 'qdel'):
        await query.answer()

    if ident == 'yes':
        chat = data_parts[2]
        lst_msg_id = data_parts[3]
        skip = data_parts[4]

        await show_collection_picker(query, chat, lst_msg_id, skip)

    elif ident == 'ask_skip':
        chat = data_parts[2]
        lst_msg_id = data_parts[3]

        await query.message.edit("📝 <b>Send the number of messages to skip:</b>\n\nSend <code>0</code> to start from beginning.", reply_markup=ui_keyboard([]))

        try:
            msg = await wait_for_user_message(bot, chat_id=query.message.chat.id, user_id=query.from_user.id, timeout=60)
            skip = int(msg.text)
            if not 0 <= skip <= int(lst_msg_id):
                raise ValueError
        except (ValueError, TypeError, asyncio.TimeoutError):
            return await query.message.edit("❌ Invalid number or Timeout. Try again.", reply_markup=ui_keyboard([]))
        try:
            await msg.delete()
        except Exception:
            logger.debug("Could not delete indexing skip reply", exc_info=True)

        await show_collection_picker(query, chat, lst_msg_id, skip)


    else:
        await _handle_queue(bot, query, data_parts)


@Client.on_message(filters.private & filters.user(ADMINS) & (filters.forwarded | filters.text))
async def auto_index(bot, message):
    origin = getattr(message, "forward_origin", None)
    forward_chat = getattr(origin, "chat", None)
    if message.text and not message.text.startswith("https://t.me") and not forward_chat:
        raise ContinuePropagation

    if forward_chat and forward_chat.type == enums.ChatType.CHANNEL:
        last_msg_id = getattr(origin, "message_id", None)
        if not isinstance(last_msg_id, int) or last_msg_id <= 0:
            return await message.reply("❌ Original channel message ID is unavailable. Send a message link instead.")
        chat_id = forward_chat.username or forward_chat.id

    elif message.text and message.text.startswith("https://t.me"):
        try:
            match = re.fullmatch(
                r"https://t\.me/(?:(?:c/([0-9]+))|(?:s/)?([A-Za-z][A-Za-z0-9_]*))/(?:[0-9]+/)?([1-9][0-9]*)/?",
                message.text.strip().split("?")[0])
            if not match:
                raise ValueError
            private_id, username, last = match.groups()
            chat_id = int("-100" + private_id) if private_id else username
            last_msg_id = int(last)
        except ValueError:
            return await message.reply('❌ Invalid message link!')
    else:
        raise ContinuePropagation

    try:
        chat = await bot.get_chat(chat_id)
        chat_id = chat.id
    except Exception as e:
        return await message.reply(f'❌ Error: {e}')

    if chat.type != enums.ChatType.CHANNEL:
        return await message.reply("⚠️ I can only index channels.")

    buttons = [
        [
            ui_button('⚡ START INDEXING (Skip 0)', callback_data=f'index#yes#{chat_id}#{last_msg_id}#0')
        ],
        [
            ui_button('📝 CUSTOM SKIP', callback_data=f'index#ask_skip#{chat_id}#{last_msg_id}')
        ],
        [
            ui_button('❌ CANCEL', callback_data='close_data')
        ]
    ]
    queue_note = ""
    if is_indexing_active():
        q_pos = len(INDEX_QUEUE) + 1
        queue_note = (
            f"\n\n⏳ <i>Another index is running — selecting a collection will add this "
            f"to Queue (#{q_pos}) and auto-start next.</i>"
        )
    # A standalone control card has no reply chain. Kurigram can otherwise
    # fetch replied-to messages while parsing edits to a reply card; a Telegram
    # FloodWait on that fetch can stall the collection-selection callback.
    await bot.send_message(
        message.chat.id,
        f'🗂️ <b>Ready to Index:</b>\n\n'
        f'📢 Channel: <b>{html.escape(chat.title or str(chat_id))}</b>\n'
        f'📨 Total Messages: <code>{last_msg_id}</code>{queue_note}\n\n'
        f'Choose an option:',
        reply_markup=ui_keyboard(buttons)
    )


async def index_files_to_db(lst_msg_id, chat, msg, bot, skip, collection_type="primary"):
    global _ACTIVE_JOB_KEY
    start_time = time.time()
    last_update_time = time.time()

    job = _active
    store = _store
    cursor = job.get("cursor", skip) if job else skip
    counts = job.get("counts", {}) if job else {}
    total_files = counts.get("saved", 0)
    duplicate = counts.get("duplicate", 0)
    errors = counts.get("errors", 0)
    deleted = counts.get("deleted", 0)
    no_media = counts.get("no_media", 0)
    unsupported = counts.get("unsupported", 0)
    badfiles = counts.get("badfiles", 0)
    current = counts.get("current", 0)

    try:
        chat_obj = await asyncio.wait_for(bot.get_chat(chat), STATUS_IO_TIMEOUT)
        chat_title = html.escape(chat_obj.title or str(chat))
        chat_id_str = str(chat_obj.id)
    except Exception:
        chat_title = "Unknown Channel"
        chat_id_str = str(chat)

    INDEX_BATCH_SIZE = 100
    pending_media = []

    async def _flush_batch():
        nonlocal total_files, duplicate, errors
        if not pending_media:
            return
        batch = pending_media[:]
        s, d, e = await save_files_batch(batch, collection_type=collection_type, client=bot)
        del pending_media[:len(batch)]
        total_files += s
        duplicate += d
        errors += e

    def collect(message):
        nonlocal deleted, no_media, unsupported, badfiles
        if message.empty:
            deleted += 1
            return
        elif not message.media:
            no_media += 1
            return
        elif message.media not in [enums.MessageMediaType.VIDEO, enums.MessageMediaType.DOCUMENT]:
            unsupported += 1
            return

        media = getattr(message, message.media.value, None)
        if not media:
            unsupported += 1
            return

        file_size = getattr(media, 'file_size', None) or 0
        if collection_type != 'archive' and file_size < 2097152:
            badfiles += 1
            return

        media.caption = message.caption
        pending_media.append(media)

    async def checkpoint():
        # The cursor may lag the deduplicated source writes, never lead them.
        await _flush_batch()
        if job and not errors and cursor != job.get("cursor", skip):
            async with _changes:
                if job.get("cancelled"):
                    return
                snapshot = dict(saved=total_files, duplicate=duplicate, errors=errors,
                                deleted=deleted, no_media=no_media, unsupported=unsupported,
                                badfiles=badfiles, current=current)
                await store.write({"$set": {"jobs.0.cursor": cursor, "jobs.0.counts": snapshot}})
                job["cursor"] = cursor

    async def finish(heading, hint=""):
        nonlocal msg
        elapsed = get_readable_time(time.time() - start_time)
        report = f"<b>{heading}</b>\n" + index_status_text(
            collection_type, elapsed, current, total_files, duplicate, deleted,
            no_media, unsupported, errors, badfiles)
        if hint:
            report += "\n\n" + hint
        msg = await _safe_edit(msg, bot, report)
        if LOG_CHANNEL:
            try:
                await asyncio.wait_for(bot.send_message(LOG_CHANNEL, script.LOG_INDEX_TXT.format(
                    title=chat_title, chat_id=html.escape(chat_id_str), report=report)), STATUS_IO_TIMEOUT)
            except Exception:
                logger.warning("Could not send indexing report", exc_info=True)

    async with lock:
        async def finish_cancelled():
            global _ACTIVE_JOB_KEY
            _ACTIVE_JOB_KEY = None
            temp.CANCEL = False
            await _flush_batch()
            await finish("🛑 Indexing cancelled")

        try:
            if temp.CANCEL:
                await finish_cancelled()
                return
            async for message in bot.iter_messages(chat, lst_msg_id, cursor):
                time_taken = get_readable_time(time.time() - start_time)

                if temp.CANCEL:
                    await finish_cancelled()
                    return

                if current and current % 50 == 0 and (time.time() - last_update_time > 4):
                    await checkpoint()
                    last_update_time = time.time()
                    btn = [[
                        ui_button('CANCEL', callback_data=f'index#cancel#{chat}#{lst_msg_id}#{skip}')
                    ]]
                    try:
                        await asyncio.wait_for(msg.edit_text(
                            text="<b>📊 Indexing Progress</b>\n"
                                 + index_status_text(collection_type, time_taken, current, total_files,
                                                     duplicate, deleted, no_media, unsupported, errors, badfiles),
                            reply_markup=ui_keyboard(btn)
                        ), STATUS_IO_TIMEOUT)
                    except FloodWait:
                        pass
                    except Exception as exc:
                        if "MESSAGE_NOT_MODIFIED" not in str(exc).upper():
                            logger.warning("Could not update indexing progress: %s", exc)

                if temp.CANCEL:
                    await finish_cancelled()
                    return
                collect(message)
                current += 1
                cursor = getattr(message, "id", None) or cursor + 1
                if current % INDEX_BATCH_SIZE == 0:
                    await checkpoint()

            if temp.CANCEL:
                await finish_cancelled()
                return
            await checkpoint()
            if temp.CANCEL:
                await finish_cancelled()
                return
            _ACTIVE_JOB_KEY = None
            if errors:
                await finish("⚠️ Indexing finished with errors", "🔄 Retry this range to sync Source and Master.")
            else:
                await finish("✅ Indexing complete")
        except asyncio.CancelledError:
            # A graceful stop can also commit a partially filled batch.
            if job and not job.get("cancelled") and not store.failed:
                try:
                    async with asyncio.timeout(10):
                        await checkpoint()
                except Exception:
                    logger.warning("Will replay uncommitted index batch", exc_info=True)
            raise
        except QueueUnavailable:
            raise
        except Exception:
            _ACTIVE_JOB_KEY = None
            temp.CANCEL = False
            logger.exception("Indexing failed")
            # A failed batch stays pending; retry once before reporting the
            # failure. Database writes are deduplicated on retry.
            try:
                await _flush_batch()
            except Exception:
                logger.exception("Could not save pending files after indexing failure")
            errors += 1
            await finish("❌ Indexing interrupted", "🔄 Retry this range. Some files may be missing.")
