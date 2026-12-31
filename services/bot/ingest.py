"""Ingest operations. Context supplies runtime dependencies."""

import re
import html
import time
import asyncio
from pyrogram import ContinuePropagation, enums
from pyrogram.errors import FloodWait


async def auto_index(ctx, bot, message):
    origin = getattr(message, "forward_origin", None)
    forward_chat = getattr(origin, "chat", None)
    if message.text and not message.text.startswith("https://t.me") and not forward_chat:
        raise ContinuePropagation

    if forward_chat and forward_chat.type == enums.ChatType.CHANNEL:
        last_msg_id = getattr(origin, "message_id", None)
        if not isinstance(last_msg_id, int) or last_msg_id <= 0:
            return await message.reply(
                "❌ Original channel message ID is unavailable. Send a message link instead."
            )
        chat_id = forward_chat.username or forward_chat.id

    elif message.text and message.text.startswith("https://t.me"):
        try:
            match = re.fullmatch(
                r"https://t\.me/(?:(?:c/([0-9]+))|(?:s/)?([A-Za-z][A-Za-z0-9_]*))/(?:[0-9]+/)?([1-9][0-9]*)/?",
                message.text.strip().split("?")[0],
            )
            if not match:
                raise ValueError
            private_id, username, last = match.groups()
            chat_id = int("-100" + private_id) if private_id else username
            last_msg_id = int(last)
        except ValueError:
            return await message.reply("❌ Invalid message link!")
    else:
        raise ContinuePropagation

    try:
        chat = await bot.get_chat(chat_id)
        chat_id = chat.id
    except Exception as e:
        return await message.reply(f"❌ Error: {e}")

    if chat.type != enums.ChatType.CHANNEL:
        return await message.reply("⚠️ I can only index channels.")

    buttons = [
        [ctx.ui_button("⚡ START INDEXING (Skip 0)", callback_data=f"index#yes#{chat_id}#{last_msg_id}#0")],
        [ctx.ui_button("📝 CUSTOM SKIP", callback_data=f"index#ask_skip#{chat_id}#{last_msg_id}")],
        [ctx.ui_button("❌ CANCEL", callback_data="close_data")],
    ]
    queue_note = ""
    if ctx.is_indexing_active():
        q_pos = len(ctx.INDEX_QUEUE) + 1
        queue_note = (
            f"\n\n⏳ <i>Another index is running — selecting a collection will add this "
            f"to Queue (#{q_pos}) and auto-start next.</i>"
        )
    # A standalone control card has no reply chain. Kurigram can otherwise
    # fetch replied-to messages while parsing edits to a reply card; a Telegram
    # FloodWait on that fetch can stall the collection-selection callback.
    await bot.send_message(
        message.chat.id,
        f"🗂️ <b>Ready to Index:</b>\n\n"
        f"📢 Channel: <b>{html.escape(chat.title or str(chat_id))}</b>\n"
        f"📨 Total Messages: <code>{last_msg_id}</code>{queue_note}\n\n"
        f"Choose an option:",
        reply_markup=ctx.ui_keyboard(buttons),
    )


