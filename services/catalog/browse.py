"""Browse operations. Context supplies runtime dependencies."""

import re
import json
import hashlib
import zlib
import uuid
import asyncio
import base64
from datetime import datetime, timedelta


def _cursor_context(q, col, gf):
    return hashlib.sha256(json.dumps([q.lower(), col, gf], ensure_ascii=False).encode()).hexdigest()[:20]


def _validate_group_cursor(ctx, state, context):
    if (
        not isinstance(state, dict)
        or state.get("v") != 1
        or state.get("ctx") != context
        or not isinstance(state.get("groups"), list)
        or len(state["groups"]) > ctx._GROUP_CURSOR_SEEN_LIMIT
        or not isinstance(state.get("seen"), list)
        or len(state["seen"]) > ctx._GROUP_CURSOR_SEEN_LIMIT
        or any(not isinstance(item, str) or len(item) > 256 for item in state["groups"] + state["seen"])
        or not isinstance(state.get("gp"), int)
        or not 0 <= state["gp"] <= len(state["groups"])
        or not isinstance(state.get("fp"), int)
        or not 0 <= state["fp"] <= 100000000
        or not isinstance(state.get("mp", 0), int)
        or not 0 <= state.get("mp", 0) <= 100000000
    ):
        raise ValueError("Invalid cursor data")


async def _encode_group_cursor(ctx, state):
    try:
        ctx._validate_group_cursor(state, state.get("ctx"))
    except ValueError as exc:
        raise ctx._GroupCursorLimitError from exc
    payload = json.dumps(state, separators=(",", ":"), ensure_ascii=False).encode()
    if len(payload) > ctx._GROUP_CURSOR_RAW_LIMIT:
        raise ctx._GroupCursorLimitError
    compressed = zlib.compress(payload, 6)
    inline = ctx._GROUP_CURSOR_PREFIX + base64.urlsafe_b64encode(compressed).decode().rstrip("=")
    if len(inline) <= ctx._GROUP_CURSOR_INLINE_LIMIT and len(payload) <= ctx._GROUP_CURSOR_INLINE_RAW_LIMIT:
        return inline
    token = uuid.uuid4().hex
    try:
        await ctx.group_search_cursors.insert_one(
            {
                "_id": token,
                "payload": compressed,
                "expires_at": datetime.utcnow() + timedelta(seconds=ctx._GROUP_CURSOR_TTL),
            }
        )
    except Exception as exc:
        ctx.logger.warning(f"group pagination snapshot write failed: {exc}")
        raise ctx._GroupCursorStorageError from exc
    return ctx._GROUP_CURSOR_STORED_PREFIX + token


async def _decode_group_cursor(ctx, value, context):
    try:
        if value.startswith(ctx._GROUP_CURSOR_PREFIX) and len(value) <= 48000:
            encoded = value[len(ctx._GROUP_CURSOR_PREFIX) :]
            compressed = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
            limit = ctx._GROUP_CURSOR_INLINE_RAW_LIMIT
        elif re.fullmatch(r"g2_[0-9a-f]{32}", value):
            try:
                stored = await ctx.group_search_cursors.find_one(
                    {
                        "_id": value[len(ctx._GROUP_CURSOR_STORED_PREFIX) :],
                        "expires_at": {"$gt": datetime.utcnow()},
                    }
                )
            except Exception as exc:
                ctx.logger.warning(f"group pagination snapshot read failed: {exc}")
                raise ctx._GroupCursorStorageError from exc
            if not stored:
                raise ValueError("Expired group pagination cursor")
            compressed = bytes(stored["payload"])
            limit = ctx._GROUP_CURSOR_RAW_LIMIT
        else:
            raise ValueError("Invalid group pagination cursor")
        decoder = zlib.decompressobj()
        payload = decoder.decompress(compressed, limit + 1)
        if len(payload) > limit or decoder.unconsumed_tail or decoder.unused_data or not decoder.eof:
            raise ValueError("Cursor too large or incomplete")
        state = json.loads(payload)
        ctx._validate_group_cursor(state, context)
        return state
    except (ValueError, TypeError, KeyError, zlib.error) as exc:
        raise ValueError("Invalid or expired group pagination cursor.") from exc


def _card_cursor_token(card):
    if card.get("group"):
        return "g:" + str(card.get("gid") or card.get("key") or "")
    fid = str(card.get("file_id") or "")
    return "f:" + hashlib.blake2s(fid.encode(), digest_size=16).hexdigest()


