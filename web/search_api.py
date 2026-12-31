import sys
from functools import partial
from services.admin import artwork
from services.admin import group_members
from services.catalog import browse
from services.catalog import playback
from services.admin import files
from services.admin import scans
from services.admin import group_editor

import os
import re
import json
import time
import hmac
import hashlib
import zlib
import html as _html
import asyncio
import logging
import urllib.parse
from collections import OrderedDict, Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import datetime
from functools import cache, wraps
from pathlib import Path
from lru import LRU
from aiohttp import web
from media_queue import background_send
from pyrogram.errors import FloodWait
from pymongo.errors import DuplicateKeyError

from utils import temp, get_size, get_duration_str
from stream_security import sign_params, STREAM_TTL, verify
from info import BIN_CHANNEL, ADMINS, is_bot_admin, BOT_TOKEN, MAX_WEB_RESULTS, MAX_THUMB_CACHE, MEDIA_STORAGE_CHANNEL
from database.ia_filterdb import invalidate_recent, COLLECTIONS, FILE_COLLECTIONS, groups, group_seq, group_search_cursors, get_files_by_ids, find_phrase_files, search_groups, get_groups_by_ids, get_search_results, get_recent_files, db as filter_db, delete_single_file, permanently_delete_source_file, build_media_meta, doc_resolution_text, msg_media, FILE_PROJECTION, FILE_PROJECTION_SCORED, GROUP_PROJECTION, GROUP_LIBRARY_ORDER, _build_regex, _strict_text_query, build_query_filter, build_actor_search_filter, actors, group_tag_gids, group_tag_or_clause, is_group_id_query, invalidate_group_tag_cache, unpack_new_file_id, propagate_file_edit, propagate_file_fields, hide_from_master
from database.ia_filterdb import reconcile_manual_resolution
from web.utils.media_info import get_media_info, prime_media_info
from web.utils.shared_work import shared_read, shared_task
from media_probe import probe_telegram_file, should_probe_media
from database.users_chats_db import db
from database import ia_filterdb as library_db
from web.web_assets import get_auth as web_get_auth, get_client_ip, fast_json, fast_json_response, DEFAULT_MEDIA_MODE
from web.media_cards import MEDIA_CARD_JS
from web.media_urls import file_thumbnail, group_cover, thumbnail_version
from web.playlist_picker import PLAYLIST_PICKER
from web.brand import BRAND_MARKUP, BRAND_CSS, FAVICON_LINKS
from web.theme import THEME_TOKENS, MINI_SKIN
from web.player_assets import PLAYER_UI
from web.grouping import (AUTO_SERIES_MAX, GROUP_TYPES,
                          ambiguous_episode, ambiguous_release, auto_group_plan, duration_seconds, assign_episode_labels, episode_assignments, episode_identity,
                          episode_sort_key, filename_release_label, group_type, label_episode_key,
                          order_series, quality_title_key, series_key, series_title, strip_release_segments)

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)

search_routes = web.RouteTableDef()


MAX_CACHE = MAX_THUMB_CACHE
thumb_semaphore = asyncio.Semaphore(15)
thumb_cache = LRU(MAX_CACHE)
thumb_locks = {}

@asynccontextmanager
async def _thumbnail_lock(key):
    entry = thumb_locks.get(key)
    if entry is None:
        entry = [asyncio.Lock(), 0]
        thumb_locks[key] = entry
    entry[1] += 1
    try:
        async with entry[0]:
            yield
    finally:
        entry[1] -= 1
        if not entry[1] and thumb_locks.get(key) is entry:
            del thumb_locks[key]


_catalog_cache = OrderedDict()


async def catalog_image(key, *, cache=True):
    """Share downloads across authenticated catalogue views, capped at 12 MiB."""
    async with _thumbnail_lock(("catalog", key)):
        if cache and key in _catalog_cache:
            _catalog_cache.move_to_end(key)
            return _catalog_cache[key]
        async with thumb_semaphore:
            file_data = await temp.BOT.download_media(key, in_memory=True)
            if not file_data:
                return None
            try:
                body = file_data.getvalue()
            finally:
                file_data.close()
        if cache and body and len(body) <= 512 * 1024:
            _catalog_cache[key] = body
            while len(_catalog_cache) > 24:
                _catalog_cache.popitem(last=False)
        return body


# Opt in on larger deployments. A speculative page can trigger many Telegram reads.
_PREFETCH_NEXT_PAGE = os.getenv("PREFETCH_NEXT_PAGE", "false").lower() in ("1", "true", "yes")
_prefetch_pending = set()
PREFETCH_CACHE = LRU(40)
TRENDING_CACHE = LRU(40)
TRENDING_CACHE_TTL = 300
_SEARCH_CACHE_EPOCH = 0


def _invalidate_search_caches():
    global _SEARCH_CACHE_EPOCH
    _SEARCH_CACHE_EPOCH += 1
    invalidate_recent()
    PREFETCH_CACHE.clear()
    TRENDING_CACHE.clear()
    _master_pages.clear()
    _GH_CACHE.clear()
    _SIB_CACHE.clear()
    invalidate_group_tag_cache()

# A slow Telegram extraction must not occupy all saved-thumbnail download slots.
_extraction_slots = asyncio.Semaphore(4)


_poster_jobs = set()
_poster_slots = asyncio.Semaphore(8)


_queue_backup = partial(artwork._queue_backup, _context)


_store_poster = partial(artwork._store_poster, _context)


_remember_upload = partial(artwork._remember_upload, _context)


_preview_repairs = {}
_preview_worker = asyncio.Semaphore(1)


_schedule_preview_repair = partial(artwork._schedule_preview_repair, _context)


_get_or_fetch_thumb = partial(artwork._get_or_fetch_thumb, _context)


_backfill_media_meta = partial(artwork._backfill_media_meta, _context)


_backfill_duration = partial(artwork._backfill_duration, _context)


_THUMB_BACKFILL_TASKS = set()
_THUMB_BACKFILL_SEMAPHORE = asyncio.Semaphore(2)
_THUMB_BACKFILL_LIMIT = 32


_run_thumb_backfill = partial(artwork._run_thumb_backfill, _context)


_schedule_thumb_backfill = partial(artwork._schedule_thumb_backfill, _context)


_warming = set()
_warm_slots = asyncio.Semaphore(3)


_warm_thumbnail = partial(artwork._warm_thumbnail, _context)


