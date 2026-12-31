"""Delivery operations. Context supplies runtime dependencies."""

import asyncio
import html
from time import monotonic
from pyrogram import enums
from pyrogram.errors import FloodWait
from pyrogram.types import LinkPreviewOptions


async def _send_group_media(ctx, client, target, media, **kwargs):
    """Pace group sends and share Telegram's cooldown across concurrent groups."""
    for attempt in range(2):
        async with ctx._GROUP_SEND_LOCK:
            delay = ctx._group_send_not_before - monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                if not ctx.temp.SEND_ALL_ENABLED:
                    return None
                message = await client.send_cached_media(target, media, **kwargs)
            except FloodWait as exc:
                ctx._group_send_not_before = max(ctx._group_send_not_before, monotonic() + max(0, exc.value))
                if attempt:
                    raise
            else:
                ctx._group_send_not_before = monotonic() + ctx._GROUP_SEND_INTERVAL
                return message


def _clear_web_search_cache():
    try:
        from web.search_api import _invalidate_search_caches

        _invalidate_search_caches()
    except Exception:
        pass


async def _cleanup_bot_deleted_files(ctx, affected):
    if not affected:
        return True
    try:
        from web.search_api import cleanup_bot_delete_results

        await cleanup_bot_delete_results(affected)
        return True
    except Exception:
        ctx.logger.exception("Could not reconcile groups after bot delete")
        return False


async def start(ctx, client, message):
    if not message.from_user or message.from_user.id not in ctx.ADMINS:
        return await message.reply(ctx.ACCESS_DENIED)

    if message.chat.type in [enums.ChatType.GROUP, enums.ChatType.SUPERGROUP]:
        if not await ctx.db.get_chat(message.chat.id):
            total = await client.get_chat_members_count(message.chat.id)
            await client.send_message(
                ctx.LOG_CHANNEL,
                ctx.script.NEW_GROUP_TXT.format(
                    html.escape(message.chat.title or ""),
                    message.chat.id,
                    f"@{message.chat.username or 'Private'}",
                    total,
                ),
            )
            await ctx.db.add_chat(message.chat.id, message.chat.title)
        return await message.reply(
            f"<b>Hey {message.from_user.mention}, <i>{ctx.get_wish()}</i>\nHow can I help you?</b>"
        )

    if not await ctx.db.is_user_exist(message.from_user.id):
        await ctx.db.add_user(message.from_user.id, message.from_user.first_name)
        await client.send_message(
            ctx.LOG_CHANNEL, ctx.script.NEW_USER_TXT.format(message.from_user.mention, message.from_user.id)
        )

    if len(message.command) > 1 and message.command[1].count("_") >= 2:
        try:
            _, group_id, file_id = message.command[1].split("_", 2)
            try:
                await message.delete()
            except Exception:
                pass
            grp_id = int(group_id)
            file = await ctx.get_file_details(file_id)
            if not file:
                return await message.reply("❌ File Not Found!")
            settings = await ctx.get_settings(grp_id)
            caption = ctx._file_caption(settings.get("caption", ctx.script.FILE_CAPTION), file)
            group = (
                await ctx.get_group_for_file(file_id, file.get("group_id"))
                if ctx.temp.SEND_ALL_ENABLED
                else None
            )
            btn = []
            group_row = ctx._group_button(group) if ctx.temp.SEND_ALL_ENABLED else None
            if group_row:
                btn.append(group_row)
            if ctx.IS_STREAM:
                btn.append([ctx.ui_button("▶️ Watch / Download", callback_data=f"stream#{file_id}")])
            btn.append([ctx.ui_button("❌ Close", callback_data=f"close_{message.from_user.id}")])
            target_media = file.get("file_ref") if file.get("file_ref") else file_id
            msg = await client.send_cached_media(
                message.chat.id,
                target_media,
                caption=caption,
                protect_content=settings.get("file_secure", ctx.PROTECT_CONTENT),
                reply_markup=ctx.ui_keyboard(btn),
            )
            if ctx.PM_FILE_DELETE_TIME > 0:
                # Persist the file deadline before attempting the optional notice.
                try:
                    await ctx.db.add_to_delete_queue(message.chat.id, msg.id, ctx.PM_FILE_DELETE_TIME)
                except Exception:
                    ctx.logger.warning(
                        "Could not schedule file deletion for %s/%s", message.chat.id, msg.id, exc_info=True
                    )
                    try:
                        await msg.reply(
                            "⚠️ Auto-delete could not be scheduled. Please delete this file manually."
                        )
                    except Exception:
                        ctx.logger.warning("Could not warn about unscheduled file deletion", exc_info=True)
                    return
                del_msg = await msg.reply(
                    f"⚠️ This message will delete in {ctx.get_readable_time(ctx.PM_FILE_DELETE_TIME)}."
                )
                await ctx.db.add_to_delete_queue(message.chat.id, del_msg.id, ctx.PM_FILE_DELETE_TIME)
                pair = {"file_msg": msg.id, "note_msg": del_msg.id}
                ctx.temp.PM_FILES[msg.id] = pair

                def expire_pair(mid=msg.id):
                    if ctx.temp.PM_FILES.get(mid) is pair:
                        ctx.temp.PM_FILES.pop(mid, None)

                asyncio.get_running_loop().call_later(ctx.PM_FILE_DELETE_TIME, expire_pair)
            return
        except Exception as e:
            ctx.logger.error(f"Start File Extraction Error: {e}")
        return

    await message.reply(
        ctx.script.START_TXT.format(message.from_user.mention, ctx.get_wish()),
        link_preview_options=LinkPreviewOptions(is_disabled=True),
        reply_markup=ctx._main_menu(),
    )


