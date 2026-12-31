"""Group members operations. Context supplies runtime dependencies."""

import time
import uuid
import asyncio
from collections import defaultdict
from pymongo import ReturnDocument


async def _mark_files(
    ctx, ids, gid, expected_gid=None, suppress_auto=False, strict=False, only_unassigned=False
):
    ids = [i for i in ids if i]
    if not ids:
        return
    if gid:
        upd = {"$set": {"group_id": str(gid)}, "$unset": {"group_auto_excluded": ""}}
    else:
        upd = {"$unset": {"group_id": ""}}
        if suppress_auto:
            upd["$set"] = {"group_auto_excluded": True}
    flt = {"_id": {"$in": ids}}
    if expected_gid is not None:
        if suppress_auto:
            flt["$or"] = [{"group_id": str(expected_gid)}, {"group_id": {"$exists": False}}]
        else:
            flt["group_id"] = str(expected_gid)
    elif only_unassigned and gid:
        flt["$or"] = [{"group_id": str(gid)}, {"group_id": {"$exists": False}}]
        flt["group_auto_excluded"] = {"$ne": True}

    async def mark(col):
        try:
            await col.update_many(flt, upd)
        except Exception as e:
            ctx.logger.warning(f"mark group_id failed ({col.name}): {e}")
            return col.name

    results = await asyncio.gather(*(mark(col) for col in ctx.FILE_COLLECTIONS.values()))
    failures = [name for name in results if name]
    if strict and failures:
        ctx._invalidate_search_caches()
        raise RuntimeError("Could not update group marks in: " + ", ".join(failures))


async def _live_group_files(ctx, ids):
    ids = list(dict.fromkeys(i for i in ids if i))
    rows, runtimes, blocked = {}, defaultdict(set), set()

    async def read_collection(col, batch):
        projection = {"file_name": 1, "duration": 1, "duration_seconds": 1, "group_auto_excluded": 1}
        return [doc async for doc in col.find({"_id": {"$in": batch}}, projection)]

    for start in range(0, len(ids), 1000):
        batch = ids[start : start + 1000]
        # Read the independent collections concurrently, but merge in their
        # original order so filename precedence and conflict handling stay intact.
        pages = await asyncio.gather(*(read_collection(col, batch) for col in ctx.FILE_COLLECTIONS.values()))
        for docs in pages:
            for doc in docs:
                fid = doc["_id"]
                rows.setdefault(fid, {"_id": fid, "file_name": str(doc.get("file_name") or "")})
                seconds = ctx.duration_seconds(doc)
                if seconds:
                    runtimes[fid].add(seconds)
                if doc.get("group_auto_excluded"):
                    blocked.add(fid)
    for fid, row in rows.items():
        values = runtimes[fid]
        row["duration_seconds"] = next(iter(values)) if len(values) == 1 else 0
        row["duration"] = row["duration_seconds"]
    return rows, blocked


async def _persist_joins(ctx, joins, strict=False):
    async with ctx._AUTO_GROUP_LOCK:
        return await ctx._persist_joins_locked(joins, strict=strict)


async def _persist_joins_locked(ctx, joins, strict=False):
    accepted, blocked = set(), set()
    try:
        by = {}
        for gid, fid, name in joins:
            by.setdefault(str(gid), {})[fid] = name
        fresh, blocked = await ctx._live_group_files(
            {fid for candidates in by.values() for fid in candidates}
        )
        targets = {g["_id"]: g async for g in ctx.groups.find({"_id": {"$in": list(by)}})}
        member_meta, _ = await ctx._live_group_files(
            fid for group in targets.values() for fid in group.get("file_ids") or []
        )
        for gid, candidates in by.items():
            group = targets.get(gid)
            if not group:
                continue
            claimed = set()
            async for other in ctx.groups.find(
                {"_id": {"$ne": gid}, "file_ids": {"$in": list(candidates)}}, {"file_ids": 1}
            ):
                claimed.update(other.get("file_ids") or [])
            excluded = set(group.get("excluded") or [])
            blocked.update(fid for fid in candidates if fid in excluded)
            keys = ctx._stored_auto_keys(group)
            items = {
                fid: row
                for fid, row in fresh.items()
                if fid in candidates
                and fid not in blocked
                and fid not in excluded
                and fid not in claimed
                and keys.intersection(ctx._file_auto_keys(ctx._row_name(row)))
                and ctx._join_compatible(group, row, member_meta)
            }
            if not items:
                continue
            ids = list(items)
            flt = {"_id": gid, "file_ids": group.get("file_ids", []), "excluded": {"$nin": ids}}
            for field in ("group_type", "auto_keys"):
                flt[field] = group[field] if field in group else {"$exists": False}
            added_keys = set().union(*(ctx._file_auto_keys(ctx._row_name(row)) for row in items.values()))
            update = {
                "$addToSet": {
                    "file_ids": {"$each": ids},
                    "files": {
                        "$each": [{"id": fid, "name": ctx._row_name(row)} for fid, row in items.items()]
                    },
                    "auto_keys": {"$each": sorted(added_keys)},
                }
            }
            if any(ctx._next_episode(group, row, member_meta) for row in items.values()):
                flt.update(auto_created=True, manual_edit={"$ne": True}, updated_at=group.get("updated_at"))
                first = ctx._row_name(member_meta[group["file_ids"][0]])
                update["$set"] = {
                    "group_type": "series",
                    "name": (ctx.series_title(first) or group["name"])[:200],
                    "updated_at": int(time.time()),
                }
            result = await ctx.groups.update_one(flt, update)
            if result.matched_count:
                accepted.update((gid, fid) for fid in ids)
                await ctx._mark_files(ids, gid, only_unassigned=True, strict=strict)
                ctx.logger.info(f"🗂️ Group #{gid}: {len(ids)} new file(s) added")
        if accepted:
            ctx._invalidate_search_caches()
    except Exception as e:
        ctx.logger.warning(f"persist group joins failed: {e}")
        if strict:
            raise
    return accepted, blocked


