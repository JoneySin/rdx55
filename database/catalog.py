"""Catalog operations. Context supplies runtime dependencies."""

import re
import asyncio
import time
import uuid
from bson.objectid import ObjectId


async def get_file_details(ctx, file_id):
    try:
        for col in [ctx.primary, ctx.cloud, ctx.archive]:
            doc = await col.find_one({"_id": file_id}, ctx.FILE_PROJECTION)
            if doc:
                doc["file_id"] = doc["_id"]
                return doc
        mcol = ctx._master_col()
        if mcol is not None:
            doc = await mcol.find_one({"_id": file_id}, ctx.FILE_PROJECTION)
            if doc:
                doc["file_id"] = doc["_id"]
                return doc
        return None
    except Exception as e:
        ctx.logger.error(f"get_file_details error: {e}")
        return None


async def group_tag_gids(ctx, raw_query, regex=None, limit=400):
    raw = str(raw_query or "").strip()
    if not raw:
        return []
    generation = ctx._group_tag_generation
    cache_key = (raw.lower(), limit)
    now = time.monotonic()
    hit = ctx._GROUP_TAG_CACHE.get(cache_key)
    if hit and hit[0] > now:
        return list(hit[1])

    def _done(out):
        if generation != ctx._group_tag_generation:
            return list(out)
        if len(ctx._GROUP_TAG_CACHE) > 500:
            ctx._GROUP_TAG_CACHE.clear()
        ctx._GROUP_TAG_CACHE[cache_key] = (now + ctx._GROUP_TAG_CACHE_TTL, out)
        return list(out)

    try:
        if ctx._GROUP_ID_QUERY.match(raw):
            # Resolve the entire list in one indexed read. Prefer the displayed
            # number over legacy string IDs, preserving the order the user typed.
            numbers = {}
            for token in re.findall(r"#(\d+)", raw):
                try:
                    number = int(token)
                except ValueError:
                    continue
                if number <= 2**63 - 1:
                    numbers[number] = str(number)
            if not numbers:
                return _done([])
            query = {"$or": [{"num": {"$in": list(numbers)}}, {"_id": {"$in": list(numbers.values())}}]}
            by_num, by_id = {}, set()
            async for row in ctx.groups.find(query, {"num": 1}):
                gid = str(row["_id"])
                by_id.add(gid)
                if row.get("num") in numbers:
                    by_num[row["num"]] = gid
            matches = (by_num.get(n, gid if gid in by_id else None) for n, gid in numbers.items())
            return _done(list(dict.fromkeys(gid for gid in matches if gid)))
        if regex is None:
            regex = ctx._build_regex(raw)
        if not regex:
            return []
        out, seen = [], set()

        def _add(doc):
            gid = str(doc.get("_id") or "")
            if gid and gid not in seen:
                seen.add(gid)
                out.append(gid)

        async def direct_tags():
            cur = ctx.groups.find(
                {
                    "$or": [
                        {"caption": regex},
                        {"actors": regex},
                        {"episode_meta.caption": regex},
                        {"episode_meta.actors": regex},
                    ]
                },
                {"_id": 1},
            )
            return await cur.limit(limit).to_list(length=limit)

        async def actor_tags():
            try:
                acur = ctx.actors.find({"$or": [{"name": regex}, {"tags": regex}]}, {"name": 1})
                names = [a.get("name") for a in await acur.limit(200).to_list(length=200) if a.get("name")]
                if names:
                    ecur = ctx.groups.find(
                        {"$or": [{"actors": {"$in": names}}, {"episode_meta.actors": {"$in": names}}]},
                        {"_id": 1},
                    )
                    return await ecur.limit(limit).to_list(length=limit)
            except Exception as exc:
                ctx.logger.debug(f"group_tag_gids actor expansion failed: {exc}")
            return []

        # Independent direct-tag and actor lookups can run together. Preserve
        # direct matches first and keep actor lookup failures non-fatal.
        direct, expanded = await asyncio.gather(direct_tags(), actor_tags(), return_exceptions=True)
        if isinstance(direct, BaseException):
            raise direct
        if isinstance(expanded, BaseException):
            raise expanded
        for d in direct + expanded:
            _add(d)
        return _done(out)
    except Exception as e:
        ctx.logger.warning(f"group_tag_gids failed: {e}")
        return []


async def group_tag_or_clause(ctx, raw_query, regex=None):
    gids = await ctx.group_tag_gids(raw_query, regex)
    return {"group_id": {"$in": gids}} if gids else None