async def bg_prefetch_worker(tg_id, q, col, mode, prefetch_offset, lim):
    cache_key = (library_db._recent_generation, tg_id, q, col, mode, prefetch_offset, lim)
    epoch = _SEARCH_CACHE_EPOCH
    pending = (epoch, cache_key)
    if cache_key in PREFETCH_CACHE or pending in _prefetch_pending or len(_prefetch_pending) >= 40:
        return
    _prefetch_pending.add(pending)
    try:
        docs, next_off = await _shared_file_page(q, col, prefetch_offset, lim)

        if docs and epoch == _SEARCH_CACHE_EPOCH and cache_key[0] == library_db._recent_generation:
            PREFETCH_CACHE[cache_key] = (docs, next_off)

            if mode != "none":
                for doc in docs:
                    if (doc.get("thumb_url") or "").startswith("TG_ID:"):
                        _warm_thumbnail(doc, epoch)

    except Exception as e:
        logger.error(f"❌ Prefetch worker execution failed: {e}")
    finally:
        _prefetch_pending.discard(pending)


INIT_DATA_MAX_AGE = max(60, int(os.environ.get("INIT_DATA_TTL", "86400")))


def verify_telegram_init_data(init_data: str) -> dict | None:
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        received_hash = parsed.pop("hash", None)
        if not received_hash:
            return None
        try:
            auth_date = int(parsed.get("auth_date", 0))
        except (TypeError, ValueError):
            return None
        now = time.time()
        if auth_date <= 0 or (now - auth_date) > INIT_DATA_MAX_AGE or (auth_date - now) > 300:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_hash, received_hash):
            return None
        user_str = parsed.get("user", "{}")
        return json.loads(user_str)
    except Exception:
        return None


async def _resolve_role_for_tg(tg_id):
    return "admin" if is_bot_admin(tg_id, ADMINS) and tg_id not in temp.BANNED_USERS else None


async def get_user_role(req):
    if isinstance(req, web.Request) and 'verified_telegram_admin' in req:
        return 'admin', req['verified_telegram_admin']
    init_data = req.headers.get("X-Telegram-Init-Data", "").strip()
    if init_data:
        user = verify_telegram_init_data(init_data)
        if isinstance(user, dict):
            tg_id = user.get("id")
            if tg_id:
                role = await _resolve_role_for_tg(tg_id)
                if role: return role, tg_id
        return None, None

    role, tg_id = await web_get_auth(req)
    return (role, tg_id) if role else (None, None)


def _row_in_collection(row, col):
    copies = row.get("copies")
    if col in ("all", "master"):
        return True
    if copies:
        return col in copies
    return row.get("raw_collection") == col


def _build_results_list(all_m, mode):
    results_list = []
    for doc in all_m:
        fid = doc.get("file_ref") or doc.get("_id")
        db_id = doc.get("_id")
        source_collection_name = doc.get("source_col", "primary")
        seconds = duration_seconds(doc)
        detected_res = doc_resolution_text(doc)
        display_res, _ = _quality_description(doc.get("quality_override"), detected_res, doc.get("file_name"))

        tg_thumb = "" if mode == "none" else file_thumbnail(doc)

        results_list.append({
            "file_id": db_id,
            "name": doc.get("file_name", "Unknown File"),
            "episode_hint": episode_identity(doc.get("file_name")),
            "size": get_size(doc.get("file_size", 0)),
            "duration": get_duration_str(seconds),
            "duration_seconds": seconds,
            "res": display_res,
            "detected_res": detected_res,
            "quality_override": str(doc.get("quality_override") or ""),
            "type": (doc.get("file_type") or "document").upper(),
            "source": source_collection_name.capitalize(),
            "raw_collection": source_collection_name,
            "copies": list(doc.get("copies") or ()) or [source_collection_name],
            "poster": tg_thumb,
            "tg_thumb": tg_thumb,
            "stream_id": fid,
            "watch": f"/setup_stream?file_id={fid}&mode=watch",
            "download": f"/setup_stream?file_id={fid}&mode=download",
            "caption": doc.get("caption", ""),
            "gid": str(doc.get("group_id") or ""),
            "group_num": str(doc.get("group_id") or ""),
            "group_auto_excluded": bool(doc.get("group_auto_excluded")),
        })
    return results_list


_RES_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:240|360|480|540|576|720|1080|1440|2160|4320)\s*[pP]|4[kK]|8[kK]|(?i:fhd|qhd|uhd))(?![A-Za-z0-9])")
_EXT_TAIL_RE = re.compile(
    r"[\s._\-]*(?<![A-Za-z0-9])(?:mp4|mkv|avi|mov|webm|m4v|ts|wmv|flv|mpg|mpeg)\s*$", re.I)
_SEP_RE = re.compile(r"[\s|_\-–.,:;()\[\]{}+~!@#$%^&*=/\\'\"`<>?·•]+")
_DIM_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9])(\d{3,4})[x×](\d{3,4})(?![A-Za-z0-9])", re.I)


def _strip_dimensions(name):
    def replace(match):
        w, h = int(match.group(1)), int(match.group(2))
        return " " if 320 <= w <= 7680 and 200 <= h <= 4320 else match.group(0)
    return _DIM_TOKEN_RE.sub(replace, name)


def _group_key(name):
    s = _EXT_TAIL_RE.sub("", str(name or ""))
    s = _strip_dimensions(_RES_TOKEN_RE.sub(" ", s)).lower()
    return _SEP_RE.sub(" ", s).strip()


def _group_title(name):
    s = _EXT_TAIL_RE.sub("", strip_release_segments(name)[0])
    s = _strip_dimensions(_RES_TOKEN_RE.sub(" ", s))
    s = re.sub(r"([|\-–_.])(\s*\1)+", r"\1", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"^[\s|\-–_.]+|[\s|\-–_.]+$", "", s)
    return s


def _quality_label(res_text, name=""):
    # Prefer supplied metadata (or an explicit override) to a filename hint.
    value = str(res_text or "")
    m = re.search(r"(?<!\d)(\d{3,5})\s*[x×]\s*(\d{3,5})(?!\d)", value, re.I)
    eh = 0
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        # Use the shorter display axis, allowing for cropped widescreen frames.
        long_edge, short_edge = max(w, h), min(w, h)
        eh = max(short_edge, int(long_edge * 9 / 16))
    else:
        t = _RES_TOKEN_RE.search(value) or _RES_TOKEN_RE.search(str(name or ""))
        if t:
            tok = t.group(0).lower().replace(" ", "")
            eh = {"4k": 2160, "8k": 4320, "uhd": 2160, "fhd": 1080, "qhd": 1440}.get(tok) or int(re.sub(r"\D", "", tok) or 0)
    if not eh:
        return "", 0
    for lim, lab in ((4000, "8K"), (2000, "2160p"), (1300, "1440p"), (1000, "1080p"),
                     (650, "720p"), (450, "480p"), (330, "360p"), (220, "240p")):
        if eh >= lim:
            return lab, eh
    return f"{eh}p", eh


def _quality_description(override, detected, name):
    override = str(override or "").strip()
    if override:
        _, height = _quality_label(override)
        if not height:
            _, height = _quality_label(detected, name)
        return override, height
    return _quality_label(detected, name)


