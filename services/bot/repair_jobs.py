"""Repair jobs operations. Context supplies runtime dependencies."""

import asyncio
import random
from pymongo.errors import AutoReconnect, CursorNotFound


async def _read_repair_page(
    ctx, collection, phase_query, run, *, last_id=None, has_last=False, cross_type=False
):
    """Read and close one bounded page before any slow Telegram processing."""
    if has_last:
        # A normal range uses the _id index, but MongoDB's query comparisons
        # are type-bracketed. The infrequent expression fallback crosses BSON
        # types so an imported non-string ID cannot hide later records.
        seek = (
            {"$expr": {"$gt": ["$_id", {"$literal": last_id}]}} if cross_type else {"_id": {"$gt": last_id}}
        )
        page_query = {"$and": [phase_query, seek]}
    else:
        page_query = phase_query
    for attempt in range(ctx.REPAIR_PAGE_ATTEMPTS):
        cursor = None
        try:
            projection = {
                "_id": 1,
                ctx.RESOLUTION_POLICY_FIELD: 1,
                "thumb_url": 1,
                ctx.RETRY_FIELD: 1,
                ctx.ERROR_FIELD: 1,
                "quality_override": 1,
                "meta.resolution_probe_v": 1,
                "meta.mime": 1,
                "file_type": 1,
                "file_name": 1,
                ctx.RESOLUTION_FAILURE_FIELD: 1,
            }
            cursor = collection.find(page_query, projection).sort("_id", 1).limit(ctx.REPAIR_PAGE_SIZE)
            return await cursor.to_list(length=ctx.REPAIR_PAGE_SIZE)
        except (CursorNotFound, AutoReconnect):
            if attempt + 1 == ctx.REPAIR_PAGE_ATTEMPTS:
                raise
            ctx.logger.warning("Repair page read interrupted in %s; retrying", collection.name, exc_info=True)
        finally:
            if cursor is not None:
                try:
                    await cursor.close()
                except Exception:
                    ctx.logger.warning("Could not close repair page cursor", exc_info=True)
        await ctx._pause(run, min(2**attempt, 5))
        if run.stop.is_set():
            return []


async def _process_record(ctx, client, run, collection, fid, phase_query, pending, *, web_input=None):
    # Read the pre-claim state so the running token cannot be mistaken for
    # an earlier failure. A crash still leaves the claim saved for retry.
    claimed = await collection.find_one_and_update(
        {"$and": [{"_id": fid}, phase_query]},
        {"$set": {ctx.RETRY_FIELD: run.claim}},
        projection=ctx._REPAIR_PROJECTION,
    )
    if claimed is None:
        return False
    run.begin_file(fid)
    error = await ctx._repair_file(client, collection, claimed, run, pending, web_input=web_input)
    # Probe failures have a separate flag shared with the file editor.
    # Other failures retain the retry marker until a successful retry.
    if error:
        run.count("errors")
        if error["stage"].startswith("Thumbnail"):
            run.thumbnail_error = error
        update = {"$set": {ctx.RETRY_FIELD: run.token, ctx.ERROR_FIELD: error}}
    else:
        update = {"$unset": {ctx.RETRY_FIELD: "", ctx.ERROR_FIELD: ""}}
    await collection.update_one({"_id": fid, ctx.RETRY_FIELD: run.claim}, update)
    return True


async def repair_web_preview(ctx, client, collection, fid, existing, message, preview):
    """Reuse an actual web fetch without a library scan or another BIN send."""
    if message is None and not existing.get("file_ref"):
        return False
    run = ctx.RepairRun()
    if not ctx.library_maintenance.try_begin_repair(run.claim):
        return False
    try:
        if any(
            await asyncio.gather(
                *(
                    col.find_one({"_id": fid, **ctx.FAILED_QUERY}, {"_id": 1})
                    for col in ctx.FILE_COLLECTIONS.values()
                    if col is not collection
                )
            )
        ):
            return False
        guard = {
            ctx.RESOLUTION_POLICY_FIELD: 1,
            "file_ref": existing.get("file_ref"),
            "thumb_url": existing.get("thumb_url"),
            ctx.REVIEWED_FIELD: {"$ne": True},
        }
        return await ctx._process_record(
            client,
            run,
            collection,
            fid,
            {"$and": [ctx._scope_query("new"), guard]},
            [],
            web_input=(message, preview),
        )
    finally:
        ctx.library_maintenance.end_repair()


async def retry_file(ctx, client, fid, copies):
    """Run the same repair steps for the reviewed copies, without a library scan."""
    run = ctx.RepairRun(scope="failed")
    if not ctx.library_maintenance.try_begin_repair(run.claim):
        return False
    pending = []
    try:
        for source, snapshot in copies.items():
            # A preceding source can fix a mirror. Recheck eligibility, and
            # never take over a different retry claim.
            marker = snapshot.get(ctx.RETRY_FIELD, {"$exists": False})
            query = {"$and": [ctx._scope_query(run.scope, run.token), {ctx.RETRY_FIELD: marker}]}
            await ctx._process_record(client, run, ctx.FILE_COLLECTIONS[source], fid, query, pending)
        return True
    finally:
        try:
            await ctx._flush_messages(client, pending, run)
        finally:
            ctx.library_maintenance.end_repair()


