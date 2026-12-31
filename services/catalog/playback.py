"""Playback operations. Context supplies runtime dependencies."""

import time
import asyncio
from aiohttp import web


def _switch_item(ctx, fid, doc, label):
    size = ctx.get_size(doc.get("file_size")) if doc.get("file_size") else ""
    detected = ctx.doc_resolution_text(doc)
    override = str(doc.get("quality_override") or "")
    quality_key, height = ctx._quality_label(override) if override else ("", 0)
    if not height:
        quality_key, _ = ctx._quality_label(detected, str(doc.get("file_name") or ""))
    return {
        "file_id": fid,
        "name": str(doc.get("file_name") or "Untitled"),
        "label": str(label or ""),
        "quality_key": quality_key,
        "thumb_col": doc.get("source_col") or "master",
        "thumb_revision": ctx.thumbnail_version(doc),
        "duration": ctx.get_duration_str(ctx.duration_seconds(doc)),
        "size": size,
        "res": detected,
    }


def _switch_quality(ctx, doc):
    label, height = ctx._quality_description(
        doc.get("quality_override"), ctx.doc_resolution_text(doc), str(doc.get("file_name") or "")
    )
    return height if height > 0 else 10**9, label


def _series_episodes(ctx, rows, member_docs, current_id):
    buckets, order = {}, []
    for row in rows:
        member = row["file_id"]
        doc = member_docs[member]
        detected = row.get("episode_detected_label") or ctx.episode_identity(str(doc.get("file_name") or ""))
        key = f"episode:{detected}" if detected else f"file:{member}"
        if key not in buckets:
            buckets[key] = {"key": key, "label": "", "custom": "", "items": []}
            order.append(key)
        bucket = buckets[key]
        if row.get("episode_custom_label") and not bucket["custom"]:
            bucket["custom"] = str(row["episode_custom_label"])
        if row.get("episode_label") and not bucket["label"]:
            bucket["label"] = str(row["episode_label"])
        height, quality = ctx._switch_quality(doc)
        bucket["items"].append((height, str(doc.get("file_name") or "").lower(), member, quality))

    episodes = []
    for position, key in enumerate(order, 1):
        bucket = buckets[key]
        bucket["items"].sort(key=lambda entry: (entry[0], entry[1]))
        items = [
            ctx._switch_item(member, member_docs[member], quality)
            for _, _, member, quality in bucket["items"]
        ]
        for item in items:
            item["current"] = item["file_id"] == current_id
        episodes.append(
            {
                "key": key,
                "label": bucket["custom"] or bucket["label"] or f"#{position}",
                "current": any(item["current"] for item in items),
                "items": items,
            }
        )

    current_episode = next((episode["key"] for episode in episodes if episode["current"]), "")
    total = len(episodes)
    if total > ctx.SWITCH_EPISODE_LIMIT:
        current = next((episode for episode in episodes if episode["key"] == current_episode), None)
        episodes = episodes[: ctx.SWITCH_EPISODE_LIMIT]
        if current and current["key"] not in {episode["key"] for episode in episodes}:
            episodes[-1] = current
    return episodes, current_episode, total


