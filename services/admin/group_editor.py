"""Group editor operations. Context supplies runtime dependencies."""

import re
import time
import hmac
import hashlib
import uuid
from aiohttp import web


async def api_group_list(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response(
            {"error": "Core Admin Authorization Required!"}, status=403, dumps=ctx.fast_json
        )
    q = req.query.get("q", "").strip().lstrip("#").strip()
    exact = await ctx.groups.find_one({"_id": q}) if q.isdigit() else None
    if not q:
        flt = {}
    elif q.isdigit():
        flt = {"_id": {"$ne": q}, "name": {"$regex": re.escape(q), "$options": "i"}}
    else:
        flt = {"name": {"$regex": re.escape(q), "$options": "i"}}

    def summary(g):
        return {
            "id": str(g["_id"]),
            "num": g.get("num", ""),
            "name": ctx._display_group_name(g),
            "group_type": ctx.group_type(g),
            "count": len(g.get("file_ids", [])),
        }

    out = [summary(exact)] if exact else []
    async for g in ctx.groups.find(flt).sort("updated_at", -1).limit(25 - len(out)):
        out.append(summary(g))
    return web.json_response({"groups": out}, dumps=ctx.fast_json)


def _group_preview_signature(ctx, group):
    def pairs(key, value_key):
        return [
            [str(item.get("id") or ""), str(item.get(value_key) or "")]
            for item in (group.get(key) or [])
            if isinstance(item, dict)
        ]

    visible = {
        "id": str(group["_id"]),
        "num": str(group.get("num") or group["_id"]),
        "name": str(group.get("name") or ""),
        "type": ctx.group_type(group),
        "instance_id": str(group.get("instance_id") or ""),
        "file_ids": [str(fid) for fid in (group.get("file_ids") or [])],
        "files": pairs("files", "name"),
        "episode_keys": pairs("files", "episode_key"),
        "episode_order": [str(fid) for fid in (group.get("episode_order") or [])],
        "episode_labels": pairs("episode_labels", "label"),
        "quality_labels": pairs("quality_labels", "label"),
        "thumb_url": str(group.get("thumb_url") or ""),
        "thumb_fid": str(group.get("thumb_fid") or ""),
        "thumb_col": str(group.get("thumb_col") or ""),
        "thumb_revision": str(group.get("thumb_revision") or ""),
        "created_at": str(group.get("created_at") or ""),
    }
    return hashlib.sha256(ctx.fast_json(visible).encode("utf-8")).hexdigest()


def _target_changed_response(ctx):
    return web.json_response(
        {"error": "Target group changed. Please review it again.", "code": "target_changed"},
        status=409,
        dumps=ctx.fast_json,
    )


def _check_group_preview(ctx, data, group):
    if "expected_target" not in data:
        return None
    expected = data["expected_target"]
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        return web.json_response(
            {"error": "Invalid target preview. Please look up the group again."},
            status=400,
            dumps=ctx.fast_json,
        )
    if not hmac.compare_digest(expected, ctx._group_preview_signature(group)):
        return ctx._target_changed_response()
    return None


def _preview_write_filter(group, require_preview):
    flt = {"_id": group["_id"]}
    if require_preview:
        for key in (
            "num",
            "name",
            "group_type",
            "instance_id",
            "file_ids",
            "files",
            "episode_order",
            "episode_labels",
            "quality_labels",
            "episode_meta",
            "thumb_url",
            "thumb_fid",
            "thumb_col",
            "thumb_revision",
            "created_at",
        ):
            flt[key] = {"$eq": group[key]} if key in group else {"$exists": False}
    return flt


async def _episode_rows(ctx, group):
    names = {
        entry["id"]: entry.get("name")
        for entry in group.get("files") or []
        if isinstance(entry, dict) and entry.get("id")
    }
    ids = group.get("file_ids") or []
    missing = [fid for fid in ids if not names.get(fid)]
    if missing:
        names.update({d["_id"]: d.get("file_name") for d in await ctx.get_files_by_ids(missing)})
    return ctx.order_series([{"file_id": fid, "name": names.get(fid)} for fid in ids], group)


async def _episode_choices(ctx, group):
    rows = await ctx._episode_rows(group)
    choices = {}
    for row in rows:
        key = row["episode_detected_label"]
        if not key:
            continue
        option = choices.setdefault(key, {"key": key, "label": key, "count": 0})
        option["count"] += 1
        if row["episode_custom_label"] and option["label"] == key:
            option["label"] = row["episode_custom_label"]
    return list(choices.values())


async def api_group_preview(ctx, req):
    def respond(data, status=200):
        return web.json_response(
            data, status=status, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"}
        )

    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return respond({"error": "Core Admin Authorization Required!"}, status=403)
    gid = req.query.get("id", "").strip()
    if gid.startswith("#"):
        gid = gid[1:].strip()
    if not re.fullmatch(r"[0-9]{1,64}", gid):
        return respond({"error": "Enter a valid group number."}, status=400)
    try:
        g = await ctx.groups.find_one({"_id": gid})
        if not g:
            return respond({"error": f"Group #{gid} was not found."}, status=404)

        members = list(g.get("file_ids") or [])
        member_set = set(members)
        ordered = (
            [fid for fid in (g.get("episode_order") or []) if fid in member_set]
            if ctx.group_type(g) == "series"
            else []
        )
        ordered = list(dict.fromkeys(ordered + members))
        sample = ordered[:5]
        docs = await ctx.library_db.lookup_file_documents(
            sample,
            ctx.FILE_COLLECTIONS,
            {"file_name": 1, "meta": 1, "quality_override": 1, "thumb_url": 1, "thumb_revision": 1},
        )

        labels = {
            item.get("id"): str(item.get("label") or "")
            for item in (g.get("episode_labels") or [])
            if isinstance(item, dict) and item.get("id")
        }
        quality_labels = ctx._quality_labels(g)
        preview_members = []
        for fid in sample:
            doc = docs.get(fid, {})
            source = doc.get("source_col", "")
            name = str(doc.get("file_name") or "")
            label = (
                labels.get(fid, "")
                if ctx.group_type(g) == "series"
                else quality_labels.get(fid)
                or ctx._quality_description(doc.get("quality_override"), ctx.doc_resolution_text(doc), name)[
                    0
                ]
            )
            preview_members.append(
                {"name": name or "File unavailable", "label": label, "source": source, "available": bool(doc)}
            )

        cover, cover_label = "", ""
        custom = str(g.get("thumb_url") or "").startswith("TG_ID:")
        if custom or (g.get("thumb_fid") in member_set and g.get("thumb_col") in ctx.FILE_COLLECTIONS):
            cover = ctx.group_cover(g, custom=custom)
            cover_label = "Group cover"
        else:
            for fid in sample:
                if fid in docs:
                    cover = ctx.file_thumbnail(docs[fid])
                    cover_label = "Sample file"
                    break
        result = {
            "id": gid,
            "num": g.get("num") or gid,
            "name": ctx._display_group_name(g),
            "group_type": ctx.group_type(g),
            "count": len(members),
            "files": preview_members,
            "more": max(0, len(members) - len(sample)),
            "cover": cover,
            "cover_label": cover_label,
            "signature": ctx._group_preview_signature(g),
        }
        if ctx.group_type(g) == "series":
            result["episodes"] = await ctx._episode_choices(g)
        return respond({"group": result})
    except Exception as exc:
        ctx.logger.warning(f"group preview failed: {exc}")
        return respond({"error": "Could not load group information. Please try again."}, status=503)


def _clean_group_tags(data):
    a = c = None
    if "actors" in data:
        raw_list = data.get("actors")
        if not isinstance(raw_list, list):
            raise ValueError("Actors list must be a list of names.")
        a = list(dict.fromkeys(str(x).strip()[:120] for x in raw_list if str(x or "").strip()))[:50]
    if "caption" in data:
        c = str(data.get("caption") or "").strip()[:500]
    return a, c


async def _check_episode_add(ctx, target, items, episode):
    if not target or ctx.group_type(target) != "series" or not isinstance(episode, dict) or len(items) != 1:
        return "Select one file and a saved series."
    fid, name = items[0]
    members = target.get("file_ids") or []
    if fid not in members and len(members) >= ctx.AUTO_SERIES_MAX:
        return "Series is full."
    key = episode.get("key")
    exists = any(option["key"] == key for option in await ctx._episode_choices(target))
    if episode.get("create") is True:
        if (
            not isinstance(key, str)
            or not re.fullmatch(r"(?:S[0-9]{2})?E(?:[0-9]{2}|[1-9][0-9]{2})", key)
            or key.endswith("E00")
        ):
            return "Enter a valid episode number (1–999)."
        if exists:
            return "Episode already exists. Select it from the list."
    elif not exists:
        return "Episode changed. Refresh the series."
    if ctx.ambiguous_episode(name):
        return "A multi-episode file cannot be assigned to a single episode."
    if fid in members and (ctx.episode_assignments(target).get(fid) or ctx.episode_identity(name)) == key:
        return "File is already in this episode."
    return None


def _group_cover_fields(ctx, data, members):
    fields = {}
    if "thumb_file_id" in data:
        fid = str(data.get("thumb_file_id") or "").strip()
        col = str(data.get("thumb_col") or "").strip().lower()
        if fid and (col not in ctx.FILE_COLLECTIONS or fid not in members):
            raise ValueError("Thumbnail must be a file in this group and in a file collection.")
        fields.update(thumb_fid=fid, thumb_col=col if fid else "")
    if data.get("clear_custom"):
        fields["thumb_url"] = ""
    if fields:
        fields["thumb_revision"] = uuid.uuid4().hex
    return fields


async def api_group_save(ctx, req):
    data, err = await ctx._admin_json(req)
    if err:
        return err
    try:
        supplied = data.get("items", [])
        if not isinstance(supplied, list) or any(not isinstance(x, dict) for x in supplied):
            return web.json_response({"error": "Invalid file selection."}, status=400, dumps=ctx.fast_json)
        file_ids = list(dict.fromkeys(str(x.get("id") or "").strip() for x in supplied if x.get("id")))
        gid = str(data.get("group_id") or "").strip()
        name = str(data.get("name") or "").strip()[:200]
        requested_type = data.get("group_type", "quality")
        if not isinstance(requested_type, str) or requested_type not in ctx.GROUP_TYPES:
            return web.json_response({"error": "Choose quality or series."}, status=400, dumps=ctx.fast_json)
        if not file_ids:
            return web.json_response({"error": "Select a file."}, status=400, dumps=ctx.fast_json)

        target = await ctx.groups.find_one({"_id": gid}) if gid else None
        if gid and not target:
            return web.json_response({"error": "Group not found."}, status=404, dumps=ctx.fast_json)
        if target:
            preview_error = ctx._check_group_preview(data, target)
            if preview_error is not None:
                return preview_error
        if not gid and not name:
            return web.json_response({"error": "Enter a group name."}, status=400, dumps=ctx.fast_json)
        if not gid and len(file_ids) < 2:
            return web.json_response(
                {"error": "A group needs at least 2 distinct files."}, status=400, dumps=ctx.fast_json
            )
        try:
            clean_actors, clean_caption = ctx._clean_group_tags(data)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400, dumps=ctx.fast_json)
        docs = await ctx.get_files_by_ids(file_ids)
        by_id = {d["_id"]: d for d in docs}
        if any(fid not in by_id for fid in file_ids):
            return web.json_response(
                {"error": "Some selected files no longer exist. Refresh and try again."},
                status=400,
                dumps=ctx.fast_json,
            )
        items = [(fid, str(by_id[fid].get("file_name") or "")) for fid in file_ids]
        episode = data.get("episode")
        if "episode" in data:
            problem = await ctx._check_episode_add(target, items, episode)
            if problem:
                return web.json_response({"error": problem}, status=409, dumps=ctx.fast_json)
        auto_keys = sorted(set().union(*(ctx._file_auto_keys(name) for _, name in items)))
        try:
            cover = ctx._group_cover_fields(data, set(file_ids).union((target or {}).get("file_ids") or []))
            episode_data = ctx._episode_updates(data, file_ids) if not target else {}
            if not target:
                episode_data.update(ctx._quality_updates(data, file_ids))
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400, dumps=ctx.fast_json)
        now = int(time.time())

        if target:
            saved_type = ctx.group_type(target)
            num, name = target.get("num") or gid, target.get("name", "")
            fresh = [(i, n) for i, n in items if i not in (target.get("file_ids") or [])]
            add = {"file_ids": {"$each": file_ids}}
            if fresh:
                add["files"] = {"$each": [{"id": i, "name": n} for i, n in fresh]}
            if auto_keys:
                add["auto_keys"] = {"$each": auto_keys}
            changes = {"updated_at": now, "scanned_at": 0, "manual_edit": True, **cover}
            if episode and episode.get("create") and target.get("episode_order"):
                # Insert a missing episode without reordering the admin's other entries.
                rank = ctx.episode_sort_key(episode["key"])

                ordered = [r for r in await ctx._episode_rows(target) if r["file_id"] != file_ids[0]]
                pos = next(
                    (
                        i
                        for i, r in enumerate(ordered)
                        if r["episode_detected_label"]
                        and ctx.episode_sort_key(r["episode_detected_label"]) > rank
                    ),
                    len(ordered),
                )
                changes["episode_order"] = [r["file_id"] for r in ordered]
                changes["episode_order"].insert(pos, file_ids[0])
            if episode and not fresh:
                fid, filename = items[0]
                files = [entry for entry in target.get("files") or [] if entry.get("id") != fid]
                files.append({"id": fid, "name": filename, "episode_key": episode["key"]})
                result = await ctx.groups.update_one(
                    ctx._preview_write_filter(target, True),
                    {"$set": {**changes, "files": files}, "$pull": {"episode_labels": {"id": fid}}},
                )
                if not result.matched_count:
                    return ctx._target_changed_response()
                ctx._invalidate_search_caches()
                return web.json_response(
                    {
                        "success": True,
                        "group_id": gid,
                        "num": num,
                        "group_name": name,
                        "group_type": saved_type,
                    },
                    dumps=ctx.fast_json,
                )
            if episode:
                add["files"]["$each"][0]["episode_key"] = episode["key"]
            result = await ctx.groups.update_one(
                ctx._preview_write_filter(target, bool(episode) or "expected_target" in data),
                {"$addToSet": add, "$set": changes, "$pull": {"excluded": {"$in": file_ids}}},
            )
            if not result.matched_count:
                return ctx._target_changed_response()
        else:
            num = await ctx._next_group_num()
            gid = str(num)
            saved_type = requested_type
            members = [{"id": i, "name": n} for i, n in items]
            if saved_type == "series" and episode_data.get("episode_labels"):
                members = ctx.assign_episode_labels(
                    {"file_ids": file_ids, "files": members}, episode_data["episode_labels"]
                )
            await ctx.groups.insert_one(
                {
                    "_id": gid,
                    "num": num,
                    "name": name,
                    "instance_id": uuid.uuid4().hex,
                    "file_ids": file_ids,
                    "actors": clean_actors or [],
                    "caption": clean_caption or "",
                    "files": members,
                    "auto_keys": auto_keys,
                    "excluded": [],
                    "group_type": saved_type,
                    **episode_data,
                    "thumb_fid": "",
                    "thumb_col": "",
                    "thumb_url": "",
                    "scanned_at": 0,
                    "created_at": now,
                    "updated_at": now,
                    "manual_edit": True,
                    **cover,
                }
            )

        if cover:
            ctx.thumb_cache.pop(f"g:{gid}", None)
        other = {"_id": {"$ne": gid}, "file_ids": {"$in": file_ids}}
        affected = [str(group["_id"]) async for group in ctx.groups.find(other, {"_id": 1})]
        await ctx.groups.update_many(
            other,
            {
                "$pull": {
                    "file_ids": {"$in": file_ids},
                    "files": {"id": {"$in": file_ids}},
                    "episode_order": {"$in": file_ids},
                    "episode_labels": {"id": {"$in": file_ids}},
                    "quality_labels": {"id": {"$in": file_ids}},
                },
                "$addToSet": {"excluded": {"$each": file_ids}},
                "$set": {"updated_at": now},
            },
        )
        await ctx.groups.update_many(
            {"_id": {"$ne": gid}, "thumb_fid": {"$in": file_ids}},
            {"$set": {"thumb_fid": "", "thumb_col": ""}},
        )
        try:
            await ctx._mark_files(file_ids, gid, strict=True)
        finally:
            if affected:
                await ctx._group_cleanup(dissolve_ids=affected, strict=True)
            else:
                ctx._invalidate_search_caches()
        return web.json_response(
            {"success": True, "group_id": gid, "num": num, "group_name": name, "group_type": saved_type},
            dumps=ctx.fast_json,
        )
    except Exception as e:
        ctx.logger.error(f"group save error: {e}")
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)


