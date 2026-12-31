"""Posts operations. Context supplies runtime dependencies."""

import asyncio
from aiohttp import web
from bson.objectid import ObjectId
from pymongo.errors import DuplicateKeyError


async def _post_group_snapshot(ctx, group):
    """Build the same editable snapshot for single and bulk post creation."""
    gid = str(group["_id"])
    ids = list(dict.fromkeys(str(fid) for fid in (group.get("file_ids") or []) if fid))
    if len(ids) > 1000:
        raise ValueError("This group has more than 1000 files; add files manually instead.")
    columns = ctx.search_api.FILE_COLLECTIONS
    # Post editors may use source copies absent from the visible Master library.
    sources = {name: columns[name] for name in sorted(columns, key=lambda name: name != "master")}
    docs = await ctx.lookup_file_documents(ids, sources)
    ctx.search_api.apply_group_quality_labels(group, docs)
    qualities = {fid: ctx.search_api._switch_quality(doc) for fid, doc in docs.items()}
    live = [
        {"file_id": fid, "name": str(docs[fid].get("file_name") or "Untitled file")}
        for fid in ids
        if fid in docs
    ]
    kind = ctx.group_type(group)
    if kind == "series":
        live = ctx.order_series(live, group)
    else:
        live.sort(key=lambda row: (qualities[row["file_id"]][0], row["name"].casefold()))
    files = []
    for row in live:
        _, quality = qualities[row["file_id"]]
        heading = (row.get("episode_label") or row["name"]) if kind == "series" else "Download Links"
        files.append(
            {
                "file_id": row["file_id"],
                "name": row["name"],
                "heading": heading,
                "label": quality or ("Play" if kind == "series" else row["name"]),
            }
        )
    cover = str(group.get("thumb_url") or "")
    if not ctx.post_image_src(cover):
        cover = ""
        selected_fid, selected_col = group.get("thumb_fid"), group.get("thumb_col")
        if selected_fid in docs and selected_col in columns:
            # Respect the selected collection: its poster can differ from Master.
            selected_doc = docs[selected_fid]
            if selected_doc["source_col"] != selected_col:
                selected_doc = await columns[selected_col].find_one(
                    {"_id": selected_fid}, {"thumb_url": 1, "thumb_revision": 1}
                )
            cover = ctx._post_file_cover(selected_doc, selected_col)
        if not cover and live:
            # Match the dashboard's representative: first series item or
            # highest-quality version. The thumbnail endpoint can warm it later.
            if kind == "series":
                choices = live
            else:
                known = [row for row in live if qualities[row["file_id"]][0] < 10**9]
                unknown = [row for row in live if qualities[row["file_id"]][0] >= 10**9]
                choices = list(reversed(known)) + unknown
            for row in choices:
                cover = ctx._post_file_cover(docs[row["file_id"]])
                if cover:
                    break
    return {
        "group": {
            "id": gid,
            "name": ctx.search_api._display_group_name(group, docs.values()),
            "type": kind,
            "cover": cover,
        },
        "videos": files,
        "missing": len(ids) - len(docs),
    }


