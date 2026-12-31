import sys
from functools import partial
from database import indexing
from database import statistics
from database import metadata
from database import queries
from database import suggestions
from database import timeline
from database import deletion
from database import recovery
from database import catalog

from database.search import SearchPlan, SearchRepository, missing_index, page as search_page
import logging
import os
from functools import wraps
from lru import LRU
import re
import asyncio
import time
import weakref
from bson.objectid import ObjectId
from bson import BSON
from pymongo.errors import DuplicateKeyError, OperationFailure
from pyrogram.file_id import FileId
from pyrogram.errors import FloodWait
from database.connection import client as client, database as db
from info import USE_CAPTION_FILTER, DELETE_CHANNEL
from utils import temp
from library_maintenance import (
    ERROR_FIELD,
    FAILED_QUERY,
    PROBE_ERROR_FIELD,
    RESOLUTION_FAILURE_FIELD,
    RETRY_FIELD,
    has_repair_failure,
)
from media_probe import should_probe_media, probe_telegram_file

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)

primary = db["Primary"]
cloud = db["Cloud"]
archive = db["Archive"]
master = db["Master"]
actors = db["Actors"]
posts = db["Posts"]
groups = db["QualityGroups"]
group_seq = db["QualityGroupSeq"]
group_search_cursors = db["GroupSearchCursors"]
recycle_bin = db["RecycleBin"]

COLLECTIONS = {
    "primary": primary,
    "cloud": cloud,
    "archive": archive,
    "master": master,
    "actors": actors,
}

FILE_COLLECTIONS = {k: v for k, v in COLLECTIONS.items() if k != "actors"}


def _master_col():
    return FILE_COLLECTIONS.get("master")


def source_file_collections():
    return {k: v for k, v in FILE_COLLECTIONS.items() if k != "master"}


def _master_cols_for_groups():
    mcol = _master_col()
    if mcol is not None:
        return [mcol]
    return [primary, cloud, archive]


_insert_missing_into_master = partial(indexing._insert_missing_into_master, _context)


prune_master_orphans = partial(indexing.prune_master_orphans, _context)

_pull_master_tags = partial(indexing._pull_master_tags, _context)


_stats_cache = None
_stats_cache_time = 0
STATS_CACHE_TTL = 60

GROUP_LIBRARY_ORDER = [("created_at", -1), ("num", -1), ("_id", -1)]
RECENT_ORDER = [("added_on", -1), ("_id", -1)]
RECYCLE_ORDER = [("deleted_at", -1), ("_id", -1)]


ensure_indexes = partial(indexing.ensure_indexes, _context)


db_count_documents = partial(statistics.db_count_documents, _context)


get_saved_group_counts = partial(statistics.get_saved_group_counts, _context)


get_directory_counts = partial(statistics.get_directory_counts, _context)


get_post_category_counts = partial(statistics.get_post_category_counts, _context)

META_SCHEMA_VERSION = 2

build_media_meta = partial(metadata.build_media_meta, _context)

msg_media = metadata.msg_media

_DOC_MIME_TYPE_MAP = (
    ("video/", "video"),
    ("audio/", "audio"),
)

media_true_type = partial(metadata.media_true_type, _context)

# v1 was also written by indexing. Only a successful library repair writes v2.
RESOLUTION_PROBE_VERSION = 2
RESOLUTION_MANUAL_FIELD = "_resolution_manual_complete"
# quality_override is only written by the admin file editor. It also covers
# existing admin edits made before a poster was required to clear a failure.
ADMIN_QUALITY = re.compile(r"\S")
NO_ADMIN_QUALITY = {"quality_override": {"$not": ADMIN_QUALITY}}
# The former _resolution_policy is present on some existing files. Only
# first inserts after this rollout carry the new marker, including mirrors.
RESOLUTION_POLICY_FIELD = "_library_repair_v"
SAVED_THUMBNAIL = re.compile(r"^(?:TG_ID:(?!NO_THUMB$)|https?://)\S+$", re.I)
LEGACY_POSTER = {RESOLUTION_POLICY_FIELD: {"$exists": False}, "thumb_url": SAVED_THUMBNAIL}
# A saved poster never waives a failed or interrupted repair.
ACCEPTED_LEGACY_FILE = {**LEGACY_POSTER, "$nor": FAILED_QUERY["$or"]}
UNVERIFIED_RESOLUTION = {
    **NO_ADMIN_QUALITY,
    "meta.resolution_probe_v": {"$ne": RESOLUTION_PROBE_VERSION},
    "$nor": [ACCEPTED_LEGACY_FILE],
}


has_legacy_poster = partial(metadata.has_legacy_poster, _context)


resolution_status = partial(metadata.resolution_status, _context)


editor_verification_status = partial(metadata.editor_verification_status, _context)


reconcile_manual_resolution = partial(metadata.reconcile_manual_resolution, _context)


