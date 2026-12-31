"""Actors operations. Context supplies runtime dependencies."""

from aiohttp import web
from bson.objectid import ObjectId


async def api_create_actor(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    try:
        reader = await req.multipart()
        name, bio, tags_raw, image_bytes, category = None, None, "", None, "actor"
        insta, yt, twitter = "", "", ""
        links_present, labels, urls = False, [], []
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "name":
                name = (await part.read()).decode().strip()
            elif part.name == "bio":
                bio = (await part.read()).decode().strip()
            elif part.name == "tags":
                tags_raw = (await part.read()).decode().strip()
            elif part.name == "category":
                category = (await part.read()).decode().strip()
            elif part.name == "insta":
                insta = ctx._clean_link((await part.read()).decode())
            elif part.name == "yt":
                yt = ctx._clean_link((await part.read()).decode())
            elif part.name == "twitter":
                twitter = ctx._clean_link((await part.read()).decode())
            elif part.name == "links_present":
                links_present = True
            elif part.name == "link_label":
                labels.append((await part.read()).decode())
            elif part.name == "link_url":
                urls.append((await part.read()).decode())
            elif part.name == "photo":
                image_bytes = await part.read()

        if not name or not bio or not image_bytes:
            return ctx.catalog_form_result(
                req, "/admin/create_actor", "Name, biography and profile photo are required."
            )
        try:
            links = ctx._parse_profile_links(labels, urls) if links_present else None
        except ValueError as exc:
            return ctx.catalog_form_result(req, "/admin/create_actor", str(exc))

        with ctx.io.BytesIO(image_bytes) as img_buffer:
            img_buffer.name = f"{name.replace(' ', '_')}.jpg"
            msg = await ctx.temp.BOT.send_photo(chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=img_buffer)
        if not msg or not msg.photo:
            return ctx.catalog_form_result(
                req, "/admin/create_actor", "Profile photo upload failed. Please retry.", 500
            )

        tg_photo_id = (
            msg.photo.sizes[-1].file_id
            if hasattr(msg.photo, "sizes") and msg.photo.sizes
            else msg.photo.file_id
        )
        now_ts = int(ctx.time.time())
        profile = {
            "name": name,
            "bio": bio,
            "category": category,
            "tags": [t.strip() for t in tags_raw.split(",") if t.strip()],
            "photo_url": f"TG_ID:{tg_photo_id}",
            "is_actor_permanent": True,
            "photo_updated_at": now_ts,
            "photo_revision": ctx.uuid.uuid4().hex,
            "social_links": {"instagram": insta, "youtube": yt, "twitter": twitter},
            "gallery": [],
            "is_gallery_permanent": True,
            "created_at": now_ts,
        }
        if links is not None:
            profile["profile_links"] = links
        await ctx.actors.insert_one(profile)
        return ctx.catalog_form_result(req, "/actors?msg=Profile+created+successfully!")
    except Exception as e:
        return ctx.catalog_form_result(
            req, "/admin/create_actor", str(e) or "Could not create the profile.", 500
        )


async def api_actor_search_handler(ctx, req):
    role, tg_id = await ctx.get_auth(req)
    if not role:
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    if role == "admin" and req.query.get("fresh") == "1":
        ctx._invalidate_search_caches()

    actor_id, q_custom = req.query.get("id"), req.query.get("q", "").strip()
    off = req.query.get("offset", "0")
    col = req.query.get("col", "all").lower()
    mode = req.query.get("mode", ctx.DEFAULT_MEDIA_MODE).lower()
    want_group = req.query.get("group", "1") == "1"
    gf = req.query.get("gf", "all").lower()

    if not actor_id:
        return web.json_response(
            {"results": [], "next_offset": "", "is_admin": role == "admin"}, dumps=ctx.fast_json
        )
    if not ObjectId.is_valid(actor_id):
        return web.json_response({"error": "Invalid profile ID"}, status=400, dumps=ctx.fast_json)
    actor = await ctx.actors.find_one({"_id": ObjectId(actor_id)})
    if not actor:
        return web.json_response(
            {"results": [], "next_offset": "", "is_admin": role == "admin"}, dumps=ctx.fast_json
        )

    tags_list = actor.get("tags", [])
    search_query, final_tags = (q_custom, []) if q_custom else (tags_list[0] if tags_list else "", tags_list)
    if not search_query:
        return web.json_response(
            {"results": [], "next_offset": "", "is_admin": role == "admin"}, dumps=ctx.fast_json
        )

    try:
        results_list, next_offset = await ctx.actor_search_page(
            actor_id, search_query, final_tags, col, off, ctx.MAX_WEB_RESULTS, mode, gf, want_group
        )
    except ValueError:
        return web.json_response(
            {"error": "Invalid or expired pagination cursor. Start the search again."},
            status=400,
            dumps=ctx.fast_json,
        )
    except ctx._GroupCursorLimitError:
        return web.json_response(
            {"error": "Too many results to continue. Please narrow your search."},
            status=400,
            dumps=ctx.fast_json,
        )
    except ctx._GroupCursorStorageError:
        return web.json_response(
            {"error": "Pagination is temporarily unavailable. Please try again."},
            status=503,
            dumps=ctx.fast_json,
        )
    except Exception:
        return web.json_response(
            {"error": "Search is temporarily unavailable."}, status=503, dumps=ctx.fast_json
        )

    return web.json_response(
        {"results": results_list, "next_offset": next_offset, "is_admin": role == "admin"},
        dumps=ctx.fast_json,
    )


async def api_actor_update_profile(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    try:
        d = await req.post()
        actor_id, name, bio = d.get("actor_id"), d.get("name", "").strip(), d.get("bio", "").strip()
        category = d.get("category", "actor").strip()
        if not actor_id or not name or not bio:
            return ctx.catalog_form_result(req, "/actors", "Name and biography are required.")
        oid = ObjectId(actor_id)
        existing = await ctx.actors.find_one({"_id": oid})
        if not existing:
            return ctx.catalog_form_result(req, "/actors", "Profile not found.", 404)
        updates = {
            "name": name,
            "bio": bio,
            "category": category,
            "tags": [t.strip() for t in d.get("tags", "").strip().split(",") if t.strip()],
        }
        if "links_present" in d:
            try:
                updates["profile_links"] = ctx._parse_profile_links(
                    d.getall("link_label", []), d.getall("link_url", [])
                )
            except ValueError as exc:
                return ctx.catalog_form_result(req, f"/actor/{actor_id}", str(exc))
        else:
            fields = {"insta": "instagram", "yt": "youtube", "twitter": "twitter"}
            supplied = {key: d[field] for field, key in fields.items() if field in d}
            if supplied:
                legacy = dict(existing.get("social_links") or {})
                for key, value in supplied.items():
                    legacy[key] = ctx._clean_link(value)
                updates["social_links"] = legacy
                if isinstance(existing.get("profile_links"), list):
                    links = ctx._profile_links(existing)
                    for key, value in supplied.items():
                        label = ctx._LEGACY_LINK_LABELS[key]
                        links = [link for link in links if link["label"].casefold() != label.casefold()]
                        if ctx._clean_link(value):
                            links.append({"label": label, "url": ctx._clean_link(value)})
                    updates["profile_links"] = links
        result = await ctx.actors.update_one({"_id": oid}, {"$set": updates})
        if not result.matched_count:
            return ctx.catalog_form_result(req, "/actors", "Profile not found.", 404)
        return ctx.catalog_form_result(req, f"/actor/{actor_id}?msg=Profile+updated+successfully!")
    except Exception as e:
        return ctx.catalog_form_result(req, "/actors", str(e) or "Could not update the profile.", 500)


async def api_actor_update_avatar(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    try:
        data = await req.post()
        photo = data.get("photo")
        if not ObjectId.is_valid(data.get("actor_id")) or not isinstance(photo, web.FileField):
            return web.json_response({"success": False, "error": "Invalid assets data"}, status=400)
        image = photo.file.read()
        if not image:
            return web.json_response({"success": False, "error": "Empty photo"}, status=400)
        if not await ctx.actors.find_one({"_id": ObjectId(data["actor_id"])}, {"_id": 1}):
            return web.json_response({"success": False, "error": "Profile not found"}, status=404)
        with ctx.io.BytesIO(image) as img_buffer:
            img_buffer.name = f"avatar_{data.get('actor_id')}_{int(ctx.time.time())}.jpg"
            msg = await ctx.temp.BOT.send_photo(chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=img_buffer)

        if not msg or not msg.photo:
            return web.json_response(
                {"success": False, "error": "Telegram upload failed"}, dumps=ctx.fast_json
            )
        tg_photo_id = (
            msg.photo.sizes[-1].file_id
            if hasattr(msg.photo, "sizes") and msg.photo.sizes
            else msg.photo.file_id
        )

        revision, updated_at = ctx.uuid.uuid4().hex, int(ctx.time.time())
        result = await ctx.actors.update_one(
            {"_id": ObjectId(data.get("actor_id"))},
            {
                "$set": {
                    "photo_url": f"TG_ID:{tg_photo_id}",
                    "is_actor_permanent": True,
                    "photo_updated_at": updated_at,
                    "photo_revision": revision,
                }
            },
        )
        if not result.matched_count:
            return web.json_response(
                {"success": False, "error": "Profile not found"}, status=404, dumps=ctx.fast_json
            )
        return web.json_response(
            {"success": True, "photo_updated_at": updated_at, "photo_revision": revision}, dumps=ctx.fast_json
        )
    except Exception:
        return web.json_response({"success": False, "error": "Avatar update failed"}, status=500)


async def api_actor_gallery_upload(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    try:
        reader = await req.multipart()
        actor_id, image_bytes_list = None, []
        while True:
            part = await reader.next()
            if part is None:
                break
            if part.name == "actor_id":
                actor_id = (await part.read()).decode().strip()
            elif part.name == "gallery_img":
                image_bytes = await part.read()
                if image_bytes:
                    image_bytes_list.append(image_bytes)

        if not ObjectId.is_valid(actor_id) or not image_bytes_list:
            return web.HTTPFound("/actors?err=Assets reading packet failure")

        if not await ctx.actors.find_one({"_id": ObjectId(actor_id)}, {"_id": 1}):
            return web.HTTPFound("/actors?err=Profile+not+found")
        tg_photo_ids = []
        for image_number, image_bytes in enumerate(image_bytes_list, start=1):
            with ctx.io.BytesIO(image_bytes) as img_buffer:
                img_buffer.name = f"gallery_{actor_id}_{int(ctx.time.time())}_{image_number}.jpg"
                msg = await ctx.temp.BOT.send_photo(chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=img_buffer)

            if not msg or not msg.photo:
                return web.HTTPFound(
                    f"/actor/{actor_id}?err=Telegram Node Gallery Upload Failed ({image_number}/{len(image_bytes_list)})"
                )
            tg_photo_id = (
                msg.photo.sizes[-1].file_id
                if hasattr(msg.photo, "sizes") and msg.photo.sizes
                else msg.photo.file_id
            )
            value = f"TG_ID:{tg_photo_id}"
            result = await ctx.actors.update_one(
                {"_id": ObjectId(actor_id)},
                {
                    "$push": {"gallery": value},
                    "$set": {
                        "is_gallery_permanent": True,
                        "gallery_updated_at": int(ctx.time.time()),
                        "gallery_revision": ctx.uuid.uuid4().hex,
                    },
                },
            )
            if not result.matched_count:
                return web.HTTPFound("/actors?err=Profile+not+found")
            tg_photo_ids.append(value)
        return web.HTTPFound(
            f"/actor/{actor_id}?msg={len(tg_photo_ids)} portrait(s) uploaded successfully to star gallery!"
        )
    except Exception:
        return web.HTTPFound("/actors?err=Gallery+upload+interrupted")


async def api_actor_gallery_delete(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    try:
        body = await req.json()
        actor_id, index = body.get("actor_id"), body.get("index")
        if not actor_id or index is None:
            return web.json_response(
                {"success": False, "error": "Missing actor_id/index"}, dumps=ctx.fast_json
            )
        ok = await ctx.delete_gallery_image_by_index(actor_id, int(index))
        if not ok:
            return web.json_response(
                {"success": False, "error": "Profile or gallery changed. Refresh and try again."},
                dumps=ctx.fast_json,
            )
        return web.json_response({"success": True}, dumps=ctx.fast_json)
    except Exception as e:
        return web.json_response({"success": False, "error": str(e)}, dumps=ctx.fast_json)


async def api_actor_delete(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    if not req.query.get("id"):
        return web.json_response({"error": "Missing ID"}, status=400, dumps=ctx.fast_json)
    try:
        ok = await ctx.delete_actor_profile(req.query.get("id"))
        if not ok:
            return web.json_response({"error": "Actor not found"}, status=404, dumps=ctx.fast_json)
        return web.json_response({"success": True}, dumps=ctx.fast_json)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500, dumps=ctx.fast_json)