async def _cursor_search_page(ctx, context, col, offset, lim, mode, gf, initial_groups, raw_fetch):
    value = str(offset or "0")
    if value.startswith((ctx._GROUP_CURSOR_PREFIX, ctx._GROUP_CURSOR_STORED_PREFIX)):
        state = await ctx._decode_group_cursor(value, context)
    else:
        try:
            legacy_offset = max(0, int(value))
        except (TypeError, ValueError) as exc:
            raise ValueError("Invalid group pagination offset.") from exc
        found = await initial_groups()
        found = found or []
        if gf in ("quality", "series"):
            found = [group for group in found if ctx.group_type(group) == gf]
        group_ids = list(dict.fromkeys(str(group["_id"]) for group in found if group.get("_id")))
        gp = min(legacy_offset, len(group_ids))
        state = {
            "v": 1,
            "ctx": context,
            "groups": group_ids,
            "gp": gp,
            "fp": max(0, legacy_offset - len(group_ids)),
            "seen": ["g:" + gid for gid in group_ids[:gp]],
        }

    seen = set(state["seen"])
    cards = []
    positions = {}

    def remember(token):
        seen.add(token)

    def save_seen():
        state["seen"] = sorted(seen)

    def eligible(card):
        if col != "all":
            if card.get("group"):
                if not any(ctx._row_in_collection(v, col) for v in card.get("variants", [])):
                    return False
            elif not ctx._row_in_collection(card, col):
                return False
        if gf == "group":
            return bool(card.get("group"))
        if gf in ("quality", "series"):
            return bool(card.get("group")) and card.get("group_type") == gf
        return True

    while state["gp"] < len(state["groups"]) and len(cards) < lim:
        wanted = state["groups"][state["gp"] : state["gp"] + max(1, lim - len(cards))]
        page_groups = await ctx.get_groups_by_ids(wanted)
        state["gp"] += len(wanted)
        for card in await ctx._group_cards(page_groups, mode):
            token = ctx._card_cursor_token(card)
            if token not in seen and eligible(card):
                positions[token] = len(cards)
                cards.append(card)
                remember(token)
    if state["gp"] < len(state["groups"]):
        save_seen()
        return cards, await ctx._encode_group_cursor(state)

    more = False
    for _ in range(4 if gf == "all" else 12):
        pos = state["fp"]
        docs, nxt = await raw_fetch(pos, max(lim * 2, 16))
        if not docs:
            more = False
            break
        by_id = {}
        for index, doc in enumerate(docs):
            by_id.setdefault(doc.get("_id"), index)
        results = await ctx._finalize(ctx._build_results_list(docs, mode), True, "all", mode, siblings=True)
        for card in results:
            ids = (
                [variant.get("file_id") for variant in card.get("variants", [])]
                if card.get("group")
                else [card.get("file_id")]
            )
            anchor = min((by_id[fid] for fid in ids if fid in by_id), default=None)
            if anchor is None or not eligible(card):
                continue
            token = ctx._card_cursor_token(card)
            if token in seen:
                if card.get("group") and token in positions:
                    cards[positions[token]] = card
                continue
            if len(cards) >= lim:
                state["fp"] = pos + anchor
                save_seen()
                return cards, await ctx._encode_group_cursor(state)
            positions[token] = len(cards)
            cards.append(card)
            remember(token)
        state["fp"] = pos + len(docs)
        more = bool(nxt)
        if not more:
            break
    if more:
        save_seen()
        return cards, await ctx._encode_group_cursor(state)
    return cards, ""


async def _grouped_cursor_page(ctx, q, col, offset, lim, mode, gf):
    context = ctx._cursor_context(q, col, gf)

    async def initial_groups():
        return await ctx._group_hits(q) if q and col in ("all", "master") else []

    async def raw_fetch(pos, count):
        return await ctx._fetch_page(q, col, pos, count)

    return await ctx._cursor_search_page(context, col, offset, lim, mode, gf, initial_groups, raw_fetch)


async def actor_ordered_file_page(ctx, reg_flt, col, offset, limit):
    return await ctx._ordered_file_page("", col, offset, limit, actor_filter=reg_flt)