async def _switches_for(ctx, fid, *, admin=False):
    candidates = []
    async for candidate in ctx.groups.find({"file_ids": fid}):
        candidates.append(candidate)
        if len(candidates) == 2:
            break
    if not candidates:
        return None
    group = next((g for g in candidates if ctx.group_type(g) == "series"), candidates[0])

    members = list(dict.fromkeys(str(member) for member in (group.get("file_ids") or []) if member))
    member_docs = {d["_id"]: d for d in await ctx.get_files_by_ids(members)}
    ctx.apply_group_quality_labels(group, member_docs)
    live = [member for member in members if member in member_docs]
    if fid not in member_docs or len(live) < 2:
        return None

    gtype = ctx.group_type(group)
    group_info = {
        "id": str(group["_id"]),
        "num": str(group.get("num") or group["_id"]),
        "name": ctx._display_group_name(group, member_docs.values()),
        "type": gtype,
        "count": len(live),
    }

    if gtype == "series":
        if admin:
            group_info["episode_meta"] = ctx._episode_cards(group)
        ordered = ctx.order_series(
            [{"file_id": member, "name": str(member_docs[member].get("file_name") or "")} for member in live],
            group,
        )
        episodes, current_episode, total = ctx._series_episodes(ordered, member_docs, fid)
        group_info.update({"episode_count": total, "truncated": total > ctx.SWITCH_EPISODE_LIMIT})
        return {"group": group_info, "episodes": episodes, "current_episode": current_episode}

    variants = []
    for member in live:
        member_doc = member_docs[member]
        height, quality = ctx._switch_quality(member_doc)
        variants.append((height, str(member_doc.get("file_name") or "").lower(), member, quality))
    variants.sort(key=lambda row: (row[0], row[1]))
    items = [ctx._switch_item(member, member_docs[member], quality) for _, _, member, quality in variants]

    truncated = len(items) > ctx.SWITCH_ITEM_LIMIT
    if truncated:
        items = items[: ctx.SWITCH_ITEM_LIMIT]
        if fid not in {item["file_id"] for item in items}:
            height, quality = ctx._switch_quality(member_docs[fid])
            items[-1] = ctx._switch_item(fid, member_docs[fid], quality)
    for item in items:
        item["current"] = item["file_id"] == fid
    group_info["truncated"] = truncated
    return {"group": group_info, "items": items}


async def api_file_switches(ctx, req):
    def respond(data, status=200):
        return web.json_response(
            data, status=status, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"}
        )

    role, _ = await ctx.get_user_role(req)
    if not role:
        return respond({"error": "Unauthorized Web Access!"}, status=403)
    fid = str(req.query.get("file_id") or "").strip()
    if not fid or len(fid) > 200:
        return respond({"error": "Enter a valid file."}, status=400)
    try:
        result = await ctx._switches_for(fid, admin=role == "admin")
    except Exception:
        ctx.logger.warning("in-player switch lookup failed", exc_info=True)
        return respond({"error": "Could not load other versions. Please try again."}, status=503)
    return respond(result or {"group": None, "items": []})


async def api_watch_switch(ctx, req):
    def respond(data, status=200):
        return web.json_response(
            data, status=status, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"}
        )

    try:
        data = await req.json()
    except Exception:
        return respond({"error": "Invalid request."}, status=400)
    try:
        mid = int(data.get("mid"))
    except (TypeError, ValueError):
        return respond({"error": "Invalid message id."}, status=400)
    e = data.get("e")
    s = data.get("s")
    target_fid = str(data.get("file_id") or "").strip()
    if not target_fid or len(target_fid) > 200:
        return respond({"error": "Enter a valid file."}, status=400)
    if not ctx.verify(mid, e, s):
        return respond({"error": "Watch link expired or invalid."}, status=403)
    try:
        info = await ctx.get_media_info(mid)
        raw_fid = getattr(info, "file_id", None) if info else None
        origin_fid = ctx.unpack_new_file_id(raw_fid) if raw_fid else None
        if not origin_fid:
            return respond({"error": "Original file not found."}, status=404)
        switches = await ctx._switches_for(origin_fid)
        if not switches:
            return respond({"error": "No versions available for this file."}, status=404)
        allowed = {origin_fid}
        for item in switches.get("items") or []:
            if item.get("file_id"):
                allowed.add(item["file_id"])
        for ep in switches.get("episodes") or []:
            for item in ep.get("items") or []:
                if item.get("file_id"):
                    allowed.add(item["file_id"])
        if target_fid not in allowed:
            return respond({"error": "Requested file is not part of this group."}, status=403)
        url = await ctx._tunnel_stream(target_fid, "inline")
        return respond({"url": url})
    except Exception as exc:
        ctx.logger.warning("watch page switch failed", exc_info=True)
        return respond({"error": str(exc) or "Could not switch version."}, status=503)


def stream_target_path(msg_id: int, mode: str) -> str:
    return f"/{'download' if mode in ('download', 'inline') else 'watch'}/{msg_id}"


async def _wait_for_telegram(ctx, timeout: float = 6.0):
    client = getattr(ctx.temp, "BOT", None)
    if client is not None:
        return client
    deadline = time.monotonic() + max(0.0, timeout)
    while time.monotonic() < deadline:
        await asyncio.sleep(0.25)
        client = getattr(ctx.temp, "BOT", None)
        if client is not None:
            return client
    return None


