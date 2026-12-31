"""Files operations. Context supplies runtime dependencies."""

import gc
import time
import uuid
from aiohttp import web
from pymongo.errors import DuplicateKeyError


async def api_delete(ctx, req):
    role, tg_id = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        data = await req.json()
        fid = data.get("file_id")
        scope = str(data.get("scope") or data.get("collection") or "primary").lower()
        if not isinstance(fid, str) or not fid:
            return web.json_response({"error": "Missing file_id!"}, status=400, dumps=ctx.fast_json)
        cleanup_col = None
        permanent = data.get("permanent", False)
        if not isinstance(permanent, bool):
            return web.json_response({"error": "Invalid delete mode."}, status=400, dumps=ctx.fast_json)
        if permanent and (not data.get("scope") or scope not in ("primary", "cloud", "archive")):
            return web.json_response(
                {"error": "Choose one source collection for permanent delete."},
                status=400,
                dumps=ctx.fast_json,
            )
        if permanent:
            success = await ctx.permanently_delete_source_file(fid, scope)
            cleanup_col = scope
        elif scope == "all":
            success = await ctx.delete_single_file(fid, "master", deleted_by=tg_id)
            cleanup_col = "master"
        elif scope == "master":
            success = await ctx.hide_from_master(fid, deleted_by=tg_id)
            if success:
                try:
                    await ctx._group_cleanup(pull_ids=[fid], strict=True)
                except Exception as e:
                    ctx.logger.error(f"file hidden from Master but group cleanup failed: {e}")
                    return web.json_response(
                        {
                            "error": "File was hidden from All catalog, but group metadata could not be updated. Please check the group."
                        },
                        status=500,
                        dumps=ctx.fast_json,
                    )
        elif scope in ctx.COLLECTIONS:
            success = await ctx.delete_single_file(fid, scope, deleted_by=tg_id)
            if scope in ctx.FILE_COLLECTIONS:
                cleanup_col = scope
        else:
            return web.json_response({"error": "Invalid target collection!"}, status=400, dumps=ctx.fast_json)
        if not success:
            # A multi-copy operation may already have recycled some copies.
            # Refresh the views and make the partial outcome explicit.
            ctx._invalidate_file_caches(fid)
            msg = (
                "Permanent delete could not be completed. The selected copy may already be deleted; check the library before retrying. Existing Recycle Bin entries were not deleted."
                if permanent
                else "Could not delete every copy. Some copies may already be in the Recycle Bin; check the library and Recycle Bin before retrying."
                if scope == "all"
                else "Could not move this file to the Recycle Bin. Check the library and Recycle Bin before retrying."
            )
            return web.json_response({"error": msg}, status=409, dumps=ctx.fast_json)
        try:
            if cleanup_col:
                await ctx._cleanup_deleted_copy(fid, cleanup_col)
            elif scope not in ctx.FILE_COLLECTIONS:
                await ctx._group_cleanup()
        except Exception as e:
            ctx.logger.error(f"file deleted but group cleanup failed: {e}")
            return web.json_response(
                {
                    "error": "File was deleted, but group metadata could not be updated. Please check the group."
                },
                status=500,
                dumps=ctx.fast_json,
            )
        finally:
            ctx._invalidate_file_caches(fid)
        return web.json_response({"success": success}, dumps=ctx.fast_json)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)


