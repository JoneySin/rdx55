"""Suggestions operations. Context supplies runtime dependencies."""

import re
import asyncio
import unicodedata
from difflib import SequenceMatcher


def _spell_words(text, max_words):
    text = unicodedata.normalize("NFKC", text[:512]).casefold()
    chars = (c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in text)
    return [word[:40] for word in "".join(chars).split()[:max_words]]


def _spell_score(ctx, words, title):
    title_words = ctx._spell_words(title, 32)
    if not title_words:
        return 0.0
    scores = []
    for word in words:
        best = max(SequenceMatcher(None, word, token, autojunk=False).ratio() for token in title_words)
        if best < 0.65:
            return 0.0
        scores.append(best)
    score = sum(scores) / len(scores)
    return score if score >= 0.72 else 0.0


def _spell_fragments(words):
    fragments = []
    for word in sorted((w for w in words if len(w) >= 4), key=len, reverse=True)[:3]:
        for start in (0, (len(word) - 3) // 2, len(word) - 3):
            fragment = word[start : start + 3]
            if fragment not in fragments:
                fragments.append(fragment)
    return fragments


async def get_db_spell_suggestions(ctx, query, limit=5, collection_type="all"):
    if collection_type == "all" and ctx._master_col() is not None:
        collection_type = "master"
    loop = asyncio.get_running_loop()
    gate = ctx._SPELL_LOOKUP_GATES.get(loop)
    if gate is None:
        gate = ctx._SPELL_LOOKUP_GATES[loop] = asyncio.Semaphore(2)
    if gate.locked():
        return []
    async with gate:
        try:
            return await asyncio.wait_for(
                ctx._find_db_spell_suggestions(query, limit, collection_type), timeout=8
            )
        except asyncio.TimeoutError:
            ctx.logger.warning("Spell suggestion lookup timed out")
            return []


async def _find_db_spell_suggestions(ctx, query, limit, collection_type):
    q = str(query or "").strip()
    words = ctx._spell_words(q, 8)
    if not words or len(q) > 120 or limit <= 0:
        return []
    limit = min(limit, 5)
    cols = (
        [ctx.primary, ctx.cloud, ctx.archive]
        if collection_type == "all"
        else [ctx.COLLECTIONS.get(collection_type, ctx.primary)]
    )
    text_query = " ".join(words)
    fragments = ctx._spell_fragments(words)

    async def candidates_from(col, use_text):
        try:
            if use_text:
                cursor = col.find(
                    {"$text": {"$search": text_query}}, {"file_name": 1, "score": {"$meta": "textScore"}}
                )
                cursor = cursor.sort([("score", {"$meta": "textScore"})])
            else:
                cursor = col.find(
                    {
                        "$or": [
                            {"file_name": re.compile(re.escape(part), re.IGNORECASE)} for part in fragments
                        ]
                    },
                    {"file_name": 1},
                )
            return (
                await cursor.limit(ctx._SPELL_CANDIDATES_PER_COLLECTION)
                .max_time_ms(ctx._SPELL_MAX_TIME_MS)
                .to_list(length=ctx._SPELL_CANDIDATES_PER_COLLECTION)
            )
        except Exception as exc:
            ctx.logger.warning("Spell candidate lookup failed in %s: %s", col.name, exc)
            return []

    tasks = [candidates_from(col, True) for col in cols]
    if fragments:
        tasks.extend(candidates_from(col, False) for col in cols)
    rows = await asyncio.gather(*tasks)
    ranked, seen = [], set()
    examined = 0
    for row in rows:
        for doc in row:
            examined += 1
            if examined % 5 == 0:
                await asyncio.sleep(0)
            name = doc.get("file_name")
            if not isinstance(name, str):
                continue
            title = re.sub(r"\s+", " ", name).strip()
            key = title.casefold()
            if not title or key in seen or key == q.casefold():
                continue
            seen.add(key)
            score = ctx._spell_score(words, title)
            if score:
                ranked.append((score, title))
    ranked.sort(key=lambda item: (-item[0], item[1].casefold()))

    async def searchable(title):
        try:
            files, _, _, _ = await ctx.get_search_results(
                title, 1, 0, collection_type=collection_type, bypass_count=True
            )
            return bool(files)
        except Exception as exc:
            ctx.logger.warning("Spell suggestion verification failed: %s", exc)
            return False

    verified = []
    candidates = [title for _, title in ranked[: ctx._SPELL_MAX_VERIFICATIONS]]
    for offset in range(0, len(candidates), 3):
        batch = candidates[offset : offset + 3]
        checks = await asyncio.gather(*(searchable(title) for title in batch))
        verified.extend(title for title, ok in zip(batch, checks) if ok)
        if len(verified) >= limit:
            break
    return verified[:limit]
