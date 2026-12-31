"""Artwork operations. Context supplies runtime dependencies."""

import io
import time
import uuid
import asyncio
from collections import deque
from aiohttp import web
from pyrogram.errors import FloodWait


async def _queue_backup(ctx, *args):
    # Apply backpressure before creating tasks, not after filling RAM with images.
    await ctx._poster_slots.acquire()
    job = asyncio.create_task(ctx._store_poster(*args))
    ctx._poster_jobs.add(job)

    def finished(task):
        ctx._poster_slots.release()
        ctx._poster_jobs.discard(task)
        if not task.cancelled() and task.exception():
            ctx.logger.warning("Poster backup failed", exc_info=task.exception())

    job.add_done_callback(finished)


async def _store_poster(ctx, target_collection, col_name, fid, existing, thumb_id, img_bytes):
    fields = {"thumb_url": f"TG_ID:{thumb_id}"}
    try:
        with io.BytesIO(img_bytes) as photo_buf:
            photo_buf.name = f"thumb_{fid}.jpg"
            uploaded = await ctx.background_send(
                ctx.temp.BOT.send_photo, chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=photo_buf
            )
        fields = ctx.library_db.stored_thumbnail_fields(uploaded) or fields
    except Exception:
        ctx.logger.warning(
            "Thumbnail re-upload to MEDIA_STORAGE_CHANNEL failed; using extracted thumb_id", exc_info=True
        )
    observed_thumb = (existing or {}).get("thumb_url", {"$exists": False})
    result = await target_collection.update_one(
        {
            "_id": fid,
            "thumb_url": observed_thumb,
            "is_thumb_permanent": {"$ne": True},
            "thumb_source": {"$ne": "web"},
            "thumb_admin_set": {"$ne": True},
        },
        {"$set": fields},
    )
    if not result.matched_count:
        return
    await ctx.propagate_file_fields(
        fid,
        set_fields=fields,
        guard={
            "is_thumb_permanent": {"$ne": True},
            "thumb_source": {"$ne": "web"},
            "thumb_admin_set": {"$ne": True},
        },
        skip_collections=[col_name],
    )


def _remember_upload(ctx, key, revision, image):
    # Bound memory and only serve JPEG data from the existing JPEG endpoint.
    if len(image) <= 512 * 1024 and image.startswith(b"\xff\xd8\xff") and image.endswith(b"\xff\xd9"):
        ctx.thumb_cache[f"{key}:{revision}"] = bytes(image)


def _schedule_preview_repair(ctx, col, fid, existing, msg, image, cache_key):
    if not existing.get(ctx.library_db.RESOLUTION_POLICY_FIELD):
        return False
    if fid in ctx._preview_repairs:
        return True
    if len(ctx._preview_repairs) >= 24:
        return False
    try:
        from plugins.temp.repair_library_TEMP import repair_web_preview
    except ImportError:
        return False

    async def work():
        try:
            async with ctx._preview_worker:
                changed = await repair_web_preview(ctx.temp.BOT, col, fid, existing, msg, image)
                if changed and not image:
                    ctx.thumb_cache.pop(cache_key, None)
        except Exception:
            ctx.logger.warning("Background preview repair interrupted", exc_info=True)
        finally:
            ctx._preview_repairs.pop(fid, None)

    ctx._preview_repairs[fid] = asyncio.create_task(work())
    return True


