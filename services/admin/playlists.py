"""Playlists operations. Context supplies runtime dependencies."""

import re
import time


async def list_playlists(ctx, req):
    role, _ = await ctx.search_api.get_user_role(req)
    if role != "admin":
        return ctx._json({"error": "Admin only."}, 403)
    try:
        offset = int(req.query.get("offset", "0"))
        if offset < 0 or offset > 1_000_000:
            raise ValueError
    except ValueError:
        return ctx._json({"error": "Invalid offset."}, 400)
    query = req.query.get("q", "").strip()
    if len(query) > 120:
        return ctx._json({"error": "Search is too long."}, 400)
    name_filter = {"name": {"$regex": re.escape(query), "$options": "i"}} if query else {}
    try:
        docs = (
            await ctx.playlists.find(name_filter)
            .sort([("updated_at", -1), ("_id", -1)])
            .skip(offset)
            .limit(ctx.PAGE_SIZE + 1)
            .to_list(length=ctx.PAGE_SIZE + 1)
        )
        page = docs[: ctx.PAGE_SIZE]
        try:
            covers = await ctx._playlist_covers(page) if req.query.get("covers") != "0" else {}
        except Exception:
            # Playlist management remains usable when the file library is offline.
            ctx.logger.warning("Could not load playlist covers", exc_info=True)
            covers = {}
        return ctx._json(
            {
                "playlists": [dict(ctx._summary(p), cover=covers.get(str(p["_id"]), "")) for p in page],
                "next_offset": offset + ctx.PAGE_SIZE if len(docs) > ctx.PAGE_SIZE else None,
            }
        )
    except Exception:
        ctx.logger.exception("Could not list playlists")
        return ctx._json({"error": "Could not load playlists. Please retry."}, 503)


async def create_playlist(ctx, req):
    role, uid = await ctx.search_api.get_user_role(req)
    if role != "admin":
        return ctx._json({"error": "Admin only."}, 403)
    try:
        data = await req.json()
    except Exception:
        return ctx._json({"error": "Invalid request."}, 400)
    name = ctx._name(data.get("name")) if isinstance(data, dict) else ""
    if not name:
        return ctx._json({"error": "Enter a playlist name (up to 120 characters)."}, 400)
    file_ids = []
    if "file_id" in data:
        fid = data["file_id"]
        if not ctx._valid_file_id(fid):
            return ctx._json({"error": "Invalid video."}, 400)
        try:
            if fid not in await ctx._file_docs([fid], {"_id": 1}):
                return ctx._json({"error": "Video not found in the library."}, 404)
        except Exception:
            ctx.logger.exception("Could not validate playlist video")
            return ctx._json({"error": "Could not validate video. Please retry."}, 503)
        file_ids = [fid]
    now = time.time()
    doc = {
        "name": name,
        "file_ids": file_ids,
        "version": 1,
        "created_at": now,
        "updated_at": now,
        "created_by": uid,
    }
    try:
        result = await ctx.playlists.insert_one(doc)
        doc["_id"] = result.inserted_id
        return ctx._json({"playlist": ctx._summary(doc)}, 201)
    except Exception:
        ctx.logger.exception("Could not create playlist")
        return ctx._json({"error": "Could not create playlist. Check before retrying."}, 503)


async def get_playlist(ctx, oid):
    try:
        doc = await ctx.playlists.find_one({"_id": oid})
        if not doc:
            return ctx._json({"error": "Playlist not found."}, 404)
        ids = doc.get("file_ids") or []
        docs = await ctx._file_docs(ids)
        results = {
            row["file_id"]: row for row in ctx.search_api._build_results_list(list(docs.values()), "tg")
        }
        items = [
            {
                "file_id": fid,
                "name": str(results[fid].get("name") or "Untitled video"),
                "size": results[fid].get("size", ""),
                "duration": results[fid].get("duration", ""),
                "res": results[fid].get("res", ""),
                "raw_collection": results[fid].get("raw_collection", "primary"),
                "tg_thumb": results[fid].get("tg_thumb", ""),
                "available": True,
            }
            if fid in results
            else {"file_id": fid, "name": "Unavailable video", "available": False}
            for fid in ids
        ]
        return ctx._json({"playlist": ctx._summary(doc), "items": items})
    except Exception:
        ctx.logger.exception("Could not load playlist")
        return ctx._json({"error": "Could not load playlist. Please retry."}, 503)


async def update_playlist(ctx, oid, data):
    try:
        doc = await ctx.playlists.find_one({"_id": oid})
        if not doc:
            return ctx._json({"error": "Playlist not found."}, 404)
        if doc["version"] != data["version"]:
            return ctx._json({"error": "Playlist changed. Reload and try again."}, 409)
        ids = list(doc.get("file_ids") or [])
        action = data.get("action")
        if action == "add":
            fid = data.get("file_id")
            if not ctx._valid_file_id(fid):
                return ctx._json({"error": "Invalid video."}, 400)
            if fid in ids:
                return ctx._json({"error": "This video is already in the playlist."}, 409)
            if len(ids) >= ctx.MAX_ITEMS:
                return ctx._json({"error": "This playlist is full (500 videos)."}, 400)
            if fid not in await ctx._file_docs([fid], {"_id": 1}):
                return ctx._json({"error": "Video not found in the library."}, 404)
            change = {"$push": {"file_ids": fid}}
        elif action == "remove":
            fid = data.get("file_id")
            if not ctx._valid_file_id(fid) or fid not in ids:
                return ctx._json({"error": "Video not in this playlist."}, 404)
            change = {"$pull": {"file_ids": fid}}
        elif action == "reorder":
            wanted = data.get("file_ids")
            if (
                not isinstance(wanted, list)
                or len(wanted) != len(ids)
                or any(not ctx._valid_file_id(fid) for fid in wanted)
                or len(set(wanted)) != len(wanted)
                or set(wanted) != set(ids)
            ):
                return ctx._json({"error": "Order must contain exactly the playlist videos."}, 400)
            change = {"$set": {"file_ids": wanted}}
        else:
            return ctx._json({"error": "Unknown playlist action."}, 400)
        change.setdefault("$set", {})["updated_at"] = time.time()
        change["$inc"] = {"version": 1}
        result = await ctx.playlists.update_one({"_id": oid, "version": doc["version"]}, change)
        if not result.matched_count:
            return ctx._json({"error": "Playlist changed. Reload and try again."}, 409)
        return ctx._json({"success": True, "version": doc["version"] + 1})
    except Exception:
        ctx.logger.exception("Could not update playlist")
        return ctx._json({"error": "Could not update playlist. Refresh before retrying."}, 503)


async def delete_playlist(ctx, oid, data):
    try:
        result = await ctx.playlists.delete_one({"_id": oid, "version": data["version"]})
        if not result.deleted_count:
            return ctx._json({"error": "Playlist changed or no longer exists. Reload and try again."}, 409)
        return ctx._json({"success": True})
    except Exception:
        ctx.logger.exception("Could not delete playlist")
        return ctx._json({"error": "Could not delete playlist. Refresh before retrying."}, 503)
