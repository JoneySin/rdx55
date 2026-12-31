"""Indexing operations. Context supplies runtime dependencies."""

import asyncio
import time
from pymongo import InsertOne
from pymongo.errors import BulkWriteError
from pyrogram.errors import FloodWait


async def _insert_missing_into_master(ctx, docs, tag="primary", *, strict=False):
    mcol = ctx._master_col()
    if mcol is None:
        if strict:
            raise RuntimeError("Master collection unavailable")
        return 0
    docs = [d for d in docs if d and d.get("_id") is not None]
    docs = [d for d in docs if not d.get("master_hidden")]
    if not docs:
        return 0
    tag = str(tag or "primary")
    try:
        existing = {d["_id"] async for d in mcol.find({"_id": {"$in": [d["_id"] for d in docs]}}, {"_id": 1})}
        if existing:
            try:
                await mcol.update_many({"_id": {"$in": list(existing)}}, {"$addToSet": {"sources": tag}})
            except Exception:
                if strict:
                    raise
                ctx.logger.warning("Master sources tag write failed", exc_info=True)
        ops = [InsertOne({**d, "sources": [tag]}) for d in docs if d["_id"] not in existing]
        if not ops:
            return 0
        try:
            res = await mcol.bulk_write(ops, ordered=False)
            ins = getattr(res, "inserted_count", None)
            return len(ops) if ins is None else int(ins)
        except BulkWriteError as bwe:
            if strict:
                raise
            return int((bwe.details or {}).get("nInserted") or 0)
    except Exception:
        if strict:
            raise
        ctx.logger.warning("Master mirror write failed (source copies are safe)", exc_info=True)
        return 0


async def prune_master_orphans(ctx, ids, *, strict=False):
    mcol = ctx._master_col()
    if mcol is None or not ids:
        return 0
    removed = 0
    ids = list({i for i in ids if i})
    for start in range(0, len(ids), 1000):
        chunk = ids[start : start + 1000]
        still_live = set()
        for col in ctx.source_file_collections().values():
            try:
                async for doc in col.find({"_id": {"$in": chunk}}, {"_id": 1}):
                    still_live.add(doc["_id"])
            except Exception:
                ctx.logger.warning("Master orphan check failed (%s)", col.name, exc_info=True)
                if strict:
                    raise
                return removed
        gone = [fid for fid in chunk if fid not in still_live]
        if gone:
            try:
                res = await mcol.delete_many({"_id": {"$in": gone}})
                removed += int(res.deleted_count or 0)
            except Exception:
                ctx.logger.warning("Master orphan prune failed", exc_info=True)
                if strict:
                    raise
    return removed


async def _pull_master_tags(ctx, ids, tag, *, strict=False):
    mcol = ctx._master_col()
    if mcol is None or not ids or not tag:
        return
    try:
        await mcol.update_many({"_id": {"$in": [i for i in ids if i]}}, {"$pull": {"sources": tag}})
    except Exception:
        ctx.logger.warning("Master sources pull failed", exc_info=True)
        if strict:
            raise


