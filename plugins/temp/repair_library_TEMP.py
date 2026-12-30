import asyncio
import logging
import random
import re
import secrets
import time
from dataclasses import dataclass, field

from pyrogram import Client, filters
from pyrogram.errors import BadRequest, FloodWait, MessageNotModified
from pymongo import ReturnDocument
from pymongo.errors import AutoReconnect, CursorNotFound
from keyboards import ui_button, ui_keyboard

from database.ia_filterdb import (
    FILE_COLLECTIONS, META_SCHEMA_VERSION, RESOLUTION_FAILURE_FIELD, RESOLUTION_MANUAL_FIELD,
    RESOLUTION_PROBE_VERSION, apply_media_meta_update, groups,
    best_thumbnail_id, build_meta_migration_query, msg_media, propagate_file_fields,
)
from info import ADMINS, BIN_CHANNEL, LOG_CHANNEL, MEDIA_STORAGE_CHANNEL
from media_probe import VIDEO_EXTS, probe_telegram_file, should_probe_media
import library_maintenance
from library_maintenance import ERROR_FIELD, FAILED_QUERY, PROBE_ERROR_FIELD, RETRY_FIELD, REVIEWED_FIELD
from utils import get_readable_time
from web.search_api import _invalidate_search_caches, thumb_cache

logger = logging.getLogger(__name__)
THUMB_QUERY = {"thumb_url": {"$not": re.compile(r"^TG_ID:"), "$ne": "NO_THUMB"},
               "thumb_source": {"$ne": "web"}, "thumb_admin_set": {"$ne": True}}
DELETE_BATCH = 100
REPAIR_PAGE_SIZE = 25
REPAIR_PAGE_ATTEMPTS = 3
_REPAIR_PROJECTION = {"_id": 1, "file_ref": 1, "file_id": 1, "file_name": 1,
                      "file_size": 1, "file_type": 1, "meta": 1,
                      "thumb_url": 1, "thumb_source": 1, "thumb_admin_set": 1,
                      "thumb_revision": 1, ERROR_FIELD: 1,
                      RESOLUTION_FAILURE_FIELD: 1, RESOLUTION_MANUAL_FIELD: 1}
# A schema version only says metadata was stored, not that dimensions were
# successfully read from the file. Re-probe older records once, including v2.
_VIDEO_FILENAME = re.compile(r"(?:\.|\s)(?:" + "|".join(sorted(re.escape(ext[1:]) for ext in VIDEO_EXTS)) + r")\s*$", re.I)
RESOLUTION_QUERY = {"$and": [
    {"meta.resolution_probe_v": {"$ne": RESOLUTION_PROBE_VERSION}},
    {RESOLUTION_MANUAL_FIELD: {"$ne": True}},
    {"$or": [
        {RESOLUTION_FAILURE_FIELD: True},
        {"file_type": {"$in": ["video", "animation", "videonote", "video_note"]}},
        {"meta.mime": {"$regex": r"^video/", "$options": "i"}},
        {"file_name": _VIDEO_FILENAME},
    ]},
]}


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
    probe_failed: int = 0
    thumbs: int = 0
    no_thumb: int = 0
    errors: int = 0
    cleanup_errors: int = 0
    group_errors: int = 0
    started: float = field(default_factory=time.monotonic)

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
            return {"$and": [FAILED_QUERY, {"$or": [
                {RETRY_FIELD: {"$exists": True}}, {PROBE_ERROR_FIELD + ".run": {"$ne": token}}
            ]}]}
        return FAILED_QUERY
    if scope != "new":
        raise ValueError("Unknown repair scope")
    return {"$and": [{"$or": [build_meta_migration_query(), RESOLUTION_QUERY, THUMB_QUERY]},
                     {"$nor": FAILED_QUERY["$or"]}, {REVIEWED_FIELD: {"$ne": True}}]}


def _error(stage, reason):
    return {"stage": stage, "reason": reason, "at": int(time.time())}


def _needs_thumb(doc):
    thumb = doc.get("thumb_url")
    return (doc.get("thumb_source") != "web" and doc.get("thumb_admin_set") is not True and thumb != "NO_THUMB"
            and not (isinstance(thumb, str) and thumb.startswith("TG_ID:")))


def _needs_meta(doc):
    meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
    mime = meta.get("mime")
    return ("err" not in meta and
            (meta.get("v") != META_SCHEMA_VERSION or
             (doc.get("file_type") == "document" and isinstance(mime, str)
              and (mime.startswith("video/") or mime.startswith("audio/")))))