async def _stream_reference(ctx, fid):
    # Playback needs no captions, thumbnails or cross-collection copy inventory.
    for name in ("master", "primary", "cloud", "archive"):
        collection = ctx.FILE_COLLECTIONS.get(name)
        if collection is None:
            continue
        try:
            row = await collection.find_one({"_id": fid}, {"file_ref": 1})
        except Exception:
            ctx.logger.warning("Stream reference lookup failed in %s", name, exc_info=True)
            continue
        if row:
            return row.get("file_ref") or fid
    return fid


async def _prepare_stream(ctx, client, fid, count_play):
    msg = await client.send_cached_media(chat_id=ctx.BIN_CHANNEL, file_id=fid)
    ctx.prime_media_info(msg, warm=True)
    cleanup = ctx.db.add_to_delete_queue(ctx.BIN_CHANNEL, msg.id, ctx.STREAM_TTL)
    if count_play:
        await asyncio.gather(cleanup, ctx.db.track_video_play())
    else:
        await cleanup
    return msg


async def _tunnel_stream(ctx, fid: str, mode: str, *, resolve: bool = True) -> str:
    if await ctx._wait_for_telegram(6.0) is None:
        raise RuntimeError("Telegram client is still connecting. Please retry in a few seconds.")
    if not isinstance(fid, str) or not fid:
        raise ValueError("Invalid file identifier")
    client = ctx.temp.BOT
    if resolve:
        fid = await ctx._stream_reference(fid)
    key = (client, ctx.BIN_CHANNEL, fid)
    # Reopening a normal inline stream must not extend its original expiry.
    reusable = resolve and mode == "inline"
    if reusable:
        cached = ctx._recent_inline.get(key)
        if cached and cached[0] > time.monotonic():
            await ctx.db.track_video_play()
            return cached[1]
    count_play = mode in ("watch", "inline")
    task, owner = ctx.shared_task(ctx._stream_jobs, key, ctx._prepare_stream, client, fid, count_play)
    msg = await asyncio.shield(task)
    if count_play and not owner:
        await ctx.db.track_video_play()
    inline = "&inline=1" if mode == "inline" else ""
    url = f"{ctx.stream_target_path(msg.id, mode)}?{ctx.sign_params(msg.id, ctx.STREAM_TTL)}{inline}"
    if reusable:
        ctx._recent_inline[key] = (time.monotonic() + min(120, ctx.STREAM_TTL // 2), url)
    return url


async def setup_stream(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if not role:
        return web.Response(text="❌ Unauthorized Access Denied!", status=403)
    fid = req.query.get("file_id")
    mode = req.query.get("mode", "watch")
    if not fid:
        return web.Response(text="❌ Missing file_id!", status=400)
    try:
        return web.HTTPFound(await ctx._tunnel_stream(fid, mode))
    except Exception as e:
        ctx.logger.warning(f"setup_stream failed for {fid}: {e}")
        msg = (
            str(e) if "still connecting" in str(e).lower() else "Could not prepare stream. Please try again."
        )
        return web.Response(text=f"❌ {msg}", status=500)


async def setup_stream_post(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if not role:
        return web.json_response({"error": "Unauthorized Web Access!"}, status=403, dumps=ctx.fast_json)
    try:
        data = await req.json()
        fid = data.get("file_id")
        mode = data.get("mode", "watch")
    except Exception:
        fid = req.query.get("file_id")
        mode = req.query.get("mode", "watch")
    if not fid:
        return web.json_response({"error": "Missing file_id!"}, status=400, dumps=ctx.fast_json)
    try:
        return web.json_response({"url": await ctx._tunnel_stream(fid, mode)}, dumps=ctx.fast_json)
    except Exception as e:
        ctx.logger.warning(f"setup_stream_post failed for {fid}: {e}")
        msg = (
            str(e) if "still connecting" in str(e).lower() else "Could not prepare stream. Please try again."
        )
        return web.json_response({"error": msg}, status=500, dumps=ctx.fast_json)
