"""Filters operations. Context supplies runtime dependencies."""

import asyncio
import html
import re
from pyrogram import ContinuePropagation, enums


async def is_valid_search(message):
    if not message.from_user or not message.text or message.text.startswith("/"):
        return False
    if getattr(message, "forward_origin", None) or message.photo or message.video or message.document:
        return False
    if message.entities and any(
        e.type in [enums.MessageEntityType.URL, enums.MessageEntityType.TEXT_LINK] for e in message.entities
    ):
        return False
    if not any(c.isalnum() for c in message.text):
        return False
    return True


async def start_auto_delete_timer(ctx, client, chat_id, message_id, delay=300):
    task_key = f"{chat_id}_{message_id}"

    previous = ctx.ACTIVE_DELETE_TASKS.pop(task_key, None)
    if previous:
        previous.cancel()
    if delay is None:
        return

    async def _delete_task():
        try:
            await asyncio.sleep(delay)
            await client.delete_messages(chat_id, message_id)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            ctx.logger.error(f"Auto-delete runtime error: {e}")
        finally:
            if ctx.ACTIVE_DELETE_TASKS.get(task_key) is asyncio.current_task():
                ctx.ACTIVE_DELETE_TASKS.pop(task_key, None)

    task = asyncio.create_task(_delete_task())
    ctx.ACTIVE_DELETE_TASKS[task_key] = task


async def get_spell_suggestions(ctx, query, limit=5, collection_type="all"):
    return await ctx.get_db_spell_suggestions(query, limit=limit, collection_type=collection_type)


async def _settings_admin(ctx, client, event):
    actor = event.from_user
    if not actor:
        return False
    message = getattr(event, "message", None) or event
    return await ctx.is_check_admin(client, message.chat.id, actor.id)


async def group_settings_panel(ctx, client, message):
    if not await ctx._settings_admin(client, message):
        return
    settings = await ctx.get_settings(message.chat.id)
    await message.reply(
        f"⚙️ <b>Welcome to Inline Control Center!</b>\n\nConfigure settings for <b>{html.escape(message.chat.title or '')}</b> 👇",
        reply_markup=ctx.get_settings_markup(settings),
    )


async def toggle_settings_callback(ctx, client, query):
    try:
        if not await ctx._settings_admin(client, query):
            return await query.answer("❌ Only Group Admins can tweak settings!", show_alert=True)
        await query.answer()

        key = query.data.removeprefix("set_toggle_")
        settings = await ctx.save_group_settings(query.message.chat.id, key)
        await query.message.edit_reply_markup(reply_markup=ctx.get_settings_markup(settings))
    except Exception as e:
        ctx.logger.error(f"Settings Toggle Error: {e}")


async def close_admin_panel(ctx, client, query):
    if not await ctx._settings_admin(client, query):
        return await query.answer("Only group admins can close this panel.", show_alert=True)
    await query.answer()
    try:
        await query.message.delete()
    except Exception:
        pass


async def search_toggle(ctx, client, message):
    if not await ctx._settings_admin(client, message):
        return
    if len(message.command) != 2 or message.command[1].lower() not in ("on", "off"):
        return await message.reply("Usage: `/search on` or `/search off`")
    state = message.command[1].lower() == "on"
    await ctx.save_group_settings(message.chat.id, "search_enabled", state)
    await message.reply(f"✅ Search is now **{'ENABLED' if state else 'DISABLED'}**")


async def pm_search(ctx, client, message):
    if not await ctx.is_valid_search(message):
        raise ContinuePropagation

    settings = await ctx.get_settings(message.chat.id)
    await ctx.auto_filter(client, message, collection_type=ctx.temp.SEARCH_MODE, settings=settings)


async def group_search(ctx, client, message):
    if not await ctx.is_valid_search(message):
        raise ContinuePropagation
    chat_id, user_id = message.chat.id, message.from_user.id

    settings = await ctx.get_settings(chat_id)
    if not settings.get("search_enabled", True):
        return

    text_lower = message.text.lower()

    if "http" in text_lower or "t.me/" in text_lower:
        if re.search(r"(?:http|www\.|t\.me/)", text_lower):
            if not await ctx.is_check_admin(client, chat_id, user_id):
                try:
                    await message.delete()
                except Exception:
                    pass
                msg = await message.reply("❌ External Links not allowed in Premium Group!")
                await asyncio.sleep(5)
                try:
                    await msg.delete()
                except Exception:
                    pass
                return

    await ctx.auto_filter(client, message, collection_type=ctx.temp.SEARCH_MODE, settings=settings)


async def close_callback(ctx, client, query):
    try:
        parts = query.data.split("_")
        if len(parts) > 1 and parts[1].isdigit() and int(parts[1]) != query.from_user.id:
            return await query.answer("❌ You cannot close this result!", show_alert=True)
        await query.answer()

        chat_id = query.message.chat.id
        current_msg_id = query.message.id

        await ctx.start_auto_delete_timer(client, chat_id, current_msg_id, delay=None)

        search_key = f"{chat_id}-{current_msg_id}"
        ctx.BUTTONS.pop(search_key, None)

        msg_ids_to_clean = [current_msg_id]
        reply_id = None
        if query.message.reply_to_message:
            reply_id = query.message.reply_to_message.id
        elif getattr(query.message, "reply_to_message_id", None):
            reply_id = query.message.reply_to_message_id
        if reply_id:
            msg_ids_to_clean.append(reply_id)
            reply_key = f"{chat_id}-{reply_id}"
            ctx.BUTTONS.pop(reply_key, None)

        for k, v in list(ctx.temp.PM_FILES.items()):
            if v.get("file_msg") == current_msg_id or k == current_msg_id:
                if v.get("note_msg"):
                    msg_ids_to_clean.append(v["note_msg"])
                del ctx.temp.PM_FILES[k]
                break

        msg_ids_to_clean = [m for m in msg_ids_to_clean if m]
        cleanup = [client.delete_messages(chat_id, msg_ids_to_clean)]
        cleanup.extend(ctx.db.remove_from_delete_queue(chat_id, mid) for mid in msg_ids_to_clean)
        await asyncio.gather(*cleanup, return_exceptions=True)
    except Exception:
        try:
            await query.message.delete()
        except Exception:
            pass
