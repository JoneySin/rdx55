"""Recycle operations. Context supplies runtime dependencies."""

import hashlib
import asyncio
import re
import time
import uuid
from bson import BSON
from aiohttp import web


async def _active_list(ctx, req, *, view):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        source, col, flt = ctx._active_query(req)
        offset = max(0, int(req.query.get("offset", 0)))
        limit = max(1, min(int(req.query.get("limit", 24)), 100))
        if view == "failed":
            total, rows = await ctx._failure_page(req.query.get("col", "all").lower(), flt, offset, limit)
        else:
            if view == "short":
                flt = {"$and": [flt, ctx._short_duration_query()]} if flt else ctx._short_duration_query()
            cursor = col.find(flt).sort("_id", -1).skip(offset).limit(limit)
            total, docs = await asyncio.gather(col.count_documents(flt), cursor.to_list(length=limit))
            rows = [{source: doc} for doc in docs]
        items = []
        for copies in rows:
            source = "master" if "master" in copies else next(iter(copies))
            doc = copies[source]
            fid = doc.get("_id")
            if not isinstance(fid, str):
                continue  # Only string media IDs are supported by the delete API.
            try:
                size = ctx.get_size(doc.get("file_size") or 0)
            except (TypeError, ValueError):
                size = ""
            item = {
                "id": fid,
                "file_name": str(doc.get("file_name") or "Untitled file"),
                "collection": source,
                "file_size": size,
                "revision": ctx._failure_revision(copies) if view == "failed" else ctx._active_revision(doc),
                "group_id": str(doc.get("group_id") or ""),
                "thumb": ctx.file_thumbnail(doc, source),
            }
            if view == "failed":
                item["failures"] = ctx._failure_details(copies)
                item["delete_sources"] = list(ctx._failed_delete_targets(copies))
            if view in ("failed", "short"):
                item["caption"] = str(doc.get("caption") or "")
            if view == "short":
                seconds = ctx.duration_seconds(doc)
                item["duration_seconds"] = seconds
                item["duration"] = ctx.get_duration_str(seconds) if seconds else "0:00 (unknown)"
            items.append(item)
        return web.json_response(
            {"total": total, "items": items}, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"}
        )
    except (TypeError, ValueError) as exc:
        return web.json_response({"error": str(exc) or "Invalid page."}, status=400, dumps=ctx.fast_json)
    except Exception:
        return web.json_response({"error": "Could not load active files."}, status=503, dumps=ctx.fast_json)