async def _confirm_joined_members(ctx, manual, joins, accepted):
    rejected = {i for gid, i, _ in joins if (gid, i) not in accepted}
    for i in rejected:
        manual.pop(i, None)
    if not rejected:
        return
    try:
        async for g in ctx.groups.find({"file_ids": {"$in": list(rejected)}}):
            for i in g.get("file_ids") or []:
                if i in rejected:
                    manual[i] = g
    except Exception as e:
        ctx.logger.warning(f"group membership recheck failed: {e}")


async def _mark_scanned(ctx, gids):
    try:
        await ctx.groups.update_many({"_id": {"$in": list(gids)}}, {"$set": {"scanned_at": int(time.time())}})
    except Exception as e:
        ctx.logger.warning(f"mark scanned failed: {e}")


async def _auto_persist(ctx, cards, scan=False):
    resolved, blocked, fresh = {}, set(), {}
    stats = {"created": 0, "added": 0}
    async with ctx._AUTO_GROUP_LOCK:
        ids = list(
            dict.fromkeys(
                v["file_id"] for card in cards for v in card.get("variants", []) if v.get("file_id")
            )
        )
        try:
            fresh, blocked = await ctx._live_group_files(ids)
            blocked.update(fid for fid in ids if fid not in fresh)
            joins = []
            resolved = await ctx._manual_map(
                [fresh[fid] for fid in ids if fid in fresh], joins, blocked, strict=True
            )
            if joins:
                accepted, excluded = await ctx._persist_joins_locked(joins, strict=scan)
                blocked.update(excluded)
                stats["added"] = len(accepted)
                await ctx._confirm_joined_members(resolved, joins, accepted)

            for start in range(0, len(ids), 1000):
                async for group in ctx.groups.find({"file_ids": {"$in": ids[start : start + 1000]}}):
                    for fid in group.get("file_ids") or []:
                        if fid in fresh:
                            resolved[fid] = group

            remaining = [
                fresh[fid] for fid in ids if fid in fresh and fid not in resolved and fid not in blocked
            ]
            plans = (
                await asyncio.to_thread(ctx.auto_group_plan, remaining, blocked)
                if len(remaining) >= 256
                else ctx.auto_group_plan(remaining, blocked)
            )
            for plan in plans:
                entries = plan["items"]
                member_ids = [fid for fid, _ in entries]
                name = ctx._row_name(entries[0][1])
                title = ctx.series_title(name) if plan["kind"] == "series" else ctx._group_title(name)
                num = await ctx._next_group_num()
                gid, now = str(num), int(time.time())
                keys = set().union(*(ctx._file_auto_keys(ctx._row_name(row)) for _, row in entries))
                group = {
                    "_id": gid,
                    "num": num,
                    "name": (title or name)[:200],
                    "instance_id": uuid.uuid4().hex,
                    "file_ids": member_ids,
                    "files": [{"id": fid, "name": ctx._row_name(row)} for fid, row in entries],
                    "auto_keys": sorted(keys),
                    "excluded": [],
                    "auto_created": True,
                    "group_type": plan["kind"],
                    "thumb_fid": "",
                    "thumb_col": "",
                    "thumb_url": "",
                    "scanned_at": now,
                    "created_at": now,
                    "updated_at": now,
                }
                if scan:
                    group["scan_created"] = True
                await ctx.groups.insert_one(group)
                await ctx._mark_files(member_ids, gid, only_unassigned=True, strict=scan)
                resolved.update({fid: group for fid in member_ids})
                stats["created"] += 1
                ctx.logger.info(f"🗂️ Auto {plan['kind']} group #{gid} saved ({len(member_ids)} files)")
            if stats["created"] or stats["added"]:
                ctx._invalidate_search_caches()
        except Exception as e:
            ctx.logger.warning(f"auto group persist failed: {e}")
            if scan:
                raise
    return resolved, blocked, fresh, stats


