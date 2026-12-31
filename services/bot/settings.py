"""Settings operations. Context supplies runtime dependencies."""

import asyncio


async def load_send_all_setting(ctx):
    ctx.temp.SEND_ALL_ENABLED = await ctx.db.get_send_all_enabled()
    ctx.logger.info("📦 Send All group buttons: %s", "ON" if ctx.temp.SEND_ALL_ENABLED else "OFF")


async def load_search_mode(ctx):
    ctx.temp.SEARCH_MODE = await ctx.db.get_search_mode()
    if ctx.temp.SEARCH_MODE == "all":
        ctx.temp.SEARCH_MODE = "master"
    ctx.logger.info("🔎 Search mode: %s", ctx.temp.SEARCH_MODE.upper())


async def _save_setting(ctx, key, value):
    async with ctx._settings_lock:
        try:
            if key == "mode":
                await ctx.db.set_search_mode(value)
                ctx.temp.SEARCH_MODE = value
            else:
                await ctx.db.set_send_all_enabled(value)
                ctx.temp.SEND_ALL_ENABLED = value
        except Exception:
            ctx.logger.exception("Could not persist %s", key)
            return False
    return True


async def send_all_toggle(ctx, client, message):
    arg = message.command[1].lower() if len(message.command) == 2 else ""
    if arg in ("on", "off") and not await ctx._save_setting("sendall", arg == "on"):
        return await message.reply("⚠️ Could not save Send All. Please retry.")
    text, panel = ctx._send_panel()
    await message.reply(text, reply_markup=panel)


async def send_all_cb(ctx, client, query):
    if not query.from_user or query.from_user.id not in ctx.ADMINS:
        return await query.answer("Admin access required.", show_alert=True)
    enabled = query.data == "sendall#on"
    if not await ctx._save_setting("sendall", enabled):
        return await query.answer("Could not save Send All. Retry.", show_alert=True)
    await query.answer("Send All " + ("ON" if enabled else "OFF"))
    text, panel = ctx._send_panel()
    try:
        await query.message.edit_text(text, reply_markup=panel)
    except Exception:
        ctx.logger.debug("Could not refresh Send All panel", exc_info=True)


async def search_mode_cmd(ctx, client, message):
    if len(message.command) > 1:
        mode = message.command[1].lower()
        if mode == "all":
            mode = "master"
        if len(message.command) != 2 or mode not in ctx.SEARCH_MODE_LABELS:
            return await message.reply("Use /mode master, primary, cloud or archive.")
        if not await ctx._save_setting("mode", mode):
            return await message.reply("⚠️ Could not save mode. Please retry.")
    await message.reply(
        ctx._search_mode_text(ctx.temp.SEARCH_MODE),
        reply_markup=ctx._search_mode_markup(ctx.temp.SEARCH_MODE),
    )


async def search_mode_cb(ctx, client, query):
    if not query.from_user or query.from_user.id not in ctx.ADMINS:
        return await query.answer("❌ Admin access required.", show_alert=True)
    mode = query.data.split("#", 1)[1].strip().lower()
    if mode not in ctx.SEARCH_MODE_LABELS:
        return await query.answer("❌ Invalid search mode.", show_alert=True)
    if not await ctx._save_setting("mode", mode):
        return await query.answer("Could not save mode. Retry.", show_alert=True)
    await query.answer(f"✅ Search mode: {mode.upper()}")
    try:
        await query.message.edit_text(ctx._search_mode_text(mode), reply_markup=ctx._search_mode_markup(mode))
    except Exception:
        ctx.logger.debug("Could not refresh search-mode panel", exc_info=True)


async def sync_master_cmd(ctx, client, message):
    if ctx.is_master_sync_running():
        return await message.reply("⏳ All catalog sync is already running — let it finish.")
    msg = await message.reply(
        "🔄 <b>All catalog sync started...</b>\n"
        "Primary / Cloud / Archive → All catalog (missing copies only)."
    )

    async def _run():
        try:
            stats = await ctx.sync_master_collection()
            if stats is None:
                text = "❌ All catalog is not available on this deployment."
            elif stats.get("error"):
                text = f"⚠️ All catalog sync {stats['error']}."
            else:
                ctx._clear_web_search_cache()
                heading = "⚠️ Master sync incomplete" if stats["errors"] else "✅ Master sync complete"
                text = (
                    f"<b>{heading}</b>\n\n"
                    f"Hidden: <code>{stats['hidden']}</code>\n"
                    f"Unconfirmed records: <code>{stats['unconfirmed']}</code>\n"
                    f"🔎 Scanned: <code>{stats['scanned']}</code>\n"
                    f"🌟 Newly mirrored: <code>{stats['copied']}</code>\n"
                    f"♻️ Already in All catalog: <code>{stats['existing']}</code>\n"
                    f"❗ Errors: <code>{stats['errors']}</code>"
                )
            await msg.edit(text)
        except Exception:
            ctx.logger.exception("All catalog sync task failed")
            try:
                await msg.edit("❌ Master sync failed. Check server logs.")
            except Exception:
                pass

    asyncio.create_task(_run())