async def actor_search_page(
    ctx, actor_id, search_query, final_tags, col, offset, limit, mode, gf, want_group=True
):
    col = col if col in ("all", "primary", "cloud", "archive") else "all"
    gf = (
        {
            "ungroup": "single",
            "single": "single",
            "group": "group",
            "quality": "quality",
            "series": "series",
        }.get(gf, "all")
        if want_group
        else "all"
    )
    regex, reg_flt, all_terms = ctx.build_actor_search_filter(search_query, final_tags)
    if not reg_flt:
        return [], ""

    if not want_group or gf == "single":
        file_offset = max(0, int(offset))
        docs, nxt = await ctx.actor_ordered_file_page(reg_flt, col, file_offset, limit)
        return await ctx._annotate_raw_groups(ctx._build_results_list(docs, mode)), nxt

    context = ctx._cursor_context(f"actor:{actor_id}:{'|'.join(t.lower() for t in all_terms)}", col, gf)

    async def initial_groups():
        try:
            return (
                await ctx.groups.find(
                    {"$or": [{"name": regex}, {"files.name": regex}, {"caption": regex}, {"actors": regex}]},
                    ctx.GROUP_PROJECTION,
                )
                .sort(ctx.GROUP_LIBRARY_ORDER)
                .limit(600)
                .to_list(length=600)
            )
        except Exception as exc:
            ctx.logger.warning(f"actor group lookup failed: {exc}")
            return []

    async def raw_fetch(pos, count):
        return await ctx.actor_ordered_file_page(reg_flt, col, pos, count)

    return await ctx._cursor_search_page(context, col, offset, limit, mode, gf, initial_groups, raw_fetch)


async def _read_file_page(collection, query, fields, order, skip, take):
    return await collection.find(query, fields).sort(order).skip(skip).limit(take).to_list(length=take)


async def _ordered_file_page(ctx, q, col, offset, limit, plans=None, *, actor_filter=None):
    if col == "all":
        sources = (
            ("master",) if ctx.FILE_COLLECTIONS.get("master") is not None else ("primary", "cloud", "archive")
        )
    else:
        sources = (col,)
    if not q and actor_filter is None:
        ordered = {
            name: ctx.FILE_COLLECTIONS[name] for name in sources if ctx.FILE_COLLECTIONS.get(name) is not None
        }
        return await ctx.get_recent_files(limit, offset, col, cache_first=True, ordered_sources=ordered)
    result, skip = [], offset
    target = limit + 1
    regex = ctx._build_regex(q) if q else None
    plans = {} if plans is None else plans
    for source in sources:
        collection = ctx.FILE_COLLECTIONS.get(source)
        if collection is None or len(result) >= target:
            continue
        if actor_filter is not None:
            plans[source] = actor_filter, False
        if source not in plans:
            if "_tag" not in plans:
                plans["_tag"] = await ctx.group_tag_or_clause(q, regex) if q else None
                plans["_idq"] = bool(q and ctx.is_group_id_query(q))
            query, text_search = ctx.build_query_filter(q, regex) if q else ({}, False)
            if query is not None and text_search and plans["_tag"] and not plans["_idq"]:
                try:
                    has_text = bool(await collection.find(query, {"_id": 1}).limit(1).to_list(length=1))
                except Exception as exc:
                    ctx.logger.warning(f"{source} text search unavailable, using filename search: {exc}")
                    has_text = False
                if not has_text:
                    query, text_search = ctx.build_query_filter("", regex)
            tag_clause = plans["_tag"]
            if plans["_idq"]:
                query, text_search = (tag_clause if tag_clause else {"group_id": {"$in": []}}), False
            elif tag_clause and query is not None:
                query, text_search = {"$or": [query, tag_clause]}, False
            plans[source] = query, text_search
        query, text_search = plans[source]
        if query is None:
            continue
        take = target - len(result)
        projection = ctx.FILE_PROJECTION_SCORED if text_search else ctx.FILE_PROJECTION
        order = [("score", {"$meta": "textScore"}), ("_id", -1)] if text_search else [("_id", -1)]
        try:
            docs = await ctx._read_file_page(collection, query, projection, order, skip, take)
        except Exception as exc:
            if not text_search:
                raise
            ctx.logger.warning("%s text search unavailable: %s", source, exc)
            docs = None
        # Only probe when an empty later page could also mean the end of text results.
        fallback = docs is None or (text_search and not docs and not skip)
        if text_search and skip and docs == []:
            fallback = not await collection.find(query, {"_id": 1}).limit(1).to_list(length=1)
        if fallback:
            query, text_search = ctx.build_query_filter("", regex)
            plans[source] = query, text_search
            if query is None:
                continue
            docs = await ctx._read_file_page(
                collection, query, ctx.FILE_PROJECTION, [("_id", -1)], skip, take
            )
        if docs:
            for doc in docs:
                if actor_filter is not None:
                    doc["file_id"] = doc["_id"]
                doc["source_col"] = source
            result.extend(docs)
            skip = 0
        elif skip and len(sources) > 1:
            skip = max(0, skip - await collection.count_documents(query))
    return result[:limit], (offset + limit if len(result) > limit else "")


