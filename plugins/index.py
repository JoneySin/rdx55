import sys
from functools import partial
from services.bot import index_queue
from services.bot import ingest

import re
import time
import asyncio
import logging
from collections import deque
from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from input_waiter import wait_for_user_message
from info import ADMINS, LOG_CHANNEL
from database.ia_filterdb import save_files_batch
from keyboards import ui_button, ui_keyboard
from utils import temp, get_readable_time
from Script import script

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)
lock = asyncio.Lock()
INDEX_QUEUE = deque()
_QUEUE_ACTIVE = False
_QUEUE_SEQ = 0
_ACTIVE_MSG_KEY = None
_ACTIVE_JOB_KEY = None


def is_indexing_active():
    return _QUEUE_ACTIVE or lock.locked()


def _msg_key(msg):
    chat_id = getattr(getattr(msg, "chat", None), "id", None)
    msg_id = getattr(msg, "id", None)
    return (chat_id, msg_id) if (chat_id is not None and msg_id is not None) else None


# Do not let an unresponsive status update hold up the queue indefinitely.
STATUS_IO_TIMEOUT = 15


_safe_edit = partial(index_queue._safe_edit, _context)


def collection_picker_markup(chat, lst_msg_id, skip):
    return ui_keyboard(
        [
            [
                ui_button("✅ PRIMARY", callback_data=f"index#start#{chat}#{lst_msg_id}#{skip}#primary"),
                ui_button("📂 CLOUD", callback_data=f"index#start#{chat}#{lst_msg_id}#{skip}#cloud"),
            ],
            [ui_button("📦 ARCHIVES", callback_data=f"index#start#{chat}#{lst_msg_id}#{skip}#archive")],
            [ui_button("❌ CANCEL", callback_data="close_data")],
        ]
    )


async def show_collection_picker(query, chat, lst_msg_id, skip):
    await query.message.edit(
        "🗂️ <b>Select Collection to Index:</b>\n"
        f"⏭️ Skip: <code>{skip}</code>\n\n"
        "• <b>PRIMARY</b> - Main database\n"
        "• <b>CLOUD</b> - Cloud storage\n"
        "• <b>ARCHIVES</b> - Archive storage",
        reply_markup=collection_picker_markup(chat, lst_msg_id, skip),
    )


def index_status_text(
    collection_type, time_taken, current, saved, duplicate, deleted, no_media, unsupported, errors, badfiles
):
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


@Client.on_callback_query(filters.regex(r"^index#"))
async def index_files(bot, query):
    return await index_queue.index_files(_context, bot, query)


@Client.on_message(filters.private & filters.user(ADMINS) & (filters.forwarded | filters.text))
async def auto_index(bot, message):
    return await ingest.auto_index(_context, bot, message)


index_files_to_db = partial(ingest.index_files_to_db, _context)