async def send_group_files(ctx, client, query):
    if not query.message or not query.from_user:
        return await query.answer("❌ Invalid request.", show_alert=True)

    uid = query.from_user.id
    if uid not in ctx.ADMINS:
        return await query.answer("Admin access required.", show_alert=True)
    if not ctx.temp.SEND_ALL_ENABLED:
        return await query.answer("❌ Send All buttons are turned off by the admin.", show_alert=True)

    gid = query.data.split("#", 1)[1].strip() if "#" in query.data else ""
    if not gid:
        return await query.answer("❌ Group not found.", show_alert=True)

    send_key = (uid, gid)
    if send_key in ctx._GROUP_SEND_ACTIVE:
        return await query.answer("⏳ This group is already being sent.", show_alert=True)
    ctx._GROUP_SEND_ACTIVE.add(send_key)

    try:
        groups = await ctx.get_groups_by_ids([gid])
        group = groups[0] if groups else None
        if not group:
            return await query.answer("❌ This group is no longer available.", show_alert=True)

        order = ctx._group_member_order(group)
        if len(order) < 2:
            return await query.answer("❌ This group has only one file.", show_alert=True)

        await query.answer(
            f"📤 Sending {len(order)} files…"
            if query.message.chat.id == uid
            else "📩 Check your PM — sending all files…"
        )

        files = await ctx.get_files_by_ids(order)
        by_id = {str(doc.get("_id")): doc for doc in files if doc}
        ordered = [by_id[fid] for fid in order if fid in by_id]
        if not ordered:
            try:
                await client.send_message(
                    query.message.chat.id,
                    "❌ Could not load the group's files. They may be unavailable; please try again later.",
                )
            except Exception:
                ctx.logger.warning("Could not report unavailable group files for %s", gid, exc_info=True)
            return

        settings = await ctx.get_settings(query.message.chat.id)
        template = settings.get("caption", ctx.script.FILE_CAPTION)
        protect_content = settings.get("file_secure", ctx.PROTECT_CONTENT)
        target = uid
        sent = 0
        scheduled = 0

        for file in ordered:
            if not ctx.temp.SEND_ALL_ENABLED:
                break
            fid = str(file.get("_id"))
            buttons = [[ctx.ui_button("❌ Close", callback_data=f"close_{uid}")]]
            if ctx.IS_STREAM:
                buttons.insert(0, [ctx.ui_button("▶️ Watch / Download", callback_data=f"stream#{fid}")])
            media = file.get("file_ref") if file.get("file_ref") else fid
            caption = ctx._file_caption(template, file)

            try:
                message = await ctx._send_group_media(
                    client,
                    target,
                    media,
                    caption=caption,
                    protect_content=protect_content,
                    reply_markup=ctx.ui_keyboard(buttons),
                )
            except FloodWait:
                ctx.logger.warning("Group send FloodWait retry failed for %s", fid)
                continue
            except Exception as e:
                ctx.logger.warning("Group send failed for %s: %s", fid, e)
                continue
            if message is not None:
                sent += 1
                if ctx.PM_FILE_DELETE_TIME > 0:
                    try:
                        # Schedule each successful send immediately; a later send,
                        # FloodWait or failed notice must not strand earlier files.
                        await ctx.db.add_to_delete_queue(target, message.id, ctx.PM_FILE_DELETE_TIME)
                        scheduled += 1
                    except Exception:
                        ctx.logger.warning(
                            "Could not schedule group file deletion for %s/%s",
                            target,
                            message.id,
                            exc_info=True,
                        )

        if not sent:
            try:
                await client.send_message(
                    query.message.chat.id,
                    "❌ Files could not be sent. Telegram may be busy; check that you have started the bot in PM and try again later.",
                )
            except Exception:
                pass
            return

        if ctx.PM_FILE_DELETE_TIME > 0:
            if scheduled == sent:
                text = (
                    f"⚠️ Each of these {sent} files is scheduled for deletion "
                    f"{ctx.get_readable_time(ctx.PM_FILE_DELETE_TIME)} after it was sent."
                )
            else:
                text = (
                    f"⚠️ Auto-delete could not be scheduled for {sent - scheduled} of {sent} files. "
                    "Please delete the sent files manually if needed."
                )
            try:
                note = await client.send_message(target, text)
                await ctx.db.add_to_delete_queue(target, note.id, ctx.PM_FILE_DELETE_TIME)
            except Exception:
                ctx.logger.warning("Could not send or schedule group deletion notice", exc_info=True)
        if sent < len(order):
            try:
                await client.send_message(
                    query.message.chat.id,
                    f"⚠️ Sent {sent} of {len(order)} files. Some were unavailable or could not be sent; please try again later.",
                )
            except Exception:
                ctx.logger.warning("Could not report incomplete group send for %s", gid, exc_info=True)
    finally:
        ctx._GROUP_SEND_ACTIVE.discard(send_key)


