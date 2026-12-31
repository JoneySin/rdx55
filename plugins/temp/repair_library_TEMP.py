import sys
from functools import partial
from services.bot import repair
from services.bot import repair_jobs

import asyncio
import logging
import re
import secrets
import time
from dataclasses import dataclass, field

from pyrogram import Client, filters
from pyrogram.errors import FloodWait
from keyboards import ui_button, ui_keyboard
from media_queue import background_send

from database.ia_filterdb import (
    FILE_COLLECTIONS,
    META_SCHEMA_VERSION,
    RESOLUTION_FAILURE_FIELD,
    UNVERIFIED_RESOLUTION,
    resolution_status,
    RESOLUTION_PROBE_VERSION,
    RESOLUTION_POLICY_FIELD,
    LEGACY_POSTER,
    has_legacy_poster,
    apply_media_meta_update,
    groups,
    best_thumbnail_id,
    build_meta_migration_query,
    msg_media,
    propagate_file_fields,
    stored_thumbnail_fields,
)
from info import ADMINS, BIN_CHANNEL, LOG_CHANNEL, MEDIA_STORAGE_CHANNEL
from media_probe import VIDEO_EXTS, probe_telegram_file, should_probe_media, video_thumbnail
import library_maintenance
from library_maintenance import ERROR_FIELD, FAILED_QUERY, PROBE_ERROR_FIELD, RETRY_FIELD, REVIEWED_FIELD
from utils import get_readable_time
from web.search_api import _invalidate_search_caches, thumb_cache

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)
DELETE_BATCH = 100
REPAIR_PAGE_SIZE = 500
REPAIR_PAGE_ATTEMPTS = 3
_REPAIR_PROJECTION = {
    "_id": 1,
    "file_ref": 1,
    "file_id": 1,
    "file_name": 1,
    "file_size": 1,
    "file_type": 1,
    "meta": 1,
    "thumb_url": 1,
    "thumb_source": 1,
    "thumb_admin_set": 1,
    "thumb_revision": 1,
    "is_thumb_permanent": 1,
    ERROR_FIELD: 1,
    PROBE_ERROR_FIELD: 1,
    RESOLUTION_FAILURE_FIELD: 1,
    RESOLUTION_POLICY_FIELD: 1,
    RETRY_FIELD: 1,
    "quality_override": 1,
    REVIEWED_FIELD: 1,
}
# A schema version only says metadata was stored, not that dimensions were
# successfully read from the file.
_VIDEO_FILENAME = re.compile(
    r"(?:\.|\s)(?:" + "|".join(sorted(re.escape(ext[1:]) for ext in VIDEO_EXTS)) + r")\s*$", re.I
)
_VIDEO_TYPES = ("video", "animation", "videonote", "video_note")
_VIDEO_FILTER = {
    "$or": [
        {"file_type": {"$in": list(_VIDEO_TYPES)}},
        {"meta.mime": {"$regex": r"^video/", "$options": "i"}},
        {"file_name": _VIDEO_FILENAME},
    ]
}
RESOLUTION_QUERY = {
    **UNVERIFIED_RESOLUTION,
    "$or": [{RESOLUTION_FAILURE_FIELD: True}, _VIDEO_FILTER],
}
# New Telegram previews still need a durable backup. Keep existing posters
# unless an explicit thumbnail error is being retried.
THUMB_QUERY = {
    "$nor": [{**LEGACY_POSTER, ERROR_FIELD + ".stage": {"$not": re.compile("^Thumbnail")}}],
    "thumb_source": {"$ne": "web"},
    "thumb_admin_set": {"$ne": True},
    "is_thumb_permanent": {"$ne": True},
    "$or": [{"thumb_url": {"$ne": "NO_THUMB"}}, _VIDEO_FILTER],
}


@dataclass
class RepairRun:
    scope: str = "new"
    token: str = field(default_factory=lambda: secrets.token_hex(6))
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    status: object = None
    total: int = 0
    scanned: int = 0
    meta: int = 0
    probed: int = 0
    pending_resolution: int = 0
    already_verified: int = 0
    admin_verified: int = 0
    probe_failed: int = 0
    thumbs: int = 0
    no_thumb: int = 0
    kept: int = 0
    errors: int = 0
    cleanup_errors: int = 0
    group_errors: int = 0
    started: float = field(default_factory=time.monotonic)

    _current_id: object = field(default_factory=object)
    _counted: set = field(default_factory=set)
    thumbnail_error: dict = None

    def begin_file(self, fid):
        # Copies are processed consecutively. Share the outcome of an
        # expensive failed extraction while still claiming each copy.
        if self._current_id != fid:
            self._current_id = fid
            self._counted.clear()
            self.thumbnail_error = None
            self.scanned += 1

    def count(self, metric):
        if metric == "kept" and "thumbs" in self._counted:
            return
        if metric == "thumbs" and "kept" in self._counted:
            self.kept -= 1
            self._counted.remove("kept")
        if metric not in self._counted:
            setattr(self, metric, getattr(self, metric) + 1)
            self._counted.add(metric)

    @property
    def claim(self):
        return "running:" + self.token


_active_run = None
_menus = {}
_SCOPES = {"new": "New files only", "failed": "Retry failed files"}


