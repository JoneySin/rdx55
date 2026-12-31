"""Repair operations. Context supplies runtime dependencies."""

import asyncio
import io
import secrets
from types import SimpleNamespace
from pyrogram.errors import BadRequest, FloodWait, MessageNotModified


async def _show(ctx, run, text, running=True):
    try:
        await run.status.edit(text, reply_markup=ctx._buttons(run) if running else None)
    except MessageNotModified:
        pass
    except Exception:
        ctx.logger.warning("Could not update repair progress", exc_info=True)


async def _pause(run, seconds):
    try:
        await asyncio.wait_for(run.stop.wait(), timeout=seconds)
    except asyncio.TimeoutError:
        pass


async def _flush_messages(ctx, client, pending, run):
    while pending:
        batch = pending[: ctx.DELETE_BATCH]
        del pending[: ctx.DELETE_BATCH]
        try:
            await client.delete_messages(ctx.BIN_CHANNEL, batch)
        except FloodWait as exc:
            await asyncio.sleep(exc.value + 1)
            try:
                await client.delete_messages(ctx.BIN_CHANNEL, batch)
            except Exception:
                run.cleanup_errors += len(batch)
                ctx.logger.warning("Could not clean repair messages", exc_info=True)
        except Exception:
            run.cleanup_errors += len(batch)
            ctx.logger.warning("Could not clean repair messages", exc_info=True)


async def _update_thumb(ctx, collection, doc, value):
    observed_thumb = doc["thumb_url"] if "thumb_url" in doc else {"$exists": False}
    revision = secrets.token_hex(16)
    result = await collection.update_one(
        {"$and": [{"_id": doc["_id"], "thumb_url": observed_thumb}, ctx.THUMB_QUERY]},
        {"$set": {**value, "thumb_revision": revision}},
    )
    if result.modified_count:
        await ctx._sync_thumb(collection, doc["_id"], value, revision)
    return result


async def _sync_thumb(ctx, collection, fid, value, revision):
    try:
        guard = ctx.THUMB_QUERY
        if value.get("thumb_url") == "NO_THUMB":
            # Never erase a preview on another copy with a negative result.
            guard = {**guard, "thumb_url": {"$in": [None, ""]}}
        await ctx.propagate_file_fields(
            fid,
            set_fields={**value, "thumb_revision": revision},
            guard=guard,
            skip_collections=[collection],
            strict=True,
        )
        await ctx.groups.update_many({"thumb_fid": fid}, {"$set": {"thumb_revision": revision}})
    finally:
        for cname in ctx.FILE_COLLECTIONS:
            ctx.thumb_cache.pop(f"{cname}:{fid}", None)
        ctx._invalidate_search_caches()


async def _thumbnail_bytes(ctx, client, doc, media, fid, samples):
    # Prefer the freshly returned preview, then the one cached at indexing.
    old = str(doc.get("thumb_url") or "")
    cached = old[6:] if old.startswith("TG_ID:") else None
    for thumb_id in dict.fromkeys((ctx.best_thumbnail_id(media), cached)):
        if not thumb_id:
            continue
        try:
            buffer = await client.download_media(thumb_id, in_memory=True)
            if buffer:
                with buffer:
                    data = buffer.getvalue()
                    if data:
                        return data
        except FloodWait:
            raise
        except Exception as exc:
            ctx.logger.debug("Telegram preview unavailable (%s)", type(exc).__name__)
    if ctx._is_video(doc) or ctx.should_probe_media(media, doc.get("file_name")):
        return await ctx.video_thumbnail(
            client,
            getattr(media, "file_id", None) or fid,
            getattr(media, "file_size", None) or doc.get("file_size"),
            samples,
        )
    return None