async def ensure_indexes(ctx):
    failed = []

    async def ensure(collection, keys, name, **options):
        try:
            if options.get("default_language") == "none":
                # Preserve existing language semantics. Never drop a live search index.
                existing = (await collection.index_information()).get(name, {})
                if existing.get("default_language") == "english":
                    options["default_language"] = "english"
                    ctx.logger.info("Keeping existing English text index %s", name)
            await collection.create_index(keys, name=name, **options)
        except Exception as exc:
            failed.append(name)
            ctx.logger.warning("Index %s on %s unavailable: %s", name, collection.name, exc)

    text_keys = [("file_name", "text")]
    if ctx.USE_CAPTION_FILTER:
        text_keys.append(("caption", "text"))
    for name, col in ctx.FILE_COLLECTIONS.items():
        await ensure(col, text_keys, f"{name}_text", default_language="none")
        await ensure(col, "file_name", f"{name}_filename_idx")
        await ensure(col, ctx.RECENT_ORDER, f"{name}_recent_idx")
        await ensure(col, "group_id", f"{name}_group_idx", sparse=True)
        for marker in (ctx.RESOLUTION_FAILURE_FIELD, ctx.RETRY_FIELD):
            await ensure(col, marker, f"{name}{marker}_idx", sparse=True)

    await ensure(ctx.db["Playlists"], [("updated_at", -1), ("_id", -1)], "playlist_recent_idx")
    for catalog in (ctx.actors, ctx.posts):
        await ensure(catalog, [("created_at", -1), ("_id", -1)], "catalog_recent_idx")
    await ensure(ctx.actors, [("name", "text")], "actors_name_text", default_language="none")
    for old in ("groups_members_idx", "groups_name_idx"):
        try:
            await ctx.db["Groups"].drop_index(old)
        except Exception:
            pass
    await ensure(ctx.groups, "file_ids", "qg_file_ids_idx")
    await ensure(ctx.groups, "num", "qg_num_idx")
    await ensure(ctx.groups, "actors", "qg_actors_idx")
    await ensure(ctx.groups, "episode_meta.actors", "qg_episode_actors_idx")
    await ensure(ctx.groups, "auto_keys", "qg_autokeys_idx")
    await ensure(ctx.groups, "name", "qg_name_idx")
    await ensure(
        ctx.groups, [("name", "text"), ("files.name", "text")], "qg_text_idx", default_language="none"
    )
    await ensure(ctx.groups, [("updated_at", -1), ("_id", -1)], "qg_recent_idx")
    await ensure(ctx.groups, ctx.GROUP_LIBRARY_ORDER, "qg_library_order_idx")
    await ensure(ctx.group_search_cursors, "expires_at", "group_search_cursor_ttl", expireAfterSeconds=0)
    await ensure(ctx.recycle_bin, [("source_col", 1), ("file_id", 1)], "recycle_file_idx", unique=True)
    await ensure(ctx.recycle_bin, ctx.RECYCLE_ORDER, "recycle_recent_idx")
    await ensure(ctx.recycle_bin, [("source_col", 1), *ctx.RECYCLE_ORDER], "recycle_source_recent_idx")
    await ensure(
        ctx.posts, [("title", "text"), ("tags", "text")], "posts_search_idx", default_language="none"
    )
    return failed


def stored_thumbnail_fields(message):
    """Only storage-channel photos qualify as permanent, not index previews."""
    photo = getattr(message, "photo", None)
    sizes = getattr(photo, "sizes", None)
    photo_id = getattr(photo, "file_id", None) or (getattr(sizes[-1], "file_id", None) if sizes else None)
    if photo_id:
        return {"thumb_url": f"TG_ID:{photo_id}", "is_thumb_permanent": True}
    return None


def best_thumbnail_id(media):
    choices = (
        t
        for t in getattr(media, "thumbs", None) or ()
        if isinstance(getattr(t, "file_id", None), str)
        and len(t.file_id.strip()) > 20
        and "NO_THUMB" not in t.file_id
    )
    best = max(
        choices, default=None, key=lambda t: (getattr(t, "width", 0) or 0) * (getattr(t, "height", 0) or 0)
    )
    return best.file_id.strip() if best else None


async def _index_probe(ctx, client, media):
    name = getattr(media, "file_name", None) or ""
    if not client or not ctx.should_probe_media(media, name):
        return None
    if not ctx._probe_all and all(getattr(media, k, 0) for k in ("width", "height", "duration")):
        return None
    if time.monotonic() < ctx._probe_resume_at or getattr(ctx.temp, "CANCEL", False):
        return None
    try:
        return await asyncio.wait_for(
            ctx.probe_telegram_file(
                client,
                media.file_id,
                file_size=getattr(media, "file_size", None) or 0,
                file_name=name,
                head_mb=1,
                tail_mb=2,
            ),
            timeout=12,
        )
    except FloodWait as exc:
        ctx._probe_resume_at = max(ctx._probe_resume_at, time.monotonic() + exc.value + 1)
    except Exception:
        ctx.logger.debug("Index probe deferred to repair", exc_info=True)
    return None


async def _index_retry(ctx, operation):
    try:
        return await operation()
    except Exception:
        ctx.logger.warning("Retrying index database operation", exc_info=True)
        await asyncio.sleep(0.4)
        return await operation()