async def api_group_update(ctx, req):
    data, err = await ctx._admin_json(req)
    if err:
        return err
    try:
        gid = str(data.get("group_id") or "").strip()
        g = await ctx.groups.find_one({"_id": gid})
        if not g:
            return web.json_response({"error": "Group not found."}, status=404, dumps=ctx.fast_json)
        if "rename_episode" in data:
            change = data["rename_episode"]
            if ctx.group_type(g) != "series" or not isinstance(change, dict) or not change.get("key"):
                return web.json_response({"error": "Select a series episode."}, status=400)
            ids = [
                r["file_id"]
                for r in await ctx._episode_rows(g)
                if r["episode_detected_label"] == change["key"]
            ]
            if not ids:
                return ctx._target_changed_response()
            labels = [entry for entry in g.get("episode_labels") or [] if entry["id"] not in ids]
            labels.extend({"id": fid, "label": change.get("label")} for fid in ids)
            try:
                fields = ctx._episode_updates({"episode_labels": labels}, g["file_ids"])
                fields.update(ctx._quality_updates(change, ids, g))
            except ValueError as exc:
                return web.json_response({"error": str(exc)}, status=400)
            fields["files"] = ctx.assign_episode_labels(
                g, fields["episode_labels"], pin=dict.fromkeys(ids, change["key"])
            )
            meta = ctx._episode_meta(g, change["key"])
            try:
                actors_list, caption = ctx._clean_group_tags(change)
            except ValueError as exc:
                return web.json_response({"error": str(exc)}, status=400)
            if actors_list is not None:
                meta["actors"] = actors_list
            if caption is not None:
                meta["caption"] = caption
            if "thumb_file_id" in change:
                cover = change["thumb_file_id"]
                if cover != "" and cover not in ids:
                    return web.json_response({"error": "Choose a file from this episode."}, status=400)
                meta.update(thumb_fid=cover, thumb_url="", thumb_revision=uuid.uuid4().hex)
            fields.update(
                updated_at=int(time.time()), manual_edit=True, episode_meta=ctx._with_episode_meta(g, meta)
            )
            result = await ctx.groups.update_one(ctx._preview_write_filter(g, True), {"$set": fields})
            if not result.matched_count:
                return ctx._target_changed_response()
            ctx._invalidate_search_caches()
            return web.json_response({"success": True})
        upd = {"updated_at": int(time.time())}
        try:
            upd.update(ctx._group_cover_fields(data, g.get("file_ids") or []))
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400, dumps=ctx.fast_json)
        if "group_type" in data:
            kind = data["group_type"]
            if not isinstance(kind, str) or kind not in ctx.GROUP_TYPES:
                return web.json_response(
                    {"error": "Choose quality or series."}, status=400, dumps=ctx.fast_json
                )
            upd["group_type"] = kind
            if kind != ctx.group_type(g):
                upd["scanned_at"] = 0
        try:
            upd.update(ctx._episode_updates(data, g.get("file_ids") or []))
            upd.update(ctx._quality_updates(data, g.get("file_ids") or [], g))
            if upd.get("group_type", ctx.group_type(g)) == "series" and "episode_labels" in upd:
                upd["files"] = ctx.assign_episode_labels(g, upd["episode_labels"])
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400, dumps=ctx.fast_json)
        if "name" in data:
            nm = str(data.get("name") or "").strip()[:200]
            if not nm:
                return web.json_response(
                    {"error": "Group name cannot be empty."}, status=400, dumps=ctx.fast_json
                )
            upd["name"] = nm
        if "actors" in data or "caption" in data:
            try:
                clean_actors, clean_caption = ctx._clean_group_tags(data)
            except ValueError as exc:
                return web.json_response({"error": str(exc)}, status=400, dumps=ctx.fast_json)
            if clean_actors is not None:
                upd["actors"] = clean_actors
            if clean_caption is not None:
                upd["caption"] = clean_caption
        if data.get("clear_custom"):
            ctx.thumb_cache.pop(f"g:{gid}", None)
        upd["manual_edit"] = True
        result = await ctx.groups.update_one(ctx._preview_write_filter(g, "files" in upd), {"$set": upd})
        if not result.matched_count:
            return ctx._target_changed_response()
        await ctx._group_cleanup()
        return web.json_response({"success": True}, dumps=ctx.fast_json)
    except Exception as e:
        ctx.logger.error(f"group update error: {e}")
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)


