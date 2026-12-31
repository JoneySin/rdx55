"""Menu operations. Context supplies runtime dependencies."""

import asyncio
from services.admin.metrics import metric, overview
import html
from time import time as time_now
from pyrogram.types import LinkPreviewOptions


async def build_stats_texts(ctx):
    summary, chats = await asyncio.gather(overview(ctx, ctx.db), metric(ctx.db.total_chat_count, 0))
    users, f = summary.users, summary.files
    bin_count = f"{summary.deleted:,}" if isinstance(summary.deleted, int) else "Unavailable"
    dir_total, dir_actors, dir_apps, dir_web = summary.directories
    post_total, post_movies, post_webseries, post_appvid, post_porn = summary.posts

    uptime = ctx.get_readable_time(time_now() - ctx.temp.START_TIME)

    admin_text = ctx.script.STATUS_TXT.format(
        users,
        chats,
        f.get("total", 0),
        f.get("primary", 0),
        f.get("primary_thumb", 0),
        f.get("cloud", 0),
        f.get("cloud_thumb", 0),
        f.get("archive", 0),
        f.get("archive_thumb", 0),
        f.get("master", 0),
        f.get("master_thumb", 0),
        bin_count,
        dir_total,
        dir_actors,
        dir_apps,
        dir_web,
        post_total,
        post_movies,
        post_webseries,
        post_appvid,
        post_porn,
        f.get("total_thumb", 0),
        uptime,
    )

    return admin_text


async def stats(ctx, _, message):
    msg = await message.reply("🔄 Fetching Advanced Database Metrics...")

    try:
        stats_text = await ctx.build_stats_texts()

        buttons = [[ctx.ui_button("❌ CLOSE PANEL", callback_data=f"close_{message.from_user.id}")]]
        await msg.edit(stats_text, reply_markup=ctx.ui_keyboard(buttons))

    except Exception as ex:
        await msg.edit(
            f"❌ **System Error during Stats generation:**\n\n<code>{html.escape(str(ex))}</code>\n\n_Please check your script.py placeholders._"
        )


async def ui_cb(ctx, client, query):
    data = query.data
    buttons_markup = None

    if not query.from_user or query.from_user.id not in ctx.ADMINS:
        return await query.answer("❌ You are not an Admin!", show_alert=True)
    await query.answer()

    if data == "back_start":
        text = ctx.script.START_TXT.format(query.from_user.mention, ctx.get_wish())
        buttons_markup = ctx._main_menu()

    elif data == "help":
        text = ctx.script.HELP_TXT.format(query.from_user.mention)
        btn = [[ctx.ui_button("👨‍💻 Common Commands", callback_data="user_cmds")]]
        btn[0].append(ctx.ui_button("👮‍♂️ Admin Commands", callback_data="admin_cmds"))
        btn.append([ctx.ui_button("⬅️ Back Menu", callback_data="back_start")])
        buttons_markup = ctx.ui_keyboard(btn)

    elif data == "user_cmds":
        text = ctx.script.COMMON_COMMAND_TXT
        btn = [[ctx.ui_button("⬅️ Back Menu", callback_data="help")]]
        buttons_markup = ctx.ui_keyboard(btn)

    elif data == "admin_cmds":
        text = ctx.script.ADMIN_COMMAND_TXT
        btn = [[ctx.ui_button("⬅️ Back Menu", callback_data="help")]]
        buttons_markup = ctx.ui_keyboard(btn)

    elif data == "stats":
        try:
            text = await ctx.build_stats_texts()
            buttons_markup = ctx.ui_keyboard([[ctx.ui_button("⬅️ Back Menu", callback_data="back_start")]])
        except Exception as ex:
            ctx.logger.error(f"Stats callback failed: {ex}")
            return

    try:
        if getattr(query.message, "media", None) or getattr(query.message, "photo", None):
            await query.message.edit_caption(caption=text, reply_markup=buttons_markup)
        else:
            await query.message.edit_text(
                text=text,
                reply_markup=buttons_markup,
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
    except Exception:
        try:
            await query.message.edit_text(text=text, reply_markup=buttons_markup)
        except Exception:
            try:
                await query.message.edit_caption(caption=text, reply_markup=buttons_markup)
            except Exception:
                pass