async def api_file_copies(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    fid = str(req.query.get("file_id") or "")
    if not fid:
        return web.json_response({"error": "Missing file_id"}, status=400, dumps=ctx.fast_json)
    copies = []
    for name, col in ctx.FILE_COLLECTIONS.items():
        try:
            if await col.find_one({"_id": fid}, {"_id": 1}):
                copies.append(name)
        except Exception:
            continue
    return web.json_response({"copies": copies}, dumps=ctx.fast_json)


async def api_file_editor(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    fid = req.query.get("file_id", "").strip()
    col = req.query.get("collection", "").lower()
    if not fid or col not in ctx.FILE_COLLECTIONS:
        return web.json_response({"error": "Invalid file or collection."}, status=400, dumps=ctx.fast_json)
    try:
        doc = await ctx.FILE_COLLECTIONS[col].find_one({"_id": fid})
        if not doc:
            return web.json_response(
                {"error": "File not found. Refresh and try again."}, status=404, dumps=ctx.fast_json
            )
        owner = await ctx.groups.find_one({"file_ids": fid}, {"_id": 1, "num": 1})
        detected = ctx.doc_resolution_text(doc) or ctx._quality_label("", doc.get("file_name", ""))[0]
        return web.json_response(
            {
                "group_id": str(owner["_id"]) if owner else "",
                "quality_override": str(doc.get("quality_override") or ""),
                "resolution_status": await ctx.library_db.editor_verification_status(doc, col),
                "detected_quality": detected,
            },
            dumps=ctx.fast_json,
            headers={"Cache-Control": "no-store"},
        )
    except Exception as e:
        ctx.logger.warning(f"file editor lookup failed: {e}")
        return web.json_response(
            {"error": "Could not load file details. Please retry."}, status=500, dumps=ctx.fast_json
        )


async def api_edit_name(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        data = await req.json()
        fid = data.get("file_id")
        col = data.get("collection", "primary").lower()

        new_name = data.get("new_name", "").strip()
        add_caption = data.get("add_caption", "").strip()
        target_col = data.get("target_collection", col).lower()
        quality = data.get("quality_override") if "quality_override" in data else None
        if quality is not None and (
            not isinstance(quality, str) or len(quality.strip()) > 40 or any(ord(c) < 32 for c in quality)
        ):
            return web.json_response(
                {"error": "Quality must be a single line of at most 40 characters."},
                status=400,
                dumps=ctx.fast_json,
            )

        if not fid or col not in ctx.FILE_COLLECTIONS or target_col not in ctx.FILE_COLLECTIONS:
            return web.json_response({"error": "Missing structural inputs!"}, status=400, dumps=ctx.fast_json)

        if "master" in (col, target_col) and col != target_col:
            return web.json_response(
                {"error": "All catalog is auto-managed — move between Primary, Cloud and Archive only."},
                status=400,
                dumps=ctx.fast_json,
            )

        doc = await ctx.COLLECTIONS[col].find_one({"_id": fid})
        if not doc:
            return web.json_response(
                {"error": "File not found in database!"}, status=404, dumps=ctx.fast_json
            )

        update_fields = {}
        if new_name:
            update_fields["file_name"] = new_name

        update_fields["caption"] = add_caption
        if quality is not None and quality.strip():
            update_fields["quality_override"] = quality.strip()
        clear_quality = quality is not None and not quality.strip()

        if col != target_col:
            # Insert-only: a destination copy is never overwritten, including a
            # concurrent index operation that wins after the initial read.
            moved_doc = {**doc, **update_fields}
            if clear_quality:
                moved_doc.pop("quality_override", None)
            try:
                await ctx.COLLECTIONS[target_col].insert_one(moved_doc)
            except DuplicateKeyError:
                return web.json_response(
                    {
                        "error": "A copy already exists in the destination collection. No files were changed; choose another collection."
                    },
                    status=409,
                    dumps=ctx.fast_json,
                )
            except Exception:
                ctx.logger.exception("Destination insert failed or timed out during collection move")
                return web.json_response(
                    {
                        "error": "Move could not be confirmed. Check both collections before retrying; the original was not deleted."
                    },
                    status=500,
                    dumps=ctx.fast_json,
                )
            try:
                removed = await ctx.COLLECTIONS[col].delete_one(
                    {"_id": fid, "$expr": {"$eq": ["$$ROOT", {"$literal": doc}]}}
                )
            except Exception:
                ctx.logger.exception("Source removal failed or timed out during collection move")
                return web.json_response(
                    {
                        "error": "The destination copy was created, but source removal could not be confirmed. Check both collections before retrying."
                    },
                    status=500,
                    dumps=ctx.fast_json,
                )
            if not removed.deleted_count:
                return web.json_response(
                    {
                        "error": "The source changed during the move. The destination copy was kept; check both collections before retrying."
                    },
                    status=409,
                    dumps=ctx.fast_json,
                )
            master = ctx.FILE_COLLECTIONS.get("master")
            if master is not None:
                try:
                    await master.update_one({"_id": fid}, {"$addToSet": {"sources": target_col}})
                    await master.update_one({"_id": fid}, {"$pull": {"sources": col}})
                except Exception:
                    ctx.logger.exception("Master source metadata update failed after collection move")
                    return web.json_response(
                        {
                            "error": "The file moved, but the All catalog could not be updated. Check the library before retrying."
                        },
                        status=500,
                        dumps=ctx.fast_json,
                    )
        else:
            update = {"$set": update_fields}
            if clear_quality:
                update["$unset"] = {"quality_override": ""}
            await ctx.COLLECTIONS[col].update_one({"_id": fid}, update)

        await ctx.propagate_file_edit(
            fid,
            name=new_name or None,
            caption=add_caption,
            quality=(quality.strip() if (quality is not None and quality.strip()) else None),
            clear_quality=clear_quality,
        )

        if new_name:
            await ctx.groups.update_many(
                {"files.id": fid},
                {
                    "$set": {"files.$.name": new_name, "scanned_at": 0, "updated_at": int(time.time())},
                    "$addToSet": {"auto_keys": {"$each": sorted(ctx._file_auto_keys(new_name))}},
                },
            )
        if col != target_col:
            await ctx.groups.update_many(
                {"thumb_fid": fid, "thumb_col": col},
                {
                    "$set": {
                        "thumb_col": target_col,
                        "thumb_revision": uuid.uuid4().hex,
                        "updated_at": int(time.time()),
                    }
                },
            )
            ctx.thumb_cache.pop(f"{col}:{fid}", None)
            ctx.thumb_cache.pop(f"{target_col}:{fid}", None)

        try:
            if quality is not None:
                await ctx.reconcile_manual_resolution(fid, clear_quality=clear_quality)
        except Exception:
            ctx.logger.exception("File edit saved, but manual resolution status could not be synchronized")
            return web.json_response(
                {
                    "partial": True,
                    "error": "File changes were saved, but failed-list status could not be synchronized. Please retry.",
                },
                status=500,
                dumps=ctx.fast_json,
            )
        return web.json_response({"success": True}, dumps=ctx.fast_json)
    except Exception as e:
        ctx.logger.error(f"Edit/Transfer Error: {e}")
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)
    finally:
        ctx._invalidate_search_caches()


async def api_db_stats(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response({"error": "Admin Authorization Required!"}, status=403, dumps=ctx.fast_json)

    try:
        stats = await ctx.filter_db.command("dbstats")
        used_bytes = stats.get("storageSize", 0) + stats.get("indexSize", 0)
        limit_bytes = 512 * 1024 * 1024
        percent = (used_bytes / limit_bytes) * 100

        return web.json_response(
            {"used": ctx.get_size(used_bytes), "total": "512.0 MB", "percent": min(round(percent, 2), 100)},
            dumps=ctx.fast_json,
        )
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)


async def api_flush_cache(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response({"error": "Admin Authorization Required!"}, status=403, dumps=ctx.fast_json)
    try:
        ctx.thumb_cache.clear()
        ctx._invalidate_search_caches()
        gc.collect()
        return web.json_response({"success": True}, dumps=ctx.fast_json)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)