async def _get_or_fetch_thumb(ctx, fid, col_name="primary", is_retry=False, version="", *, saved_only=False):
    cache_key = f"{col_name}:{fid}" + (f":{version[:100]}" if version else "")

    if is_retry:
        if cache_key in ctx.thumb_cache and ctx.thumb_cache[cache_key] == "NO_THUMB":
            del ctx.thumb_cache[cache_key]

    if cache_key in ctx.thumb_cache:
        cached_val = ctx.thumb_cache[cache_key]
        return None if cached_val == "NO_THUMB" else cached_val

    async with ctx._thumbnail_lock(cache_key):
        if cache_key in ctx.thumb_cache:
            cached_val = ctx.thumb_cache[cache_key]
            return None if cached_val == "NO_THUMB" else cached_val

        async def _fetch():
            if col_name not in ctx.FILE_COLLECTIONS:
                ctx.thumb_cache[cache_key] = "NO_THUMB"
                return None
            target_collection = ctx.FILE_COLLECTIONS[col_name]
            existing = await target_collection.find_one(
                {"_id": fid},
                {
                    ctx.library_db.RESOLUTION_POLICY_FIELD: 1,
                    "thumb_url": 1,
                    "thumb_revision": 1,
                    "is_thumb_permanent": 1,
                    "thumb_source": 1,
                    "thumb_admin_set": 1,
                    "duration": 1,
                    "meta": 1,
                    "file_ref": 1,
                    "file_size": 1,
                    "file_name": 1,
                },
            )
            if not existing:
                ctx.thumb_cache[cache_key] = "NO_THUMB"
                return None

            indexed_preview = (
                existing.get(ctx.library_db.RESOLUTION_POLICY_FIELD)
                and not existing.get("is_thumb_permanent")
                and not existing.get("thumb_admin_set")
                and existing.get("thumb_source") != "web"
            )
            if saved_only and indexed_preview:
                return None  # Only an actual view should start repair.
            if existing and (existing.get("thumb_url") or "").startswith("TG_ID:"):
                saved_thumb_id = existing["thumb_url"].replace("TG_ID:", "")
                try:
                    async with ctx.thumb_semaphore:
                        file_data = await ctx.temp.BOT.download_media(saved_thumb_id, in_memory=True)
                    if file_data:
                        img_bytes = file_data.getvalue()
                        ctx.thumb_cache[cache_key] = img_bytes
                        if indexed_preview:
                            ctx._schedule_preview_repair(
                                target_collection, fid, existing, None, img_bytes, cache_key
                            )
                        return img_bytes
                except FloodWait:
                    return None
                except Exception:
                    pass
                if (
                    existing.get("is_thumb_permanent")
                    or existing.get("thumb_source") == "web"
                    or existing.get("thumb_admin_set") is True
                ):
                    return None

            if saved_only:
                return None
            async with ctx._extraction_slots:
                return await _extract(target_collection, existing)

        async def _extract(target_collection, existing):
            for attempt in range(2):
                msg = None
                try:
                    msg = await ctx.background_send(
                        ctx.temp.BOT.send_cached_media,
                        chat_id=ctx.BIN_CHANNEL,
                        file_id=existing.get("file_ref") or fid,
                    )
                    await ctx.db.add_to_delete_queue(ctx.BIN_CHANNEL, msg.id, 5)
                    media = (
                        ctx.msg_media(msg) or getattr(msg, "video", None) or getattr(msg, "document", None)
                    )
                    thumbs = getattr(media, "thumbs", None) or []
                    thumb_id = ctx.library_db.best_thumbnail_id(media) or (
                        thumbs[0].file_id if thumbs else None
                    )
                    img_bytes = None
                    if thumb_id:
                        try:
                            file_data = await ctx.temp.BOT.download_media(thumb_id, in_memory=True)
                            if file_data:
                                with file_data:
                                    img_bytes = file_data.getvalue()
                        except FloodWait:
                            raise
                        except Exception:
                            ctx.logger.debug("Preview download failed, trying video fallback", exc_info=True)
                    if not ctx._schedule_preview_repair(
                        target_collection, fid, existing, msg, img_bytes, cache_key
                    ):
                        await ctx._schedule_thumb_backfill(target_collection, fid, existing, msg)
                        if img_bytes:
                            await ctx._queue_backup(
                                target_collection, col_name, fid, existing, thumb_id, img_bytes
                            )
                    ctx.thumb_cache[cache_key] = img_bytes or "NO_THUMB"
                    return img_bytes or None

                except FloodWait as exc:
                    ctx.logger.info("Thumbnail deferred for Telegram cooldown (%ss)", exc.value)
                    return None
                except Exception:
                    # Never send the same media again for a failed DB update.
                    if msg is not None or attempt:
                        ctx.logger.warning("Thumbnail extraction failed", exc_info=True)
                        return ctx.thumb_cache.get(cache_key)
                    await asyncio.sleep(1)

            return None

        return await _fetch()


