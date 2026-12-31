"""Index queue operations. Context supplies runtime dependencies."""

import asyncio
from pyrogram.errors import FloodWait


async def _safe_edit(ctx, msg, bot, text, reply_markup=None):
    # Pass None when clearing the keyboard rather than sending an empty inline
    # markup. The latter can be rejected, including by the fallback send.
    kwargs = {"reply_markup": reply_markup}
    for attempt in range(2):
        try:
            await asyncio.wait_for(msg.edit(text, **kwargs), timeout=ctx.STATUS_IO_TIMEOUT)
            return msg
        except FloodWait as e:
            ctx.logger.warning("Index status edit rate-limited for %ss", e.value)
            if attempt == 0:
                await asyncio.sleep(e.value)
                continue
        except Exception as e:
            if "MESSAGE_NOT_MODIFIED" in str(e).upper():
                return msg
            ctx.logger.warning(
                "Index status edit failed (attempt %s/2): %s: %s", attempt + 1, type(e).__name__, e
            )
            if attempt == 0:
                await asyncio.sleep(1)
                continue

    # Avoid leaving an apparently active Cancel button on a stale progress card.
    try:
        await asyncio.wait_for(msg.edit_reply_markup(reply_markup=None), timeout=ctx.STATUS_IO_TIMEOUT)
    except Exception as e:
        if "MESSAGE_NOT_MODIFIED" not in str(e).upper():
            ctx.logger.warning("Could not clear stale index controls: %s: %s", type(e).__name__, e)
    chat_target = getattr(getattr(msg, "chat", None), "id", None)
    if chat_target is not None and bot is not None:
        try:
            fallback = await asyncio.wait_for(
                bot.send_message(chat_target, text, **kwargs), timeout=ctx.STATUS_IO_TIMEOUT
            )
            if fallback is not None:
                return fallback
        except Exception as e:
            ctx.logger.error("Could not deliver index status to the admin: %s: %s", type(e).__name__, e)
    else:
        ctx.logger.error("Could not deliver index status: missing chat or bot")
    return msg