async def link_generator(ctx, client, message):

    media = (
        getattr(message.reply_to_message, "document", None)
        or getattr(message.reply_to_message, "video", None)
        or getattr(message.reply_to_message, "audio", None)
    )
    if not media:
        return await message.reply("❌ **No streamable media found in the replied message.**")

    ttl = ctx.PUBLIC_LINK_TTL
    if len(message.command) > 2:
        return await message.reply("Usage: /link, /link 30m, /link 12h, /link 3d or /link 0")
    if len(message.command) > 1:
        arg = message.command[1].lower()
        if arg in ("0", "never", "forever"):
            ttl = None
        else:
            secs = await ctx.get_seconds(arg)
            if secs <= 0:
                return await message.reply(
                    "❌ **Usage:** `/link` (default 1 day)\n`/link 12h` | `/link 3d` | `/link 30m` | `/link 0` (never expire)"
                )
            ttl = min(secs, ctx.MAX_ADMIN_TTL)

    msg = await message.reply("⏳ Creating public link…")
    try:
        copied = await message.reply_to_message.copy(ctx.BIN_CHANNEL)
        ctx.prime_media_info(copied, warm=True)
        q = ctx.sign_params(copied.id, ttl, public=True)
        valid_txt = "No expiry" if ttl is None else ctx.get_readable_time(ttl)
        btn = [
            [
                ctx.ui_button("🍿 WATCH ONLINE", url=f"{ctx.URL}share/watch/{copied.id}?{q}"),
                ctx.ui_button("📥 FAST DOWNLOAD", url=f"{ctx.URL}share/download/{copied.id}?{q}"),
            ],
            [ctx.ui_button("❌ CLOSE ❌", callback_data=f"close_{message.from_user.id}")],
        ]
        if ttl is not None:
            try:
                await ctx.db.add_to_delete_queue(ctx.BIN_CHANNEL, copied.id, ttl)
            except Exception:
                ctx.logger.exception("Could not schedule link expiry, removing unpublished copy")
                await copied.delete()
                raise
        await msg.edit_text(
            f"<b>Public link</b> · Anyone with this link can watch or download this file.\n⏳ <b>Valid for:</b> <code>{valid_txt}</code>",
            reply_markup=ctx.ui_keyboard(btn),
        )
    except Exception as e:
        ctx.logger.warning("Public link creation failed: %s", type(e).__name__)
        await msg.edit_text("Could not create the public link. Please try again.")


async def stream_cb(ctx, client, query):
    file_id = query.data.split("#")[1]
    answered = False
    try:
        file = await ctx.get_file_details(file_id)
        if not file:
            return await query.answer("❌ File removed or structural ID broken!", show_alert=True)
        await query.answer("🔗 Generating Video Stream Tunnel Link...", show_alert=False)
        answered = True

        target_media = file.get("file_ref") if file.get("file_ref") else file_id

        msg = await client.send_cached_media(ctx.BIN_CHANNEL, target_media)
        ctx.prime_media_info(msg, warm=True)
        q = ctx.sign_params(msg.id, ctx.STREAM_TTL)
        btn = [
            [
                ctx._watch_button(
                    "🎬 Stream Online", msg.id, q, getattr(query, "message", None) and query.message.chat
                ),
                ctx.ui_button("⚡ Download File", url=f"{ctx.URL}download/{msg.id}?{q}"),
            ],
            [ctx.ui_button("❌ Close Panel", callback_data=f"close_{query.from_user.id}")],
        ]
        tasks = [
            query.message.edit_reply_markup(ctx.ui_keyboard(btn)),
            ctx.db.add_to_delete_queue(ctx.BIN_CHANNEL, msg.id, ctx.STREAM_TTL),
        ]
        q_msg = getattr(query, "message", None)
        q_chat = getattr(q_msg, "chat", None)
        q_mid = getattr(q_msg, "id", None)
        if (
            ctx.PM_FILE_DELETE_TIME > 0
            and q_mid is not None
            and q_chat is not None
            and getattr(q_chat, "type", None) == enums.ChatType.PRIVATE
        ):
            extended_pm_ttl = max(ctx.PM_FILE_DELETE_TIME, min(ctx.STREAM_TTL, 3600))
            tasks.append(ctx.db.add_to_delete_queue(q_chat.id, q_mid, extended_pm_ttl))
            pm_pair = ctx.temp.PM_FILES.get(q_mid)
            if pm_pair and pm_pair.get("note_msg"):
                tasks.append(ctx.db.add_to_delete_queue(q_chat.id, pm_pair["note_msg"], extended_pm_ttl))
        await asyncio.gather(*tasks)
    except Exception as e:
        if not answered:
            await query.answer(f"Error: {e}", show_alert=True)
        else:
            ctx.logger.warning(f"Stream callback failed for {file_id}: {e}")