def _shared_release_label(names):
    labels = [filename_release_label(name) for name in names]
    if len(labels) < 2 or not all(labels):
        return ""
    first = " ".join(labels[0].split())
    if all(" ".join(label.split()).casefold() == first.casefold() for label in labels[1:]):
        return first
    return ""


def _automatic_group_name(base, names):
    source = _shared_release_label(names)
    return f"{base} l {source}" if base and source else base


def _display_group_name(group, rows=()):
    base = str((group or {}).get("name") or "")
    if not group or not group.get("auto_created") or group_type(group) != "quality":
        return base
    ids = list(dict.fromkeys(group.get("file_ids") or []))
    snapshots = {item.get("id"): str(item.get("name") or "") for item in (group.get("files") or [])
                 if isinstance(item, dict) and item.get("id")}
    for row in rows:
        fid = _row_id(row)
        if fid in ids:
            snapshots[fid] = _row_name(row)
    if len(ids) < 2 or any(not snapshots.get(fid) for fid in ids):
        return base
    names = [snapshots[fid] for fid in ids]
    # Preserve administrator-edited names; only decorate the original auto name.
    if " ".join(base.split()).casefold() != " ".join(_group_title(names[0]).split()).casefold():
        return base
    return _automatic_group_name(base, names)


def _row_id(row):
    return row.get("file_id") or row.get("_id")


def _row_name(row):
    return str(row.get("name") or row.get("file_name") or "")


def _file_auto_keys(name):
    keys = {_group_key(name), quality_title_key(name)}
    if episode_identity(name):
        keys.add(series_key(name))
    return {key for key in keys if key}


def _stored_auto_keys(group):
    keys = set()
    for value in group.get("auto_keys") or []:
        value = str(value or "")
        if value:
            keys.update((value, quality_title_key(value)))
            if episode_identity(value):
                keys.add(series_key(value))
    if keys:
        for item in group.get("files") or []:
            if isinstance(item, dict):
                keys.update(_file_auto_keys(item.get("name") or ""))
    return {key for key in keys if key}


def _next_episode(group, incoming, members):
    # An unedited auto group of E01 encodes can become the series when E02 arrives.
    if (group_type(group) != "quality" or not group.get("auto_created")
            or group.get("manual_edit") or group.get("excluded") or group.get("episode_labels")
            or group.get("episode_order") or group.get("updated_at") != group.get("created_at")):
        return False
    name = _row_name(incoming)
    key, episode = series_key(name), episode_identity(name)
    ids = group.get("file_ids") or []
    if len(key) < 2 or not episode or len(ids) < 2:
        return False
    names = [_row_name(members.get(fid, {})) for fid in ids]
    previous = episode_identity(names[0])
    return bool(previous and previous != episode and all(
        episode_identity(n) == previous and series_key(n) == key for n in names))


def _join_compatible(group, incoming, members):
    ids = list(dict.fromkeys(group.get("file_ids") or []))
    if not ids or any(fid not in members for fid in ids):
        return False
    name = _row_name(incoming)
    if (ambiguous_episode(name) or ambiguous_release(name)
            or any(ambiguous_episode(_row_name(members[fid])) or ambiguous_release(_row_name(members[fid]))
                   for fid in ids)):
        return False
    episode = episode_identity(name)
    if group_type(group) == "series":
        key = series_key(name) if episode else ""
        return bool(key) and all(episode_identity(_row_name(members[fid]))
                                 and series_key(_row_name(members[fid])) == key for fid in ids)
    if episode and _next_episode(group, incoming, members):
        return True
    key, seconds = quality_title_key(name), duration_seconds(incoming)
    return bool(key and seconds) and all(
        quality_title_key(_row_name(members[fid])) == key
        and duration_seconds(members[fid]) == seconds
        and episode_identity(_row_name(members[fid])) == episode for fid in ids)


async def _manual_map(items, joins=None, blocked=None, strict=False):
    rows = []
    for item in items:
        if isinstance(item, dict):
            row = item
        else:
            row = {"file_id": item[0], "name": item[1]}
        if _row_id(row):
            rows.append(row)
    out = {}
    if not rows:
        return out
    ids = {_row_id(row) for row in rows}
    keys = set().union(*(_file_auto_keys(_row_name(row)) for row in rows))
    def legacy_prefix(key):
        words = key.split()[:12]
        if not words or len(words[0]) < 2:
            return None
        return re.compile("^" + re.escape(words[0]) + r"(?=\s|$)" + "".join(
            r"(?=.*\s" + re.escape(word) + r"(?=\s|$))" for word in words[1:]))
    prefixes = {pattern for key in keys if (pattern := legacy_prefix(key))}
    try:
        cond = [{"file_ids": {"$in": list(ids)}}]
        if keys:
            cond.append({"auto_keys": {"$in": list(keys | prefixes)}})
        found = [g async for g in groups.find({"$or": cond})]
        by_key = defaultdict(list)
        for group in found:
            for key in _stored_auto_keys(group):
                by_key[key].append(group)
            for fid in group.get("file_ids") or []:
                if fid in ids:
                    out[fid] = group
        candidates = [row for row in rows if _row_id(row) not in out]
        if not candidates or not by_key:
            return out
        candidate_keys = set().union(*(_file_auto_keys(_row_name(row)) for row in candidates))
        relevant = {str(group["_id"]): group for key in candidate_keys for group in by_key.get(key, [])}
        if not relevant:
            return out
        member_ids = {fid for group in relevant.values() for fid in (group.get("file_ids") or [])}
        live, exclusions = await _live_group_files(member_ids | {_row_id(row) for row in candidates})
        if blocked is not None:
            blocked.update(exclusions)
        for row in candidates:
            fid = _row_id(row)
            if fid not in live or fid in exclusions or (blocked is not None and fid in blocked):
                continue
            matches, seen = [], set()
            for key in _file_auto_keys(_row_name(live[fid])):
                for group in by_key.get(key, []):
                    gid = str(group["_id"])
                    if gid not in seen:
                        seen.add(gid)
                        matches.append(group)
            if any(fid in (group.get("excluded") or []) for group in matches):
                if blocked is not None:
                    blocked.add(fid)
                continue
            matches.sort(key=lambda group: (group_type(group) != "series", str(group["_id"])))
            for group in matches:
                if _join_compatible(group, live[fid], live):
                    out[fid] = group
                    if joins is not None:
                        joins.append((str(group["_id"]), fid, _row_name(live[fid])))
                    break
    except Exception as e:
        logger.warning(f"manual group lookup failed: {e}")
        if strict:
            raise
    return out


def _episode_meta(group, key):
    return next((dict(m) for m in group.get("episode_meta") or [] if m.get("key") == key), {"key": key})