async def _next_group_num(ctx):
    try:
        used = set()
        async for g in ctx.groups.find({}, {"num": 1, "_id": 1}):
            n = g.get("num")
            if isinstance(n, int):
                used.add(n)
            s = str(g.get("_id") or "")
            if s.isdigit():
                used.add(int(s))
        n = 1
        while n in used and n < 1000000:
            n += 1
        try:
            await ctx.group_seq.update_one({"_id": "seq"}, {"$max": {"n": n}}, upsert=True)
        except Exception:
            pass
        return n
    except Exception as e:
        ctx.logger.warning(f"gap-filling group num failed: {e}")
        d = await ctx.group_seq.find_one_and_update(
            {"_id": "seq"}, {"$inc": {"n": 1}}, upsert=True, return_document=ReturnDocument.AFTER
        )
        return int(d["n"])


async def _group_cleanup(ctx, pull_ids=None, strict=False, dissolve_ids=()):
    try:
        affected = set(dissolve_ids)
        if pull_ids:
            async for group in ctx.groups.find({"file_ids": {"$in": pull_ids}}, {"_id": 1}):
                affected.add(str(group["_id"]))
            await ctx.groups.update_many(
                {"file_ids": {"$in": pull_ids}},
                {
                    "$pull": {
                        "file_ids": {"$in": pull_ids},
                        "files": {"id": {"$in": pull_ids}},
                        "episode_order": {"$in": pull_ids},
                        "episode_labels": {"id": {"$in": pull_ids}},
                        "quality_labels": {"id": {"$in": pull_ids}},
                    }
                },
            )
            await ctx.groups.update_many(
                {"thumb_fid": {"$in": pull_ids}}, {"$set": {"thumb_fid": "", "thumb_col": ""}}
            )
        for gid in affected:
            group = await ctx.groups.find_one({"_id": gid}, {"file_ids": 1})
            if not group:
                continue
            members = group.get("file_ids") or []
            if len(set(members)) >= 2:
                continue
            deleted = await ctx.groups.delete_one({"_id": gid, "file_ids": members})
            if deleted.deleted_count:
                await ctx._mark_files(members, "", expected_gid=gid, strict=True)
                ctx.thumb_cache.pop(f"g:{gid}", None)
        # Targeted cleanup already removed all affected empty groups above.
        if not dissolve_ids and not pull_ids:
            await ctx.groups.delete_many({"file_ids": {"$size": 0}})
    except Exception as e:
        ctx.logger.warning(f"group cleanup failed: {e}")
        if strict:
            raise
    finally:
        ctx._invalidate_search_caches()


async def cleanup_bot_delete_results(ctx, affected):
    """Reconcile groups for confirmed and partially completed bot deletes."""
    by_id = defaultdict(set)
    for name, fid in affected:
        if name in ("primary", "cloud", "archive", "master") and fid:
            by_id[fid].add(name)
    async with ctx._AUTO_GROUP_LOCK:
        ids = list(by_id)
        for start in range(0, len(ids), 200):
            batch = ids[start : start + 200]
            remaining = {}
            for name, col in ctx.FILE_COLLECTIONS.items():
                if name == "master":
                    continue
                async for doc in col.find({"_id": {"$in": batch}}, {"file_name": 1}):
                    remaining.setdefault(doc["_id"], (name, doc))
                    # A partial or uncertain delete may leave this exact copy
                    # live; it must not be treated as a removed thumbnail source.
                    by_id[doc["_id"]].discard(name)
            batch = [fid for fid in batch if by_id[fid]]
            pull = [fid for fid in batch if "master" in by_id[fid] or fid not in remaining]
            for fid in batch:
                if fid not in remaining or "master" in by_id[fid]:
                    continue
                source, doc = remaining[fid]
                await ctx.groups.update_many(
                    {"files.id": fid},
                    {
                        "$set": {
                            "files.$.name": str(doc.get("file_name") or ""),
                            "updated_at": int(time.time()),
                        }
                    },
                )
                await ctx.groups.update_many(
                    {"thumb_fid": fid, "thumb_col": {"$in": list(by_id[fid])}},
                    {"$set": {"thumb_col": source, "updated_at": int(time.time())}},
                )
            await ctx._group_cleanup(pull_ids=pull, strict=True)
            for fid in batch:
                for col in ctx.FILE_COLLECTIONS:
                    ctx.thumb_cache.pop(f"{col}:{fid}", None)
        ctx._invalidate_search_caches()


async def _cleanup_deleted_copy(ctx, fid, deleted_col):
    async with ctx._AUTO_GROUP_LOCK:
        ctx.thumb_cache.pop(f"{deleted_col}:{fid}", None)
        remaining, source = None, ""
        for name, col in ctx.FILE_COLLECTIONS.items():
            if name == "master":
                continue
            remaining = await col.find_one({"_id": fid}, {"file_name": 1})
            if remaining:
                source = name
                break
        if not remaining:
            await ctx._group_cleanup(pull_ids=[fid], strict=True)
            return
        now = int(time.time())
        await ctx.groups.update_many(
            {"files.id": fid},
            {"$set": {"files.$.name": str(remaining.get("file_name") or ""), "updated_at": now}},
        )
        await ctx.groups.update_many(
            {"thumb_fid": fid, "thumb_col": deleted_col}, {"$set": {"thumb_col": source, "updated_at": now}}
        )
        await ctx._group_cleanup(strict=True)
