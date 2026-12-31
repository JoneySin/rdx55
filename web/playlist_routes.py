import sys
from services.admin import playlists as playlist_service

"""Admin-only shared playlists of individually selected library files."""
import logging
import re
import time
from functools import wraps

from aiohttp import web
from bson import ObjectId
from web.web_assets import build_page, fast_json, get_auth, DEFAULT_MEDIA_MODE
from web import search_api
from database.ia_filterdb import lookup_file_documents
from web.media_urls import file_thumbnail
from web.playlist_page import playlist_page_body

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

logger = logging.getLogger(__name__)
playlist_routes = web.RouteTableDef()
playlists = search_api.filter_db['Playlists']
MAX_ITEMS = 500
PAGE_SIZE = 50


def _json(data, status=200):
    return web.json_response(data, status=status, dumps=fast_json, headers={'Cache-Control': 'no-store'})


def _oid(raw):
    try:
        return ObjectId(str(raw))
    except Exception:
        return None


def _playlist_item(handler):
    """Keep item access and optimistic version checks identical across routes."""
    @wraps(handler)
    async def checked(req):
        role, _ = await search_api.get_user_role(req)
        if role != 'admin':
            return _json({'error': 'Admin only.'}, 403)
        oid = _oid(req.match_info['playlist_id'])
        if not oid:
            return _json({'error': 'Invalid playlist.'}, 400)
        if req.method in ('GET', 'HEAD'):
            return await handler(oid)
        try:
            data = await req.json()
        except Exception:
            return _json({'error': 'Invalid request.'}, 400)
        version = data.get('version') if isinstance(data, dict) else None
        if type(version) is not int or not 1 <= version < 2**63:
            return _json({'error': 'Invalid playlist version.'}, 400)
        return await handler(oid, data)
    return checked


def _name(value):
    if not isinstance(value, str):
        return ''
    value = value.strip()
    return value if value and len(value) <= 120 else ''


def _valid_file_id(value):
    return isinstance(value, str) and 0 < len(value) <= 512 and value == value.strip()


async def _file_docs(ids, projection=search_api.FILE_PROJECTION):
    # Hidden library items must not reappear via a fallback source copy.
    sources = search_api.FILE_COLLECTIONS
    if sources.get("master") is not None:
        sources = {"master": sources["master"]}
    return await lookup_file_documents(ids, sources, projection)


async def _playlist_covers(docs):
    """Return the first visible, thumbnail-capable video of each playlist.

    Most lists are resolved in one read. Missing/deleted members are inspected
    in bounded batches, so a page cannot create an unbounded MongoDB $in query.
    """
    pending = {str(doc['_id']): (doc.get('file_ids') or [], 0)
               for doc in docs if doc.get('file_ids')}
    covers = {}
    checked = set()
    rows = {}
    window = 1
    while pending:
        candidates = {key: ids[pos:pos + window] for key, (ids, pos) in pending.items()}
        ids = {fid for values in candidates.values() for fid in values} - checked
        if ids:
            found = await _file_docs(ids, {"thumb_url": 1, "thumb_revision": 1})
            checked.update(ids)
            rows.update({fid: file_thumbnail(doc) for fid, doc in found.items()
                         if doc.get("thumb_url") != "NO_THUMB"})
        remaining = {}
        for key, (file_ids, pos) in pending.items():
            cover = next((rows[fid] for fid in candidates[key] if fid in rows), '')
            if cover:
                covers[key] = cover
            elif pos + window < len(file_ids):
                remaining[key] = (file_ids, pos + window)
        pending = remaining
        window = 20
    return covers


def _summary(doc):
    return {'id': str(doc['_id']), 'name': str(doc.get('name') or ''),
            'count': len(doc.get('file_ids') or []), 'version': doc['version']}


@playlist_routes.get('/playlists')
async def playlists_page(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        raise web.HTTPFound('/dashboard')
    return build_page('Playlists', playlist_page_body(DEFAULT_MEDIA_MODE), '', 'playlists', role)


@playlist_routes.get('/api/playlists')
async def list_playlists(req):
    return await playlist_service.list_playlists(_context, req)


@playlist_routes.post('/api/playlists')
async def create_playlist(req):
    return await playlist_service.create_playlist(_context, req)


@playlist_routes.get('/api/playlists/{playlist_id}')
@_playlist_item
async def get_playlist(oid):
    return await playlist_service.get_playlist(_context, oid)


@playlist_routes.patch('/api/playlists/{playlist_id}')
@_playlist_item
async def update_playlist(oid, data):
    return await playlist_service.update_playlist(_context, oid, data)


@playlist_routes.delete('/api/playlists/{playlist_id}')
@_playlist_item
async def delete_playlist(oid, data):
    return await playlist_service.delete_playlist(_context, oid, data)