async def api_recycle_active_select_all(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        _, col, flt = ctx._active_query(req)
        items, size = [], 0
        async for doc in col.find(flt).limit(ctx._ACTIVE_SELECTION_LIMIT + 1):
            if len(items) >= ctx._ACTIVE_SELECTION_LIMIT:
                return web.json_response(
                    {"error": "More than 5,000 files match. Narrow the search before selecting all."},
                    status=400,
                    dumps=ctx.fast_json,
                )
            if not isinstance(doc.get("_id"), str):
                return web.json_response(
                    {"error": "Some records have unsupported IDs; narrow the search."},
                    status=400,
                    dumps=ctx.fast_json,
                )
            raw = BSON.encode(doc)
            size += len(raw)
            if size > ctx._ACTIVE_PREVIEW_BYTES:
                return web.json_response(
                    {"error": "Selection is too large. Narrow the search."}, status=400, dumps=ctx.fast_json
                )
            items.append({"id": doc["_id"], "revision": hashlib.sha256(raw).hexdigest()})
        return web.json_response({"items": items}, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400, dumps=ctx.fast_json)
    except Exception:
        return web.json_response(
            {"error": "Could not select active files. Nothing was changed."}, status=503, dumps=ctx.fast_json
        )


async def api_recycle_active_preview(ctx, req):
    role, owner = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        data = await req.json()
        items, view, scope = data.get("items"), data.get("view"), data.get("scope")
        if (
            not isinstance(items, list)
            or not 0 < len(items) <= ctx._ACTIVE_SELECTION_LIMIT
            or view not in ("all", "primary", "cloud", "archive")
            or scope not in (("all", "master") if view == "all" else (view,))
        ):
            raise ValueError("Invalid selection or scope.")
        versions = {}
        for item in items:
            fid, rev = item.get("id"), item.get("revision")
            if (
                not isinstance(fid, str)
                or not fid
                or len(fid) > 512
                or fid in versions
                or not isinstance(rev, str)
                or not re.fullmatch(r"[0-9a-f]{64}", rev)
            ):
                raise ValueError("Invalid selected file.")
            versions[fid] = rev
        view_col = ctx.recycle_db.FILE_COLLECTIONS.get("master" if view == "all" else view)
        if view_col is None:
            raise ValueError("Collection is unavailable.")
        current, snapshot_bytes = {}, 0
        async for doc in view_col.find({"_id": {"$in": list(versions)}}):
            snapshot_bytes += len(BSON.encode(doc))
            if snapshot_bytes > ctx._ACTIVE_PREVIEW_BYTES:
                raise ValueError("Selection is too large.")
            current[doc["_id"]] = doc
        if len(current) != len(versions) or any(
            ctx._active_revision(current[fid]) != rev for fid, rev in versions.items()
        ):
            return web.json_response(
                {"error": "Some selected files changed. Refresh and select them again; nothing was deleted."},
                status=409,
                dumps=ctx.fast_json,
            )
        targets = {fid: {} for fid in versions}
        if scope == "master" or view != "all":
            for fid, doc in current.items():
                targets[fid][scope] = doc
        else:
            for name in ("primary", "cloud", "archive"):
                col = ctx.recycle_db.FILE_COLLECTIONS.get(name)
                if col is None:
                    raise ValueError("A source collection is unavailable.")
                async for doc in col.find({"_id": {"$in": list(versions)}}):
                    snapshot_bytes += len(BSON.encode(doc))
                    if snapshot_bytes > ctx._ACTIVE_PREVIEW_BYTES:
                        raise ValueError("Selection is too large.")
                    targets[doc["_id"]][name] = doc
            if scope == "all":
                for fid, copies in targets.items():
                    if not copies:
                        copies["master"] = current[fid]  # orphan: preserve it in the bin
        if any(not copies for copies in targets.values()):
            return web.json_response(
                {"error": "Some selected files are no longer available. Refresh and select again."},
                status=409,
                dumps=ctx.fast_json,
            )
        now = time.monotonic()
        for token, preview in list(ctx._ACTIVE_PREVIEWS.items()):
            if preview["expires"] <= now or preview["owner"] == owner:
                ctx._ACTIVE_PREVIEWS.pop(token, None)
        if len(ctx._ACTIVE_PREVIEWS) >= 20:
            return web.json_response(
                {"error": "Too many active previews. Try again later."}, status=503, dumps=ctx.fast_json
            )
        token = uuid.uuid4().hex
        ctx._ACTIVE_PREVIEWS[token] = {
            "owner": owner,
            "expires": now + ctx._ACTIVE_PREVIEW_TTL,
            "targets": targets,
            "scope": scope,
        }
        return web.json_response(
            {
                "success": True,
                "token": token,
                "files": len(targets),
                "copies": sum(map(len, targets.values())),
            },
            dumps=ctx.fast_json,
        )
    except (ValueError, TypeError, AttributeError):
        return web.json_response(
            {"error": "Invalid or oversized selection. Select fewer files and try again."},
            status=400,
            dumps=ctx.fast_json,
        )
    except Exception:
        return web.json_response(
            {"error": "Could not prepare preview. Nothing was deleted."}, status=503, dumps=ctx.fast_json
        )


async def _move_active_copies(ctx, fid, owner, copies, *, require_all=False):
    """Recycle only reviewed records and reconcile groups and caches for both pages."""
    from web import search_api

    failed, moved = 0, 0
    for name, snapshot in copies.items():
        if name == "master":
            ok = await ctx.recycle_db.hide_from_master(fid, deleted_by=owner, expected_doc=snapshot)
        else:
            ok = await ctx.recycle_db.delete_single_file(fid, name, deleted_by=owner, expected_doc=snapshot)
        if ok:
            moved += 1
        else:
            failed += 1
        try:
            if name == "master" and ok:
                await search_api.cleanup_bot_delete_results([("master", fid)])
            elif name != "master" and (
                ok or not await ctx.recycle_db.FILE_COLLECTIONS[name].find_one({"_id": fid}, {"_id": 1})
            ):
                # The record may have been deleted even if subsequent mirror
                # cleanup failed; still reconcile its group metadata.
                await search_api._cleanup_deleted_copy(fid, name)
        except Exception:
            failed += 1
    if require_all:
        for col in ctx.recycle_db.source_file_collections().values():
            if await col.find_one({"_id": fid}, {"_id": 1}):
                failed += 1  # A changed, failed or newly added source remains.
                break
    bases = {f"{name}:{fid}" for name in ctx.recycle_db.FILE_COLLECTIONS}
    prefixes = tuple(base + ":" for base in bases)
    for key in list(search_api.thumb_cache.keys()):
        if key in bases or key.startswith(prefixes):
            search_api.thumb_cache.pop(key, None)
    search_api._invalidate_search_caches()
    if failed:
        return web.json_response(
            {
                "error": "Some copies or group cleanup could not be completed. Check the library and bin before retrying.",
                "moved": moved,
            },
            status=409,
            dumps=ctx.fast_json,
        )
    return web.json_response({"success": True, "moved": moved}, dumps=ctx.fast_json)


async def api_recycle_active_execute(ctx, req):
    role, owner = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        data = await req.json()
        token, fid = data.get("token"), data.get("id")
        preview = ctx._ACTIVE_PREVIEWS.get(token) if isinstance(token, str) else None
        if (
            not preview
            or preview["owner"] != owner
            or preview["expires"] <= time.monotonic()
            or fid not in preview["targets"]
        ):
            return web.json_response(
                {
                    "error": "Preview expired or file already processed. Refresh before retrying.",
                    "code": "preview_expired",
                },
                status=409,
                dumps=ctx.fast_json,
            )
        copies = preview["targets"].pop(fid)  # claim before the first await; never execute twice
        if not preview["targets"]:
            ctx._ACTIVE_PREVIEWS.pop(token, None)
        return await ctx._move_active_copies(fid, owner, copies, require_all=preview["scope"] == "all")
    except Exception:
        return web.json_response(
            {"error": "Operation interrupted. Check the library and Recycle Bin before retrying."},
            status=500,
            dumps=ctx.fast_json,
        )


async def api_recycle_list(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        offset = max(0, int(req.query.get("offset", 0)))
        limit = max(1, min(int(req.query.get("limit", 24)), 100))
    except (TypeError, ValueError):
        return web.json_response({"error": "Invalid page."}, status=400, dumps=ctx.fast_json)
    q = str(req.query.get("q", "") or "").strip()[:120]
    collection = str(req.query.get("col", "all") or "all").lower()
    if collection not in ("all", "primary", "cloud", "archive"):
        collection = "all"
    try:
        total, docs = await ctx.list_recycle_files(q, offset, limit, collection)
    except Exception:
        return web.json_response(
            {"error": "Could not load the Recycle Bin. Please try again."},
            status=503,
            dumps=ctx.fast_json,
            headers={"Cache-Control": "no-store"},
        )
    items = []
    for doc in docs:
        original = doc.get("original") or {}
        raw_size = original.get("file_size") or 0
        try:
            size = ctx.get_size(raw_size) if raw_size else ""
        except (TypeError, ValueError):
            size = ""
        items.append(
            {
                "id": str(doc.get("_id", "")),
                "file_id": str(doc.get("file_id", "")),
                "file_name": str(original.get("file_name") or doc.get("file_name") or "Deleted file"),
                "file_size": size,
                "collection": str(doc.get("source_col") or ""),
                "deleted_at": int(doc.get("deleted_at") or 0),
                "deleted_by": doc.get("deleted_by"),
                "group_id": str(original.get("group_id") or ""),
                "thumb": str(original.get("thumb_url") or ""),
                "playable": bool(str(original.get("file_ref") or "").strip()),
            }
        )
    return web.json_response(
        {"total": total, "offset": offset, "limit": limit, "items": items},
        dumps=ctx.fast_json,
        headers={"Cache-Control": "no-store"},
    )


async def api_recycle_select_all(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    q = str(req.query.get("q", "") or "").strip()[:120]
    collection = str(req.query.get("col", "all") or "all").lower()
    if collection not in ("all", "primary", "cloud", "archive"):
        return web.json_response({"error": "Invalid collection."}, status=400, dumps=ctx.fast_json)
    flt = {}
    if q:
        flt["file_name"] = re.compile(re.escape(q), re.IGNORECASE)
    if collection != "all":
        flt["source_col"] = collection
    try:
        docs = await ctx.recycle_db.recycle_bin.find(flt, {"_id": 1}).limit(5001).to_list(length=5001)
    except Exception:
        return web.json_response(
            {"error": "Could not select entries. No entries were changed."}, status=503, dumps=ctx.fast_json
        )
    if len(docs) > 5000:
        return web.json_response(
            {"error": "More than 5,000 entries match. Narrow the search before selecting all."},
            status=400,
            dumps=ctx.fast_json,
        )
    return web.json_response(
        {"ids": [str(doc["_id"]) for doc in docs]}, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"}
    )


async def api_recycle_active_stream(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        data = await req.json()
    except Exception:
        return web.json_response({"error": "Invalid request."}, status=400, dumps=ctx.fast_json)
    if not isinstance(data, dict):
        return web.json_response({"error": "Invalid request."}, status=400, dumps=ctx.fast_json)
    fid, source = data.get("id"), data.get("collection")
    if (
        not isinstance(fid, str)
        or not fid.strip()
        or len(fid) > 512
        or source not in ("master", "primary", "cloud", "archive")
    ):
        return web.json_response({"error": "Invalid file or collection."}, status=400, dumps=ctx.fast_json)
    col = ctx.recycle_db.FILE_COLLECTIONS.get(source)
    if col is None:
        return web.json_response(
            {"error": "This collection is unavailable."}, status=503, dumps=ctx.fast_json
        )
    try:
        doc = await col.find_one({"_id": fid}, {"file_ref": 1, "file_id": 1})
    except Exception:
        return web.json_response(
            {"error": "Could not load the active file."}, status=503, dumps=ctx.fast_json
        )
    if doc is None:
        return web.json_response(
            {"error": "This active file is no longer in the selected collection."},
            status=404,
            dumps=ctx.fast_json,
        )
    ref = doc.get("file_ref") or doc.get("file_id") or fid
    if not isinstance(ref, str) or not ref.strip():
        return web.json_response(
            {"error": "This record has no Telegram media reference to play."}, status=400, dumps=ctx.fast_json
        )
    try:
        from web.search_api import _tunnel_stream

        url = await _tunnel_stream(ref.strip(), "inline", resolve=False)
    except Exception as exc:
        from web.search_api import logger as search_logger

        search_logger.warning("Active file preview failed for %s: %s", fid, exc)
        if "still connecting" in str(exc).lower():
            return web.json_response({"error": str(exc)}, status=503, dumps=ctx.fast_json)
        return web.json_response(
            {"error": "Telegram could not open this media. It may have expired."},
            status=502,
            dumps=ctx.fast_json,
        )
    return web.json_response({"url": url}, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"})


async def _admin_payload(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return None, web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        data = await req.json()
    except Exception:
        return None, web.json_response({"error": "Invalid request."}, status=400, dumps=ctx.fast_json)
    if not isinstance(data, dict):
        return None, web.json_response({"error": "Invalid request."}, status=400, dumps=ctx.fast_json)
    return data, None


async def api_recycle_stream(ctx, req):
    data, error = await ctx._admin_payload(req)
    if error is not None:
        return error
    original = await ctx.get_recycle_original(str(data.get("id") or ""))
    if not isinstance(original, dict) or not original:
        return web.json_response(
            {"error": "This item is no longer in the Recycle Bin."}, status=404, dumps=ctx.fast_json
        )
    file_ref = str(original.get("file_ref") or "").strip()
    if not file_ref:
        return web.json_response(
            {"error": "This record has no Telegram media reference to play."}, status=400, dumps=ctx.fast_json
        )
    try:
        from web.search_api import _tunnel_stream

        url = await _tunnel_stream(file_ref, "inline")
    except Exception as e:
        from web.search_api import logger as search_logger

        search_logger.warning("Recycle preview failed for %s: %s", data.get("id"), e)
        if "still connecting" in str(e):
            return web.json_response({"error": str(e)}, status=503, dumps=ctx.fast_json)
        return web.json_response(
            {"error": "Telegram could not open this media. It may have expired."},
            status=502,
            dumps=ctx.fast_json,
        )
    return web.json_response({"url": url}, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"})


async def api_recycle_restore(ctx, req):
    data, error = await ctx._admin_payload(req)
    if error is not None:
        return error
    replace = data.get("replace", False)
    revision = data.get("revision")
    if not isinstance(replace, bool) or (replace and (not isinstance(revision, str) or len(revision) != 64)):
        return web.json_response(
            {"error": "Invalid replacement confirmation."}, status=400, dumps=ctx.fast_json
        )
    original = await ctx.get_recycle_original(str(data.get("id") or ""))
    result = await ctx.restore_recycle_file(str(data.get("id") or ""), replace=replace, revision=revision)
    # A failed operation can still have written part of a restore. Don't leave
    # cached search results or thumbnails showing the pre-restore record.
    try:
        from web.search_api import _invalidate_search_caches, thumb_cache, FILE_COLLECTIONS

        _invalidate_search_caches()
        fid = (original or {}).get("_id")
        if fid is not None:
            prefixes = [f"{name}:{fid}" for name in FILE_COLLECTIONS]
            for key in thumb_cache.keys():
                if any(key == prefix or key.startswith(prefix + ":") for prefix in prefixes):
                    thumb_cache.pop(key, None)
    except Exception:
        pass
    if not result.get("ok"):
        if result.get("conflict"):
            return web.json_response(
                {key: result[key] for key in ("error", "conflict", "collection", "current_name", "revision")},
                status=409,
                dumps=ctx.fast_json,
            )
        status = 409 if result.get("changed") else 400
        return web.json_response(
            {"error": result.get("error") or "Could not restore."}, status=status, dumps=ctx.fast_json
        )
    return web.json_response(
        {
            "success": True,
            "replaced": bool(result.get("replaced")),
            "collection": result.get("collection") or "",
        },
        dumps=ctx.fast_json,
    )


async def api_recycle_purge(ctx, req):
    data, error = await ctx._admin_payload(req)
    if error is not None:
        return error
    bulk = data.get("bulk", False)
    if not isinstance(bulk, bool):
        return web.json_response({"error": "Invalid deletion mode."}, status=400, dumps=ctx.fast_json)
    if not await ctx.purge_recycle_file(str(data.get("id") or ""), send_to_channel=not bulk):
        return web.json_response(
            {"error": "This item is unavailable or another restore is in progress. Please refresh."},
            status=409,
            dumps=ctx.fast_json,
        )
    return web.json_response({"success": True}, dumps=ctx.fast_json)


async def api_recycle_count(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    try:
        count = await ctx.recycle_file_count()
    except Exception:
        return web.json_response(
            {"error": "Could not count Recycle Bin entries. Please try again."},
            status=503,
            dumps=ctx.fast_json,
            headers={"Cache-Control": "no-store"},
        )
    return web.json_response({"count": count}, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"})
