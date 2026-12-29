"""Server-rendered catalogues. Search endpoints retain their own permission checks."""
from html import escape

from aiohttp import web

from web.catalog_cards import render_catalog_card
from web.catalog_search import CATALOG_PAGE_SIZE, catalog_page
from web.web_assets import DEFAULT_CATALOG_MODE, DIRECTORY_CSS, build_page, fast_json, section_title

PROFILES = {'all': 'All', 'actor': '🎭 Actor', 'app': '📱 App', 'website': '🌐 Website'}
POSTS = {'All': 'All', 'Movies': '🎬 Movies', 'Web Series': '📺 Web Series',
         'App Video': '📱 App Video', 'Porn': '🔞 Porn', 'Uncategorized': 'Uncategorized'}
VIEWS = {'poster': '🖼️ Poster', 'text': '📄 Text'}


def menu(key, options):
    items = ''.join(
        f'<button type="button" class="cdd-item" data-val="{escape(value)}">{escape(label)}</button>'
        for value, label in options.items()
    )
    return f'''<div class="cdd-wrap">
        <button type="button" class="catalog-trigger" aria-expanded="false" aria-controls="{key}_menu">
        <span id="{key}_lbl"></span><span class="cdd-arrow" aria-hidden="true">▼</span></button>
        <div class="cdd-menu" id="{key}_menu">{items}</div></div>'''


def card_list(rows, kind, mode):
    return ''.join(render_catalog_card(row, kind, mode) for row in rows)


async def catalog_response(page, kind, mode='poster', both=False):
    """Keep response shape consistent for both catalogues and their initial templates."""
    try:
        rows, more = await page
    except Exception:
        label = 'Profile' if kind == 'actor' else 'Post'
        return web.json_response({'error': f'{label} search temporarily unavailable.'}, status=503, dumps=fast_json)
    if mode not in VIEWS:
        mode = DEFAULT_CATALOG_MODE
    payload = {'html': card_list(rows, kind, mode), 'has_next': more}
    if both and rows:
        other = 'text' if mode == 'poster' else 'poster'
        payload.update(mode=mode, alternate=card_list(rows, kind, other))
    if not rows:
        message = 'No profiles matching your filters found.' if kind == 'actor' else 'No posts matching your search.'
        payload['html'] = f'<div class="empty">{message}</div>'
    return web.json_response(payload, dumps=fast_json)


async def render_catalog(kind, collection, role):
    rows, more = await catalog_page(collection, {})
    profiles = kind == 'actor'
    prefix, view, title = ('dir', 'mode', 'Actors') if profiles else ('post', 'view', 'Posts')
    categories = PROFILES if profiles else POSTS
    actions = ''
    if role == 'admin':
        if not profiles:
            categories = dict(POSTS, __needs_details='Needs details')
            actions = '<a href="/admin/bulk_posts">Group posts</a>'
        actions += f'<a class="primary" href="/admin/create_{kind}">+ Create{" Profile" if profiles else ""}</a>'
    filters = [menu(prefix + '_cat', categories), menu(prefix + '_' + view, VIEWS)]
    templates = []
    for mode in VIEWS if profiles else ('poster',):
        cards = card_list(rows, kind, mode)
        templates.append(f'<template id="{prefix}_initial_{mode}">{cards}</template>')
    hint = 'Search names or tags' if profiles else 'Search movies, series, posts…'
    body = f'''{DIRECTORY_CSS}
    <main class="main catalog">
      {section_title(title.lower(), actions)}
      <div class="search-box">
        <div class="s-row-1" id="{prefix}SearchRow">
          <input type="search" id="{prefix}_q" class="s-input" aria-label="Search {title}" placeholder="{hint}">
          <span class="s-spinner" id="{prefix}Spinner"></span>
        </div>
        <div class="s-row-2">{''.join(filters if profiles else reversed(filters))}</div>
      </div>
      <div id="{prefix}_grid_container" class="dir-grid" aria-live="polite"></div>
      {''.join(templates)}
      <div class="pg-bar" id="{prefix}_pg_box" style="display:none">
        <button class="pg-btn" id="{prefix}_pBtn">Previous</button>
        <span id="{prefix}_pgInfo"></span>
        <button class="pg-btn" id="{prefix}_nBtn">Next</button>
      </div>
    </main>
    <script>mountCatalog('{prefix}', '{DEFAULT_CATALOG_MODE}', {CATALOG_PAGE_SIZE}, {str(bool(more)).lower()})</script>'''
    return build_page(title + ' · RdxTv', body, '', title.lower(), role)


async def directory_response(request, role, collection, kind, read_page):
    from web.catalog_search import directory_filter
    if not role:
        return web.json_response({"error": "Access denied."}, status=403, dumps=fast_json)
    params = request.query
    query = directory_filter(params, kind, role)
    read = read_page(collection, query, params.get("offset", 0))
    if kind == "actor":
        return await catalog_response(read, kind, params.get("mode", DEFAULT_CATALOG_MODE),
                                      params.get("views") == "both")
    return await catalog_response(read, kind)
