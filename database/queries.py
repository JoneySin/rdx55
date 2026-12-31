"""Queries operations. Context supplies runtime dependencies."""

import re
from pymongo.errors import OperationFailure


def _build_regex(ctx, query: str):
    query = " ".join(query.split())
    if not query:
        return None
    q_lower = query.lower()

    if len(query) < 2 or (len(query) == 2 and q_lower not in ctx.ALLOWED_SHORT):
        return None
    if " " not in query:
        raw = r"(\b|[\.\+\-_])" + re.escape(query) + r"(\b|[\.\+\-_])"
    else:
        raw = re.escape(query).replace(r"\ ", r".*[\s\.\+\-_]")

    try:
        return re.compile(raw, flags=re.IGNORECASE)
    except Exception:
        return re.compile(re.escape(query), flags=re.IGNORECASE)


def _strict_text_query(raw_query: str) -> str:
    clean = (raw_query or "").replace('"', "").replace("'", "").strip()
    words = clean.split()
    return " ".join(f'"{w}"' for w in words)


def build_query_filter(ctx, raw_query: str, regex, lang=None):
    strict_query = ctx._strict_text_query(raw_query)
    if strict_query:
        flt = {"$text": {"$search": strict_query}}
        if lang:
            flt = {"$and": [flt, {"file_name": re.compile(lang, re.IGNORECASE)}]}
        return flt, True

    if regex:
        flt = (
            {"$or": [{"file_name": regex}, {"caption": regex}]}
            if ctx.USE_CAPTION_FILTER
            else {"file_name": regex}
        )
        if lang:
            flt = {"$and": [flt, {"file_name": re.compile(lang, re.IGNORECASE)}]}
        return flt, False

    return None, False


def _apply_group_filter(flt, exclude_grouped=False, grouped_only=False):
    if exclude_grouped:
        return {"$and": [flt, {"group_id": {"$exists": False}}]}
    if grouped_only:
        return {"$and": [flt, {"group_id": {"$exists": True}}]}
    return flt


def _tag_docs(docs, col_name: str):
    for doc in docs:
        doc["file_id"] = doc["_id"]
        doc["source_col"] = col_name
    return docs


def _plan(ctx, query, scored):
    return ctx.SearchPlan(query, ctx.FILE_PROJECTION_SCORED if scored else ctx.FILE_PROJECTION, scored)


async def _search(
    ctx,
    col,
    raw_query: str,
    regex,
    offset: int,
    limit: int,
    lang=None,
    bypass_count=False,
    exclude_grouped=False,
    grouped_only=False,
    cached_total=None,
):
    flt, is_text = ctx.build_query_filter(raw_query, regex, lang)
    flt, is_text = await ctx.group_tag_search_flt(raw_query, regex, flt, is_text)
    if not flt:
        return [], 0
    flt = ctx._apply_group_filter(flt, exclude_grouped, grouped_only)

    try:
        docs = await ctx._plan(flt, is_text).read(col, offset, limit)
        # An empty later text page must not restart the search in another order.
        if is_text and offset and not docs and await col.find(flt, {"_id": 1}).limit(1).to_list(length=1):
            return [], 0
        fallback = is_text and not docs
    except OperationFailure as exc:
        # A missing text index should not break Mini App or bot searches during
        # an index rebuild. Preserve other database errors for the caller.
        if (
            not ctx.missing_index(exc)
            or not ctx._strict_text_query(raw_query)
            or ctx.is_group_id_query(raw_query)
        ):
            raise
        fallback = True
        cached_total = None
    if fallback:
        flt, _ = ctx.build_query_filter("", regex, lang)
        if not is_text:
            # Mixed text/tag queries still need their independent tag matches.
            clause = await ctx.group_tag_or_clause(raw_query, regex)
            if clause:
                flt = {"$or": [flt, clause]} if flt else clause
        if not flt:
            return [], 0
        flt = ctx._apply_group_filter(flt, exclude_grouped, grouped_only)
        docs = await ctx._plan(flt, False).read(col, offset, limit)

    if not docs:
        return [], 0
    count = (
        0 if bypass_count else (cached_total if cached_total is not None else await col.count_documents(flt))
    )
    return docs, count


async def get_search_results(
    ctx,
    query,
    max_results,
    offset=0,
    lang=None,
    collection_type="primary",
    bypass_count=False,
    cached_counts=None,
    counts_out=None,
    exclude_grouped=False,
    grouped_only=False,
):
    source = "master" if collection_type == "all" and ctx._master_col() is not None else collection_type
    raw = str(query or "").strip()
    if not raw or max_results <= 0:
        return [], "", 0, source
    offset = max(0, offset)
    regex = ctx._build_regex(raw)
    if source != "all":
        rows, count = await ctx._search(
            ctx.COLLECTIONS.get(source, ctx.primary),
            raw,
            regex,
            offset,
            max_results + int(bypass_count),
            lang,
            bypass_count,
            exclude_grouped,
            grouped_only,
            (cached_counts or {}).get(source),
        )
        if counts_out is not None:
            counts_out[source] = count
        label = "All" if source == "master" else source.capitalize()
        return ctx.search_page(rows, label, offset, max_results, None if bypass_count else count)

    sources = {"primary": ctx.primary, "cloud": ctx.cloud, "archive": ctx.archive}
    query_filter, scored = ctx.build_query_filter(raw, regex, lang)
    if not query_filter:
        return [], "", 0, source
    query_filter, scored = await ctx.group_tag_search_flt(raw, regex, query_filter, scored)

    async def read(flt, score, cached):
        plan = ctx._plan(ctx._apply_group_filter(flt, exclude_grouped, grouped_only), score)
        return await ctx.SearchRepository(sources, plan).fetch(
            offset, max_results, bypass_count, cached, counts_out
        )

    try:
        return await read(query_filter, scored, cached_counts)
    except OperationFailure as exc:
        if not ctx.missing_index(exc) or ctx.is_group_id_query(raw) or not ctx._strict_text_query(raw):
            raise
        fallback, _ = ctx.build_query_filter("", regex, lang)
        clause = await ctx.group_tag_or_clause(raw, regex) if not scored else None
        if clause:
            fallback = {"$or": [fallback, clause]} if fallback else clause
        if not fallback:
            return [], "", 0, "None"
        return await read(fallback, False, None)
