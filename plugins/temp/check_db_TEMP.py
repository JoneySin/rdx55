import sys
from functools import partial
from services.bot import transfer

import asyncio
import time
import secrets
from pymongo import AsyncMongoClient
from pyrogram import Client, filters
from keyboards import ui_button, ui_keyboard
from info import ADMINS, DATABASE_URL, DATABASE_NAME

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

BATCH_SIZE = 500
STATUS_EDIT_INTERVAL = 4
DECISION_TIMEOUT = 300

PENDING = {}
ACTIVE = {}
SOURCE = {}
DECISION_FUTURES = {}


def _size_fmt(num_bytes):
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if num_bytes < 1024:
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.2f} PB"


def _progress_bar(done, total, width=12):
    pct = 0 if total <= 0 else min(100, int(done * 100 / total))
    filled = int(width * pct / 100)
    return "▓" * filled + "░" * (width - filled) + f" {pct}%"


@Client.on_message(filters.private & filters.user(ADMINS) & filters.command("check_db"))
async def check_db_cmd(bot, message):
    return await transfer.check_db_cmd(_context, bot, message)


@Client.on_callback_query(filters.user(ADMINS) & filters.regex(r"^dbop:"))
async def dbop_callback(bot, cq):
    return await transfer.dbop_callback(_context, bot, cq)


_forget_uri = transfer._forget_uri


_clear = partial(transfer._clear, _context)


_expire = partial(transfer._expire, _context)


_report = transfer._report


@Client.on_message(filters.private & filters.user(ADMINS) & filters.command("cancel"))
async def cancel_pending(bot, message):
    return await transfer.cancel_pending(_context, bot, message)


@Client.on_callback_query(filters.user(ADMINS) & filters.regex(r"^existwarn:"))
async def existing_collection_decision(bot, cq):
    return await transfer.existing_collection_decision(_context, bot, cq)


_decision = partial(transfer._decision, _context)


_insert_batch = transfer._insert_batch


_indexes = transfer._indexes


_copy = partial(transfer._copy, _context)


_collection_id = transfer._collection_id


@Client.on_message(
    filters.private & filters.user(ADMINS) & filters.text & ~filters.command(["check_db", "cancel"])
)
async def receive_new_url(bot, message):
    return await transfer.receive_new_url(_context, bot, message)
