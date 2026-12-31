"""Results operations. Context supplies runtime dependencies."""

import html
from pyrogram.types import LinkPreviewOptions


async def _load_page(ctx, search, source, offset=0, cached=None):
    counts = {}
    options = {"collection_type": source, "counts_out": counts}
    if cached is not None:
        options["cached_counts"] = cached
    rows, following, total, label = await ctx.get_search_results(
        search, ctx.MAX_BOT_RESULTS, offset, **options
    )
    return rows, following, total, label, counts


async def auto_filter(ctx, client, msg, collection_type="all", settings=None):
    search = msg.text.strip()

    files, next_offset, total, act_src, counts_out = await _load_page(ctx, search, collection_type)

    if not settings:
        settings = await ctx.get_settings(msg.chat.id)
    auto_delete = settings.get("auto_delete", True)

    if not files:
        if ctx.SPELL_CHECK and settings.get("spell_check", True):
            suggestions = await ctx.get_spell_suggestions(search, limit=5, collection_type=collection_type)
            if suggestions:
                try:
                    m = await msg.reply("🤔 Checking spelling...")
                except Exception:
                    return
                skey = f"{m.chat.id}-{m.id}"
                ctx.SPELL_SUGGESTIONS[skey] = suggestions
                btn = [
                    [
                        ctx.ui_button(
                            f"🔍 {s[:100]}{'…' if len(s) > 100 else ''}",
                            callback_data=f"spellchk_{msg.from_user.id}_{skey}_{i}",
                        )
                    ]
                    for i, s in enumerate(suggestions)
                ]
                cap = "🤔 **Did you mean?**"
                try:
                    await m.edit_text(cap, reply_markup=ctx.ui_keyboard(btn))
                    if auto_delete:
                        await ctx.start_auto_delete_timer(client, m.chat.id, m.id, delay=300)
                except Exception:
                    pass
                return

        try:
            m = await msg.reply(
                ctx.script.NOT_FILE_TXT.format(msg.from_user.mention, html.escape(search, quote=False))
            )
            if auto_delete:
                await ctx.start_auto_delete_timer(client, m.chat.id, m.id, delay=15)
        except Exception:
            pass
        return

    key = f"{msg.chat.id}-{msg.id}"
    ctx.BUTTONS[key] = {"query": search, "counts": {act_src.lower(): counts_out}}

    cap, markup = ctx.get_filter_ui(
        search,
        files,
        total,
        act_src,
        0,
        msg.chat.id,
        msg.from_user.id,
        key,
        next_offset,
        delay=300 if auto_delete else 0,
    )

    try:
        res = await msg.reply(
            cap, reply_markup=markup, link_preview_options=LinkPreviewOptions(is_disabled=True)
        )
        if auto_delete:
            await ctx.start_auto_delete_timer(client, res.chat.id, res.id, delay=300)
    except Exception as e:
        ctx.logger.error(f"Auto filter response error: {e}")


async def _edit_results(ctx, client, query, search, files, total, source, offset, key, next_offset, settings):
    message = query.message
    delay = 300 if settings.get("auto_delete", True) else None
    caption, markup = ctx.get_filter_ui(
        search,
        files,
        total,
        source,
        offset,
        message.chat.id,
        query.from_user.id,
        key,
        next_offset,
        delay=delay,
    )
    await message.edit_text(
        caption, reply_markup=markup, link_preview_options=LinkPreviewOptions(is_disabled=True)
    )
    # Turning off auto-delete must also cancel a timer set by the previous page.
    await ctx.start_auto_delete_timer(client, message.chat.id, message.id, delay=delay)


async def spell_check_handler(ctx, client, query):
    answered = False
    try:
        _, req_id, skey, idx = query.data.split("_", 3)
        if int(req_id) != query.from_user.id:
            return await query.answer("❌ This suggestion is not for you!", show_alert=True)

        if skey != f"{query.message.chat.id}-{query.message.id}":
            return await query.answer("❌ This suggestion has expired, please search again.", show_alert=True)
        suggestions = ctx.SPELL_SUGGESTIONS.get(skey)
        if not suggestions or not idx.isdecimal() or int(idx) >= len(suggestions):
            return await query.answer("❌ This suggestion has expired, please search again.", show_alert=True)
        suggestion = suggestions[int(idx)]

        await query.answer("🔍 Searching...", show_alert=False)
        answered = True
        files, next_offset, total, act_src, counts_out = await _load_page(
            ctx, suggestion, ctx.temp.SEARCH_MODE
        )

        if not files:
            return await query.message.edit_text("❌ This file is no longer available. Please search again.")

        key = f"{query.message.chat.id}-{query.message.id}"
        ctx.BUTTONS[key] = {"query": suggestion, "counts": {act_src.lower(): counts_out}}

        settings = await ctx.get_settings(query.message.chat.id)

        await ctx._edit_results(
            client, query, suggestion, files, total, act_src, 0, key, next_offset, settings
        )

    except Exception as e:
        ctx.logger.error(f"Spellcheck Callback Error: {e}")
        if answered:
            return
        await query.answer("❌ Error during search!", show_alert=True)


async def pagination_handler(ctx, client, query):
    try:
        data = query.data.split("_")
        req, key = data[1], data[2]
        if int(req) != query.from_user.id:
            return await query.answer("❌ Not for you!", show_alert=True)
    except Exception:
        return await query.answer("❌ Error!", show_alert=True)

    entry = ctx.BUTTONS.get(key)
    if not entry:
        return await query.answer("❌ Search Expired!", show_alert=True)
    if entry.get("loading"):
        return await query.answer("Loading…")
    try:
        offset, coll_type = int(data[3]), ctx.SHORT_TO_SRC[data[4]]
        if offset < 0:
            raise ValueError
    except (IndexError, KeyError, ValueError):
        return await query.answer("Please search again.", show_alert=True)

    entry["loading"] = True
    try:
        await query.answer()
        search = entry["query"]
        files, next_off, total, act_src, counts = await _load_page(
            ctx, search, coll_type, offset, entry["counts"].get(coll_type)
        )
        if not files:
            entry["counts"].pop(coll_type, None)
            if offset:
                offset = 0
                files, next_off, total, act_src, counts = await _load_page(ctx, search, coll_type)
            if not files:
                await query.message.edit_text("No matching files remain. Please search again.")
                return
        if counts:
            entry["counts"][coll_type] = counts
        settings = await ctx.get_settings(query.message.chat.id)
        await ctx._edit_results(client, query, search, files, total, act_src, offset, key, next_off, settings)
    except Exception:
        ctx.logger.exception("Pagination delivery failed")
    finally:
        entry.pop("loading", None)