def _needs_resolution(doc):
    meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
    if meta.get("resolution_probe_v") == RESOLUTION_PROBE_VERSION or doc.get(RESOLUTION_MANUAL_FIELD) is True:
        return False
    mime = str(meta.get("mime") or "").lower()
    return (doc.get(RESOLUTION_FAILURE_FIELD) is True
            or doc.get("file_type") in ("video", "animation", "videonote", "video_note")
            or mime.startswith("video/") or bool(_VIDEO_FILENAME.search(str(doc.get("file_name") or ""))))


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
        "<i>Source and Master copies count separately.</i>",
        "",
        "<b>🛠 Repair results</b>",
        f"🎬 Metadata updated: <code>{run.meta:,}</code>",
        f"📐 Resolution verified: <code>{run.probed:,}</code>",
        f"🖼 Thumbnails saved: <code>{run.thumbs:,}</code>",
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


async def _show(run, text, running=True):
    try:
        await run.status.edit(text, reply_markup=_buttons(run) if running else None)
    except MessageNotModified:
        pass
    except Exception:
        logger.warning("Could not update repair progress", exc_info=True)


async def _pause(run, seconds):
    try:
        await asyncio.wait_for(run.stop.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


async def _flush_messages(client, pending, run):
    while pending:
        batch = pending[:DELETE_BATCH]
        del pending[:DELETE_BATCH]
        try:
            await client.delete_messages(BIN_CHANNEL, batch)
        except FloodWait as exc:
            await asyncio.sleep(exc.value + 1)
            try:
                await client.delete_messages(BIN_CHANNEL, batch)
            except Exception:
                run.cleanup_errors += len(batch)
                logger.warning("Could not clean repair messages", exc_info=True)
        except Exception:
            run.cleanup_errors += len(batch)
            logger.warning("Could not clean repair messages", exc_info=True)


async def _update_thumb(collection, doc, value):
    observed_thumb = doc["thumb_url"] if "thumb_url" in doc else {"$exists": False}
    revision = secrets.token_hex(16)
    result = await collection.update_one(
        {"$and": [{"_id": doc["_id"], "thumb_url": observed_thumb}, THUMB_QUERY]},
        {"$set": {**value, "thumb_revision": revision}})
    if result.modified_count:
        await _sync_thumb(collection, doc["_id"], value, revision)
    return result


async def _sync_thumb(collection, fid, value, revision):
    try:
        slots = [{"thumb_url": {"$exists": False}}, {"thumb_url": ""}, {"thumb_url": None}]
        if str(value.get("thumb_url", "")).startswith("TG_ID:"):
            slots.append({"thumb_url": "NO_THUMB"})
        await propagate_file_fields(
            fid, set_fields={**value, "thumb_revision": revision},
            guard={"$or": slots, "thumb_source": {"$ne": "web"}, "thumb_admin_set": {"$ne": True}},
            skip_collections=[collection], strict=True)
        await groups.update_many({"thumb_fid": fid}, {"$set": {"thumb_revision": revision}})
    finally:
        for cname in FILE_COLLECTIONS:
            thumb_cache.pop(f"{cname}:{fid}", None)
        _invalidate_search_caches()


async def _repair_file(client, collection, doc, run, pending):
    need_meta, need_thumb = _needs_meta(doc), _needs_thumb(doc)
    need_resolution = _needs_resolution(doc)
    if doc.get(RESOLUTION_FAILURE_FIELD) and not need_resolution:
        await collection.update_one(
            {"_id": doc["_id"], RETRY_FIELD: run.claim, "$or": [
                {"meta.resolution_probe_v": RESOLUTION_PROBE_VERSION}, {RESOLUTION_MANUAL_FIELD: True}]},
            {"$unset": {RESOLUTION_FAILURE_FIELD: "", PROBE_ERROR_FIELD: ""}})
    # Retry the failed write even if the thumbnail itself was already saved.
    if (doc.get(ERROR_FIELD) or {}).get("stage") == "Cover sync" and not need_thumb:
        try:
            value = {"thumb_url": doc.get("thumb_url")}
            if str(value["thumb_url"]).startswith("TG_ID:"):
                value["is_thumb_permanent"] = True
            await _sync_thumb(collection, doc["_id"], value, doc.get("thumb_revision") or secrets.token_hex(16))
        except Exception as exc:
            run.group_errors += 1
            return _error("Cover sync", f"Could not refresh related thumbnails ({type(exc).__name__}).")
    if not need_meta and not need_resolution and not need_thumb:
        return None
    fid = doc.get("file_ref") or doc.get("file_id") or doc.get("_id")
    if not fid:
        return _error("Telegram", "No media reference is available.")
    for attempt in range(4):
        msg = None
        stage = "Telegram fetch"
        try:
            msg = await client.send_cached_media(chat_id=BIN_CHANNEL, file_id=fid)
            media = msg_media(msg)
            if not media:
                return _error(stage, "The cached Telegram message contains no media.")
            if need_meta or need_resolution:
                stage = "Metadata"
                probed, diagnostics = {}, {}
                name = str(getattr(media, "file_name", None) or doc.get("file_name") or "")
                probe_needed = need_resolution or (
                    doc.get(RESOLUTION_MANUAL_FIELD) is not True and should_probe_media(media, name))
                if probe_needed:
                    try:
                        probed = await probe_telegram_file(
                            client, getattr(media, "file_id", None) or fid,
                            file_size=getattr(media, "file_size", None) or doc.get("file_size") or 0,
                            file_name=name, diagnostics=diagnostics) or {}
                    except FloodWait:
                        raise
                    except Exception as exc:
                        diagnostics["reason"] = f"Video probe stopped ({type(exc).__name__})."
                        logger.warning("Media probe failed for %s", doc.get("_id"), exc_info=True)
                if probe_needed and not _valid_dimensions(probed):
                    # Do not overwrite dimensions, migrate v2, or mark this video
                    # as verified when probing failed. Keep it retryable.
                    reason = diagnostics.get("reason") or (
                        "Dimensions are outside the supported 16×16 to 7680×4320 range."
                        if probed.get("w") and probed.get("h") else
                        "No readable video dimensions were found in the sampled data.")
                    failure = {RESOLUTION_FAILURE_FIELD: True,
                               PROBE_ERROR_FIELD: {**_error("Resolution", reason), "run": run.token}}
                    guard = {"meta.resolution_probe_v": {"$ne": RESOLUTION_PROBE_VERSION},
                             RESOLUTION_MANUAL_FIELD: {"$ne": True}, REVIEWED_FIELD: {"$ne": True}}
                    failed = await collection.update_one({"_id": doc["_id"], **guard}, {"$set": failure})
                    run.probe_failed += int(bool(failed.matched_count))
                    await propagate_file_fields(doc["_id"], set_fields=failure,
                                                guard=guard, skip_collections=[collection], strict=True)
                    logger.warning("Resolution unverified for file %s; retry repair", doc.get("_id"))
                else:
                    marker = {"resolution_probe_v": RESOLUTION_PROBE_VERSION} if probe_needed else None
                    saved = await apply_media_meta_update(
                        collection, doc["_id"], media, current_type=doc.get("file_type") or "",
                        probed=probed or None, extra_meta=marker,
                        clear_resolution_failure=probe_needed, repair=True)
                    if saved is not None:
                        run.meta += 1
                        _invalidate_search_caches()
                        if probe_needed:
                            run.probed += 1
                # FloodWait retries for the thumbnail must not re-run this step.
                need_meta = need_resolution = False

            if run.stop.is_set():
                return _error("Interrupted", "Repair stopped before the remaining steps.")
            if need_thumb:
                stage = "Thumbnail"
                thumbs = getattr(media, "thumbs", None) or []
                thumb_id = best_thumbnail_id(media)
                if thumbs and not thumb_id:
                    return _error(stage, "No usable thumbnail ID returned by Telegram")
                if not thumb_id:
                    stage = "Cover sync"
                    result = await _update_thumb(collection, doc, {"thumb_url": "NO_THUMB"})
                    run.no_thumb += bool(result.modified_count)
                else:
                    stage = "Thumbnail download"
                    buffer = await client.download_media(thumb_id, in_memory=True)
                    if not buffer:
                        return _error(stage, "Thumbnail download returned no data")
                    try:
                        if not buffer.seek(0, 2):
                            return _error(stage, "Empty Telegram thumbnail")
                        buffer.seek(0)
                        stage = "Thumbnail upload"
                        uploaded = await client.send_photo(chat_id=MEDIA_STORAGE_CHANNEL, photo=buffer)
                    finally:
                        buffer.close()
                    photo = getattr(uploaded, "photo", None)
                    sizes = getattr(photo, "sizes", None) if photo else None
                    new_id = getattr(photo, "file_id", None) or (getattr(sizes[-1], "file_id", None) if sizes else None)
                    if not new_id:
                        return _error(stage, "Thumbnail upload returned no file ID")
                    stage = "Cover sync"
                    result = await _update_thumb(collection, doc, {"thumb_url": f"TG_ID:{new_id}", "is_thumb_permanent": True})
                    run.thumbs += bool(result.modified_count)
                need_thumb = False
            return None
        except FloodWait as exc:
            if run.status is None or attempt == 3:
                return _error(stage, f"Telegram rate limit. Wait {exc.value}s before retrying.")
            await _show(run, _summary(run, f"⏳ Telegram rate limit: waiting {exc.value + 10}s"))
            await _pause(run, exc.value + 10)
            if run.stop.is_set():
                return _error("Interrupted", "Repair cancelled during a Telegram rate limit.")
        except Exception as exc:
            if stage == "Cover sync":
                run.group_errors += 1
            logger.warning("Repair failed for file %s", doc.get("_id"), exc_info=True)
            reason = "Telegram rejected the request" if isinstance(exc, BadRequest) else "Operation failed"
            return _error(stage, f"{reason} ({type(exc).__name__}).")
        finally:
            if msg is not None:
                pending.append(msg.id)
                if len(pending) >= DELETE_BATCH:
                    await _flush_messages(client, pending, run)


async def _read_repair_page(collection, phase_query, run, *, last_id=None, has_last=False, cross_type=False):
    """Read and close one bounded page before any slow Telegram processing."""
    if has_last:
        # A normal range uses the _id index, but MongoDB's query comparisons
        # are type-bracketed. The infrequent expression fallback crosses BSON
        # types so an imported non-string ID cannot hide later records.
        seek = ({"$expr": {"$gt": ["$_id", {"$literal": last_id}]}} if cross_type
                else {"_id": {"$gt": last_id}})
        page_query = {"$and": [phase_query, seek]}
    else:
        page_query = phase_query
    for attempt in range(REPAIR_PAGE_ATTEMPTS):
        cursor = None
        try:
            cursor = collection.find(page_query, {"_id": 1}).sort("_id", 1).limit(REPAIR_PAGE_SIZE)
            return await cursor.to_list(length=REPAIR_PAGE_SIZE)
        except (CursorNotFound, AutoReconnect):
            if attempt + 1 == REPAIR_PAGE_ATTEMPTS:
                raise
            logger.warning("Repair page read interrupted in %s; retrying", collection.name, exc_info=True)
        finally:
            if cursor is not None:
                try:
                    await cursor.close()
                except Exception:
                    logger.warning("Could not close repair page cursor", exc_info=True)
        await _pause(run, min(2 ** attempt, 5))
        if run.stop.is_set():
            return []


async def _process_record(client, run, collection, fid, phase_query, pending):
    # Claim before Telegram work so cancellation or a crash
    # also defers this record to a future run.
    claimed = await collection.find_one_and_update(
        {"$and": [{"_id": fid}, phase_query]},
        {"$set": {RETRY_FIELD: run.claim}},
        projection=_REPAIR_PROJECTION, return_document=ReturnDocument.AFTER)
    if claimed is None:
        return False
    run.scanned += 1
    error = await _repair_file(client, collection, claimed, run, pending)
    # Probe failures have a separate flag shared with the file editor.
    # Other failures retain the retry marker until a successful retry.
    if error:
        run.errors += 1
        update = {"$set": {RETRY_FIELD: run.token, ERROR_FIELD: error}}
    else:
        update = {"$unset": {RETRY_FIELD: "", ERROR_FIELD: ""}}
    await collection.update_one({"_id": fid, RETRY_FIELD: run.claim}, update)
    return True


async def retry_file(client, fid, copies):
    """Run the same repair steps for the reviewed copies, without a library scan."""
    run = RepairRun(scope="failed")
    if not library_maintenance.try_begin_repair(run.claim):
        return False
    pending = []
    try:
        for source, snapshot in copies.items():
            # A preceding source can fix a mirror. Recheck eligibility, and
            # never take over a different retry claim.
            marker = snapshot.get(RETRY_FIELD, {"$exists": False})
            query = {"$and": [_scope_query(run.scope, run.token), {RETRY_FIELD: marker}]}
            await _process_record(client, run, FILE_COLLECTIONS[source], fid, query, pending)
        return True
    finally:
        try:
            await _flush_messages(client, pending, run)
        finally:
            library_maintenance.end_repair()


async def run_repair(client, run):
    phase_query = _scope_query(run.scope, run.token)
    pending = []
    interrupted = False
    try:
        counts = await asyncio.gather(*(col.count_documents(phase_query) for col in FILE_COLLECTIONS.values()))
        run.total = sum(counts)
        await _show(run, _summary(run, "🔄 Library repair running"))
        for (name, collection), count in zip(FILE_COLLECTIONS.items(), counts):
            if not count or run.stop.is_set():
                continue
            logger.info("Repairing collection %s (%s)", name, run.scope)
            last_id, has_last = None, False
            while not run.stop.is_set():
                page = await _read_repair_page(collection, phase_query, run,
                                               last_id=last_id, has_last=has_last)
                if not page and has_last and not run.stop.is_set():
                    page = await _read_repair_page(collection, phase_query, run,
                                                   last_id=last_id, has_last=True, cross_type=True)
                if not page:
                    break
                for doc in page:
                    if run.stop.is_set():
                        break
                    last_id, has_last = doc["_id"], True
                    if not await _process_record(client, run, collection, last_id, phase_query, pending):
                        continue
                    if run.scanned % 10 == 0 or run.scanned == run.total:
                        await _show(run, _summary(run, "🔄 Library repair running"))
                    if not run.stop.is_set():
                        await _pause(run, random.uniform(8.0, 14.0))
    except asyncio.CancelledError:
        interrupted = True
        raise
    except Exception:
        interrupted = True
        run.errors += 1
        logger.exception("Library repair stopped unexpectedly")
    finally:
        await _flush_messages(client, pending, run)
        heading = ("🛑 Library repair cancelled" if run.stop.is_set() else
                   "❌ Library repair interrupted" if interrupted else
                   "⚠️ Library repair finished with errors" if run.errors or run.cleanup_errors or run.probe_failed else
                   "✅ Library repair complete")
        report = _summary(run, heading)
        await _show(run, report, running=False)
        if LOG_CHANNEL:
            try:
                await client.send_message(LOG_CHANNEL, report)
            except Exception:
                logger.warning("Could not send library repair log", exc_info=True)


@Client.on_message(filters.command("repair_library") & filters.user(ADMINS))
async def repair_library_cmd(client, message):
    if not message.from_user or message.from_user.id not in ADMINS:
        return
    if _active_run is not None:
        return await message.reply("⏳ A library repair is already running.")
    buttons = [[ui_button(title, callback_data="repair_scope:" + scope)] for scope, title in _SCOPES.items()]
    buttons.append([ui_button("Cancel", callback_data="repair_scope:cancel")])
    menu = await message.reply(
        "<b>Library repair</b>\nChoose what to process.\n\n"
        "New files only — pending work without previous failures.\n"
        "Retry failed files — previous errors and unfinished repairs.",
        reply_markup=ui_keyboard(buttons))
    _menus[message.from_user.id] = (menu.chat.id, menu.id)


@Client.on_callback_query(filters.regex(r"^repair_scope:(new|failed|cancel)$"))
async def repair_scope(client, query):
    global _active_run
    if not query.from_user or query.from_user.id not in ADMINS:
        return await query.answer("Admin only.", show_alert=True)
    uid = query.from_user.id
    if not query.message or _menus.get(uid) != (query.message.chat.id, query.message.id):
        return await query.answer("Please use your latest /repair_library menu.", show_alert=True)
    scope = query.data.split(":", 1)[1]
    if scope not in _SCOPES and scope != "cancel":
        return await query.answer("Invalid repair option.", show_alert=True)
    if scope == "cancel":
        _menus.pop(uid)
        await query.answer()
        return await query.message.edit("Library repair cancelled.")
    run = RepairRun(scope=scope, status=query.message)
    if not library_maintenance.try_begin_repair(run.claim):
        return await query.answer("A library repair is already running.", show_alert=True)
    _menus.pop(uid)
    _active_run = run
    try:
        await query.answer("Starting repair…")
        await _show(run, "Starting " + _SCOPES[scope] + "…")
        await run_repair(client, run)
    finally:
        if _active_run is run:
            _active_run = None
        library_maintenance.end_repair()


@Client.on_callback_query(filters.regex(r"^repair_cancel:"))
async def repair_cancel(client, query):
    run = _active_run
    if not query.from_user or query.from_user.id not in ADMINS:
        return await query.answer("❌ Admin only.", show_alert=True)
    if (not run or not run.status or not query.message or query.data != f"repair_cancel:{run.token}"
            or query.message.chat.id != run.status.chat.id or query.message.id != run.status.id):
        return await query.answer("This repair is no longer running.", show_alert=True)
    run.stop.set()
    await query.answer("🛑 Stopping after the current operation.")