async def save_files_batch(ctx, medias, collection_type="primary", *, client=None):
    """Only mirror confirmed source records. Replaying a batch never replaces edits."""
    col = ctx.FILE_COLLECTIONS[collection_type]
    unique = {}
    errors = duplicate = 0
    for media in medias:
        try:
            fid = ctx.unpack_new_file_id(media.file_id)
            if not fid:
                raise ValueError("Missing file ID")
            if fid in unique:
                duplicate += 1
            else:
                unique[fid] = media
        except Exception:
            errors += 1
            ctx.logger.warning("Invalid index file ID", exc_info=True)
    if not unique:
        return 0, duplicate, errors

    async def read_source():
        return {d["_id"]: d async for d in col.find({"_id": {"$in": list(unique)}})}

    async def other_copies(other):
        # A file indexed into another source keeps its original eligibility.
        # Fetch only policy and visibility, in the same batched lookup.
        query = {"_id": {"$in": list(unique)}}
        projection = {
            "_id": 1,
            "master_hidden": 1,
            ctx.RESOLUTION_POLICY_FIELD: 1,
            "thumb_url": 1,
            ctx.RETRY_FIELD: 1,
            ctx.RESOLUTION_FAILURE_FIELD: 1,
            ctx.ERROR_FIELD: 1,
        }
        return [doc async for doc in other.find(query, projection)]

    try:
        others = [other for other in ctx.FILE_COLLECTIONS.values() if other is not col]
        existing, *copies = await asyncio.gather(
            ctx._index_retry(read_source),
            *(ctx._index_retry(lambda other=other: other_copies(other)) for other in others),
        )
        hidden = {d["_id"] for batch in copies for d in batch if d.get("master_hidden")}
        legacy = {
            d["_id"]
            for batch in copies
            for d in batch
            if ctx.has_legacy_poster(d) and not ctx.has_repair_failure(d)
        }
        legacy.difference_update(d["_id"] for batch in copies for d in batch if ctx.has_repair_failure(d))
    except Exception:
        ctx.logger.exception("Index lookup failed")
        return 0, duplicate, errors + len(unique)
    duplicate += len(existing)
    pending = {}
    slots = asyncio.Semaphore(2)
    now = time.time()
    deadline = time.monotonic() + 12

    async def prepare(fid, media):
        try:
            probe = None
            if fid not in legacy:
                async with slots:
                    if time.monotonic() < deadline:
                        probe = await ctx._index_probe(client, media)
            _, fields, caption = ctx._prepare_file_fields(media, probe, file_id=fid)
            if fid in legacy:
                fields.pop(ctx.RESOLUTION_POLICY_FIELD)
            doc = {"_id": fid, **fields, "added_on": now}
            if caption:
                doc["caption"] = caption
            if fid in hidden:
                doc["master_hidden"] = True
            pending[fid] = doc
        except Exception:
            ctx.logger.warning("Could not prepare index record", exc_info=True)

    await asyncio.gather(*(prepare(k, m) for k, m in unique.items() if k not in existing))
    errors += len(unique) - len(existing) - len(pending)
    confirmed = dict(existing)
    for attempt in range(2):
        if not pending:
            break
        try:
            await col.bulk_write([InsertOne(d) for d in pending.values()], ordered=False)
            confirmed.update(pending)
            pending.clear()
        except Exception:
            # An unordered write can partially succeed, even on a network timeout.
            ctx.logger.warning("Checking index batch after write error", exc_info=True)
            try:
                actual = await ctx._index_retry(read_source)
            except Exception:
                ctx.logger.exception("Cannot confirm source writes")
                break
            for fid in pending.keys() & actual.keys():
                confirmed[fid] = actual[fid]
                del pending[fid]
            if pending and not attempt:
                await asyncio.sleep(0.4)
    errors += len(pending)
    saved = len(confirmed) - len(existing)
    if collection_type != "master" and confirmed:

        async def mirror():
            docs = [doc for fid, doc in confirmed.items() if fid not in hidden]
            await ctx._insert_missing_into_master(docs, tag=collection_type, strict=True)

        try:
            await ctx._index_retry(mirror)
        except Exception:
            ctx.logger.exception("Source saved but Master sync failed")
            errors += 1
    return saved, duplicate, errors