async def api_actor_suggest(ctx, req):
    role, _ = await ctx.get_user_role(req)
    if role != "admin":
        return web.json_response({"error": "Admin only."}, status=403, dumps=ctx.fast_json)
    q = str(req.rel_url.query.get("q") or "").strip()
    if not q:
        return web.json_response({"items": []}, dumps=ctx.fast_json)
    try:
        regex = ctx._build_regex(q)
        if not regex:
            return web.json_response({"items": []}, dumps=ctx.fast_json)
        cur = ctx.actors.find({"$or": [{"name": regex}, {"tags": regex}]}, {"name": 1}).limit(8)
        docs = await cur.to_list(length=8)
        items = [{"name": str(d.get("name") or "")} for d in docs if d.get("name")]
        return web.json_response({"items": items}, dumps=ctx.fast_json)
    except Exception as e:
        ctx.logger.error(f"actor_suggest error: {e}")
        return web.json_response({"items": []}, dumps=ctx.fast_json)


async def api_group_remove_file(ctx, req):
    data, err = await ctx._admin_json(req)
    if err:
        return err
    try:
        gid = str(data.get("group_id") or "").strip()
        fid = str(data.get("file_id") or "").strip()
        if not gid or not fid:
            return web.json_response({"error": "Missing inputs!"}, status=400, dumps=ctx.fast_json)
        g = await ctx.groups.find_one({"_id": gid})
        if not g:
            return web.json_response({"error": "Group not found."}, status=404, dumps=ctx.fast_json)
        if fid not in (g.get("file_ids") or []):
            return web.json_response({"error": "File is not in this group."}, status=400, dumps=ctx.fast_json)
        upd = {
            "$pull": {
                "file_ids": fid,
                "files": {"id": fid},
                "episode_order": fid,
                "episode_labels": {"id": fid},
                "quality_labels": {"id": fid},
            },
            "$addToSet": {"excluded": fid},
            "$set": {"updated_at": int(time.time())},
        }
        if g.get("thumb_fid") == fid:
            upd["$set"].update({"thumb_fid": "", "thumb_col": ""})
        await ctx._mark_files([fid], "", expected_gid=gid, suppress_auto=True, strict=True)
        result = await ctx.groups.update_one({"_id": gid, "file_ids": fid}, upd)
        if not result.matched_count:
            ctx._invalidate_search_caches()
            return ctx._target_changed_response()
        await ctx._group_cleanup(dissolve_ids=[gid], strict=True)
        return web.json_response(
            {"success": True, "group_deleted": not bool(await ctx.groups.find_one({"_id": gid}, {"_id": 1}))},
            dumps=ctx.fast_json,
        )
    except Exception as e:
        ctx.logger.error(f"group remove error: {e}")
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)