def _scope_query(scope, token=None):
    if scope == "failed":
        # A failed probe is mirrored to other copies. Do not probe those again
        # this run unless they have independent unfinished work.
        if token:
            return {
                "$and": [
                    FAILED_QUERY,
                    {"$or": [{RETRY_FIELD: {"$exists": True}}, {PROBE_ERROR_FIELD + ".run": {"$ne": token}}]},
                ]
            }
        return FAILED_QUERY
    if scope != "new":
        raise ValueError("Unknown repair scope")
    # Dismissing an unrelated error is not resolution verification.
    return {
        "$nor": [*FAILED_QUERY["$or"], LEGACY_POSTER],
        "$or": [
            RESOLUTION_QUERY,
            {REVIEWED_FIELD: {"$ne": True}, "$or": [build_meta_migration_query(), THUMB_QUERY]},
        ],
    }


def _error(stage, reason):
    return {"stage": stage, "reason": reason, "at": int(time.time())}


def _is_video(doc):
    meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
    return (
        doc.get("file_type") in _VIDEO_TYPES
        or str(meta.get("mime") or "").lower().startswith("video/")
        or bool(_VIDEO_FILENAME.search(str(doc.get("file_name") or "")))
    )


def _needs_thumb(doc):
    if has_legacy_poster(doc) and not (doc.get(ERROR_FIELD) or {}).get("stage", "").startswith("Thumbnail"):
        return False
    return (
        doc.get("thumb_source") != "web"
        and doc.get("thumb_admin_set") is not True
        and doc.get("is_thumb_permanent") is not True
        and (doc.get("thumb_url") != "NO_THUMB" or _is_video(doc))
    )


def _needs_meta(doc):
    meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
    mime = meta.get("mime")
    return "err" not in meta and (
        meta.get("v") != META_SCHEMA_VERSION
        or (
            doc.get("file_type") == "document"
            and isinstance(mime, str)
            and (mime.startswith("video/") or mime.startswith("audio/"))
        )
    )


def _needs_resolution(doc):
    return resolution_status(doc) in ("pending", "failed") and (
        doc.get(RESOLUTION_FAILURE_FIELD) is True or _is_video(doc)
    )


def _valid_dimensions(probed):
    try:
        w, h = int(probed.get("w") or 0), int(probed.get("h") or 0)
        return 16 <= w <= 7680 and 16 <= h <= 4320
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False


def _buttons(run):
    return ui_keyboard([[ui_button("🛑 Cancel repair", callback_data=f"repair_cancel:{run.token}")]])


def _summary(run, heading):
    lines = [
        f"<b>{heading}</b>",
        f"⏱ {get_readable_time(time.monotonic() - run.started)}",
        "",
        f"<b>📚 {_SCOPES[run.scope]}</b>",
        f"Checked: <code>{run.scanned:,}</code>  ·  Initially pending: <code>{run.total:,}</code>",
        f"Resolution pending at start: <code>{run.pending_resolution:,}</code>",
        "",
        "<b>🛠 Repair results</b>",
        f"🎬 Metadata updated: <code>{run.meta:,}</code>",
        f"📐 Verified by repair now: <code>{run.probed:,}</code>",
        f"Previously verified by repair: <code>{run.already_verified:,}</code>",
        f"Quality set by admin: <code>{run.admin_verified:,}</code>",
        f"🖼 Thumbnails saved: <code>{run.thumbs:,}</code>",
        f"🔒 Existing posters kept: <code>{run.kept:,}</code>",
        f"📭 No thumbnail: <code>{run.no_thumb:,}</code>",
    ]
    if run.probe_failed or run.errors or run.cleanup_errors or run.group_errors:
        lines.extend(["", "<b>⚠️ Needs attention</b>"])
        if run.probe_failed:
            lines.append(f"🔄 Resolution probe failed (retry): <code>{run.probe_failed:,}</code>")
        if run.errors:
            lines.append(f"❗ Errors: <code>{run.errors:,}</code>")
        if run.group_errors:
            lines.append(f"↳ Includes group covers: <code>{run.group_errors:,}</code>")
        if run.cleanup_errors:
            lines.append(f"🧹 Cleanup failures: <code>{run.cleanup_errors:,}</code>")
        if not heading.endswith("running") and (run.probe_failed or run.errors):
            lines.append("\nReview Admin → Failed Files or choose Retry failed files in /repair_library.")
    return "\n".join(lines)


_show = partial(repair._show, _context)


_pause = repair._pause


_flush_messages = partial(repair._flush_messages, _context)


_update_thumb = partial(repair._update_thumb, _context)


_sync_thumb = partial(repair._sync_thumb, _context)


_thumbnail_bytes = partial(repair._thumbnail_bytes, _context)


_repair_file = partial(repair._repair_file, _context)


_read_repair_page = partial(repair_jobs._read_repair_page, _context)


_process_record = partial(repair_jobs._process_record, _context)


repair_web_preview = partial(repair_jobs.repair_web_preview, _context)


retry_file = partial(repair_jobs.retry_file, _context)


_pending_files = partial(repair_jobs._pending_files, _context)


run_repair = partial(repair_jobs.run_repair, _context)


@Client.on_message(filters.command("repair_library") & filters.user(ADMINS))
async def repair_library_cmd(client, message):
    return await repair_jobs.repair_library_cmd(_context, client, message)


@Client.on_callback_query(filters.regex(r"^repair_scope:(new|failed|cancel)$"))
async def repair_scope(client, query):
    return await repair_jobs.repair_scope(_context, client, query)


@Client.on_callback_query(filters.regex(r"^repair_cancel:"))
async def repair_cancel(client, query):
    return await repair_jobs.repair_cancel(_context, client, query)
