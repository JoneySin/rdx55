import sys
from functools import partial
from services.bot import filters as filter_service
from services.bot import results

import asyncio
import html
import re
import math
import logging
from lru import LRU
from pyrogram import Client, filters
from keyboards import ui_button, ui_keyboard

from info import MAX_BOT_RESULTS, SPELL_CHECK
from utils import get_size, is_check_admin, temp, get_settings, save_group_settings
from database.ia_filterdb import get_search_results, get_db_spell_suggestions
from database.users_chats_db import db
from Script import script

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)

BUTTONS = LRU(300)
SRC_TO_SHORT = {"master": "mst", "primary": "pri", "cloud": "cld", "archive": "arc", "all": "all"}
SHORT_TO_SRC = {"mst": "master", "pri": "primary", "cld": "cloud", "arc": "archive", "all": "all"}

SPELL_SUGGESTIONS = LRU(300)

ACTIVE_DELETE_TASKS = {}

is_valid_search = filter_service.is_valid_search

start_auto_delete_timer = partial(filter_service.start_auto_delete_timer, _context)

get_spell_suggestions = partial(filter_service.get_spell_suggestions, _context)


def get_filter_ui(search, files, total, act_src, offset, chat_id, req_id, key, next_off, delay=300):
    list_items = [
        f"📁 <a href='https://t.me/{temp.U_NAME}?start=file_{chat_id}_{f['_id']}'>[{get_size(f['file_size'])}] {html.escape(str(f['file_name']), quote=False)}</a>"
        for f in files
    ]
    files_text = "\n\n".join(list_items)

    total_pages = math.ceil(total / MAX_BOT_RESULTS)
    curr_page = (int(offset) // MAX_BOT_RESULTS) + 1

    delay_min = max(1, round((delay or 0) / 60))

    header_bq = (
        f"<blockquote>🎬 <b>Total:</b> {total}\n📚 <b>Source:</b> {act_src.upper()}\n"
        f"📄 <b>Page:</b> {curr_page}/{total_pages}</blockquote>"
    )
    footer_bq = f"<blockquote>⚠️ This message will delete in {delay_min}m.</blockquote>" if delay else ""

    cap = f"{header_bq}\n\n{files_text}\n\n{footer_bq}".rstrip()

    btn = []

    act_src_lower = act_src.lower()
    act_src_short = SRC_TO_SHORT.get(act_src_lower, "all")

    nav = []
    prev_off = int(offset) - MAX_BOT_RESULTS
    if prev_off >= 0:
        nav.append(ui_button("◀️ Prev", callback_data=f"nav_{req_id}_{key}_{prev_off}_{act_src_short}"))

    if next_off:
        nav.append(ui_button("Next ▶️", callback_data=f"nav_{req_id}_{key}_{next_off}_{act_src_short}"))

    if nav:
        btn.append(nav)

    return cap, ui_keyboard(btn) if btn else None


def get_settings_markup(settings):
    s_del = "✅ ON" if settings.get("auto_delete", True) else "❌ OFF"
    s_spl = "✅ ON" if settings.get("spell_check", True) else "❌ OFF"
    buttons = [
        [ui_button(f"⏳ Auto Delete: {s_del}", callback_data="set_toggle_auto_delete")],
        [ui_button(f"🧠 Spell Check: {s_spl}", callback_data="set_toggle_spell_check")],
        [ui_button("❌ Close Panel", callback_data="close_admin_panel")],
    ]
    return ui_keyboard(buttons)


_settings_admin = partial(filter_service._settings_admin, _context)


@Client.on_message(filters.command("settings") & filters.group)
async def group_settings_panel(client, message):
    return await filter_service.group_settings_panel(_context, client, message)


@Client.on_callback_query(filters.regex(r"^set_toggle_"))
async def toggle_settings_callback(client, query):
    return await filter_service.toggle_settings_callback(_context, client, query)


@Client.on_callback_query(filters.regex(r"^close_admin_panel"))
async def close_admin_panel(client, query):
    return await filter_service.close_admin_panel(_context, client, query)


@Client.on_message(filters.command("search") & filters.group)
async def search_toggle(client, message):
    return await filter_service.search_toggle(_context, client, message)


@Client.on_message(filters.private & filters.text & filters.incoming)
async def pm_search(client, message):
    return await filter_service.pm_search(_context, client, message)


@Client.on_message(filters.group & filters.text & filters.incoming)
async def group_search(client, message):
    return await filter_service.group_search(_context, client, message)


auto_filter = partial(results.auto_filter, _context)


@Client.on_callback_query(filters.regex(r"^close_(?!admin_panel)"))
async def close_callback(client, query):
    return await filter_service.close_callback(_context, client, query)


_edit_results = partial(results._edit_results, _context)


@Client.on_callback_query(filters.regex(r"^spellchk_"))
async def spell_check_handler(client, query):
    return await results.spell_check_handler(_context, client, query)


@Client.on_callback_query(filters.regex(r"^nav_"))
async def pagination_handler(client, query):
    return await results.pagination_handler(_context, client, query)
