import sys
from functools import partial
from services.bot import delivery
from services.bot import settings
from services.bot import menu
from services.bot import moderation

import asyncio
import html
import logging
import secrets
from time import time as time_now
from pyrogram import Client, filters, enums
from pyrogram.errors import FloodWait
from pyrogram.types import WebAppInfo
from keyboards import ui_button, ui_keyboard

from Script import script
from database.ia_filterdb import (
    get_file_details,
    delete_files,
    preview_source_delete,
    execute_source_delete_preview,
    get_group_for_file,
    get_files_by_ids,
    get_groups_by_ids,
    sync_master_collection,
    is_master_sync_running,
)
from database.users_chats_db import db

from info import URL, BIN_CHANNEL, ADMINS, LOG_CHANNEL, IS_STREAM, PM_FILE_DELETE_TIME, PROTECT_CONTENT
from utils import get_settings, get_size, temp, get_readable_time, get_wish, get_seconds
from stream_security import sign_params, PUBLIC_LINK_TTL, STREAM_TTL, MAX_ADMIN_TTL
from web.utils.media_info import prime_media_info

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)
ACCESS_DENIED = "❌ Access denied."


def _to_https_url(raw_url: str) -> str:
    url = raw_url.strip() if raw_url else ""
    if not url:
        return ""
    if url.startswith("http://"):
        url = "https://" + url[len("http://") :]
    if not url.startswith("https://"):
        url = f"https://{url}"
    return url


def _build_mini_app_url(base_url: str) -> str:
    url = _to_https_url(base_url)
    return f"{url.rstrip('/')}/miniapp" if url else ""


def _is_private_chat(chat) -> bool:
    if not chat:
        return False
    ctype = getattr(chat, "type", None)
    if ctype is not None:
        return ctype == enums.ChatType.PRIVATE
    cid = getattr(chat, "id", None)
    return isinstance(cid, int) and cid > 0


def _watch_button(label: str, msg_id: int, query_str: str, chat=None):
    watch_url = f"{URL}watch/{msg_id}?{query_str}"
    if _is_private_chat(chat):
        return ui_button(label, web_app=WebAppInfo(url=_to_https_url(watch_url)))
    return ui_button(label, url=watch_url)


MINI_APP_URL = _build_mini_app_url(URL)

_GROUP_SEND_ACTIVE = set()
# This gate applies only to Send All, never to thumbnail loading or other sends.
_GROUP_SEND_LOCK = asyncio.Lock()
_GROUP_SEND_INTERVAL = 0.5
_group_send_not_before = 0.0


_send_group_media = partial(delivery._send_group_media, _context)


_clear_web_search_cache = delivery._clear_web_search_cache


_cleanup_bot_deleted_files = partial(delivery._cleanup_bot_deleted_files, _context)


load_send_all_setting = partial(settings.load_send_all_setting, _context)


load_search_mode = partial(settings.load_search_mode, _context)


def _group_member_order(group):
    members = list(dict.fromkeys(str(x) for x in (group.get("file_ids") or [])))
    if (group.get("group_type") or "quality") != "series":
        return members
    saved = [str(x) for x in (group.get("episode_order") or [])]
    member_ids = set(members)
    return list(dict.fromkeys([x for x in saved if x in member_ids] + members))


def _group_action_label(group):
    count = len({str(x) for x in (group.get("file_ids") or [])})
    if (group.get("group_type") or "quality") == "series":
        return f"⚡Send All {count} Files"
    return f"♻️Send All {count} Files"


def _group_button(group):
    if not group or len(group.get("file_ids") or []) < 2:
        return None
    return [
        ui_button(
            _group_action_label(group),
            callback_data=f"grp#{group['_id']}",
            style=enums.ButtonStyle.PRIMARY,
        )
    ]


def _file_caption(template, file):
    return (template or script.FILE_CAPTION).format(
        file_name=html.escape(str(file.get("file_name", "File")), quote=False),
        file_size=get_size(file.get("file_size") or 0),
    )


build_stats_texts = partial(menu.build_stats_texts, _context)


def _main_menu():
    return ui_keyboard(
        [
            [ui_button("🍿 Open Mini App", web_app=WebAppInfo(url=MINI_APP_URL))],
            [ui_button("+ Add to Group +", url=f"https://t.me/{temp.U_NAME}?startgroup=start")],
            [
                ui_button("👨‍🚒 Help Menu", callback_data="help"),
                ui_button("📊 Global Stats", callback_data="stats"),
            ],
        ]
    )


@Client.on_message(filters.command("start") & filters.incoming)
async def start(client, message):
    return await delivery.start(_context, client, message)