async def _backfill_media_meta(ctx, col, fid, existing, msg):
    try:
        if existing and (existing.get("meta") or {}).get("w"):
            return
        media = ctx.msg_media(msg)
        if not media:
            return
        existing = existing or {}
        probed = {}
        needs_probe = ctx.should_probe_media(media, existing.get("file_name", ""))
        if needs_probe:
            try:
                fresh_ref = getattr(media, "file_id", None) or existing.get("file_ref")
                if fresh_ref:
                    probed = await ctx.probe_telegram_file(
                        ctx.temp.BOT,
                        fresh_ref,
                        file_size=existing.get("file_size", 0) or 0,
                        file_name=str(existing.get("file_name", "")),
                    )
            except Exception:
                probed = {}
        meta = ctx.build_media_meta(media, probed or None)
        if not (meta["w"] or meta["h"] or meta["mime"]):
            return
        set_payload = {f"meta.{k}": v for k, v in meta.items()}
        pdur = 0
        if needs_probe and not (probed.get("w") and probed.get("h")):
            set_payload.pop("meta.v", None)
        else:
            try:
                pdur = int((probed or {}).get("duration") or 0)
            except (TypeError, ValueError):
                pass
        observed_meta = existing.get("meta", {"$exists": False})
        # Automatic backfills are hints. Never replace a checked resolution
        # on another copy or a concurrent admin edit.
        guard = ctx.library_db.UNVERIFIED_RESOLUTION
        saved = await col.update_one({"_id": fid, "meta": observed_meta, **guard}, {"$set": set_payload})
        if saved.matched_count:
            if "meta.v" in set_payload:
                await ctx.propagate_file_fields(
                    fid, set_fields=set_payload, guard=guard, skip_collections=[col]
                )
            else:
                await ctx.propagate_file_fields(
                    fid,
                    set_fields=set_payload,
                    guard={**guard, "$or": [{"meta.w": {"$exists": False}}, {"meta.w": 0}]},
                    skip_collections=[col],
                )
        if saved.matched_count and pdur > 0:
            try:
                media_duration = int(getattr(media, "duration", 0) or 0)
            except (TypeError, ValueError):
                media_duration = 0
            observed = existing.get("duration")
            allowed = [observed]
            if not observed and media_duration > 0:
                allowed.append(media_duration)
            dur_saved = await col.update_one(
                {"_id": fid, "duration": {"$in": allowed}}, {"$set": {"duration": pdur}}
            )
            if dur_saved.matched_count:
                await ctx.propagate_file_fields(fid, set_fields={"duration": pdur}, skip_collections=[col])
    except Exception as e:
        ctx.logger.debug(f"Media meta backfill skipped for {fid}: {e}")


async def _backfill_duration(ctx, col, fid, existing, msg):
    try:
        if existing and existing.get("duration"):
            return
        media = ctx.msg_media(msg)
        duration = int(getattr(media, "duration", 0) or 0)
        if duration > 0:
            observed = (existing or {}).get("duration", {"$exists": False})
            saved = await col.update_one({"_id": fid, "duration": observed}, {"$set": {"duration": duration}})
            if saved.matched_count:
                await ctx.propagate_file_fields(
                    fid,
                    set_fields={"duration": duration},
                    guard={"$or": [{"duration": {"$exists": False}}, {"duration": 0}, {"duration": None}]},
                    skip_collections=[col],
                )
    except Exception as e:
        ctx.logger.debug(f"Duration backfill skipped for {fid}: {e}")