async def _group_records_query(ctx, q, first=None, limit=0):
    async def matches(plan):
        if first is None:
            return await ctx.groups.find(plan[0], {"_id": 1}).limit(1).to_list(length=1)
        docs, more = await ctx._group_records_page(q, 0, limit, plan)
        if docs:
            first.append((docs, more))
        return docs

    query, projection, sorting = {}, ctx.GROUP_PROJECTION, ctx.GROUP_LIBRARY_ORDER
    if q:
        if ctx.is_group_id_query(q):
            return {"_id": {"$in": await ctx.group_tag_gids(q)}}, projection, sorting
        regex = ctx._build_regex(q)
        tag_ids = await ctx.group_tag_gids(q, regex)
        clauses = []
        if regex:
            clauses.append(
                {"$or": [{"name": regex}, {"files.name": regex}, {"caption": regex}, {"actors": regex}]}
            )
        if tag_ids:
            clauses.append({"_id": {"$in": tag_ids}})
        if clauses:
            union = clauses[0] if len(clauses) == 1 else {"$or": clauses}
            try:
                hit = await matches((union, projection, sorting))
            except Exception:
                hit = True
            if hit:
                return union, projection, sorting
        strict = ctx._strict_text_query(q)
        text_query = {"$text": {"$search": strict}} if strict else None
        if text_query:
            try:
                plan = (
                    text_query,
                    {**ctx.GROUP_PROJECTION, "score": {"$meta": "textScore"}},
                    [("score", {"$meta": "textScore"}), ("_id", -1)],
                )
                if await matches(plan):
                    return plan
            except Exception as exc:
                ctx.logger.warning(f"group text search unavailable: {exc}")
        return None, projection, sorting
    return query, projection, sorting


async def _group_records_page(ctx, q, offset, limit, plan=None):
    query, projection, sorting = plan if plan is not None else await ctx._group_records_query(q)
    if query is None:
        return [], False
    cursor = ctx.groups.find(query, projection).sort(sorting).skip(offset).limit(limit + 1)
    docs = await cursor.to_list(length=limit + 1)
    return docs[:limit], len(docs) > limit


async def _saved_member_ids(ctx, ids, q="", plan=None, master_only=False):
    if not ids:
        return set()
    query, _, _ = plan if plan is not None else await ctx._group_records_query(q)
    if query is None:
        return set()
    membership = {"file_ids": {"$in": ids}}
    match = {"$and": [query, membership]} if query else membership
    candidates = [
        g async for g in ctx.groups.find(match, {"file_ids": 1}) if len(set(g.get("file_ids") or [])) >= 2
    ]
    all_members = list(dict.fromkeys(m for g in candidates for m in (g.get("file_ids") or [])))
    # This pass only checks membership, so avoid fetching captions, thumbnails
    # and a second set of copy-presence queries for every member.
    live = set()
    collections = (ctx.FILE_COLLECTIONS["master"],) if master_only else ctx.FILE_COLLECTIONS.values()
    for start in range(0, len(all_members), 1000):
        missing = set(all_members[start : start + 1000])
        for collection in collections:
            if not missing:
                break
            found = {row["_id"] async for row in collection.find({"_id": {"$in": list(missing)}}, {"_id": 1})}
            live.update(found)
            missing.difference_update(found)
    return {
        m
        for g in candidates
        if len(set(g.get("file_ids") or []) & live) >= 2
        for m in (g.get("file_ids") or [])
    }


