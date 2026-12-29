CATALOG_PAGE_SIZE = 20
CATALOG_SORT = [('created_at', -1), ('_id', -1)]


def parse_catalog_offset(value):
    try:
        return min(2**63 - 1, max(0, int(value)))
    except (TypeError, ValueError, OverflowError):
        return 0


async def catalog_page(collection, query, offset=0, sort=None, projection=None):
    offset = parse_catalog_offset(offset)
    cursor = collection.find(query, projection) if projection is not None else collection.find(query)
    docs = await (cursor.sort(CATALOG_SORT if sort is None else sort).skip(offset)
                  .limit(CATALOG_PAGE_SIZE + 1).to_list(length=CATALOG_PAGE_SIZE + 1))
    return docs[:CATALOG_PAGE_SIZE], len(docs) > CATALOG_PAGE_SIZE