def is_group_id_query(ctx, raw_query) -> bool:
    return bool(ctx._GROUP_ID_QUERY.match(str(raw_query or "").strip()))


async def group_tag_search_flt(ctx, raw_query, regex, flt, is_text):
    if ctx.is_group_id_query(raw_query):
        gids = await ctx.group_tag_gids(raw_query, regex)
        return ({"group_id": {"$in": gids}} if gids else {"group_id": {"$in": []}}), False
    clause = await ctx.group_tag_or_clause(raw_query, regex)
    if clause and flt:
        return {"$or": [flt, clause]}, False
    return flt, is_text


async def search_groups(ctx, query, limit=600):
    raw = str(query or "").strip()
    if not raw:
        return []
    if ctx.is_group_id_query(raw):
        try:
            ids = await ctx.group_tag_gids(raw)
            if not ids:
                return []
            return (
                await ctx.groups.find({"_id": {"$in": ids}}, ctx.GROUP_PROJECTION)
                .limit(limit)
                .to_list(length=limit)
            )
        except Exception as e:
            ctx.logger.warning(f"search_groups id lookup failed: {e}")
            return None
    try:
        regex = ctx._build_regex(raw)
        strict = ctx._strict_text_query(raw)
        docs = []
        if strict:
            try:
                cur = ctx.groups.find(
                    {"$text": {"$search": strict}}, {**ctx.GROUP_PROJECTION, "score": {"$meta": "textScore"}}
                )
                cur = cur.sort([("score", {"$meta": "textScore"})]).limit(limit)
                docs = await cur.to_list(length=limit)
            except Exception as exc:
                ctx.logger.warning(f"search_groups text search unavailable, using regex: {exc}")
                docs = []
        if not docs and regex:
            docs = (
                await ctx.groups.find(
                    {"$or": [{"name": regex}, {"files.name": regex}, {"caption": regex}, {"actors": regex}]},
                    ctx.GROUP_PROJECTION,
                )
                .limit(limit)
                .to_list(length=limit)
            )
        try:
            tag_ids = await ctx.group_tag_gids(raw, regex)
            if tag_ids:
                extra = (
                    await ctx.groups.find({"_id": {"$in": tag_ids}}, ctx.GROUP_PROJECTION)
                    .limit(limit)
                    .to_list(length=limit)
                )
                have = {d["_id"] for d in docs}
                for d in extra:
                    if d["_id"] not in have:
                        have.add(d["_id"])
                        docs.append(d)
        except Exception as exc:
            ctx.logger.warning(f"search_groups tag merge failed: {exc}")
        return docs
    except Exception as e:
        ctx.logger.warning(f"search_groups failed: {e}")
        return None


async def get_groups_by_ids(ctx, ids):
    ids = [i for i in ids if i]
    if not ids:
        return []
    try:
        docs = await ctx.groups.find({"_id": {"$in": ids}}, ctx.GROUP_PROJECTION).to_list(length=len(ids))
    except Exception as e:
        ctx.logger.warning(f"get_groups_by_ids error: {e}")
        return []
    by = {d["_id"]: d for d in docs}
    return [by[i] for i in ids if i in by]


async def get_group_for_file(ctx, file_id, group_id=None):
    fid = str(file_id or "")
    gid = str(group_id or "").strip()
    if not fid:
        return None
    try:
        if gid:
            group = await ctx.groups.find_one({"_id": gid, "file_ids": fid}, ctx.GROUP_PROJECTION)
            if group:
                return group
        return await ctx.groups.find_one({"file_ids": fid}, ctx.GROUP_PROJECTION)
    except Exception as e:
        ctx.logger.warning(f"get_group_for_file error: {e}")
        return None


async def lookup_file_documents(ctx, ids, sources, projection=None, *, tolerate_errors=False):
    """Read only outstanding IDs, using the caller's collection order and visibility."""
    if projection is None:
        projection = ctx.FILE_PROJECTION
    remaining = {fid for fid in ids if fid}
    found = {}
    for name, collection in sources.items():
        if not remaining:
            break
        wanted = list(remaining)
        for start in range(0, len(wanted), 1000):
            batch = wanted[start : start + 1000]
            try:
                cursor = collection.find({"_id": {"$in": batch}}, projection)
                docs = await cursor.to_list(length=len(batch))
            except Exception:
                if not tolerate_errors:
                    raise
                ctx.logger.warning("File lookup failed in %s", name, exc_info=True)
                break
            for doc in docs:
                fid = doc["_id"]
                doc["source_col"] = name
                found[fid] = doc
                remaining.discard(fid)
    return found


