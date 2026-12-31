"""Ordered MongoDB pagination shared by the bot and the web catalog."""

import asyncio
from dataclasses import dataclass
from pymongo.errors import OperationFailure


@dataclass(frozen=True, slots=True)
class SearchPlan:
    query: dict
    fields: dict
    scored: bool

    async def read(self, collection, offset, limit):
        if limit <= 0:
            return []
        order = [("_id", -1)]
        if self.scored:
            order.insert(0, ("score", {"$meta": "textScore"}))
        cursor = collection.find(self.query, self.fields).sort(order).skip(offset).limit(limit)
        docs = await cursor.to_list(length=limit)
        for doc in docs:
            doc.update(file_id=doc["_id"], source_col=collection.name.lower())
        return docs


def source_label(names):
    return "All" if len(names) > 1 else (names[0].capitalize() if names else "None")


def page(rows, source, offset, size, total=None):
    if total is None:
        total = offset + len(rows)
    following = offset + size if total > offset + size else ""
    return rows[:size], following, total, source


class SearchRepository:
    def __init__(self, sources, plan):
        self.sources = sources
        self.plan = plan

    async def counted(self, offset, size, cached, output):
        names = tuple(self.sources)
        if cached and all(name in cached for name in names):
            counts = {name: cached[name] for name in names}
        else:
            values = await asyncio.gather(
                *(col.count_documents(self.plan.query) for col in self.sources.values())
            )
            counts = dict(zip(names, values))
        if output is not None:
            output.update(counts)
        # Counts make the source intersections independent. A page spanning
        # two collections does not have to wait for two sequential round trips.
        reads = []
        base = 0
        for name, col in self.sources.items():
            end = base + counts[name]
            start = max(offset, base)
            take = min(end, offset + size) - start
            if take > 0:
                reads.append(self.plan.read(col, start - base, take))
            base = end
        chunks = await asyncio.gather(*reads)
        rows = [item for chunk in chunks for item in chunk]
        active = [name for name in names if counts[name]]
        return page(rows, source_label(active), offset, size, base)

    async def lookahead(self, offset, size):
        rows, used = [], []
        skip = offset
        for name, col in self.sources.items():
            docs = await self.plan.read(col, skip, size + 1 - len(rows))
            if not docs and skip:
                skip = max(0, skip - await col.count_documents(self.plan.query))
                continue
            skip = 0
            if docs and len(rows) < size:
                used.append(name)
            rows.extend(docs)
            if len(rows) > size:
                break
        return page(rows, source_label(used), offset, size)

    async def fetch(self, offset, size, bypass_count, cached, output):
        if bypass_count:
            return await self.lookahead(offset, size)
        return await self.counted(offset, size, cached, output)


def missing_index(error):
    return isinstance(error, OperationFailure) and error.code in (27, 291)
