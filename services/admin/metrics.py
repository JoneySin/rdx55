"""Shared dashboard and Telegram status reads with independent failure handling."""

import asyncio
import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Overview:
    files: dict
    users: int
    directories: tuple
    posts: tuple
    deleted: int | None


async def metric(read, default):
    try:
        return await read()
    except Exception:
        logger.warning("Metric unavailable: %s", getattr(read, "__name__", "counter"), exc_info=True)
        return default


async def overview(source, users):
    files, count, directories, posts, deleted = await asyncio.gather(
        metric(source.db_count_documents, {}),
        metric(users.total_users_count, 0),
        metric(source.get_directory_counts, (0,) * 4),
        metric(source.get_post_category_counts, (0,) * 5),
        metric(source.recycle_file_count, None),
    )
    return Overview(files if isinstance(files, dict) else {}, count, directories, posts, deleted)