async def _collection_results_page(ctx, q, col, offset, limit, mode, groups_only):
    context = ctx._cursor_context(q, col, "records_group" if groups_only else "records_all")
    value = str(offset or "0")
    if value.startswith((ctx._GROUP_CURSOR_PREFIX, ctx._GROUP_CURSOR_STORED_PREFIX)):
        state = await ctx._decode_group_cursor(value, context)
        if (
            state.get("phase") not in ("groups", "files")
            or not isinstance(state.get("gg"), int)
            or not 0 <= state["gg"] <= 100000000
        ):
            raise ValueError("Invalid collection cursor")
    else:
        try:
            legacy_offset = max(0, int(value))
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid collection offset") from exc
        state = {
            "v": 1,
            "ctx": context,
            "groups": [],
            "gp": 0,
            "fp": 0,
            "seen": [],
            "gg": legacy_offset,
            "phase": "groups",
        }
    cards = []
    group_plan = None
    master_only = col in ("all", "master") and ctx.FILE_COLLECTIONS.get("master") is not None
    complete_groups = master_only and state["phase"] == "groups" and not state["gg"]
    file_plans = {}
    initial_files = None
    first = []

    async def get_group_plan():
        nonlocal group_plan
        if group_plan is None:
            capture_first = state["phase"] == "groups" and not state["gg"]
            group_plan = await ctx._group_records_query(q, first if capture_first else None, limit)
        return group_plan

    if state["phase"] == "groups":
        for _ in range(12):
            wanted = max(limit - len(cards), 1)
            plan = await get_group_plan()
            records, more = (
                first.pop() if first else await ctx._group_records_page(q, state["gg"], wanted, plan)
            )
            if records:
                # Only overlap reads when even one card per group cannot fill the page.
                render = ctx._group_cards(records, mode, master_only=master_only)
                if master_only and q and not groups_only and not more and len(records) < wanted:
                    rendered, initial_files = await asyncio.gather(
                        render, ctx._ordered_file_page(q, col, state["fp"], limit, file_plans)
                    )
                else:
                    rendered = await render
                cards.extend(
                    card
                    for card in rendered
                    if card.get("group")
                    and (
                        col == "all" or any(ctx._row_in_collection(v, col) for v in card.get("variants", []))
                    )
                )
                state["gg"] += len(records)
            if not more:
                state["phase"] = "files"
                break
            if len(cards) >= limit:
                break
        if state["phase"] == "groups":
            return cards, await ctx._encode_group_cursor(state)
        if groups_only:
            return cards, ""
    if len(cards) >= limit:
        return cards, await ctx._encode_group_cursor(state)
    # When this response already contains every matching group, membership is known.
    members = {v["file_id"] for card in cards for v in card["variants"]} if complete_groups else None
    for _ in range(12):
        if initial_files is not None:
            docs, nxt = initial_files
            initial_files = None
        else:
            docs, nxt = await ctx._ordered_file_page(q, col, state["fp"], max(limit, 1), file_plans)
        if not docs:
            return cards, ""
        grouped_ids = (
            members
            if members is not None
            else await ctx._saved_member_ids(
                [doc["_id"] for doc in docs], q, await get_group_plan(), master_only
            )
        )
        for index, doc in enumerate(docs):
            if doc["_id"] in grouped_ids:
                continue
            if len(cards) >= limit:
                state["fp"] += index
                return cards, await ctx._encode_group_cursor(state)
            row = ctx._build_results_list([doc], mode)[0]
            row.update(gid="", group_num="")
            cards.append(row)
        state["fp"] += len(docs)
        if not nxt:
            return cards, ""
    return cards, await ctx._encode_group_cursor(state)


async def _catalog_page(ctx, q, col, off, limit, mode, groups_only):
    args = (q, col, off, limit, mode, groups_only)
    if off != "0" or ctx.FILE_COLLECTIONS.get("master") is None:
        return await ctx._collection_results_page(*args)
    # Cache only shared catalog data, never the user's role or the HTTP response.
    key = (ctx._SEARCH_CACHE_EPOCH, ctx.library_db._recent_generation, id(ctx.groups), *args)
    cached = ctx._master_pages.get(key)
    if cached and cached[0] > ctx.time.monotonic():
        return cached[1]

    async def build():
        page = await ctx._collection_results_page(*args)
        # The home feed only shares in-flight work. Recent data has its own cache.
        if (
            q
            and key[:2] == (ctx._SEARCH_CACHE_EPOCH, ctx.library_db._recent_generation)
            and sum(len(c.get("variants", ())) for c in page[0]) <= 300
        ):
            ctx._master_pages[key] = (ctx.time.monotonic() + ctx._MASTER_SEARCH_TTL, page)
        return page

    return await ctx.shared_read(ctx._master_pending, key, build)
