"""Statistics operations. Context supplies runtime dependencies."""

import asyncio
import time


async def db_count_documents(ctx):
    if ctx._stats_cache and time.monotonic() - ctx._stats_cache_time < ctx.STATS_CACHE_TTL:
        return dict(ctx._stats_cache)
    generation = ctx._recent_generation
    sources = {
        "primary": ctx.primary,
        "cloud": ctx.cloud,
        "archive": ctx.archive,
        "master": ctx._master_col(),
    }

    async def counts(col):
        if col is None:
            return 0, 0
        return await asyncio.gather(
            col.estimated_document_count(),
            col.count_documents({"thumb_url": ctx.SAVED_THUMBNAIL}),
        )

    pairs = await asyncio.gather(*(counts(col) for col in sources.values()), return_exceptions=True)
    result = {}
    valid = True
    for name, pair in zip(sources, pairs):
        if isinstance(pair, BaseException):
            if not isinstance(pair, Exception):
                raise pair
            ctx.logger.warning("Statistics unavailable for %s", name, exc_info=pair)
            valid = False
            pair = (0, 0)
        result[name], result[name + "_thumb"] = pair
    for suffix in ("", "_thumb"):
        result["total" + suffix] = sum(result[name + suffix] for name in sources if name != "master")
    result["master_total"] = result["master"]
    if valid and generation == ctx._recent_generation:
        ctx._stats_cache = dict(result)
        ctx._stats_cache_time = time.monotonic()
    return result


async def get_saved_group_counts(ctx):
    pipeline = [
        {
            "$group": {
                "_id": {
                    "$cond": [
                        {"$eq": [{"$ifNull": ["$group_type", "quality"]}, "series"]},
                        "series",
                        "quality",
                    ]
                },
                "count": {"$sum": 1},
            }
        }
    ]
    counts = {"quality": 0, "series": 0}
    try:
        async for row in await ctx.groups.aggregate(pipeline):
            counts[row["_id"]] = row["count"]
    except Exception:
        ctx.logger.exception("Could not count saved groups")
        raise
    return {"total": counts["quality"] + counts["series"], **counts}


async def get_directory_counts(ctx):
    try:
        pipeline = [{"$group": {"_id": "$category", "count": {"$sum": 1}}}]
        total = apps = websites = 0
        async for row in await ctx.actors.aggregate(pipeline):
            total += row["count"]
            if row["_id"] == "app":
                apps += row["count"]
            elif row["_id"] == "website":
                websites += row["count"]
        return total, total - apps - websites, apps, websites
    except Exception as e:
        ctx.logger.error(f"Directory Stats Error: {e}")
        return 0, 0, 0, 0


async def get_post_category_counts(ctx):
    counts = {}
    try:
        pipeline = [{"$group": {"_id": {"$ifNull": ["$category", "Uncategorized"]}, "count": {"$sum": 1}}}]
        async for doc in await ctx.posts.aggregate(pipeline):
            counts[doc["_id"]] = doc["count"]
    except Exception as e:
        ctx.logger.error(f"Post Stats Error: {e}")
    return (
        sum(counts.values()),
        counts.get("Movies", 0),
        counts.get("Web Series", 0),
        counts.get("App Video", 0),
        counts.get("Porn", 0),
    )
