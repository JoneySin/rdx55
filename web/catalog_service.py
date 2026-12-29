"""Catalog request parsing, dispatch and pagination independent of HTTP."""
from dataclasses import dataclass
import asyncio
import time

from runtime_core import SharedJobs


class InvalidOffset(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Search:
    text: str
    source: str
    mode: str
    cursor: str
    kind: str

    @classmethod
    def parse(cls, params, default_mode):
        source = params.get("col", "all").lower()
        kind = "raw"
        if source in {"master", "all"} and params.get("group") == "1":
            value = params.get("gf", "all").lower()
            kind = "single" if value == "ungroup" else value
            if kind not in {"quality", "series", "group", "single"}:
                kind = "all"
        return cls(params.get("q", "").strip(), source,
                   params.get("mode", default_mode).lower(), params.get("offset", "0"), kind)

    def offset(self):
        try:
            return max(0, int(self.cursor))
        except ValueError:
            if self.kind == "single":
                raise InvalidOffset("Invalid file offset. Start the search again.") from None
            return 0


class Catalog:
    """Keep page data separate from the requesting user's permissions."""

    def __init__(self, store, clock=time.monotonic):
        self.clock = clock
        self.store = store
        self.jobs = SharedJobs()

    async def grouped(self, text, source, cursor, limit, mode, only_groups):
        db = self.store
        args = text, source, cursor, limit, mode, only_groups
        if cursor != "0" or db.FILE_COLLECTIONS.get("master") is None:
            return await db._collection_results_page(*args)

        def generation():
            return db._SEARCH_CACHE_EPOCH, db.library_db._recent_generation, id(db.groups)

        version = generation()
        key = (*version, *args)
        cached = db._master_pages.get(key)
        if cached and cached[0] > self.clock():
            return cached[1]

        async def fetch():
            page = await db._collection_results_page(*args)
            if text and version == generation() and sum(len(c.get("variants", ())) for c in page[0]) <= 300:
                db._master_pages[key] = self.clock() + db._MASTER_SEARCH_TTL, page
            return page

        return await self.jobs.read(("grouped", key), fetch)

    async def files(self, query, offset, limit, user):
        db = self.store
        text, source, mode = query.text, query.source, query.mode
        if not text:
            docs, after = await db.get_recent_files(limit, offset, source, cache_first=True)
            return db._build_results_list(docs, mode), after

        version = db._SEARCH_CACHE_EPOCH
        trend = source, mode, text.lower(), limit
        cached = db.TRENDING_CACHE.get(trend) if not offset else None
        if cached and cached["expiry"] > time.time():
            rows, after = cached["results"], cached["next_offset"]
        else:
            key = user, text, source, mode, offset, limit
            if key in db.PREFETCH_CACHE:
                docs, after = db.PREFETCH_CACHE[key]
                del db.PREFETCH_CACHE[key]
            else:
                docs, after = await self.jobs.read(
                    ("files", version, text, source, offset, limit),
                    lambda: db._fetch_page(text, source, offset, limit))
            rows = db._build_results_list(docs, mode)
            if rows and not offset and version == db._SEARCH_CACHE_EPOCH:
                db.TRENDING_CACHE[trend] = dict(results=rows, next_offset=after,
                                                expiry=time.time() + db.TRENDING_CACHE_TTL)
        if after and db._PREFETCH_NEXT_PAGE and version == db._SEARCH_CACHE_EPOCH:
            asyncio.create_task(db.bg_prefetch_worker(user, text, source, mode, after, limit))
        return rows, after

    async def page(self, query, user, admin):
        db = self.store
        limit = db.MAX_WEB_RESULTS
        start = 0
        if query.kind in {"single", "raw"}:
            start = query.offset()
            if query.kind == "single":
                docs, after = await db._ordered_file_page(query.text, query.source, start, limit)
                rows = db._build_results_list(docs, query.mode)
            else:
                files, after = await self.files(query, start, limit, user)
                rows = await db._finalize(files, False, "all", query.mode)
        else:
            args = query.text, query.source, query.cursor, limit, query.mode
            if query.kind in {"quality", "series"}:
                rows, after = await db._grouped_cursor_page(*args, query.kind)
            else:
                rows, after = await self.grouped(*args, query.kind == "group")
        result = dict(results=rows, total=start + len(rows) + int(bool(after)),
                      next_offset=after, is_admin=admin)
        if query.kind != "raw" or not query.text:
            result["is_recent"] = not query.text
        return result