async def _pending_files(ctx, phase_query, run):
    # Snapshot just the matching IDs and collection names, never the full
    # documents. Close each cursor before Telegram work. Claims recheck scope.
    files = {}
    pending_resolution = set()
    # Include failed IDs in the same paged scan to keep their other copies
    # out of New files. Retry alone may process the failed records.
    failed_ids = set()
    scan = {"$or": [phase_query, ctx.FAILED_QUERY]} if run.scope == "new" else phase_query
    for name, collection in ctx.FILE_COLLECTIONS.items():
        last_id, has_last = None, False
        while not run.stop.is_set():
            page = await ctx._read_repair_page(collection, scan, run, last_id=last_id, has_last=has_last)
            if not page and has_last and not run.stop.is_set():
                page = await ctx._read_repair_page(
                    collection, scan, run, last_id=last_id, has_last=True, cross_type=True
                )
            if not page:
                break
            for doc in page:
                last_id, has_last = doc["_id"], True
                if run.scope == "new" and ctx.library_maintenance.has_repair_failure(doc):
                    failed_ids.add(last_id)
                    continue
                files.setdefault(last_id, []).append(name)
                if ctx._needs_resolution(doc):
                    pending_resolution.add(last_id)
    for fid in failed_ids:
        files.pop(fid, None)
        pending_resolution.discard(fid)
    run.pending_resolution = len(pending_resolution)
    return files


async def run_repair(ctx, client, run):
    phase_query = ctx._scope_query(run.scope, run.token)
    pending = []
    interrupted = False
    try:
        files = await ctx._pending_files(phase_query, run)
        run.total = len(files)
        await ctx._show(run, ctx._summary(run, "🔄 Library repair running"))
        for fid, sources in files.items():
            if run.stop.is_set():
                break
            before = run.scanned
            for name in sources:
                if run.stop.is_set():
                    break
                await ctx._process_record(client, run, ctx.FILE_COLLECTIONS[name], fid, phase_query, pending)
            if run.scanned == before:
                continue
            if run.scanned % 10 == 0:
                await ctx._show(run, ctx._summary(run, "🔄 Library repair running"))
            if not run.stop.is_set() and run.scanned < run.total:
                await ctx._pause(run, random.uniform(8.0, 14.0))
    except asyncio.CancelledError:
        interrupted = True
        raise
    except Exception:
        interrupted = True
        run.errors += 1
        ctx.logger.exception("Library repair stopped unexpectedly")
    finally:
        await ctx._flush_messages(client, pending, run)
        heading = (
            "🛑 Library repair cancelled"
            if run.stop.is_set()
            else "❌ Library repair interrupted"
            if interrupted
            else "⚠️ Library repair finished with errors"
            if run.errors or run.cleanup_errors or run.probe_failed
            else "✅ Library repair complete"
        )
        report = ctx._summary(run, heading)
        await ctx._show(run, report, running=False)
        if ctx.LOG_CHANNEL:
            try:
                await client.send_message(ctx.LOG_CHANNEL, report)
            except Exception:
                ctx.logger.warning("Could not send library repair log", exc_info=True)


async def repair_library_cmd(ctx, client, message):
    if not message.from_user or message.from_user.id not in ctx.ADMINS:
        return
    if ctx._active_run is not None:
        return await message.reply("⏳ A library repair is already running.")
    buttons = [
        [ctx.ui_button(title, callback_data="repair_scope:" + scope)] for scope, title in ctx._SCOPES.items()
    ]
    buttons.append([ctx.ui_button("Cancel", callback_data="repair_scope:cancel")])
    menu = await message.reply(
        "<b>Library repair</b>\nChoose what to process.\n\n"
        "New files only — new files and missing thumbnails without previous failures.\n"
        "Retry failed files — previous errors and unfinished repairs.",
        reply_markup=ctx.ui_keyboard(buttons),
    )
    ctx._menus[message.from_user.id] = (menu.chat.id, menu.id)


async def repair_scope(ctx, client, query):
    if not query.from_user or query.from_user.id not in ctx.ADMINS:
        return await query.answer("Admin only.", show_alert=True)
    uid = query.from_user.id
    if not query.message or ctx._menus.get(uid) != (query.message.chat.id, query.message.id):
        return await query.answer("Please use your latest /repair_library menu.", show_alert=True)
    scope = query.data.split(":", 1)[1]
    if scope not in ctx._SCOPES and scope != "cancel":
        return await query.answer("Invalid repair option.", show_alert=True)
    if scope == "cancel":
        ctx._menus.pop(uid)
        await query.answer()
        return await query.message.edit("Library repair cancelled.")
    run = ctx.RepairRun(scope=scope, status=query.message)
    if not ctx.library_maintenance.try_begin_repair(run.claim):
        return await query.answer("A library repair is already running.", show_alert=True)
    ctx._menus.pop(uid)
    ctx._active_run = run
    try:
        await query.answer("Starting repair…")
        await ctx._show(run, "Starting " + ctx._SCOPES[scope] + "…")
        await ctx.run_repair(client, run)
    finally:
        if ctx._active_run is run:
            ctx._active_run = None
        ctx.library_maintenance.end_repair()


async def repair_cancel(ctx, client, query):
    run = ctx._active_run
    if not query.from_user or query.from_user.id not in ctx.ADMINS:
        return await query.answer("❌ Admin only.", show_alert=True)
    if (
        not run
        or not run.status
        or not query.message
        or query.data != f"repair_cancel:{run.token}"
        or query.message.chat.id != run.status.chat.id
        or query.message.id != run.status.id
    ):
        return await query.answer("This repair is no longer running.", show_alert=True)
    run.stop.set()
    await query.answer("🛑 Stopping after the current operation.")