async def _run_thumb_backfill(ctx, col, fid, existing, msg):
    try:
        async with ctx._THUMB_BACKFILL_SEMAPHORE:
            await ctx._backfill_duration(col, fid, existing, msg)
            await ctx._backfill_media_meta(col, fid, existing, msg)
    except Exception as exc:
        ctx.logger.warning("Thumbnail metadata backfill failed for %s: %s", fid, exc)


async def _schedule_thumb_backfill(ctx, col, fid, existing, msg):
    if existing and existing.get("duration") and (existing.get("meta") or {}).get("w"):
        return
    if len(ctx._THUMB_BACKFILL_TASKS) >= ctx._THUMB_BACKFILL_LIMIT:
        await ctx._run_thumb_backfill(col, fid, existing, msg)
        return
    task = asyncio.create_task(ctx._run_thumb_backfill(col, fid, existing, msg))
    ctx._THUMB_BACKFILL_TASKS.add(task)
    task.add_done_callback(ctx._THUMB_BACKFILL_TASKS.discard)


def _warm_thumbnail(ctx, doc, epoch):
    key = (doc["_id"], doc.get("source_col", "primary"), ctx.thumbnail_version(doc))
    if key in ctx._warming or len(ctx._warming) >= 24:
        return
    ctx._warming.add(key)

    async def run():
        try:
            async with ctx._warm_slots:
                if epoch == ctx._SEARCH_CACHE_EPOCH:
                    await ctx._get_or_fetch_thumb(key[0], col_name=key[1], version=key[2], saved_only=True)
        except Exception:
            ctx.logger.debug("Thumbnail prefetch failed", exc_info=True)
        finally:
            ctx._warming.discard(key)

    asyncio.create_task(run())


def _thumb_rate_limited(ctx, req) -> bool:
    ip = ctx.get_client_ip(req)
    now = time.time()
    if len(ctx._THUMB_RATE_HITS) > 4000 and ip not in ctx._THUMB_RATE_HITS:
        for k in list(ctx._THUMB_RATE_HITS):
            dq = ctx._THUMB_RATE_HITS[k]
            while dq and now - dq[0] >= ctx._THUMB_RATE_WINDOW:
                dq.popleft()
            if not dq:
                ctx._THUMB_RATE_HITS.pop(k, None)
    dq = ctx._THUMB_RATE_HITS.get(ip)
    if dq is None:
        dq = ctx._THUMB_RATE_HITS[ip] = deque()
    while dq and now - dq[0] >= ctx._THUMB_RATE_WINDOW:
        dq.popleft()
    if len(dq) >= ctx._THUMB_RATE_LIMIT:
        return True
    dq.append(now)
    return False