build_meta_migration_query = partial(metadata.build_meta_migration_query, _context)

apply_media_meta_update = partial(metadata.apply_media_meta_update, _context)


_prepare_file_fields = partial(metadata._prepare_file_fields, _context)


_recent_pages = LRU(16)
_recent_positions = LRU(256)
_recent_generation = 0


def invalidate_recent():
    global _recent_generation
    global _stats_cache
    _stats_cache = None
    _recent_generation += 1
    _recent_pages.clear()
    _recent_positions.clear()


def _changes_library(operation):
    @wraps(operation)
    async def wrapped(*args, **kwargs):
        try:
            return await operation(*args, **kwargs)
        finally:
            invalidate_recent()

    return wrapped


stored_thumbnail_fields = indexing.stored_thumbnail_fields


best_thumbnail_id = indexing.best_thumbnail_id


_probe_resume_at = 0.0
_probe_all = os.getenv("INDEX_PROBE_ALL", "").lower() in ("1", "true", "yes")


_index_probe = partial(indexing._index_probe, _context)


_index_retry = partial(indexing._index_retry, _context)


@_changes_library
async def save_files_batch(medias, collection_type="primary", *, client=None):
    return await indexing.save_files_batch(_context, medias, collection_type, client=client)


_MASTER_SYNC_STATE = {"running": False}

is_master_sync_running = partial(indexing.is_master_sync_running, _context)


@_changes_library
async def sync_master_collection(batch_size=500):
    return await indexing.sync_master_collection(_context, batch_size)


master_needs_backfill = partial(indexing.master_needs_backfill, _context)


propagate_file_fields = partial(indexing.propagate_file_fields, _context)


propagate_file_edit = partial(indexing.propagate_file_edit, _context)

ALLOWED_SHORT = {"hd", "4k", "3d", "8k", "5.1", "7.1", "kg", "rr", "uhd", "hevc", "x265", "x264"}

_build_regex = partial(queries._build_regex, _context)

FILE_PROJECTION = {
    "_id": 1,
    "file_name": 1,
    "file_size": 1,
    "file_type": 1,
    "file_ref": 1,
    "caption": 1,
    "thumb_url": 1,
    "thumb_revision": 1,
    "duration": 1,
    "duration_seconds": 1,
    "meta": 1,
    "quality_override": 1,
    "group_id": 1,
    "group_auto_excluded": 1,
}
FILE_PROJECTION_SCORED = {**FILE_PROJECTION, "score": {"$meta": "textScore"}}