def _with_episode_meta(group, meta):
    return [m for m in group.get("episode_meta") or [] if m["key"] != meta["key"]] + [meta]


def _episode_cards(group):
    # Telegram photo IDs stay server-side.
    return {m["key"]: {"actors": m.get("actors", []), "caption": m.get("caption", ""),
                       "thumb_fid": m.get("thumb_fid", ""), "custom_thumb": bool(m.get("thumb_url")),
                       "revision": m.get("thumb_revision", "")}
            for m in group.get("episode_meta") or []}


def group_results(results, manual=None, blocked=None):
    manual = manual or {}
    blocked = set(blocked or ())
    rows, seen = [], set()
    for row in results:
        fid = _row_id(row)
        if row.get("group_auto_excluded") and fid:
            blocked.add(fid)
        if fid and fid in seen:
            continue
        if fid:
            seen.add(fid)
        rows.append(row)

    plans = auto_group_plan([row for row in rows if _row_id(row) not in manual], blocked)
    automatic = {}
    for index, plan in enumerate(plans):
        for fid, _ in plan["items"]:
            automatic[fid] = index
    order, buckets = [], {}
    for row in rows:
        fid = _row_id(row)
        if fid in manual:
            key = ("saved", str(manual[fid]["_id"]))
        elif fid in automatic:
            key = ("auto", automatic[fid])
        else:
            order.append(("single", row))
            continue
        if key not in buckets:
            buckets[key] = []
            order.append(("group", key))
        buckets[key].append(row)

    out = []
    for kind, bucket in order:
        if kind == "single":
            out.append(bucket)
            continue
        items = buckets[bucket]
        if len(items) < 2:
            out.extend(dict(item, gid="", group_num="", group_type="") for item in items)
            continue
        mg = manual.get(_row_id(items[0])) if bucket[0] == "saved" else None
        plan = plans[bucket[1]] if not mg else None
        gid = str(mg["_id"]) if mg else ""
        num = (mg.get("num") or gid) if mg else ""
        gtype = group_type(mg) if mg else plan["kind"]
        quality_labels = _quality_labels(mg)
        variants = []
        for it in items:
            override = str(it.get("quality_override") or "")
            detected = it.get("detected_res") or (it.get("res") if not override else "")
            lab, height = _quality_description(override, detected, it.get("name"))
            custom = quality_labels.get(it["file_id"])
            if custom:
                it = dict(it, quality_custom_label=custom, quality_default=lab, res=custom)
                lab = custom
            variants.append((height, dict(it, ql=lab, quality_height=height, gid=gid, group_num=num, group_type=gtype)))
        if gtype == "series":
            vlist = order_series([d for _, d in variants], mg)
        else:
            variants.sort(key=lambda x: x[0])
            vlist = [d for _, d in variants]
            if mg:
                series_info = {d["file_id"]: d for d in order_series(vlist, mg)}
                for item in vlist:
                    info = series_info[item["file_id"]]
                    for field in ("episode_label", "episode_custom_label", "episode_detected_label", "episode_position"):
                        item[field] = info.get(field)

        chips, seen = [], {}
        if gtype == "quality":
            for d in vlist:
                lab = d["ql"] or "Unknown"
                if lab in seen:
                    seen[lab]["count"] += 1
                else:
                    seen[lab] = {"label": lab, "count": 1}
                    chips.append(seen[lab])

        choices = vlist if gtype == "series" else list(reversed(vlist))
        rep = choices[0]
        thumb = next((d.get("tg_thumb") for d in choices if d.get("tg_thumb")), "")
        if mg and thumb:
            if mg.get("thumb_url"):
                thumb = group_cover(mg, custom=True)
            elif mg.get("thumb_fid") and mg.get("thumb_col"):
                thumb = group_cover(mg, custom=False)
        if mg:
            title = _html.escape(_display_group_name(mg, vlist))
            key = "m" + gid
        else:
            name = _row_name(items[0])
            raw_title = (series_title(name) if gtype == "series" else _group_title(name)) or name
            if gtype == "quality":
                raw_title = _automatic_group_name(raw_title, [_row_name(item) for item in vlist])
            title = _html.escape(raw_title)
            identity = (gtype, plan["key"], plan.get("seconds", 0), plan.get("episode", ""))
            key = f"{zlib.crc32(repr(identity).encode('utf-8')):08x}"
        runtimes = [duration_seconds(item) for item in vlist if duration_seconds(item)]
        common_duration = Counter(runtimes).most_common(1)[0][0] if runtimes else 0
        out.append({
            "group": True,
            "group_type": gtype,
            "manual": bool(mg),
            "gid": gid,
            "nkey": "" if mg else plan["key"],
            "num": num,
            "custom_thumb": bool(mg and mg.get("thumb_url")),
            "episode_meta": _episode_cards(mg) if mg and gtype == "series" else {},
            "key": key,
            "title": title,
            "count": len(vlist),
            "episode_count": len({item.get("episode_detected_label") or ("file", item["file_id"])
                                  for item in vlist}) if gtype == "series" else None,
            "type": rep.get("type", "VIDEO"),
            "tg_thumb": thumb,
            "thumb_fid": (mg.get("thumb_fid") or "") if mg else "",
            "actors": list((mg or {}).get("actors") or []),
            "caption": str((mg or {}).get("caption") or ""),
            "duration": get_duration_str(common_duration) if gtype == "quality" else "",
            "size": rep.get("size", ""),
            "source": rep.get("raw_collection", "primary"),
            "sources": [c for c in ("primary", "cloud", "archive")
                        if any(c in (d.get("copies") or [d.get("raw_collection")]) for d in vlist)],
            "chips": chips,
            "variants": vlist,
        })
    return out


async def _fetch_page(q, col, off, lim):
    if not q:
        return await get_recent_files(lim, offset=off, collection_type=col)
    docs, nxt, _, _ = await get_search_results(q, lim, offset=off, collection_type=col, bypass_count=True)
    return docs, nxt


_file_reads = {}


async def _shared_file_page(q, col, off, lim):
    # Auth, presentation and user-specific prefetch state stay with the caller.
    key = (_SEARCH_CACHE_EPOCH, library_db._recent_generation, q, col, off, lim)
    return await shared_read(_file_reads, key, _fetch_page, q, col, off, lim)


GROUP_RESCAN_SECS = 6 * 3600


_mark_files = partial(group_members._mark_files, _context)


_live_group_files = partial(group_members._live_group_files, _context)


_persist_joins = partial(group_members._persist_joins, _context)


_persist_joins_locked = partial(group_members._persist_joins_locked, _context)


_confirm_joined_members = partial(group_members._confirm_joined_members, _context)


_mark_scanned = partial(group_members._mark_scanned, _context)