def is_master_sync_running(ctx):
    return bool(ctx._MASTER_SYNC_STATE.get("running"))


async def sync_master_collection(ctx, batch_size=500):
    mcol = ctx._master_col()
    if mcol is None:
        return None
    if ctx._MASTER_SYNC_STATE.get("running"):
        return {"error": "already running"}
    ctx._MASTER_SYNC_STATE["running"] = True
    stats = dict(scanned=0, copied=0, existing=0, errors=0, hidden=0, unconfirmed=0)
    sources = ctx.source_file_collections()

    async def sync_batch(name, batch):
        stats["scanned"] += len(batch)
        ids = [doc["_id"] for doc in batch if not doc.get("master_hidden")]

        async def hidden_in(other):
            return {
                d["_id"] async for d in other.find({"_id": {"$in": ids}, "master_hidden": True}, {"_id": 1})
            }

        async def mirror():
            blocked = await asyncio.gather(*(hidden_in(col) for key, col in sources.items() if key != name))
            hidden = set().union(*blocked)
            visible = [d for d in batch if not d.get("master_hidden") and d["_id"] not in hidden]
            count = await ctx._insert_missing_into_master(visible, tag=name, strict=True)
            return len(visible), count

        try:
            visible, copied = await ctx._index_retry(mirror)
        except Exception:
            stats["errors"] += 1
            stats["unconfirmed"] += len(batch)
            ctx.logger.exception("Master batch failed for %s", name)
            return
        stats["hidden"] += len(batch) - visible
        stats["copied"] += copied
        stats["existing"] += visible - copied

    try:
        for name, col in sources.items():
            buf = []
            try:
                async for doc in col.find({}).batch_size(batch_size):
                    buf.append(doc)
                    if len(buf) >= batch_size:
                        await sync_batch(name, buf)
                        buf = []
            except Exception:
                ctx.logger.exception("Master scan interrupted for %s", name)
                stats["errors"] += 1
            if buf:
                await sync_batch(name, buf)
        # Existing mirrors receive their source tags in the same bulk pass.
        ctx.logger.info(
            "🌟 Master sync done: scanned=%s copied=%s existing=%s errors=%s",
            stats["scanned"],
            stats["copied"],
            stats["existing"],
            stats["errors"],
        )
        return stats
    finally:
        ctx._MASTER_SYNC_STATE["running"] = False


async def master_needs_backfill(ctx):
    mcol = ctx._master_col()
    if mcol is None:
        return False
    try:
        if await mcol.estimated_document_count():
            return bool(await mcol.count_documents({"sources": {"$exists": False}}, limit=1))
        counts = await asyncio.gather(
            *(col.estimated_document_count() for col in ctx.source_file_collections().values())
        )
        return any(counts)
    except Exception:
        return False


async def propagate_file_fields(
    ctx, file_id, set_fields=None, unset_fields=None, guard=None, skip_collections=(), strict=False
):
    upd = {}
    clean_set = {k: v for k, v in (set_fields or {}).items()}
    if clean_set:
        upd["$set"] = clean_set
    if unset_fields:
        upd["$unset"] = {k: "" for k in unset_fields}
    if not upd:
        return
    skip_items = tuple(skip_collections)
    skip = {str(name).lower() for name in skip_items}
    for cname, col in ctx.FILE_COLLECTIONS.items():
        if cname in skip or str(col.name).lower() in skip or any(item is col for item in skip_items):
            continue
        flt = {"_id": file_id}
        if guard:
            flt.update(guard)
        try:
            await col.update_one(flt, upd)
        except Exception:
            ctx.logger.warning("File field propagate failed (%s)", cname, exc_info=True)
            if strict:
                raise


async def propagate_file_edit(ctx, file_id, *, name=None, caption=None, quality=None, clear_quality=False):
    set_fields = {}
    if name is not None:
        set_fields["file_name"] = name
    if caption is not None:
        set_fields["caption"] = caption
    if quality:
        set_fields["quality_override"] = quality
    await ctx.propagate_file_fields(
        file_id,
        set_fields=set_fields or None,
        unset_fields=["quality_override"] if clear_quality else None,
    )