_settings_lock = asyncio.Lock()


_save_setting = partial(settings._save_setting, _context)


def _send_panel():
    current = "ON" if temp.SEND_ALL_ENABLED else "OFF"
    return (
        f"⚙️ <b>Send All Buttons · {current}</b>\n/sendAll on  ·  /sendAll off",
        ui_keyboard(
            [
                [
                    ui_button(("✅ " if current == v else "") + v, callback_data="sendall#" + v.lower())
                    for v in ("ON", "OFF")
                ]
            ]
        ),
    )


@Client.on_message(filters.command(["sendall", "send_all"]) & filters.user(ADMINS))
async def send_all_toggle(client, message):
    return await settings.send_all_toggle(_context, client, message)


@Client.on_callback_query(filters.regex(r"^sendall#(on|off)$"))
async def send_all_cb(client, query):
    return await settings.send_all_cb(_context, client, query)


SEARCH_MODE_LABELS = {
    "master": "🌟 All",
    "primary": "🟢 Primary",
    "cloud": "🔵 Cloud",
    "archive": "🟣 Archive",
}


def _search_mode_text(current):
    return (
        "🔍 <b>Search Mode</b>\n\n"
        f"Current: <b>{SEARCH_MODE_LABELS.get(current, current.upper())}</b>\n\n"
        "• <b>🌟 All</b> — default; deduped union of Primary + Cloud + Archive "
        "(every file exactly once — fastest, no duplicates)\n"
        "• <b>Primary / Cloud / Archive</b> — search only in that collection\n"
        "This mode applies to the whole bot (PM + groups)."
    )


def _search_mode_markup(current):
    def label(mode):
        return ("✅ " if mode == current else "") + SEARCH_MODE_LABELS[mode]

    return ui_keyboard(
        [
            [
                ui_button(label("master"), callback_data="mode#master"),
                ui_button(label("primary"), callback_data="mode#primary"),
            ],
            [
                ui_button(label("cloud"), callback_data="mode#cloud"),
                ui_button(label("archive"), callback_data="mode#archive"),
            ],
            [
                ui_button("❌ Close", callback_data="close_data"),
            ],
        ]
    )


@Client.on_message(filters.command("mode") & filters.user(ADMINS))
async def search_mode_cmd(client, message):
    return await settings.search_mode_cmd(_context, client, message)


@Client.on_callback_query(filters.regex(r"^mode#"))
async def search_mode_cb(client, query):
    return await settings.search_mode_cb(_context, client, query)


@Client.on_message(filters.command("sync_master") & filters.user(ADMINS))
async def sync_master_cmd(client, message):
    return await settings.sync_master_cmd(_context, client, message)


@Client.on_callback_query(filters.regex(r"^grp#"))
async def send_group_files(client, query):
    return await delivery.send_group_files(_context, client, query)


@Client.on_message(filters.command("stats") & filters.user(ADMINS))
async def stats(_, message):
    return await menu.stats(_context, _, message)


# Confirmations are intentionally process-local: a restart invalidates them safely.
_DELETE_PREVIEWS = {}
_DELETE_PREVIEW_TTL = 300
_DELETE_PREVIEW_MAX = 10


def _expire_delete_previews():
    now = time_now()
    for token, entry in list(_DELETE_PREVIEWS.items()):
        if entry["expires"] <= now:
            _DELETE_PREVIEWS.pop(token, None)


@Client.on_message(filters.command("delete") & filters.user(ADMINS))
async def delete_file_cmd(client, message):
    return await moderation.delete_file_cmd(_context, client, message)


@Client.on_callback_query(filters.regex(r"^delpreview#(?:yes|no)#[A-Za-z0-9_-]+$"))
async def delete_preview_callback(client, query):
    return await moderation.delete_preview_callback(_context, client, query)


@Client.on_message(filters.command("delete_all") & filters.user(ADMINS))
async def delete_all_cmd(client, message):
    return await moderation.delete_all_cmd(_context, client, message)


@Client.on_message(filters.command("link") & filters.user(ADMINS))
async def link_generator(client, message):
    return await delivery.link_generator(_context, client, message)


@Client.on_callback_query(filters.regex(r"^(help|user_cmds|admin_cmds|stats|back_start)$"))
async def ui_cb(client, query):
    return await menu.ui_cb(_context, client, query)


@Client.on_callback_query(filters.regex(r"^confirm_del#"))
async def confirm_del(client, query):
    return await moderation.confirm_del(_context, client, query)


@Client.on_callback_query(filters.regex(r"^stream#"))
async def stream_cb(client, query):
    return await delivery.stream_cb(_context, client, query)