_AUTO_GROUP_LOCK = asyncio.Lock()


def _serialize_group_writes(handler):
    @wraps(handler)
    async def wrapped(req):
        async with _AUTO_GROUP_LOCK:
            resp = await handler(req)
        invalidate_group_tag_cache()
        return resp
    return wrapped


_auto_persist = partial(group_members._auto_persist, _context)


_SIB_CACHE = {}
_SIB_TTL = 300


async def _siblings(key):
    now = time.time()
    cached = _SIB_CACHE.get(key)
    if cached and cached[0] > now:
        return cached[1]
    epoch = _SEARCH_CACHE_EPOCH
    try:
        docs = await asyncio.wait_for(find_phrase_files(key, AUTO_SERIES_MAX + 1), timeout=4)
    except Exception as e:
        logger.warning(f"siblings lookup failed for '{key}': {e}")
        return None
    docs = [doc for doc in docs if quality_title_key(doc.get("file_name")) == key
            or (episode_identity(doc.get("file_name")) and series_key(doc.get("file_name")) == key)]
    if epoch == _SEARCH_CACHE_EPOCH:
        if len(_SIB_CACHE) > 800:
            _SIB_CACHE.clear()
        _SIB_CACHE[key] = (now + _SIB_TTL, docs)
    return docs


async def _expand_groups(results_list, manual, mode, joins=None, siblings=True, blocked=None):
    have = {row.get("file_id") for row in results_list}
    results_list = list(results_list)
    need, seen_groups = [], set()
    for group in list(manual.values()):
        if group["_id"] in seen_groups:
            continue
        seen_groups.add(group["_id"])
        for fid in group.get("file_ids") or []:
            if fid not in have:
                need.append((fid, group))
    if need:
        try:
            docs = await get_files_by_ids([fid for fid, _ in need])
            owner = {fid: group for fid, group in need}
            extra = _build_results_list(docs, mode)
            for row in extra:
                manual[row["file_id"]] = owner[row["file_id"]]
                have.add(row["file_id"])
            results_list += extra
        except Exception as e:
            logger.warning(f"group expand failed: {e}")

    if not siblings:
        return results_list
    try:
        joins = joins if joins is not None else []
        now = time.time()
        targets, key_groups = set(), defaultdict(set)
        for row in results_list:
            fid, name = row.get("file_id"), _row_name(row)
            group = manual.get(fid)
            if group and ((group.get("scanned_at") or 0) + GROUP_RESCAN_SECS > now
                          or not group.get("auto_keys")):
                continue
            if not group and blocked and fid in blocked:
                continue
            if not episode_identity(name) and not duration_seconds(row):
                continue
            keys = {quality_title_key(name)}
            if episode_identity(name):
                keys.add(series_key(name))
            keys.discard("")
            targets.update(keys)
            if group:
                key_groups[group["_id"]].update(keys)
        keys = sorted(targets)[:40]
        if keys:
            sibling_rows = await asyncio.gather(*[_siblings(key) for key in keys])
            sib_of = dict(zip(keys, sibling_rows))
            candidates = {}
            for docs in sibling_rows:
                for doc in docs or []:
                    fid = doc["_id"]
                    if blocked is not None and doc.get("group_auto_excluded"):
                        blocked.add(fid)
                    if fid not in have:
                        candidates.setdefault(fid, doc)
            if candidates:
                possible_joins = []
                owners = await _manual_map(list(candidates.values()), possible_joins, blocked)
                use = []
                for fid, doc in candidates.items():
                    if blocked and fid in blocked:
                        continue
                    owner = owners.get(fid)
                    if owner and owner["_id"] not in seen_groups:
                        continue
                    if owner:
                        manual[fid] = owner
                    use.append(doc)
                used = {doc["_id"] for doc in use}
                joins.extend(join for join in possible_joins if join[1] in used)
                results_list += _build_results_list(use, mode)
            done = [gid for gid, wanted in key_groups.items()
                    if wanted and all(key in sib_of and sib_of[key] is not None for key in wanted)]
            if done:
                asyncio.create_task(_mark_scanned(done))
                for group in manual.values():
                    if group["_id"] in done:
                        group["scanned_at"] = int(now)
    except Exception as e:
        logger.warning(f"sibling expand failed: {e}")
    return results_list


async def _annotate_raw_groups(results_list):
    ids = [r.get("file_id") for r in results_list if r.get("file_id")]
    if not ids:
        return results_list
    try:
        owners, wanted = {}, set(ids)
        async for g in groups.find({"file_ids": {"$in": ids}},
                                   {"file_ids": 1, "num": 1, "group_type": 1}):
            if len(set(g.get("file_ids") or [])) < 2:
                continue
            for fid in g.get("file_ids") or []:
                if fid in wanted:
                    owners[fid] = g
        out = []
        for r in results_list:
            g = owners.get(r.get("file_id"))
            gid = str(g["_id"]) if g else ""
            out.append(dict(r, gid=gid, group_num=(g.get("num") or gid) if g else "",
                            group_type=group_type(g) if g else ""))
        return out
    except Exception as e:
        logger.warning(f"raw group lookup failed: {e}")
        return results_list


async def _refresh_group_rows(rows, blocked, ids):
    ids = {fid for fid in ids if fid}
    if not ids:
        return rows, set()
    try:
        fresh, exclusions = await _live_group_files(ids)
        blocked.update(exclusions)
        updated = [dict(row, name=_row_name(fresh[row["file_id"]]),
                        duration_seconds=duration_seconds(fresh[row["file_id"]]),
                        duration=get_duration_str(duration_seconds(fresh[row["file_id"]])))
                   if row.get("file_id") in fresh else row for row in rows]
        return updated, set(fresh)
    except Exception as exc:
        logger.warning(f"group metadata lookup failed: {exc}")
        return rows, set()