async def get_files_by_ids(ctx, ids):
    master = ctx._master_col()
    sources = {"master": master} if master is not None else {}
    sources.update(primary=ctx.primary, cloud=ctx.cloud, archive=ctx.archive)
    docs = await ctx.lookup_file_documents(ids, sources, tolerate_errors=True)
    out = list(docs.values())
    for doc in out:
        doc["file_id"] = doc["_id"]
    if out:
        presence = {}
        wanted = [d["_id"] for d in out]

        async def find_copies(name, col):
            found = []
            try:
                async for hit in col.find({"_id": {"$in": wanted}}, {"_id": 1}):
                    found.append(hit["_id"])
            except Exception:
                ctx.logger.warning("file copies lookup failed (%s)", name, exc_info=True)
            return name, found

        # Copy-presence queries are independent; keep their existing failure
        # isolation while avoiding one network round trip per source in series.
        copies = await asyncio.gather(
            *(find_copies(name, col) for name, col in ctx.source_file_collections().items())
        )
        for name, found_ids in copies:
            for fid in found_ids:
                presence.setdefault(fid, set()).add(name)
        for d in out:
            copies = set(presence.get(d["_id"], ()))
            if d.get("source_col") != "master":
                copies.add(d.get("source_col") or "primary")
            d["copies"] = sorted(copies)
    return out


async def find_phrase_files(ctx, phrase, limit=100):
    words = str(phrase or "").split()[:12]
    if not words:
        return []
    indexed = [word for word in words if word.casefold() not in ctx._MONGO_ENGLISH_STOP_WORDS]
    pattern = "^" + "".join("(?=.*" + re.escape(word) + ")" for word in words)
    q = {"file_name": re.compile(pattern, re.I)}
    if indexed:
        longest = max(indexed, key=len).replace('"', " ")
        q["$text"] = {"$search": f'"{longest}"'}

    async def one(col):
        try:
            docs = await col.find(q, ctx.FILE_PROJECTION).limit(limit).to_list(length=limit)
            ctx._tag_docs(docs, col.name.lower())
            return docs
        except Exception as exc:
            ctx.logger.warning(f"find_phrase_files error ({col.name}): {exc}")
            return None

    results = await asyncio.gather(*(one(col) for col in (ctx._master_cols_for_groups())))
    if any(part is None for part in results):
        raise RuntimeError("Could not search all file collections for group siblings")
    return [doc for part in results for doc in part]


def build_actor_search_filter(ctx, actor_name, tags_list=None):
    all_terms = []
    if actor_name and str(actor_name).strip():
        all_terms.append(str(actor_name).strip())
    if tags_list and isinstance(tags_list, list):
        for t in tags_list:
            if t and str(t).strip():
                t_str = str(t).strip()
                if t_str not in all_terms:
                    all_terms.append(t_str)
    if not all_terms:
        return None, None, []

    escaped_terms = [re.escape(term) for term in all_terms]
    combined_raw = r"(" + "|".join(escaped_terms) + r")"
    try:
        regex = re.compile(combined_raw, flags=re.IGNORECASE)
    except Exception:
        regex = re.compile(re.escape(all_terms[0]), flags=re.IGNORECASE)

    reg_flt = (
        {"$or": [{"file_name": regex}, {"caption": regex}]}
        if ctx.USE_CAPTION_FILTER
        else {"file_name": regex}
    )
    return regex, reg_flt, all_terms


async def delete_actor_profile(ctx, actor_id):
    try:
        res = await ctx.actors.delete_one({"_id": ObjectId(actor_id)})
        return bool(res.deleted_count)
    except Exception as e:
        ctx.logger.error(f"delete_actor_profile error: {e}")
        return False


async def delete_gallery_image_by_index(ctx, actor_id, index: int):
    try:
        oid = ObjectId(actor_id)
        doc = await ctx.actors.find_one({"_id": oid}, {"gallery": 1})
        gallery = (doc or {}).get("gallery")
        if not isinstance(gallery, list) or index < 0 or index >= len(gallery):
            return False
        remaining = gallery[:index] + gallery[index + 1 :]
        res = await ctx.actors.update_one(
            {"_id": oid, "gallery": gallery},
            {
                "$set": {
                    "gallery": remaining,
                    "gallery_updated_at": int(time.time()),
                    "gallery_revision": uuid.uuid4().hex,
                }
            },
        )
        return bool(res.matched_count)
    except Exception as e:
        ctx.logger.error(f"delete_gallery_image error: {e}")
        return False
