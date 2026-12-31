"""Failed operations. Context supplies runtime dependencies."""

import asyncio
from aiohttp import web


def _failure_sources(ctx, scope):
    if scope == "all":
        return list(ctx.recycle_db.FILE_COLLECTIONS)
    if scope not in ("primary", "cloud", "archive") or scope not in ctx.recycle_db.FILE_COLLECTIONS:
        raise ValueError("Invalid collection.")
    return [scope]


async def _failed_copies(ctx, sources, ids):
    async def read(source):
        query = {"_id": {"$in": ids}, **ctx.repair.visible_failures()}
        return await ctx.recycle_db.FILE_COLLECTIONS[source].find(query).to_list(length=len(ids))

    copies = {}
    for name, docs in zip(sources, await asyncio.gather(*(read(s) for s in sources))):
        for doc in docs:
            copies.setdefault(doc["_id"], {})[name] = doc
    return copies


def _failure_revision(ctx, copies):
    return ctx._active_revision({name: ctx._active_revision(copies[name]) for name in sorted(copies)})


async def _failure_page(ctx, scope, flt, offset, limit):
    # The same file can fail in several collections, or only in a source that
    # has no Master copy. Fetch full records only for this page of distinct IDs.
    sources = ctx._failure_sources(scope)
    query = {"$and": [ctx.repair.visible_failures(), flt]} if flt else ctx.repair.visible_failures()
    ids = set()

    async def collect(source):
        async for row in ctx.recycle_db.FILE_COLLECTIONS[source].find(query, {"_id": 1}):
            if isinstance(row["_id"], str):
                ids.add(row["_id"])

    await asyncio.gather(*(collect(s) for s in sources))
    page = sorted(ids, reverse=True)[offset : offset + limit]
    if not page:
        return len(ids), []
    copies = await ctx._failed_copies(sources, page)
    return len(ids), [copies[fid] for fid in page if fid in copies]


def _failure_details(ctx, copies):
    issues = {}
    for name, doc in copies.items():
        for detail in ctx.repair.failure_details(doc):
            key = (detail["stage"], detail["reason"], detail["at"])
            issues.setdefault(key, {**detail, "copies": []})["copies"].append(name)
    return list(issues.values())


async def api_recycle_resolution_failed(ctx, req):
    return await ctx._active_list(req, view="failed")


def _failed_delete_targets(copies):
    # Deleting a source updates the derived Master record. Only move Master
    # directly when it is the sole failed copy under review.
    return {name: doc for name, doc in copies.items() if name != "master"} or copies


async def _retry_failure(ctx, fid, sources, copies):
    from utils import temp

    try:
        from plugins.temp.repair_library_TEMP import retry_file
    except ImportError:
        return web.json_response({"error": "The repair worker is unavailable."}, status=503)
    if not getattr(temp, "BOT", None) or not getattr(temp, "BOT_READY", False):
        return web.json_response(
            {"error": "Telegram is offline. Retry when the bot is connected."}, status=503
        )
    if not await retry_file(temp.BOT, fid, copies):
        return web.json_response(
            {"error": "A repair is already running. Try again when it finishes."}, status=409
        )
    remaining = await ctx._failed_copies(sources, [fid])
    return web.json_response({"success": True, "resolved": fid not in remaining})


async def api_failure_action(ctx, req):
    role, owner = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Core Admin Authorization Required!"}, status=403)
    action = req.match_info.get("action", "resolve")
    try:
        data = await req.json()
        if not isinstance(data, dict):
            raise ValueError()
    except (TypeError, ValueError):
        return web.json_response({"error": "Invalid request."}, status=400)
    fid, revision = data.get("id"), data.get("revision")
    stale = {"error": "The failure changed. Review the refreshed file before trying again."}
    try:
        sources = ctx._failure_sources(data.get("col"))
        if not isinstance(fid, str) or not fid or len(fid) > 512 or not isinstance(revision, str):
            raise ValueError("Invalid file or revision.")
        copies = (await ctx._failed_copies(sources, [fid])).get(fid)
        if not copies or ctx._failure_revision(copies) != revision:
            return web.json_response(stale, status=409)
        if action == "retry":
            return await ctx._retry_failure(fid, sources, copies)
        if action == "delete":
            return await ctx._move_active_copies(fid, owner, ctx._failed_delete_targets(copies))
        if any(doc.get(ctx.repair.RESOLUTION_FAILURE_FIELD) for doc in copies.values()):
            return web.json_response(
                {"error": "Set Quality in Edit file or retry the resolution check."}, status=409
            )
        fields = (
            ctx.repair.RETRY_FIELD,
            ctx.repair.ERROR_FIELD,
            ctx.repair.RESOLUTION_FAILURE_FIELD,
            ctx.repair.PROBE_ERROR_FIELD,
        )
        for source, doc in copies.items():
            # Match the failure that was reviewed. A concurrent claim or a new
            # diagnosis must survive even if the file ID is unchanged.
            guard = {k: {"$eq": doc[k]} if k in doc else {"$exists": False} for k in fields}
            result = await ctx.recycle_db.FILE_COLLECTIONS[source].update_one(
                {"_id": fid, **guard},
                {"$unset": dict.fromkeys(fields, ""), "$set": {ctx.repair.REVIEWED_FIELD: True}},
            )
            if not result.matched_count:
                return web.json_response(stale, status=409)
        return web.json_response({"success": True})
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    except Exception:
        return web.json_response(
            {"error": "Operation interrupted. Review the refreshed list and Recycle Bin."}, status=503
        )