async def api_post_group(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Admin only."}, status=403, dumps=ctx.fast_json)
    gid = str(req.query.get("id") or "").strip().lstrip("#")
    if not ctx.re.fullmatch(r"[0-9]{1,64}", gid):
        return web.json_response({"error": "Invalid group number."}, status=400, dumps=ctx.fast_json)
    try:
        group = await ctx.search_api.groups.find_one({"_id": gid})
        if not group:
            return web.json_response(
                {"error": "Group not found. Search again."}, status=404, dumps=ctx.fast_json
            )
        data = await ctx._post_group_snapshot(group)
        return web.json_response(data, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"})
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400, dumps=ctx.fast_json)
    except Exception:
        ctx.search_api.logger.exception("Could not prepare post group")
        return web.json_response(
            {"error": "Could not load the group. Please retry."}, status=503, dumps=ctx.fast_json
        )


def _group_post_id(ctx, gid):
    # The Mongo _id unique index makes simultaneous attempts and retries safe,
    # without depending on a separately-created index or a process-local lock.
    return ObjectId(ctx.hashlib.sha256(("group-post-v1:" + gid).encode()).digest()[:12])


async def api_bulk_post_groups(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Admin only."}, status=403, dumps=ctx.fast_json)
    after = str(req.query.get("after") or "")
    if after and not ctx.re.fullmatch(r"[0-9]{1,64}", after):
        return web.json_response({"error": "Invalid cursor."}, status=400, dumps=ctx.fast_json)
    try:
        flt = {"_id": {"$gt": after}} if after else {}
        groups = (
            await ctx.search_api.groups.find(flt)
            .sort("_id", 1)
            .limit(ctx.BULK_POST_PAGE_SIZE + 1)
            .to_list(length=ctx.BULK_POST_PAGE_SIZE + 1)
        )
        page = groups[: ctx.BULK_POST_PAGE_SIZE]
        ids = [ctx._group_post_id(str(group["_id"])) for group in page]
        existing = {
            p["_id"]: p async for p in ctx.posts_col.find({"_id": {"$in": ids}}, {"source_group_id": 1})
        }
        rows = []
        for group in page:
            gid = str(group["_id"])
            prior = existing.get(ctx._group_post_id(gid))
            rows.append(
                {
                    "id": gid,
                    "name": ctx.search_api._display_group_name(group),
                    "type": ctx.group_type(group),
                    "count": len(set(group.get("file_ids") or [])),
                    "signature": ctx.search_api._group_preview_signature(group),
                    "published": bool(prior and prior.get("source_group_id") == gid),
                    "conflict": bool(prior and prior.get("source_group_id") != gid),
                }
            )
        return web.json_response(
            {
                "groups": rows,
                "next": str(page[-1]["_id"]) if len(groups) > ctx.BULK_POST_PAGE_SIZE and page else "",
            },
            dumps=ctx.fast_json,
            headers={"Cache-Control": "no-store"},
        )
    except Exception:
        ctx.search_api.logger.exception("Could not list groups for bulk posts")
        return web.json_response(
            {"error": "Could not load groups. Please retry."}, status=503, dumps=ctx.fast_json
        )


async def api_bulk_post_publish(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Admin only."}, status=403, dumps=ctx.fast_json)
    try:
        data = await req.json()
        items = data.get("groups") if isinstance(data, dict) else None
        if not isinstance(items, list) or not 1 <= len(items) <= ctx.BULK_POST_LIMIT:
            raise ValueError("Select 1 to 25 groups per request.")
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("Invalid group details.")
            gid, title, signature = (item.get(k) for k in ("id", "title", "signature"))
            category, description = item.get("category", ""), item.get("description", "")
            if not isinstance(gid, str) or not ctx.re.fullmatch(r"[0-9]{1,64}", gid) or gid in seen:
                raise ValueError("Invalid or duplicate group number.")
            if not isinstance(title, str) or not title.strip() or len(title) > 250:
                raise ValueError("Every group needs a title (up to 250 characters).")
            if not isinstance(category, str) or (category and category not in ctx.POST_CATEGORIES):
                raise ValueError("Invalid category.")
            if not isinstance(description, str) or len(description) > 4000:
                raise ValueError("Invalid description.")
            if not isinstance(signature, str) or not ctx.re.fullmatch(r"[0-9a-f]{64}", signature):
                raise ValueError("Group review expired. Reload and review the group again.")
            seen.add(gid)
    except (ValueError, TypeError):
        return web.json_response(
            {"error": "Invalid selection. Check the selected groups and titles."},
            status=400,
            dumps=ctx.fast_json,
        )
    except Exception:
        return web.json_response({"error": "Invalid request."}, status=400, dumps=ctx.fast_json)

    async def publish_one(item):
        gid = item["id"]
        oid = ctx._group_post_id(gid)
        try:
            prior = await ctx.posts_col.find_one({"_id": oid}, {"source_group_id": 1})
            if prior:
                if prior.get("source_group_id") != gid:
                    raise ValueError("Post ID conflict. Create this post manually.")
                return {"id": gid, "status": "exists", "post_id": str(oid)}
            group = await ctx.search_api.groups.find_one({"_id": gid})
            if not group or ctx.search_api._group_preview_signature(group) != item["signature"]:
                raise ValueError("Group changed or was deleted. Reload and review it again.")
            snapshot = await ctx._post_group_snapshot(group)
            if snapshot["missing"] or not snapshot["videos"]:
                raise ValueError("Group has missing files or no available videos. Review it manually.")
            # Re-read before writing so a group edited during file lookup is not silently used.
            fresh = await ctx.search_api.groups.find_one({"_id": gid})
            if not fresh or ctx.search_api._group_preview_signature(fresh) != item["signature"]:
                raise ValueError("Group changed while loading. Reload and review it again.")
            post_data = {
                "_id": oid,
                "source_group_id": gid,
                "title": item["title"].strip(),
                "description": item.get("description", "").strip(),
                "category": item.get("category", ""),
                "cover_image": snapshot["group"]["cover"],
                "screenshots": [],
                "tags": [],
                "videos": [
                    {"file_id": v["file_id"], "heading": v["heading"], "custom_name": v["label"]}
                    for v in snapshot["videos"]
                ],
                "created_at": int(ctx.time.time()),
            }
            try:
                await ctx.posts_col.insert_one(post_data)
            except DuplicateKeyError:
                prior = await ctx.posts_col.find_one({"_id": oid}, {"source_group_id": 1})
                if not prior or prior.get("source_group_id") != gid:
                    raise ValueError("Post ID conflict. Create this post manually.")
                return {"id": gid, "status": "exists", "post_id": str(oid)}
            else:
                return {"id": gid, "status": "created", "post_id": str(oid)}
        except ValueError as exc:
            return {"id": gid, "status": "error", "error": str(exc)}
        except Exception:
            ctx.search_api.logger.exception("Could not create post for group %s", gid)
            return {"id": gid, "status": "error", "error": "Could not create post. Retry this group."}

    # Preserve review order and keep the pool available for interactive requests.
    results = []
    for start in range(0, len(items), 3):
        batch = items[start : start + 3]
        results.extend(await asyncio.gather(*(publish_one(item) for item in batch)))
    return web.json_response({"results": results}, dumps=ctx.fast_json, headers={"Cache-Control": "no-store"})


async def process_multipart_post(ctx, req, action="publish"):
    reader = await req.multipart()
    post_data = {
        "title": "",
        "description": "",
        "cover_image": "",
        "category": "Movies",
        "screenshots": [],
        "videos": [],
        "tags": [],
    }
    if action == "publish":
        post_data["created_at"] = int(ctx.time.time())

    screenshot_urls_raw = ""
    cover, screenshots = None, []
    uploaded_screenshots = []
    temp_v_ids, temp_v_headings, temp_v_names = [], [], []
    post_id = None

    while True:
        part = await reader.next()
        if part is None:
            break
        p_name = part.name

        if p_name == "post_id":
            post_id = (await part.read()).decode().strip()
        elif p_name == "title":
            post_data["title"] = (await part.read()).decode().strip()
        elif p_name == "description":
            post_data["description"] = (await part.read()).decode().strip()
        elif p_name == "category":
            post_data["category"] = (await part.read()).decode().strip()
        elif p_name == "tags":
            post_data["tags"] = [
                t.strip() for t in (await part.read()).decode().strip().split(",") if t.strip()
            ]

        elif p_name == "video_id":
            temp_v_ids.append((await part.read()).decode().strip())
        elif p_name == "video_heading":
            temp_v_headings.append((await part.read()).decode().strip())
        elif p_name == "video_name":
            temp_v_names.append((await part.read()).decode().strip())

        elif p_name == "cover_url":
            url = (await part.read()).decode().strip()
            if url:
                post_data["cover_image"] = url
        elif p_name == "cover_file" and part.filename:
            img_bytes = await part.read()
            if not img_bytes:
                raise ValueError("The selected cover image is empty.")
            cover = img_bytes
        elif p_name == "screenshot_urls":
            screenshot_urls_raw = (await part.read()).decode().strip()
        elif p_name == "screenshot_files" and part.filename:
            img_bytes = await part.read()
            if not img_bytes:
                raise ValueError("A selected screenshot is empty.")
            screenshots.append(img_bytes)

    old_post = None
    if action == "update":
        if not ObjectId.is_valid(post_id):
            raise ValueError("Invalid post ID.")
        old_post = await ctx.posts_col.find_one({"_id": ObjectId(post_id)})
        if not old_post:
            raise LookupError("Post not found.")
    group_post = (old_post or {}).get("source_group_id")
    if post_data["category"] not in ctx.POST_CATEGORIES and not (group_post and not post_data["category"]):
        raise ValueError("Invalid post category.")
    if not post_data["title"] or (not group_post and not post_data["description"]):
        raise ValueError("Title and description are required.")
    if not (len(temp_v_ids) == len(temp_v_headings) == len(temp_v_names)):
        raise ValueError("A selected video is incomplete. Check its episode and label.")
    for vid, vheading, vname in zip(temp_v_ids, temp_v_headings, temp_v_names):
        if not vid or not vname:
            raise ValueError("Each selected video needs a file and button label.")
        post_data["videos"].append(
            {"file_id": vid, "heading": vheading or "Download Links", "custom_name": vname}
        )

    if cover:
        img_bytes = cover
        with ctx.io.BytesIO(img_bytes) as img_buf:
            img_buf.name = "cover.jpg"
            msg = await ctx.temp.BOT.send_photo(chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=img_buf)
        if not msg or not msg.photo:
            raise ctx.PostUploadError("Cover image upload failed. Please retry.")
        tg_id = (
            msg.photo.sizes[-1].file_id
            if hasattr(msg.photo, "sizes") and msg.photo.sizes
            else msg.photo.file_id
        )
        post_data["cover_image"] = f"TG_ID:{tg_id}"
    for img_bytes in screenshots:
        with ctx.io.BytesIO(img_bytes) as img_buf:
            img_buf.name = f"ss_{int(ctx.time.time())}.jpg"
            msg = await ctx.temp.BOT.send_photo(chat_id=ctx.MEDIA_STORAGE_CHANNEL, photo=img_buf)
        if not msg or not msg.photo:
            raise ctx.PostUploadError("Screenshot upload failed. Please retry.")
        tg_id = (
            msg.photo.sizes[-1].file_id
            if hasattr(msg.photo, "sizes") and msg.photo.sizes
            else msg.photo.file_id
        )
        uploaded_screenshots.append(f"TG_ID:{tg_id}")
    tasks = []
    if post_data["cover_image"] and "ibb.co" in post_data["cover_image"]:
        tasks.append(ctx.convert_all_ibb_links([post_data["cover_image"]]))

    raw_urls = []
    if screenshot_urls_raw:
        raw_urls = [u.strip() for u in screenshot_urls_raw.split("\n") if u.strip()]
        tasks.append(ctx.convert_all_ibb_links(raw_urls))

    if tasks:
        all_results = await asyncio.gather(*tasks)
        if len(tasks) == 1 and screenshot_urls_raw:
            post_data["screenshots"].extend(all_results[0])
        elif len(tasks) == 2:
            if all_results[0]:
                post_data["cover_image"] = all_results[0][0]
            post_data["screenshots"].extend(all_results[1])
        elif len(tasks) == 1 and not screenshot_urls_raw:
            if all_results[0]:
                post_data["cover_image"] = all_results[0][0]

    post_data["screenshots"].extend(uploaded_screenshots)
    return post_data, post_id, old_post


async def api_publish_post(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"error": "Unauthorized"}, status=403, dumps=ctx.fast_json)
    try:
        post_data, _, _ = await ctx.process_multipart_post(req, "publish")
        await ctx.posts_col.insert_one(post_data)
        return ctx.catalog_form_result(req, "/posts?msg=Post+published+successfully!")
    except ctx.PostUploadError as e:
        return ctx.catalog_form_result(req, "/posts", str(e), 500)
    except ValueError as e:
        return ctx.catalog_form_result(req, "/admin/create_post", str(e))
    except LookupError:
        return ctx.catalog_form_result(req, "/admin/create_post", "Post not found.", 404)
    except Exception:
        return ctx.catalog_form_result(req, "/admin/create_post", "Could not publish the post.", 500)


async def api_update_post(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        if "application/json" in req.headers.get("Accept", ""):
            return ctx.catalog_form_result(req, "/dashboard", "Unauthorized", 403)
        return web.HTTPFound("/dashboard")
    try:
        post_data, post_id, old_post = await ctx.process_multipart_post(req, "update")
        oid = ObjectId(post_id)
        if not post_data.get("cover_image") and old_post.get("cover_image"):
            post_data["cover_image"] = old_post["cover_image"]
        result = await ctx.posts_col.update_one({"_id": oid}, {"$set": post_data})
        if not result.matched_count:
            return ctx.catalog_form_result(req, "/posts", "Post not found.", 404)
        return ctx.catalog_form_result(req, f"/post/{post_id}?msg=Post+updated+successfully!")
    except ctx.PostUploadError as e:
        return ctx.catalog_form_result(req, "/posts", str(e), 500)
    except ValueError as e:
        return ctx.catalog_form_result(req, "/posts", str(e))
    except LookupError:
        return ctx.catalog_form_result(req, "/posts", "Post not found.", 404)
    except Exception:
        return ctx.catalog_form_result(req, "/posts", "Could not update the post.", 500)


async def api_delete_post(ctx, req):
    role, _ = await ctx.get_auth(req)
    if role != "admin":
        return web.json_response({"success": False}, status=403)
    try:
        data = await req.json()
    except ValueError:
        data = None
    pid = data.get("post_id") if isinstance(data, dict) else None
    if not isinstance(pid, str) or not ObjectId.is_valid(pid):
        return web.json_response({"success": False}, status=400)
    result = await ctx.posts_col.delete_one({"_id": ObjectId(pid)})
    if not result.deleted_count:
        return web.json_response({"success": False}, status=404)
    return web.json_response({"success": True})
