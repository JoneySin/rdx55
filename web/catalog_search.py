"""Bounded listing queries for directories, playlists and media management."""
import re

CARD_FIELDS = dict.fromkeys((
    "_id", "title", "name", "category", "cover_image", "created_at",
    "photo_revision", "photo_updated_at",
), 1)
CATALOG_PAGE_SIZE = 20
CATALOG_SORT = [("created_at", -1), ("_id", -1)]


def parse_catalog_offset(value):
    try:
        return max(0, min(int(value), 2**63 - 1))
    except (ValueError, OverflowError, TypeError):
        return 0


def recycle_window(params):
    start = max(0, int(params.get("offset", 0)))
    length = min(100, max(1, int(params.get("limit", 24))))
    return start, length


def literal_filter(text, *fields):
    if not text:
        return {}
    pattern = {"$regex": re.escape(text), "$options": "i"}
    clauses = [{field: pattern} for field in fields]
    return clauses[0] if len(clauses) == 1 else {"$or": clauses}


def directory_filter(params, kind, role):
    profile = kind == "actor"
    query = literal_filter(params.get("q", "").strip(), "name" if profile else "title", "tags")
    if profile:
        category = params.get("cat", "all")
        if category != "all":
            query["category"] = category
        return query
    category = params.get("category", "All").strip()
    missing = {"$in": ["", None, "Uncategorized"]}
    if category == "__needs_details" and role == "admin":
        query["$and"] = [{"$or": [{"category": missing}, {"description": {"$in": ["", None]}}]}]
    elif category == "Uncategorized":
        query["category"] = missing
    elif category and category != "All":
        query["category"] = category
    return query


async def window(collection, query, offset, size, *, fields=None, order=CATALOG_SORT):
    cursor = collection.find(query, fields) if fields is not None else collection.find(query)
    cursor = cursor.sort(order).skip(offset).limit(size + 1)
    rows = await cursor.to_list(length=size + 1)
    return rows[:size], len(rows) > size


async def catalog_page(collection, query, offset=0):
    return await window(collection, query, parse_catalog_offset(offset), CATALOG_PAGE_SIZE,
                        fields=CARD_FIELDS)
