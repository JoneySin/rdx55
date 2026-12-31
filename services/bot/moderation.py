"""Moderation operations. Context supplies runtime dependencies."""

import html
import secrets
from time import time as time_now
from pyrogram import enums


async def delete_file_cmd(ctx, client, message):
    if len(message.command) < 3:
        return await message.reply(
            "Usage: `/delete archive Downloaded`\n"
            "Source: `primary`/`cloud`/`archive` or `all`. Matches file names and search tags; "
            "review the preview before moving files to Recycle Bin. "
            "`master` uses the existing filename-only hide behavior."
        )
    storage = message.command[1].lower()
    if storage not in ["primary", "cloud", "archive", "master", "all"]:
        return await message.reply("❌ Invalid Storage! Use: primary, cloud, archive, master, all")
    term = " ".join(message.command[2:]).strip()
    if not term or term == "*" or len(term) > 200:
        return await message.reply(
            "❌ Enter a specific search term (maximum 200 characters). To delete all files use /delete_all."
        )
    if storage == "master":
        msg = await message.reply("🙈 Removing files from the All catalog. Source copies will be kept.")
        affected = []
        count, failed = await ctx.delete_files(
            term, storage, deleted_by=message.from_user.id, detailed=True, cleanup_results=affected
        )
        if not await ctx._cleanup_bot_deleted_files(affected):
            failed += 1
        ctx._clear_web_search_cache()
        if failed:
            return await msg.edit(
                f"⚠️ `{count}` files hidden, but one or more operations failed. Check the library and Recycle Bin."
            )
        return await msg.edit(
            f"📚 `{count}` files removed from the All catalog. Source copies kept. Undo: Web → Recycle Bin → Restore."
            if count
            else "❌ No file names found matching this term in the source collections."
        )
    ctx._expire_delete_previews()
    if len(ctx._DELETE_PREVIEWS) >= ctx._DELETE_PREVIEW_MAX:
        return await message.reply("⚠️ Too many pending delete previews. Wait a few minutes and try again.")
    msg = await message.reply("🔎 Checking file names and search tags; nothing has been deleted...")
    try:
        snapshot = await ctx.preview_source_delete(term, storage)
    except ValueError as exc:
        return await msg.edit("❌ " + html.escape(str(exc)))
    except Exception:
        ctx.logger.exception("Delete preview lookup failed")
        return await msg.edit("❌ Could not check the collection. Nothing was deleted; please try again.")
    count = sum(len(docs) for docs in snapshot.values())
    if not count:
        return await msg.edit(
            "❌ No file names or search tags matched in this collection. Nothing was deleted."
        )
    ctx._expire_delete_previews()
    if len(ctx._DELETE_PREVIEWS) >= ctx._DELETE_PREVIEW_MAX:
        return await msg.edit("⚠️ Too many pending delete previews. Nothing was deleted; try again later.")
    token = secrets.token_urlsafe(9)
    ctx._DELETE_PREVIEWS[token] = {
        "owner": message.from_user.id,
        "expires": time_now() + ctx._DELETE_PREVIEW_TTL,
        "storage": storage,
        "snapshot": snapshot,
    }
    counts = ", ".join(f"{html.escape(name.title())}: {len(docs)}" for name, docs in snapshot.items())
    samples = []
    for name, docs in snapshot.items():
        for doc in docs:
            if len(samples) >= 5:
                break
            title = str(doc.get("file_name") or "Untitled").replace("\n", " ")[:110]
            samples.append(f"• {html.escape(name.title())}: {html.escape(title)}")
    text = (
        f"🔎 <b>Review delete matches</b>\nSearch: <code>{html.escape(term)}</code>\n"
        f"Collection: <b>{html.escape(storage.upper())}</b>\nMatched file records: <b>{count}</b> ({counts})\n\n"
        + "\n".join(samples)
        + ("\n…" if count > len(samples) else "")
        + "\n\nMatches include file names or search tags, not necessarily the same as Telegram search results. "
        "Only the shown collection(s) will be moved to Recycle Bin. Changed/new files will not be deleted. "
        "Preview expires in 5 minutes."
    )
    try:
        await msg.edit(
            text,
            reply_markup=ctx.ui_keyboard(
                [
                    [
                        ctx.ui_button(
                            "♻️ Confirm delete",
                            callback_data=f"delpreview#yes#{token}",
                            style=enums.ButtonStyle.DANGER,
                        ),
                        ctx.ui_button("Cancel", callback_data=f"delpreview#no#{token}"),
                    ]
                ]
            ),
        )
    except Exception:
        ctx._DELETE_PREVIEWS.pop(token, None)
        raise