async def index_files_to_db(ctx, lst_msg_id, chat, msg, bot, skip, collection_type="primary"):
    start_time = time.monotonic()
    last_update_time = time.monotonic()

    total_files = 0
    duplicate = 0
    errors = 0
    deleted = 0
    no_media = 0
    unsupported = 0
    badfiles = 0
    current = 0

    try:
        chat_obj = await bot.get_chat(chat)
        chat_title = html.escape(chat_obj.title or str(chat))
        chat_id_str = str(chat_obj.id)
    except Exception:
        chat_title = "Unknown Channel"
        chat_id_str = str(chat)

    INDEX_BATCH_SIZE = 100
    pending_media = []

    async def _flush_batch():
        nonlocal total_files, duplicate, errors
        if not pending_media:
            return
        batch = pending_media[:]
        s, d, e = await ctx.save_files_batch(batch, collection_type=collection_type, client=bot)
        del pending_media[: len(batch)]
        total_files += s
        duplicate += d
        errors += e

    async def finish(heading, hint=""):
        nonlocal msg
        elapsed = ctx.get_readable_time(time.monotonic() - start_time)
        report = f"<b>{heading}</b>\n" + ctx.index_status_text(
            collection_type,
            elapsed,
            current,
            total_files,
            duplicate,
            deleted,
            no_media,
            unsupported,
            errors,
            badfiles,
        )
        if hint:
            report += "\n\n" + hint
        msg = await ctx._safe_edit(msg, bot, report)
        if ctx.LOG_CHANNEL:
            try:
                await bot.send_message(
                    ctx.LOG_CHANNEL,
                    ctx.script.LOG_INDEX_TXT.format(
                        title=chat_title, chat_id=html.escape(chat_id_str), report=report
                    ),
                )
            except Exception:
                ctx.logger.warning("Could not send indexing report", exc_info=True)

    async with ctx.lock:

        async def finish_cancelled():
            ctx._ACTIVE_JOB_KEY = None
            ctx.temp.CANCEL = False
            await _flush_batch()
            await finish("🛑 Indexing cancelled")

        try:
            if ctx.temp.CANCEL:
                await finish_cancelled()
                return
            async for message in bot.iter_messages(chat, lst_msg_id, skip):
                if ctx.temp.CANCEL:
                    await finish_cancelled()
                    return

                current += 1

                if current % 50 == 0 and (time.monotonic() - last_update_time > 4):
                    await _flush_batch()
                    last_update_time = time.monotonic()
                    time_taken = ctx.get_readable_time(last_update_time - start_time)
                    btn = [
                        [ctx.ui_button("CANCEL", callback_data=f"index#cancel#{chat}#{lst_msg_id}#{skip}")]
                    ]
                    try:
                        await msg.edit_text(
                            text="<b>📊 Indexing Progress</b>\n"
                            + ctx.index_status_text(
                                collection_type,
                                time_taken,
                                current,
                                total_files,
                                duplicate,
                                deleted,
                                no_media,
                                unsupported,
                                errors,
                                badfiles,
                            ),
                            reply_markup=ctx.ui_keyboard(btn),
                        )
                    except FloodWait as e:
                        await asyncio.sleep(e.value)
                    except Exception as exc:
                        if "MESSAGE_NOT_MODIFIED" not in str(exc).upper():
                            ctx.logger.warning("Could not update indexing progress: %s", exc)

                if message.empty:
                    deleted += 1
                    continue
                elif not message.media:
                    no_media += 1
                    continue
                elif message.media not in [enums.MessageMediaType.VIDEO, enums.MessageMediaType.DOCUMENT]:
                    unsupported += 1
                    continue

                media = getattr(message, message.media.value, None)
                if not media:
                    unsupported += 1
                    continue

                file_size = getattr(media, "file_size", None) or 0
                if collection_type != "archive" and file_size < 2097152:
                    badfiles += 1
                    continue

                media.caption = message.caption
                pending_media.append(media)
                if len(pending_media) >= INDEX_BATCH_SIZE:
                    await _flush_batch()

            if ctx.temp.CANCEL:
                await finish_cancelled()
                return
            await _flush_batch()
            if ctx.temp.CANCEL:
                await finish_cancelled()
                return
            ctx._ACTIVE_JOB_KEY = None
            if errors:
                await finish(
                    "⚠️ Indexing finished with errors", "🔄 Retry this range to sync Source and Master."
                )
            else:
                await finish("✅ Indexing complete")
        except Exception:
            ctx._ACTIVE_JOB_KEY = None
            ctx.temp.CANCEL = False
            ctx.logger.exception("Indexing failed")
            # A failed batch stays pending; retry once before reporting the
            # failure. Database writes are deduplicated on retry.
            try:
                await _flush_batch()
            except Exception:
                ctx.logger.exception("Could not save pending files after indexing failure")
            errors += 1
            await finish("❌ Indexing interrupted", "🔄 Retry this range. Some files may be missing.")