async def _finalize(results_list, want_group, gf="all", mode=DEFAULT_MEDIA_MODE, siblings=True):
    if not want_group:
        return await _annotate_raw_groups(results_list)
    anchors = {row.get("file_id") for row in results_list if row.get("file_id")}
    joins = []
    blocked = {row.get("file_id") for row in results_list if row.get("group_auto_excluded")}
    results_list, checked = await _refresh_group_rows(results_list, blocked, anchors)
    manual = await _manual_map(results_list, joins, blocked)
    results_list = await _expand_groups(results_list, manual, mode, joins, siblings, blocked)
    added_ids = {row.get("file_id") for row in results_list} - checked
    results_list, _ = await _refresh_group_rows(results_list, blocked, added_ids)
    if joins:
        accepted, excluded = await _persist_joins(joins)
        blocked.update(excluded)
        await _confirm_joined_members(manual, joins, accepted)
    out = group_results(results_list, manual, blocked)
    autos = [row for row in out if row.get("group") and not row.get("manual")]
    if autos:
        saved, newly_blocked, fresh, _ = await _auto_persist(autos)
        manual.update(saved)
        blocked.update(newly_blocked)
        if fresh:
            results_list = [dict(row, name=_row_name(fresh[row["file_id"]]),
                                 duration_seconds=duration_seconds(fresh[row["file_id"]]),
                                 duration=get_duration_str(duration_seconds(fresh[row["file_id"]])))
                            if row.get("file_id") in fresh else row for row in results_list]
        results_list = await _expand_groups(results_list, manual, mode, siblings=False, blocked=blocked)
        out = group_results(results_list, manual, blocked)
    out = [row for row in out if (any(v.get("file_id") in anchors for v in row.get("variants", []))
                                  if row.get("group") else row.get("file_id") in anchors)]
    if gf == "group":
        out = [row for row in out if row.get("group")]
    elif gf in ("quality", "series"):
        out = [row for row in out if row.get("group") and row.get("group_type") == gf]
    elif gf == "single":
        out = [row for row in out if not row.get("group")]
    return out


_GH_CACHE = {}
_GH_TTL = 60


async def _group_hits(q):
    key = q.lower()
    c = _GH_CACHE.get(key)
    now = time.time()
    if c and c[0] > now:
        return c[1]
    epoch = _SEARCH_CACHE_EPOCH
    gs = await search_groups(q)
    if gs is None:
        return None
    gs = list(gs)
    try:
        have = {g["_id"] for g in gs}
        docs, _, _, _ = await get_search_results(q, 600, offset=0, collection_type="all",
                                                 bypass_count=True, grouped_only=True)
        gids = []
        for d in docs:
            gid = d.get("group_id")
            if gid and gid not in have and gid not in gids:
                gids.append(gid)
        if gids:
            gs += await get_groups_by_ids(gids)
    except Exception as e:
        logger.warning(f"group hits via member files failed: {e}")
    if epoch == _SEARCH_CACHE_EPOCH:
        if len(_GH_CACHE) > 300:
            _GH_CACHE.clear()
        _GH_CACHE[key] = (now + _GH_TTL, gs)
    return gs


async def _group_cards(page_groups, mode, *, master_only=False):
    ids = list(dict.fromkeys(m for g in page_groups for m in g.get("file_ids", []) if m))
    master = FILE_COLLECTIONS.get("master")
    if master_only and master is not None:
        docs = []
        for start in range(0, len(ids), 1000):
            batch = ids[start:start + 1000]
            docs.extend(await master.find({"_id": {"$in": batch}},
                        {**FILE_PROJECTION, "sources": 1}).to_list(length=len(batch)))
        # Legacy rows may lack source labels. Fetch IDs only, never file metadata.
        legacy = [d["_id"] for d in docs if not d.get("sources")]
        labels = defaultdict(list)
        if legacy:
            async def find_labels(name, col):
                async for hit in col.find({"_id": {"$in": legacy}}, {"_id": 1}):
                    labels[hit["_id"]].append(name)
            await asyncio.gather(*(find_labels(n, c) for n, c in FILE_COLLECTIONS.items() if n != "master"),
                                 return_exceptions=True)
        for d in docs:
            d.update(source_col="master", copies=sorted(d.get("sources") or labels[d["_id"]]))
        rows = _build_results_list(docs, mode)
    else:
        docs = await get_files_by_ids(ids) if ids else []
        rows = _build_results_list(docs, mode)
        rows, _ = await _refresh_group_rows(rows, set(), set(ids))
    by = {row["file_id"]: row for row in rows}
    cards = []
    for group in page_groups:
        members = list(dict.fromkeys(group.get("file_ids") or []))
        ordered = [by[m] for m in members if m in by]
        manual = {row["file_id"]: group for row in ordered}
        cards.extend(group_results(ordered, manual))
    return cards


_GROUP_CURSOR_PREFIX = "g1_"
_GROUP_CURSOR_STORED_PREFIX = "g2_"
_GROUP_CURSOR_INLINE_LIMIT = 3200
_GROUP_CURSOR_INLINE_RAW_LIMIT = 131072
_GROUP_CURSOR_RAW_LIMIT = 4_000_000
_GROUP_CURSOR_SEEN_LIMIT = 100_000
_GROUP_CURSOR_TTL = 2 * 60 * 60


class _GroupCursorStorageError(RuntimeError):
    pass


class _GroupCursorLimitError(RuntimeError):
    pass


_cursor_context = browse._cursor_context


_validate_group_cursor = partial(browse._validate_group_cursor, _context)


_encode_group_cursor = partial(browse._encode_group_cursor, _context)


_decode_group_cursor = partial(browse._decode_group_cursor, _context)


_card_cursor_token = browse._card_cursor_token


_cursor_search_page = partial(browse._cursor_search_page, _context)


_grouped_cursor_page = partial(browse._grouped_cursor_page, _context)


actor_ordered_file_page = partial(browse.actor_ordered_file_page, _context)


actor_search_page = partial(browse.actor_search_page, _context)


_read_file_page = browse._read_file_page


_ordered_file_page = partial(browse._ordered_file_page, _context)


_group_records_query = partial(browse._group_records_query, _context)


_group_records_page = partial(browse._group_records_page, _context)


_saved_member_ids = partial(browse._saved_member_ids, _context)


_collection_results_page = partial(browse._collection_results_page, _context)


_MASTER_SEARCH_TTL = 60
_master_pages = LRU(32)
_master_pending = {}


_catalog_page = partial(browse._catalog_page, _context)