_FILENAME_RES_RE = re.compile(r"(?<![A-Za-z0-9])(\d{3,4})[x×](\d{3,4})(?![A-Za-z0-9])", re.IGNORECASE)
_FILENAME_QUALITY_RE = re.compile(
    r"(?<![A-Za-z0-9])((?:240|360|480|540|576|720|1080|1440|2160|4320)\s*p|[48]k|uhd)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_RES_MIN_W, _RES_MAX_W = 320, 7680
_RES_MIN_H, _RES_MAX_H = 200, 4320

get_resolution_text = partial(metadata.get_resolution_text, _context)

doc_resolution_text = partial(metadata.doc_resolution_text, _context)

_strict_text_query = queries._strict_text_query

build_query_filter = partial(queries.build_query_filter, _context)

_apply_group_filter = queries._apply_group_filter


_tag_docs = queries._tag_docs

_plan = partial(queries._plan, _context)


_search = partial(queries._search, _context)


get_search_results = partial(queries.get_search_results, _context)


_SPELL_CANDIDATES_PER_COLLECTION = 50
_SPELL_MAX_VERIFICATIONS = 12
_SPELL_MAX_TIME_MS = 1200
_SPELL_LOOKUP_GATES = weakref.WeakKeyDictionary()


_spell_words = suggestions._spell_words


_spell_score = partial(suggestions._spell_score, _context)


_spell_fragments = suggestions._spell_fragments


get_db_spell_suggestions = partial(suggestions.get_db_spell_suggestions, _context)


_find_db_spell_suggestions = partial(suggestions._find_db_spell_suggestions, _context)


_after_recent = timeline._after_recent


get_recent_files = partial(timeline.get_recent_files, _context)


_send_permanent_delete_backup = partial(deletion._send_permanent_delete_backup, _context)


_move_to_recycle = partial(deletion._move_to_recycle, _context)


_recycle_and_delete = partial(deletion._recycle_and_delete, _context)


preview_source_delete = partial(deletion.preview_source_delete, _context)


execute_source_delete_preview = partial(deletion.execute_source_delete_preview, _context)


@_changes_library
async def delete_files(
    query, collection_type="all", deleted_by=None, *, detailed=False, cleanup_results=None
):
    return await deletion.delete_files(
        _context, query, collection_type, deleted_by, detailed=detailed, cleanup_results=cleanup_results
    )


@_changes_library
async def hide_from_master(file_id, deleted_by=None, *, expected_doc=None):
    return await deletion.hide_from_master(_context, file_id, deleted_by, expected_doc=expected_doc)


@_changes_library
async def hide_matching_files(query, deleted_by=None, *, detailed=False, cleanup_results=None):
    return await deletion.hide_matching_files(
        _context, query, deleted_by, detailed=detailed, cleanup_results=cleanup_results
    )


@_changes_library
async def delete_single_file(file_id, collection_type="primary", deleted_by=None, *, expected_doc=None):
    return await deletion.delete_single_file(
        _context, file_id, collection_type, deleted_by, expected_doc=expected_doc
    )


@_changes_library
async def permanently_delete_source_file(file_id, collection_type):
    return await deletion.permanently_delete_source_file(_context, file_id, collection_type)


list_recycle_files = partial(deletion.list_recycle_files, _context)


recycle_file_count = partial(deletion.recycle_file_count, _context)


_restore_group_membership = partial(recovery._restore_group_membership, _context)


get_recycle_original = partial(recovery.get_recycle_original, _context)


_preserve_admin_thumb = recovery._preserve_admin_thumb


_restore_revision = recovery._restore_revision


_restore_conflict = partial(recovery._restore_conflict, _context)


_replace_if_unchanged = recovery._replace_if_unchanged


_restore_source_mirror = partial(recovery._restore_source_mirror, _context)


# A short-lived bin-entry claim prevents concurrent restore/purge decisions from
# both acting on the same saved version. The lease recovers after process death.
_RESTORE_LEASE_SECONDS = 1800


_unclaimed_bin_filter = recovery._unclaimed_bin_filter


@_changes_library
async def restore_recycle_file(recycle_id, *, replace=False, revision=None):
    return await recovery.restore_recycle_file(_context, recycle_id, replace=replace, revision=revision)


_restore_journal_mirror = partial(recovery._restore_journal_mirror, _context)


_restore_progress_matches = recovery._restore_progress_matches


_restore_claimed_item = partial(recovery._restore_claimed_item, _context)


purge_recycle_file = partial(recovery.purge_recycle_file, _context)


get_file_details = partial(catalog.get_file_details, _context)

# file_ids is the authoritative ordered list; files stores searchable ID/name snapshots.
GROUP_PROJECTION = {
    "name": 1,
    "num": 1,
    "file_ids": 1,
    "files": 1,
    "auto_created": 1,
    "auto_keys": 1,
    "excluded": 1,
    "group_type": 1,
    "episode_order": 1,
    "episode_labels": 1,
    "quality_labels": 1,
    "episode_meta": 1,
    "actors": 1,
    "caption": 1,
    "thumb_fid": 1,
    "thumb_col": 1,
    "thumb_url": 1,
    "thumb_revision": 1,
    "updated_at": 1,
    "scanned_at": 1,
}


_GROUP_ID_QUERY = re.compile(r"^(?:\s*#\d+\s*[,;]?\s*)+$")

_GROUP_TAG_CACHE = {}
_GROUP_TAG_CACHE_TTL = 300
_group_tag_generation = 0


def invalidate_group_tag_cache():
    global _group_tag_generation
    _group_tag_generation += 1
    _GROUP_TAG_CACHE.clear()


group_tag_gids = partial(catalog.group_tag_gids, _context)


group_tag_or_clause = partial(catalog.group_tag_or_clause, _context)


is_group_id_query = partial(catalog.is_group_id_query, _context)


group_tag_search_flt = partial(catalog.group_tag_search_flt, _context)


search_groups = partial(catalog.search_groups, _context)


get_groups_by_ids = partial(catalog.get_groups_by_ids, _context)


get_group_for_file = partial(catalog.get_group_for_file, _context)


lookup_file_documents = partial(catalog.lookup_file_documents, _context)


get_files_by_ids = partial(catalog.get_files_by_ids, _context)

_MONGO_ENGLISH_STOP_WORDS = frozenset(
    """
a about above after again against all am an and any are as at be because been
before being below between both but by cannot could did do does doing down during
each few for from further had has have having he her here hers herself him
himself his how i if in into is it its itself me more most my myself no nor not
of off on once only or other ought our ours ourselves out over own same she
should so some such than that the their theirs them themselves then there these
they this those through to too under until up very was we were what when where
which while who whom why with would you your yours yourself yourselves
""".split()
)


find_phrase_files = partial(catalog.find_phrase_files, _context)

encode_file_id = metadata.encode_file_id

unpack_new_file_id = partial(metadata.unpack_new_file_id, _context)

build_actor_search_filter = partial(catalog.build_actor_search_filter, _context)


delete_actor_profile = partial(catalog.delete_actor_profile, _context)

delete_gallery_image_by_index = partial(catalog.delete_gallery_image_by_index, _context)