async def index_files(ctx, bot, query):
    if not query.from_user or query.from_user.id not in ctx.ADMINS:
        return await query.answer("❌ Admin access required.", show_alert=True)
    data_parts = query.data.split("#")
    if len(data_parts) < 2 or data_parts[1] not in ("yes", "ask_skip", "start", "cancel", "qdel"):
        return await query.answer("❌ Invalid indexing request.", show_alert=True)
    ident = data_parts[1]
    expected = {"yes": 5, "ask_skip": 4, "start": 6, "cancel": 5, "qdel": 3}
    if ident in expected:
        try:
            if len(data_parts) != expected[ident] or not data_parts[2]:
                raise ValueError
            if ident == "qdel":
                int(data_parts[2])
            else:
                last = int(data_parts[3])
                if last <= 0:
                    raise ValueError
                if ident in ("yes", "start", "cancel") and not 0 <= int(data_parts[4]) <= last:
                    raise ValueError
                if ident == "start" and data_parts[5] not in ("primary", "cloud", "archive"):
                    raise ValueError
        except ValueError:
            return await query.answer("❌ Invalid indexing request.", show_alert=True)
    if ident not in ("start", "cancel", "qdel"):
        await query.answer()

    if ident == "yes":
        chat = data_parts[2]
        lst_msg_id = data_parts[3]
        skip = data_parts[4]

        await ctx.show_collection_picker(query, chat, lst_msg_id, skip)

    elif ident == "ask_skip":
        chat = data_parts[2]
        lst_msg_id = data_parts[3]

        await query.message.edit(
            "📝 <b>Send the number of messages to skip:</b>\n\nSend <code>0</code> to start from beginning.",
            reply_markup=ctx.ui_keyboard([]),
        )

        try:
            msg = await ctx.wait_for_user_message(
                bot, chat_id=query.message.chat.id, user_id=query.from_user.id, timeout=60
            )
            skip = int(msg.text)
            if not 0 <= skip <= int(lst_msg_id):
                raise ValueError
        except (ValueError, TypeError, asyncio.TimeoutError):
            return await query.message.edit(
                "❌ Invalid number or Timeout. Try again.", reply_markup=ctx.ui_keyboard([])
            )
        try:
            await msg.delete()
        except Exception:
            ctx.logger.debug("Could not delete indexing skip reply", exc_info=True)

        await ctx.show_collection_picker(query, chat, lst_msg_id, skip)

    elif ident == "start":
        chat = data_parts[2]
        lst_msg_id = int(data_parts[3])
        skip = int(data_parts[4])
        collection = data_parts[5]
        msg = query.message

        try:
            chat = int(chat)
        except Exception:
            pass

        mkey = ctx._msg_key(msg)
        if mkey is not None and (
            mkey == ctx._ACTIVE_MSG_KEY or any(ctx._msg_key(j["msg"]) == mkey for j in ctx.INDEX_QUEUE)
        ):
            return await query.answer("This indexing request is already active or queued.", show_alert=False)

        if ctx.is_indexing_active():
            ctx._QUEUE_SEQ += 1
            job_id = ctx._QUEUE_SEQ
            announced = asyncio.Event()
            ctx.INDEX_QUEUE.append(
                {
                    "id": job_id,
                    "announced": announced,
                    "lst_msg_id": lst_msg_id,
                    "chat": chat,
                    "msg": msg,
                    "bot": bot,
                    "skip": skip,
                    "collection": collection,
                }
            )
            pos = len(ctx.INDEX_QUEUE)
            q_btn = ctx.ui_keyboard(
                [[ctx.ui_button("❌ Remove from Queue", callback_data=f"index#qdel#{job_id}")]]
            )
            try:
                await query.answer()
                await msg.edit(
                    f"⏳ <b>Added to Indexing Queue (#{pos})</b>\n\n"
                    f"📚 Collection: <code>{collection.upper()}</code>\n"
                    f"📨 Target Messages: <code>{lst_msg_id}</code> (Skip: <code>{skip}</code>)\n\n"
                    "It will start automatically once the current index finishes.",
                    reply_markup=q_btn,
                )
            except Exception:
                ctx.logger.debug("Could not edit queued index message", exc_info=True)
            finally:
                announced.set()
            return

        ctx._QUEUE_ACTIVE = True
        try:
            ctx._ACTIVE_MSG_KEY = mkey
            ctx._ACTIVE_JOB_KEY = (str(chat), str(lst_msg_id), str(skip))
            ctx.temp.CANCEL = False
            try:
                await query.answer()
            except Exception:
                ctx.logger.debug("Could not acknowledge index request", exc_info=True)
            cancel_markup = ctx.ui_keyboard(
                [[ctx.ui_button("CANCEL", callback_data=f"index#cancel#{chat}#{lst_msg_id}#{skip}")]]
            )
            msg = await ctx._safe_edit(
                msg,
                bot,
                f"Starting Indexing to <b>{collection.upper()}</b> collection...\n"
                "Telegram may temporarily pause requests; indexing will continue after the wait.",
                reply_markup=cancel_markup,
            )
            ctx._ACTIVE_MSG_KEY = ctx._msg_key(msg) or mkey
            try:
                await ctx.index_files_to_db(lst_msg_id, chat, msg, bot, skip, collection)
            except Exception:
                ctx.logger.exception("Active indexing job raised unexpectedly")

            while True:
                if not ctx.INDEX_QUEUE:
                    break
                next_job = ctx.INDEX_QUEUE.popleft()
                ctx._ACTIVE_MSG_KEY = ctx._msg_key(next_job["msg"])
                ctx._ACTIVE_JOB_KEY = None
                # A delayed queue announcement must never overwrite progress.
                await next_job["announced"].wait()
                n_msg = next_job["msg"]
                n_col = next_job["collection"]
                ctx._ACTIVE_MSG_KEY = ctx._msg_key(n_msg)
                ctx._ACTIVE_JOB_KEY = (
                    str(next_job["chat"]),
                    str(next_job["lst_msg_id"]),
                    str(next_job["skip"]),
                )
                ctx.temp.CANCEL = False
                n_msg = await ctx._safe_edit(
                    n_msg,
                    next_job["bot"],
                    f"▶️ <b>Queue turn reached!</b>\n"
                    f"Starting Indexing to <b>{n_col.upper()}</b> collection...\n"
                    "Telegram may temporarily pause requests; indexing will continue after the wait.",
                    reply_markup=ctx.ui_keyboard(
                        [
                            [
                                ctx.ui_button(
                                    "CANCEL",
                                    callback_data=f"index#cancel#{next_job['chat']}#{next_job['lst_msg_id']}#{next_job['skip']}",
                                )
                            ]
                        ]
                    ),
                )
                ctx._ACTIVE_MSG_KEY = ctx._msg_key(n_msg) or ctx._ACTIVE_MSG_KEY
                try:
                    await ctx.index_files_to_db(
                        next_job["lst_msg_id"],
                        next_job["chat"],
                        n_msg,
                        next_job["bot"],
                        next_job["skip"],
                        n_col,
                    )
                except Exception:
                    ctx.logger.exception("Queued indexing job raised unexpectedly")
        finally:
            ctx._ACTIVE_MSG_KEY = None
            ctx._ACTIVE_JOB_KEY = None
            ctx._QUEUE_ACTIVE = False
            ctx.temp.CANCEL = False

    elif ident == "cancel":
        job_key = (data_parts[2], str(int(data_parts[3])), str(int(data_parts[4])))
        msg_key = ctx._msg_key(query.message)
        if (
            not ctx.is_indexing_active()
            or job_key != ctx._ACTIVE_JOB_KEY
            or (msg_key is not None and ctx._ACTIVE_MSG_KEY is not None and msg_key != ctx._ACTIVE_MSG_KEY)
        ):
            await query.answer("This indexing job is no longer active.", show_alert=False)
            if msg_key != ctx._ACTIVE_MSG_KEY:
                await ctx._safe_edit(query.message, bot, "ℹ️ This indexing job is no longer active.")
            return
        # Set the flag before any await: this callback must never cancel the
        # next job if the current job finishes while Telegram acknowledges it.
        ctx.temp.CANCEL = True
        await query.answer("Cancelling this indexing job...", show_alert=False)

    elif ident == "qdel":
        job_id = int(data_parts[2])
        removed = None
        for item in list(ctx.INDEX_QUEUE):
            if item["id"] == job_id:
                ctx.INDEX_QUEUE.remove(item)
                removed = item
                break
        if removed:
            await query.answer()
            await removed["announced"].wait()
            await ctx._safe_edit(query.message, bot, "🗑 <b>Removed from Indexing Queue.</b>")
        else:
            # Do not overwrite progress if the queued job has already started.
            await query.answer("This job is already running or finished.", show_alert=False)
