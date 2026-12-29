# List requests never need full galleries, video lists, links or descriptions.
CARD_FIELDS = {field: 1 for field in (
    '_id', 'title', 'name', 'category', 'cover_image', 'created_at', 'photo_revision', 'photo_updated_at'
)}
CATALOG_PAGE_SIZE = 20
CATALOG_SORT = [('created_at', -1), ('_id', -1)]


def parse_catalog_offset(value):
    try:
        return min(2**63 - 1, max(0, int(value)))
    except (TypeError, ValueError, OverflowError):
        return 0


async def catalog_page(collection, query, offset=0):
    offset = parse_catalog_offset(offset)
    docs = await (collection.find(query, CARD_FIELDS).sort(CATALOG_SORT).skip(offset)
                  .limit(CATALOG_PAGE_SIZE + 1).to_list(length=CATALOG_PAGE_SIZE + 1))
    return docs[:CATALOG_PAGE_SIZE], len(docs) > CATALOG_PAGE_SIZE