async def delete_preview_callback(ctx, client, query):
    if query.from_user.id not in ctx.ADMINS:
        return await query.answer("❌ Admin access required.", show_alert=True)
    ctx._expire_delete_previews()
    _, action, token = query.data.split("#", 2)
    entry = ctx._DELETE_PREVIEWS.get(token)
    if not entry:
        return await query.answer("Preview expired or already used. Run /delete again.", show_alert=True)
    if entry["owner"] != query.from_user.id:
        return await query.answer(
            "Only the admin who requested this preview can confirm it.", show_alert=True
        )
    ctx._DELETE_PREVIEWS.pop(token, None)
    await query.answer()
    if action == "no":
        return await query.message.edit("Cancelled. Nothing was deleted.")
    await query.message.edit("♻️ Moving the confirmed, unchanged records to Recycle Bin...")
    affected = []
    try:
        count, failed = await ctx.execute_source_delete_preview(
            entry["snapshot"], deleted_by=query.from_user.id, cleanup_results=affected
        )
    except Exception:
        ctx.logger.exception("Confirmed delete failed")
        await ctx._cleanup_bot_deleted_files(affected)
        ctx._clear_web_search_cache()
        return await query.message.edit(
            "⚠️ Delete did not finish. Some files may already be in Recycle Bin; check before retrying."
        )
    if not await ctx._cleanup_bot_deleted_files(affected):
        failed += 1
    ctx._clear_web_search_cache()
    if failed:
        return await query.message.edit(
            f"⚠️ `{count}` records moved, but some records changed, disappeared, or could not be processed. "
            "Check the collection, groups and Recycle Bin before retrying."
        )
    return await query.message.edit(
        f"♻️ Moved `{count}` records from `{entry['storage']}` to Recycle Bin. Restore: Web → Recycle Bin."
    )


async def delete_all_cmd(ctx, client, message):
    if len(message.command) < 2:
        return await message.reply("Usage: `/delete_all primary` (or `master`/`all`)")
    storage = message.command[1].lower()
    if storage not in ["primary", "cloud", "archive", "master", "all"]:
        return await message.reply("❌ Invalid Collection Target!")

    is_hide = storage == "master"
    await message.reply(
        (
            "⚠️ <b>DANGER ZONE WARNING!</b>\n\nYou are hiding ALL documents from `master` "
            "(catalog) — Primary/Cloud/Archive copies stay safe.\nUndo: Web → Recycle Bin.\nAre you absolutely sure?"
        )
        if is_hide
        else (
            f"⚠️ <b>DANGER ZONE WARNING!</b>\n\nYou are moving ALL documents from `{storage}` to the Recycle Bin.\nThey can be restored from Web → Recycle Bin.\nAre you absolutely sure?"
        ),
        reply_markup=ctx.ui_keyboard(
            [
                [
                    ctx.ui_button(
                        "🙈 HIDE ALL FROM MASTER" if is_hide else "♻️ MOVE ALL TO RECYCLE BIN",
                        callback_data=f"confirm_del#{storage}",
                        style=enums.ButtonStyle.DANGER,
                    ),
                    ctx.ui_button("❌ ABORT", callback_data=f"close_{message.from_user.id}"),
                ]
            ]
        ),
    )


async def confirm_del(ctx, client, query):
    if query.from_user.id not in ctx.ADMINS:
        return await query.answer("❌ You are not an Admin!", show_alert=True)
    await query.answer()

    storage = query.data.split("#")[1]
    await query.message.edit(
        "🙈 Removing files from the All catalog…"
        if storage == "master"
        else "♻️ Moving collection blocks to Recycle Bin... Please stand by."
    )
    affected = []
    count, failed = await ctx.delete_files(
        "*", storage, deleted_by=query.from_user.id, detailed=True, cleanup_results=affected
    )
    if not await ctx._cleanup_bot_deleted_files(affected):
        failed += 1
    ctx._clear_web_search_cache()
    if failed:
        return await query.message.edit(
            f"⚠️ `{count}` file records moved/hidden, but one or more delete or cleanup operations failed. "
            "Check the library, groups and Recycle Bin before retrying; an older bin entry may already exist."
        )
    if storage == "master":
        await query.message.edit(
            f"📚 `{count}` files removed from the All catalog. Source copies kept. "
            "Undo: Web → Recycle Bin → Restore."
        )
    else:
        await query.message.edit(
            f"♻️ Moved `{count}` files to Recycle Bin from `{storage}`. Restore them from Web → Recycle Bin."
        )