@search_routes.get("/api/search")
async def api_search(req):
    role, tg_id = await get_user_role(req)
    if not role:
        return web.json_response({"error": "Unauthorized Access!"}, status=403, dumps=fast_json)
    if role == "admin" and req.query.get("fresh") == "1":
        _invalidate_search_caches()

    q = req.query.get("q", "").strip()
    off = req.query.get("offset", "0")
    col = req.query.get("col", "all").lower()
    mode = req.query.get("mode", DEFAULT_MEDIA_MODE).lower()
    want_group = req.query.get("group", "") == "1" and col in ("all", "master")
    gf = req.query.get("gf", "all").lower()
    gf = {"ungroup": "single", "single": "single", "group": "group",
          "quality": "quality", "series": "series"}.get(gf, "all") if want_group else "all"

    if want_group and gf == 'single':
        try:
            file_offset = max(0, int(off))
            docs, nxt = await _ordered_file_page(q, col, file_offset, MAX_WEB_RESULTS)
            return fast_json_response({'results': _build_results_list(docs, mode),
                                       'total': file_offset + len(docs) + (1 if nxt else 0),
                                       'next_offset': nxt, 'is_admin': role == 'admin',
                                       'is_recent': not bool(q)})
        except ValueError:
            return web.json_response({'error': 'Invalid file offset. Start the search again.'}, status=400, dumps=fast_json)
        except Exception as exc:
            logger.warning(f'ungrouped file search failed: {exc}')
            return web.json_response({'error': 'File search is temporarily unavailable.'}, status=503, dumps=fast_json)

    if want_group:
        try:
            cards, nxt = (await _catalog_page(q, col, off, MAX_WEB_RESULTS, mode, gf == 'group')
                          if gf in ('all', 'group') else await _grouped_cursor_page(q, col, off, MAX_WEB_RESULTS, mode, gf))
        except ValueError:
            return web.json_response({"error": "Invalid or expired pagination cursor. Start the search again."}, status=400, dumps=fast_json)
        except _GroupCursorLimitError:
            return web.json_response({"error": "Too many results to continue. Please narrow your search."}, status=400, dumps=fast_json)
        except _GroupCursorStorageError:
            return web.json_response({"error": "Pagination is temporarily unavailable. Please try again."}, status=503, dumps=fast_json)
        except Exception as exc:
            logger.warning(f"group search failed: {exc}")
            return web.json_response({"error": "Search is temporarily unavailable."}, status=503, dumps=fast_json)
        return fast_json_response({
            "results": cards, "total": len(cards) + (1 if nxt else 0), "next_offset": nxt,
            "is_admin": role == "admin", "is_recent": not bool(q),
        })

    try:
        off = max(0, int(off))
    except Exception:
        off = 0

    lim = MAX_WEB_RESULTS

    if not q:
        recent_docs, recent_next_offset = await get_recent_files(lim, off, col, cache_first=True)
        results_list = _build_results_list(recent_docs, mode)
        has_more = bool(recent_next_offset)
        return fast_json_response({
            "results": await _finalize(results_list, want_group, gf, mode),
            "total": off + len(results_list) + (1 if has_more else 0),
            "next_offset": recent_next_offset,
            "is_admin": role == "admin",
            "is_recent": True,
        })

    cache_epoch = _SEARCH_CACHE_EPOCH
    generation = library_db._recent_generation
    trend_key = (generation, col, mode, q.lower(), lim)
    if off == 0:
        now_ts = time.time()
        if trend_key in TRENDING_CACHE and TRENDING_CACHE[trend_key]["expiry"] > now_ts:
            cached = TRENDING_CACHE[trend_key]

            if _PREFETCH_NEXT_PAGE and cached["next_offset"]:
                asyncio.create_task(bg_prefetch_worker(tg_id, q, col, mode, cached["next_offset"], lim))

            return fast_json_response({
                "results": await _finalize(cached["results"], want_group, gf, mode),
                "total": off + len(cached["results"]) + (1 if cached["next_offset"] else 0),
                "next_offset": cached["next_offset"],
                "is_admin": role == "admin",
                "is_recent": False,
            })

    current_cache_key = (generation, tg_id, q, col, mode, off, lim)
    all_m = []
    next_offset = ""

    if current_cache_key in PREFETCH_CACHE:
        all_m, next_offset = PREFETCH_CACHE[current_cache_key]
        del PREFETCH_CACHE[current_cache_key]

    if not all_m:
        all_m, next_offset = await _shared_file_page(q, col, off, lim)

    has_more = bool(next_offset)

    if _PREFETCH_NEXT_PAGE and has_more:
        asyncio.create_task(bg_prefetch_worker(tg_id, q, col, mode, next_offset, lim))

    results_list = _build_results_list(all_m, mode)

    if off == 0 and results_list and cache_epoch == _SEARCH_CACHE_EPOCH and generation == library_db._recent_generation:
        TRENDING_CACHE[trend_key] = {
            "results": results_list,
            "next_offset": next_offset,
            "expiry": time.time() + TRENDING_CACHE_TTL
        }

    return fast_json_response({
        "results": await _finalize(results_list, want_group, gf, mode),
        "total": off + len(results_list) + (1 if has_more else 0),
        "next_offset": next_offset,
        "is_admin": role == "admin",
    })


_THUMB_RATE_WINDOW = 10.0
_THUMB_RATE_LIMIT = 150
_THUMB_RATE_HITS = {}


_thumb_rate_limited = partial(artwork._thumb_rate_limited, _context)


@search_routes.get("/api/thumb")
async def get_telegram_thumb(req):
    return await artwork.get_telegram_thumb(_context, req)


SWITCH_ITEM_LIMIT = 300
SWITCH_EPISODE_LIMIT = 100


_switch_item = partial(playback._switch_item, _context)


_switch_quality = partial(playback._switch_quality, _context)


_series_episodes = partial(playback._series_episodes, _context)


_switches_for = partial(playback._switches_for, _context)


@search_routes.get("/api/file/switches")
async def api_file_switches(req):
    return await playback.api_file_switches(_context, req)


@search_routes.post("/api/watch/switch")
async def api_watch_switch(req):
    return await playback.api_watch_switch(_context, req)


stream_target_path = playback.stream_target_path


_wait_for_telegram = partial(playback._wait_for_telegram, _context)


_stream_jobs = {}
_recent_inline = LRU(64)


_stream_reference = partial(playback._stream_reference, _context)


_prepare_stream = partial(playback._prepare_stream, _context)


_tunnel_stream = partial(playback._tunnel_stream, _context)


@search_routes.get("/setup_stream")
async def setup_stream(req):
    return await playback.setup_stream(_context, req)


@search_routes.post("/setup_stream")
async def setup_stream_post(req):
    return await playback.setup_stream_post(_context, req)


def _invalidate_file_caches(fid):
    for source in FILE_COLLECTIONS:
        thumb_cache.pop(f"{source}:{fid}", None)
    _invalidate_search_caches()


@search_routes.post("/api/delete")
async def api_delete(req):
    return await files.api_delete(_context, req)


@search_routes.get("/api/file_copies")
async def api_file_copies(req):
    return await files.api_file_copies(_context, req)


@search_routes.get("/api/file/editor")
async def api_file_editor(req):
    return await files.api_file_editor(_context, req)


@search_routes.post("/api/edit_name")
@_serialize_group_writes
async def api_edit_name(req):
    return await files.api_edit_name(_context, req)


_next_group_num = partial(group_members._next_group_num, _context)


_group_cleanup = partial(group_members._group_cleanup, _context)


cleanup_bot_delete_results = partial(group_members.cleanup_bot_delete_results, _context)


_cleanup_deleted_copy = partial(group_members._cleanup_deleted_copy, _context)


async def _admin_json(req):
    role, _ = await get_user_role(req)
    if role != "admin":
        return None, web.json_response({"error": "Core Admin Authorization Required!"}, status=403, dumps=fast_json)
    try:
        data = await req.json()
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        return data, None
    except Exception:
        return None, web.json_response({"error": "Invalid request body!"}, status=400, dumps=fast_json)