async def api_group_delete(ctx, req):
    data, err = await ctx._admin_json(req)
    if err:
        return err
    try:
        gid = str(data.get("group_id") or "").strip()
        async with ctx._AUTO_GROUP_LOCK:
            old = await ctx.groups.find_one({"_id": gid}, {"file_ids": 1})
            if not old:
                return web.json_response({"error": "Group not found."}, status=404, dumps=ctx.fast_json)
            await ctx._mark_files(
                old.get("file_ids", []), "", expected_gid=gid, suppress_auto=True, strict=True
            )
            await ctx.groups.delete_one({"_id": gid})
        ctx.thumb_cache.pop(f"g:{gid}", None)
        await ctx._group_cleanup()
        return web.json_response({"success": True}, dumps=ctx.fast_json)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)


async def api_group_merge(ctx, req):
    data, err = await ctx._admin_json(req)
    if err:
        return err
    try:
        src_id = str(data.get("source") or "").strip()
        tgt_id = str(data.get("target") or "").strip().lstrip("#")
        if not src_id or not tgt_id:
            return web.json_response({"error": "Enter a group number."}, status=400, dumps=ctx.fast_json)
        if src_id == tgt_id:
            return web.json_response(
                {"error": "A group cannot be merged with itself."}, status=400, dumps=ctx.fast_json
            )
        src = await ctx.groups.find_one({"_id": src_id})
        tgt = await ctx.groups.find_one({"_id": tgt_id})
        if not src:
            return web.json_response({"error": "Source group not found."}, status=404, dumps=ctx.fast_json)
        if not tgt:
            return web.json_response(
                {"error": f"Group #{tgt_id} not found."}, status=404, dumps=ctx.fast_json
            )
        preview_error = ctx._check_group_preview(data, tgt)
        if preview_error is not None:
            return preview_error
        add = {"file_ids": {"$each": src.get("file_ids", [])}}
        if src.get("files"):
            add["files"] = {"$each": src["files"]}
        if src.get("auto_keys"):
            add["auto_keys"] = {"$each": src["auto_keys"]}
        if src.get("excluded"):
            add["excluded"] = {"$each": src["excluded"]}
        updates = {"updated_at": int(time.time()), "scanned_at": 0}
        if src.get("quality_labels"):
            labels = {}
            for group in (tgt, src):
                members = set(group.get("file_ids") or [])
                for item in group.get("quality_labels") or []:
                    if not isinstance(item, dict):
                        continue
                    fid, label = item.get("id"), item.get("label")
                    if (
                        isinstance(fid, str)
                        and fid in members
                        and isinstance(label, str)
                        and 0 < len(label.strip()) <= 32
                    ):
                        labels.setdefault(fid, label.strip())
            updates["quality_labels"] = [{"id": k, "label": v} for k, v in labels.items()]
        if ctx.group_type(tgt) == "series":
            if tgt.get("episode_order") or src.get("episode_order"):

                def complete_order(group):
                    saved = group.get("episode_order") or []
                    seen = set(saved)
                    return saved + [i for i in group.get("file_ids") or [] if i not in seen]

                updates["episode_order"] = list(dict.fromkeys(complete_order(tgt) + complete_order(src)))
            labels = {x.get("id"): x for x in (tgt.get("episode_labels") or []) if isinstance(x, dict)}
            for item in src.get("episode_labels") or []:
                if isinstance(item, dict) and item.get("id") not in labels:
                    labels[item.get("id")] = item
            if labels:
                updates["episode_labels"] = list(labels.values())
        result = await ctx.groups.update_one(
            ctx._preview_write_filter(tgt, "expected_target" in data), {"$addToSet": add, "$set": updates}
        )
        if not result.matched_count:
            return ctx._target_changed_response()
        await ctx.groups.update_one(
            {"_id": tgt_id}, {"$pull": {"excluded": {"$in": src.get("file_ids", [])}}}
        )
        await ctx.groups.delete_one({"_id": src_id})
        try:
            await ctx._mark_files(src.get("file_ids", []), tgt_id, strict=True)
        finally:
            ctx.thumb_cache.pop(f"g:{src_id}", None)
            await ctx._group_cleanup()
        return web.json_response(
            {
                "success": True,
                "num": tgt.get("num", ""),
                "group_name": tgt.get("name", ""),
                "group_type": ctx.group_type(tgt),
            },
            dumps=ctx.fast_json,
        )
    except Exception as e:
        ctx.logger.error(f"group merge error: {e}")
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)