async def _repair_file(ctx, client, collection, doc, run, pending, *, web_input=None):
    need_meta, need_thumb = ctx._needs_meta(doc), ctx._needs_thumb(doc)
    need_resolution = ctx._needs_resolution(doc)
    status = ctx.resolution_status(doc)
    if status == "admin":
        run.count("admin_verified")
    elif status == "repair" and "probed" not in run._counted:
        run.count("already_verified")
    if doc.get(ctx.REVIEWED_FIELD) and run.scope == "new":
        need_meta = need_thumb = False
    if (doc.get(ctx.PROBE_ERROR_FIELD) or {}).get("run") == run.token:
        # A mirrored probe failure must not restart a probe for an
        # independent thumbnail retry on this copy.
        need_meta = need_resolution = False
    if not need_thumb and doc.get("thumb_url") not in (None, "", "NO_THUMB"):
        run.count("kept")
    samples = {}
    if doc.get(ctx.RESOLUTION_FAILURE_FIELD) and status in ("admin", "repair"):
        await collection.update_one(
            {"_id": doc["_id"], ctx.RETRY_FIELD: run.claim, "$nor": [ctx.UNVERIFIED_RESOLUTION]},
            {"$unset": {ctx.RESOLUTION_FAILURE_FIELD: "", ctx.PROBE_ERROR_FIELD: ""}},
        )
    # Retry the failed write even if the thumbnail itself was already saved.
    if (doc.get(ctx.ERROR_FIELD) or {}).get("stage") == "Cover sync" and not need_thumb:
        try:
            value = {"thumb_url": doc.get("thumb_url")}
            if str(value["thumb_url"]).startswith("TG_ID:"):
                value["is_thumb_permanent"] = True
            await ctx._sync_thumb(
                collection, doc["_id"], value, doc.get("thumb_revision") or secrets.token_hex(16)
            )
        except Exception as exc:
            run.count("group_errors")
            return ctx._error("Cover sync", f"Could not refresh related thumbnails ({type(exc).__name__}).")
    if not need_meta and not need_resolution:
        if not need_thumb:
            return None
        if run.thumbnail_error:
            return run.thumbnail_error
    fid = doc.get("file_ref") or doc.get("file_id") or doc.get("_id")
    if not fid:
        return ctx._error("Telegram", "No media reference is available.")
    for attempt in range(4):
        msg = None
        stage = "Telegram fetch"
        try:
            preview = None
            if web_input is None:
                msg = await client.send_cached_media(chat_id=ctx.BIN_CHANNEL, file_id=fid)
                media = ctx.msg_media(msg)
            else:
                # The web route owns cleanup of the borrowed BIN message.
                borrowed, preview = web_input
                if borrowed is not None:
                    media = ctx.msg_media(borrowed)
                else:
                    # Indexed preview: read video bytes using the original file
                    # reference. Never infer verified dimensions from the image.
                    meta = doc.get("meta") or {}
                    media = SimpleNamespace(
                        file_id=fid,
                        file_size=doc.get("file_size"),
                        file_name=doc.get("file_name"),
                        mime_type=meta.get("mime"),
                        width=meta.get("w"),
                        height=meta.get("h"),
                    )
            if not media:
                return ctx._error(stage, "The cached Telegram message contains no media.")
            if need_meta or need_resolution:
                stage = "Metadata"
                probed, diagnostics = {}, {}
                name = str(getattr(media, "file_name", None) or doc.get("file_name") or "")
                probe_needed = need_resolution or (
                    status in ("pending", "failed") and ctx.should_probe_media(media, name)
                )
                if probe_needed:
                    try:
                        probed = (
                            await ctx.probe_telegram_file(
                                client,
                                getattr(media, "file_id", None) or fid,
                                file_size=getattr(media, "file_size", None) or doc.get("file_size") or 0,
                                file_name=name,
                                diagnostics=diagnostics,
                                samples=samples if need_thumb else None,
                            )
                            or {}
                        )
                    except FloodWait:
                        raise
                    except Exception as exc:
                        diagnostics["reason"] = f"Video probe stopped ({type(exc).__name__})."
                        ctx.logger.warning("Media probe failed for %s", doc.get("_id"), exc_info=True)
                if probe_needed and not ctx._valid_dimensions(probed):
                    # Do not overwrite dimensions, migrate v2, or mark this video
                    # as verified when probing failed. Keep it retryable.
                    reason = diagnostics.get("reason") or (
                        "Dimensions are outside the supported 16×16 to 7680×4320 range."
                        if probed.get("w") and probed.get("h")
                        else "No readable video dimensions were found in the sampled data."
                    )
                    failure = {
                        ctx.RESOLUTION_FAILURE_FIELD: True,
                        ctx.PROBE_ERROR_FIELD: {**ctx._error("Resolution", reason), "run": run.token},
                    }
                    guard = ctx.UNVERIFIED_RESOLUTION
                    failed = await collection.update_one({"_id": doc["_id"], **guard}, {"$set": failure})
                    if failed.matched_count:
                        run.count("probe_failed")
                    await ctx.propagate_file_fields(
                        doc["_id"],
                        set_fields=failure,
                        guard=guard,
                        skip_collections=[collection],
                        strict=True,
                    )
                    ctx.logger.warning("Resolution unverified for file %s; retry repair", doc.get("_id"))
                else:
                    marker = {"resolution_probe_v": ctx.RESOLUTION_PROBE_VERSION} if probe_needed else None
                    saved = await ctx.apply_media_meta_update(
                        collection,
                        doc["_id"],
                        media,
                        current_type=None
                        if web_input and web_input[0] is None
                        else doc.get("file_type") or "",
                        probed=probed or None,
                        extra_meta=marker,
                        clear_resolution_failure=probe_needed,
                        repair=True,
                    )
                    if saved is not None:
                        run.count("meta")
                        ctx._invalidate_search_caches()
                        if probe_needed:
                            run.count("probed")
                # FloodWait retries for the thumbnail must not re-run this step.
                need_meta = need_resolution = False

            if run.stop.is_set():
                return ctx._error("Interrupted", "Repair stopped before the remaining steps.")
            if need_thumb:
                if run.thumbnail_error:
                    return run.thumbnail_error
                stage = "Thumbnail"
                data = preview or await ctx._thumbnail_bytes(client, doc, media, fid, samples)
                if not data:
                    run.count("no_thumb")
                    if (
                        ctx._is_video(doc)
                        or ctx.should_probe_media(media, doc.get("file_name"))
                        or getattr(media, "thumbs", None)
                        or str(doc.get("thumb_url")).startswith("TG_ID:")
                    ):
                        return ctx._error(
                            stage, "No readable Telegram preview or video frame. Retry or upload a poster."
                        )
                    stage = "Cover sync"
                    await ctx._update_thumb(collection, doc, {"thumb_url": "NO_THUMB"})
                else:
                    stage = "Thumbnail upload"
                    with io.BytesIO(data) as buffer:
                        buffer.name = "thumbnail.jpg"
                        uploaded = await ctx.background_send(
                            client.send_photo, chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=buffer
                        )
                    fields = ctx.stored_thumbnail_fields(uploaded)
                    if not fields:
                        return ctx._error(stage, "Thumbnail upload returned no file ID")
                    stage = "Cover sync"
                    result = await ctx._update_thumb(collection, doc, fields)
                    if result.modified_count:
                        run.count("thumbs")
                    else:
                        return ctx._error(
                            "Thumbnail",
                            "The file changed before the poster could be saved. Review and retry.",
                        )
                need_thumb = False
            return None
        except FloodWait as exc:
            if run.status is None or attempt == 3:
                return ctx._error(stage, f"Telegram rate limit. Wait {exc.value}s before retrying.")
            await ctx._show(run, ctx._summary(run, f"⏳ Telegram rate limit: waiting {exc.value + 10}s"))
            await ctx._pause(run, exc.value + 10)
            if run.stop.is_set():
                return ctx._error("Interrupted", "Repair cancelled during a Telegram rate limit.")
        except Exception as exc:
            if stage == "Cover sync":
                run.count("group_errors")
            ctx.logger.warning("Repair failed for file %s", doc.get("_id"), exc_info=True)
            reason = "Telegram rejected the request" if isinstance(exc, BadRequest) else "Operation failed"
            return ctx._error(stage, f"{reason} ({type(exc).__name__}).")
        finally:
            if msg is not None:
                pending.append(msg.id)
                if len(pending) >= ctx.DELETE_BATCH:
                    await ctx._flush_messages(client, pending, run)