def _quality_labels(group):
    return {entry["id"]: entry["label"] for entry in (group or {}).get("quality_labels") or []
            if isinstance(entry, dict) and entry.get("id") and entry.get("label")}


def apply_group_quality_labels(group, docs):
    for member, label in _quality_labels(group).items():
        if member in docs:
            docs[member] = dict(docs[member], quality_override=label)


def _quality_updates(data, members, group=None):
    # Patch only submitted files so a single episode edit preserves other episodes.
    if "quality_labels" not in data:
        return {}
    entries = data["quality_labels"]
    if not isinstance(entries, list):
        raise ValueError("Quality labels must be a list.")
    allowed, seen = set(members), set()
    labels = _quality_labels(group)
    for entry in entries:
        fid = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(fid, str) or fid not in allowed or fid in seen:
            raise ValueError("Choose distinct files from this group.")
        seen.add(fid)
        label = entry.get("label")
        if not isinstance(label, str) or len(label.strip()) > 32:
            raise ValueError("Quality labels must be at most 32 characters.")
        if label.strip():
            labels[fid] = label.strip()
        else:
            labels.pop(fid, None)
    return {"quality_labels": [{"id": fid, "label": label} for fid, label in labels.items()]}


def _episode_updates(data, members):
    allowed = set(members)
    updates = {}
    if "episode_order" in data:
        order = data["episode_order"]
        if not isinstance(order, list) or any(not isinstance(i, str) or i not in allowed for i in order):
            raise ValueError("Episode order must contain only files in the group.")
        if len(order) != len(set(order)):
            raise ValueError("Episode order contains duplicates.")
        ordered_ids = set(order)
        updates["episode_order"] = order + [i for i in members if i not in ordered_ids]
    if "episode_labels" in data:
        labels = data["episode_labels"]
        if not isinstance(labels, list):
            raise ValueError("Episode labels must be a list.")
        clean, seen = [], set()
        for item in labels:
            if (not isinstance(item, dict) or not isinstance(item.get("id"), str)
                    or item["id"] not in allowed or item["id"] in seen):
                raise ValueError("Episode labels must refer to distinct files in the group.")
            label = item.get("label", "")
            if not isinstance(label, str) or len(label.strip()) > 80:
                raise ValueError("Episode labels must be at most 80 characters.")
            seen.add(item["id"])
            if label.strip():
                clean.append({"id": item["id"], "label": label.strip()})
        updates["episode_labels"] = clean
    return updates


SCAN_STATE = {"running": False}
_SCAN_TASK = None


start_group_scan = partial(scans.start_group_scan, _context)


stop_group_scan = partial(scans.stop_group_scan, _context)


_scan_all_groups = partial(scans._scan_all_groups, _context)

@search_routes.post("/api/group/scan_all")
async def api_group_scan_all(req):
    return await scans.api_group_scan_all(_context, req)


@search_routes.get("/api/group/scan_status")
async def api_group_scan_status(req):
    return await scans.api_group_scan_status(_context, req)


@search_routes.get("/api/group/list")
async def api_group_list(req):
    return await group_editor.api_group_list(_context, req)


_group_preview_signature = partial(group_editor._group_preview_signature, _context)


_target_changed_response = partial(group_editor._target_changed_response, _context)


_check_group_preview = partial(group_editor._check_group_preview, _context)


_preview_write_filter = group_editor._preview_write_filter


_episode_rows = partial(group_editor._episode_rows, _context)


_episode_choices = partial(group_editor._episode_choices, _context)


@search_routes.get("/api/group/preview")
async def api_group_preview(req):
    return await group_editor.api_group_preview(_context, req)


_clean_group_tags = group_editor._clean_group_tags


_check_episode_add = partial(group_editor._check_episode_add, _context)


_group_cover_fields = partial(group_editor._group_cover_fields, _context)


@search_routes.post("/api/group/save")
@_serialize_group_writes
async def api_group_save(req):
    return await group_editor.api_group_save(_context, req)


@search_routes.post("/api/group/update")
@_serialize_group_writes
async def api_group_update(req):
    return await group_editor.api_group_update(_context, req)


@search_routes.get("/api/actor_suggest")
async def api_actor_suggest(req):
    return await group_editor.api_actor_suggest(_context, req)


@search_routes.post("/api/group/remove_file")
@_serialize_group_writes
async def api_group_remove_file(req):
    return await group_editor.api_group_remove_file(_context, req)


@search_routes.post("/api/group/delete")
async def api_group_delete(req):
    return await group_editor.api_group_delete(_context, req)


@search_routes.post("/api/group/merge")
@_serialize_group_writes
async def api_group_merge(req):
    return await group_editor.api_group_merge(_context, req)


@search_routes.post("/api/group/upload_thumb")
@_serialize_group_writes
async def api_group_upload_thumb(req):
    return await artwork.api_group_upload_thumb(_context, req)


@search_routes.get("/api/group/thumb")
async def api_group_thumb(req):
    return await artwork.api_group_thumb(_context, req)


_get_or_fetch_group_thumb = partial(artwork._get_or_fetch_group_thumb, _context)


@search_routes.post("/api/upload_thumb")
async def api_upload_thumb(req):
    return await artwork.api_upload_thumb(_context, req)


@search_routes.get("/api/db_stats")
async def api_db_stats(req):
    return await files.api_db_stats(_context, req)


@search_routes.post("/api/flush_cache")
async def api_flush_cache(req):
    return await files.api_flush_cache(_context, req)


@cache
def _miniapp_template():
    # Only static markup is shared. Telegram initialization happens in the browser.
    html_src = Path(__file__).with_name("miniapp.html").read_text(encoding="utf-8")
    html_src = (html_src.replace("__DEFAULT_MEDIA_MODE__", DEFAULT_MEDIA_MODE).replace("__MEDIA_CARD_JS__", MEDIA_CARD_JS)
                .replace("__BRAND_CSS__", BRAND_CSS).replace("__BRAND_MARKUP__", BRAND_MARKUP)
                .replace("__FAVICON_LINKS__", FAVICON_LINKS)
                .replace("__THEME_TOKENS__", THEME_TOKENS).replace("__MINI_SKIN__", MINI_SKIN)
                .replace("__PLAYLIST_PICKER__", PLAYLIST_PICKER).replace("__PLAYER_UI__", PLAYER_UI))
    return html_src.encode("utf-8")


@search_routes.get("/miniapp")
async def miniapp_page(req):
    try:
        body = await asyncio.to_thread(_miniapp_template)
    except FileNotFoundError:
        return web.Response(text="miniapp.html page template not found.", status=404)
    return web.Response(body=body, content_type="text/html", charset="utf-8")