async def get_telegram_thumb(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.Response(status=403, headers={"Cache-Control": "no-store"})
    fid = req.query.get("file_id")
    col_name = req.query.get("col", "primary").lower()
    is_retry = req.query.get("retry", "false").lower() == "true"
    if not fid:
        return web.Response(status=400)
    if ctx._thumb_rate_limited(req):
        return web.Response(status=429, headers={"Retry-After": "5", "Cache-Control": "no-store"})
    version = req.query.get("v", "")[:100]
    if not (version and f"{col_name}:{fid}:{version}" in ctx.thumb_cache):
        if await ctx._wait_for_telegram(2.0) is None:
            return web.Response(status=503, headers={"Retry-After": "5", "Cache-Control": "no-store"})

    headers = {"Content-Disposition": 'inline; filename="poster.jpg"', "Cache-Control": "private, no-store"}

    res = await ctx._get_or_fetch_thumb(
        fid, col_name=col_name, is_retry=is_retry, version=req.query.get("v", "")
    )
    if res is None:
        return web.Response(status=404)

    return web.Response(body=res, content_type="image/jpeg", headers=headers)


async def api_group_upload_thumb(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        reader = await req.multipart()
        gid, image_bytes, episode = "", None, None
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "group_id":
                gid = (await part.read()).decode().strip()
            elif part.name == "episode":
                episode = (await part.read()).decode().strip()
            elif part.name == "image":
                image_bytes = await part.read()
        if not gid or not image_bytes:
            return web.json_response({"error": "Missing required assets!"}, status=400, dumps=ctx.fast_json)
        group = await ctx.groups.find_one({"_id": gid})
        if not group:
            return web.json_response({"error": "Group not found."}, status=404, dumps=ctx.fast_json)
        if episode is not None and (
            not episode
            or ctx.group_type(group) != "series"
            or not any(row["episode_detected_label"] == episode for row in await ctx._episode_rows(group))
        ):
            return ctx._target_changed_response()

        with io.BytesIO(image_bytes) as buf:
            buf.name = "group_poster.jpg"
            msg = await ctx.temp.BOT.send_photo(chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=buf)
        if not msg or not msg.photo:
            return web.json_response({"error": "Telegram Node failed!"}, status=500, dumps=ctx.fast_json)
        try:
            new_id = msg.photo.sizes[-1].file_id if getattr(msg.photo, "sizes", None) else msg.photo.file_id
        except Exception:
            new_id = msg.photo.file_id

        revision = uuid.uuid4().hex
        fields = {"thumb_url": f"TG_ID:{new_id}", "thumb_revision": revision}
        cache_key = f"g:{gid}"
        if episode:
            meta = ctx._episode_meta(group, episode)
            meta.update(fields, thumb_fid="")
            fields = {"episode_meta": ctx._with_episode_meta(group, meta)}
            cache_key += f":ep:{episode}"
        fields["updated_at"] = int(time.time())
        result = await ctx.groups.update_one(ctx._preview_write_filter(group, True), {"$set": fields})
        if not result.matched_count:
            return ctx._target_changed_response()
        ctx.thumb_cache.pop(cache_key, None)
        ctx._remember_upload(cache_key, revision, image_bytes)
        await ctx._group_cleanup()
        return web.json_response({"success": True}, dumps=ctx.fast_json)
    except Exception as e:
        ctx.logger.error(f"❌ Group thumb upload crash: {e}")
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)


async def api_group_thumb(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.Response(status=403, headers={"Cache-Control": "no-store"})
    gid = req.query.get("gid", "").strip()
    if not gid:
        return web.Response(status=400)
    revision = req.query.get("v", "")[:100]
    episode = req.query.get("episode", "")
    if episode and ctx.label_episode_key(episode) != episode:
        return web.Response(status=400)
    ck = f"g:{gid}" + (f":ep:{episode}" if episode else "") + (f":{revision}" if revision else "")
    img = await ctx._get_or_fetch_group_thumb(gid, ck, episode)
    if not img:
        return web.Response(status=404)
    return web.Response(
        body=img,
        content_type="image/jpeg",
        headers={
            "Content-Disposition": 'inline; filename="poster.jpg"',
            "Cache-Control": "private, no-store",
        },
    )


async def _get_or_fetch_group_thumb(ctx, gid, cache_key, episode=""):
    img = ctx.thumb_cache.get(cache_key)
    if img is not None:
        return img
    async with ctx._thumbnail_lock(cache_key):
        img = ctx.thumb_cache.get(cache_key)
        if img is not None:
            return img
        async with ctx.thumb_semaphore:
            g = await ctx.groups.find_one({"_id": gid}, {"episode_meta" if episode else "thumb_url": 1})
            if episode:
                g = ctx._episode_meta(g or {}, episode)
            tu = (g or {}).get("thumb_url", "")
            if not tu.startswith("TG_ID:"):
                return None
            try:
                fd = await ctx.temp.BOT.download_media(tu.removeprefix("TG_ID:"), in_memory=True)
                img = fd.getvalue() if fd else None
            except Exception as e:
                ctx.logger.warning(f"group thumb fetch failed: {e}")
                return None
            if img:
                ctx.thumb_cache[cache_key] = img
            return img


async def api_upload_thumb(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        reader = await req.multipart()
        file_id_field, collection_field, image_bytes = None, None, None
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "file_id":
                file_id_field = (await part.read()).decode().strip()
            elif part.name == "collection":
                collection_field = (await part.read()).decode().strip().lower()
            elif part.name == "image":
                image_bytes = await part.read()

        if not file_id_field or not collection_field or not image_bytes:
            return web.json_response({"error": "Missing required assets!"}, status=400, dumps=ctx.fast_json)
        if collection_field not in ctx.COLLECTIONS:
            return web.json_response({"error": "Target collection missing!"}, status=400, dumps=ctx.fast_json)

        cache_k = f"{collection_field}:{file_id_field}"

        with io.BytesIO(image_bytes) as img_buffer:
            img_buffer.name = "poster.jpg"
            msg = await ctx.temp.BOT.send_photo(chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=img_buffer)

        if not msg or not msg.photo:
            return web.json_response({"error": "Telegram Node failed!"}, status=500, dumps=ctx.fast_json)

        try:
            new_thumb_id = (
                msg.photo.sizes[-1].file_id
                if hasattr(msg.photo, "sizes") and msg.photo.sizes
                else msg.photo.file_id
            )
        except Exception:
            new_thumb_id = msg.photo.file_id

        db_save_value = f"TG_ID:{new_thumb_id}"
        revision = uuid.uuid4().hex
        result = await ctx.COLLECTIONS[collection_field].update_one(
            {"_id": file_id_field},
            {
                "$set": {
                    "thumb_url": db_save_value,
                    "thumb_revision": revision,
                    "thumb_source": "web",
                    "is_thumb_permanent": True,
                    "thumb_admin_set": True,
                }
            },
        )
        if not result.matched_count:
            return web.json_response(
                {"error": "File not found in database."}, status=404, dumps=ctx.fast_json
            )

        try:
            try:
                await ctx.propagate_file_fields(
                    file_id_field,
                    set_fields={
                        "thumb_url": db_save_value,
                        "thumb_revision": revision,
                        "thumb_source": "web",
                        "is_thumb_permanent": True,
                        "thumb_admin_set": True,
                    },
                    skip_collections=[collection_field],
                    strict=True,
                )
            except Exception:
                ctx.logger.exception("Thumbnail saved, but synchronization to another collection failed")
                return web.json_response(
                    {
                        "partial": True,
                        "error": "Thumbnail saved in the selected collection, but other copies may not be updated. Check them and upload again to retry.",
                    },
                    status=500,
                    dumps=ctx.fast_json,
                )
            try:
                await ctx.groups.update_many(
                    {"thumb_fid": file_id_field}, {"$set": {"thumb_revision": revision}}
                )
            except Exception as exc:
                ctx.logger.error(f"Thumbnail saved, but group cover revision failed: {exc}")
                return web.json_response(
                    {
                        "partial": True,
                        "error": "Could not refresh the selected group cover. Edit the group to retry.",
                    },
                    status=500,
                    dumps=ctx.fast_json,
                )
        finally:
            ctx.thumb_cache.pop(cache_k, None)
            ctx._invalidate_file_caches(file_id_field)

        ctx._remember_upload(cache_k, revision, image_bytes)
        if collection_field != "master":
            ctx._remember_upload(f"master:{file_id_field}", revision, image_bytes)
        return web.json_response({"success": True, "thumb_revision": revision}, dumps=ctx.fast_json)

    except Exception as e:
        ctx.logger.error(f"❌ Upload thumb endpoint crash: {e}")
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)
