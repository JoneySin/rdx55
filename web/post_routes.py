import sys
from functools import partial
from services.admin import posts

import io, time, html, re, hashlib
from urllib.parse import urlsplit
import asyncio
import aiohttp
from aiohttp import web
from bson.objectid import ObjectId
from pymongo.errors import DuplicateKeyError
from utils import temp
from info import MEDIA_STORAGE_CHANNEL
from database.ia_filterdb import posts as posts_col, lookup_file_documents
from web.media_urls import file_thumbnail
from web.web_assets import flash_message, build_page, get_auth, fast_json
from web.post_editor import build_post_editor, post_image_src
from web.search_api import catalog_image
from web.catalog_search import catalog_page, catalog_form_result
from web.catalog_page import catalog_response, render_catalog
from web import search_api
from web.grouping import group_type, order_series

# Preserve the existing module API for application startup and injected drivers.
_context = sys.modules[__name__]

post_routes = web.RouteTableDef()

async def fetch_direct_ibb_url(session, url):
    url = url.strip()
    if not url: return None
    try:
        parsed = urlsplit(url)
        is_ibb_page = (parsed.scheme.lower() == "https" and
                       parsed.hostname in ("ibb.co", "www.ibb.co") and
                       parsed.username is None and parsed.password is None and
                       parsed.port in (None, 443))
    except ValueError:
        is_ibb_page = False
    if is_ibb_page:
        try:
            async with session.get(url, timeout=10, allow_redirects=False) as resp:
                if resp.status == 200:
                    html_content = await resp.text()
                    match = re.search(r'<meta property="og:image" content="([^"]+)"', html_content)
                    if match: return match.group(1)
        except Exception: pass
    return url

async def convert_all_ibb_links(urls):
    async with aiohttp.ClientSession() as session:
        tasks = [fetch_direct_ibb_url(session, u) for u in urls if u.strip()]
        results = await asyncio.gather(*tasks)
        return [r for r in results if r]

@post_routes.get('/admin/create_post')
async def create_post_page(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.HTTPFound('/dashboard')
    body = build_post_editor(err=req.query.get('err', ''), msg=req.query.get('msg', ''))
    return build_page("Create Post", body, "", "posts", role)


def _post_file_cover(doc, source=None):
    if not doc or doc.get('thumb_url') == 'NO_THUMB':
        return ''
    raw = str(doc.get('thumb_url') or '')
    return raw if post_image_src(raw) else file_thumbnail(doc, source)


_post_group_snapshot = partial(posts._post_group_snapshot, _context)


@post_routes.get('/api/post/group')
async def api_post_group(req):
    return await posts.api_post_group(_context, req)

BULK_POST_PAGE_SIZE = 50
BULK_POST_LIMIT = 25
POST_CATEGORIES = {'Movies', 'Web Series', 'App Video', 'Porn'}


_group_post_id = partial(posts._group_post_id, _context)


@post_routes.get('/admin/bulk_posts')
async def bulk_posts_page(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.HTTPFound('/dashboard')
    from web.bulk_post_editor import build_bulk_post_editor
    return build_page('Group posts', build_bulk_post_editor(), '', 'posts', role)


@post_routes.get('/api/post/bulk/groups')
async def api_bulk_post_groups(req):
    return await posts.api_bulk_post_groups(_context, req)


@post_routes.post('/api/post/bulk/publish')
async def api_bulk_post_publish(req):
    return await posts.api_bulk_post_publish(_context, req)


@post_routes.get('/admin/edit_post/{id}')
async def edit_post_page(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.HTTPFound('/dashboard')
    post_id = req.match_info['id']
    try:
        post = await posts_col.find_one({"_id": ObjectId(post_id)})
    except Exception:
        return web.HTTPFound('/posts?err=Invalid+post+ID')
    if not post:
        return web.HTTPFound('/posts?err=Post+not+found')
    body = build_post_editor(post, post_id, req.query.get('err', ''), req.query.get('msg', ''))
    return build_page("Edit Post", body, "", "posts", role)


class PostUploadError(Exception):
    pass


process_multipart_post = partial(posts.process_multipart_post, _context)

@post_routes.post('/api/post/publish')
async def api_publish_post(req):
    return await posts.api_publish_post(_context, req)


@post_routes.post('/api/post/update')
async def api_update_post(req):
    return await posts.api_update_post(_context, req)

@post_routes.post('/api/post/delete')
async def api_delete_post(req):
    return await posts.api_delete_post(_context, req)


@post_routes.get('/api/post/photo')
async def get_post_photo(req):
    role, _ = await get_auth(req)
    if role != "admin":
        return web.Response(status=403, headers={"Cache-Control": "no-store"})
    tg_id = req.query.get("id")
    if not tg_id: return web.Response(status=400)
    try:
        body_bytes = await catalog_image(tg_id)
        if not body_bytes: return web.Response(status=404)
        return web.Response(body=body_bytes, content_type="image/jpeg", headers={"Cache-Control": "private, no-store"})
    except: return web.Response(status=500)

@post_routes.get('/posts')
async def posts_directory_page(req):
    role, tg_id = await get_auth(req)
    if not role: return web.HTTPFound('/login')

    return await render_catalog('post', posts_col, role)

@post_routes.get('/api/posts/search')
async def api_posts_search(req):
    role, tg_id = await get_auth(req)
    if not role:
        return web.json_response({"error": "Access denied."}, status=403, dumps=fast_json)
    q = req.query.get("q", "").strip()
    category = req.query.get("category", "All").strip()

    offset = req.query.get("offset", 0)

    query = {}
    if q:
        safe_q = re.escape(q)
        query["$or"] = [{"title": {"$regex": safe_q, "$options": "i"}}, {"tags": {"$regex": safe_q, "$options": "i"}}]

    if category == "__needs_details" and role == 'admin':
        query["$and"] = [{"$or": [{"category": {"$in": ["", None, "Uncategorized"]}},
                                  {"description": {"$in": ["", None]}}]}]
    elif category == "Uncategorized":
        query["category"] = {"$in": ["", None, "Uncategorized"]}
    elif category and category != "All":
        query["category"] = category

    return await catalog_response(catalog_page(posts_col, query, offset), 'post')


@post_routes.get('/post/{id}')
async def single_post_display(req):
    role, tg_id = await get_auth(req)
    if not role: return web.HTTPFound('/login')

    try:
        post = await posts_col.find_one({"_id": ObjectId(req.match_info['id'])})
        if not post: return web.Response(text="Post Not Found", status=404)
    except: return web.Response(text="Invalid ID", status=400)

    cover = post.get("cover_image", "")
    image_url = post_image_src(cover)
    img_src = html.escape(image_url, quote=True)

    title = html.escape(post.get("title") or "Untitled")
    description = html.escape((post.get("description") or "").strip())
    cat = html.escape(post.get("category") or "")
    category = f'<span class="post-category">{cat}</span>' if cat else ""
    tags = "".join(f'<span>#{html.escape(t)}</span>' for t in post.get("tags", []) if t)
    poster = f'''<div class="post-art">
        <img src="{img_src}" alt="{title}" fetchpriority="high" decoding="async"
             onload="if(this.naturalWidth/this.naturalHeight&lt;1.48){{this.classList.add('portrait');this.parentElement.style.backgroundImage='url('+JSON.stringify(this.src)+')'}}"
             onerror="this.parentElement.hidden=true">
    </div>''' if img_src else ""

    video_buttons = ""
    videos = post.get("videos", [])
    if not videos:
        video_buttons = '<div style="margin-top:16px;color:var(--muted);font-size:14px;">No media attached.</div>'
    else:
        grouped_vids = {}
        for v in videos:
            h = v.get("heading", "Download Links")
            if h not in grouped_vids: grouped_vids[h] = []
            grouped_vids[h].append(v)

        for heading, v_list in grouped_vids.items():
            video_buttons += f'<section class="post-links"><h2>{html.escape(heading)}</h2><div class="post-actions">'
            for v in v_list:
                vid_id = html.escape(str(v.get('file_id') or ''), quote=True)
                v_name = html.escape(v.get('custom_name', 'Play'))
                player_title = html.escape(f"{heading} · {v.get('custom_name', 'Play')}", quote=True)
                video_buttons += f'<button type="button" class="ep-btn" data-fid="{vid_id}" data-title="{player_title}" onclick="playVersion(this)">{v_name}</button>'

            video_buttons += '</div></section>'

    shots = []
    for ss in post.get("screenshots", []):
        src = html.escape(post_image_src(ss), quote=True)
        if src:
            shots.append(f'<a href="{src}" target="_blank" rel="noopener"><img loading="lazy" decoding="async" src="{src}" alt="Screenshot {len(shots) + 1}"></a>')
    gallery_section = f'<section><h2>Screenshots</h2><div class="post-shots">{"".join(shots)}</div></section>' if shots else ""

    primary = ''
    if videos:
        first = html.escape(str(videos[0].get('custom_name') or 'Play'))
        primary = f"""<button class="cinema-play" type="button" onclick="playVersion(document.querySelector('.ep-btn.playing') || document.querySelector('.post-actions .ep-btn'))">
            <svg aria-hidden="true" viewBox="0 0 24 24"><path fill="currentColor" d="M6 4q0-2 2-1l13 8q2 1 0 2L8 21q-2 1-2-1Z"/></svg>
            Play now <span>{first}</span></button>"""

    admin_actions = f'''
        <a href="/admin/edit_post/{post['_id']}" aria-label="Edit post" title="Edit post">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 5l5 5M4 20l5-1L21 7a2 2 0 0 0 0-3l-1-1a2 2 0 0 0-3 0L5 15z"/></svg>
        </a>
        <button type="button" aria-label="Delete post" title="Delete post" data-id="{post['_id']}" onclick="deletePost(this)">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 14q0 1 1 1h10q1 0 1-1l1-14M10 10v7m4-7v7"/></svg>
        </button>
        <script>
        async function deletePost(button){{
            if(button.disabled||!await appConfirm('Delete post', 'Delete this post? This cannot be undone.'))return;
            button.disabled=true;
            try{{
                const response=await fetch('/api/post/delete',{{method:'POST',
                    headers:{{'Content-Type':'application/json'}},body:JSON.stringify({{post_id:button.dataset.id}})}});
                if(!response.ok||!(await response.json()).success)throw Error();
                location.replace('/posts');
            }}catch(error){{
                button.disabled=false;
                showToast('Could not delete this post. Please try again.','error');
            }}
        }}
        </script>
    ''' if role == 'admin' else ""

    page_body = f'''
    <style>
    .post-art{{width:100%;aspect-ratio:16/9;position:relative;overflow:hidden;background:var(--bg3) center/cover}}
    .post-art:has(.portrait):before{{content:"";position:absolute;inset:-24px;background:inherit;filter:blur(18px) brightness(.62)}}
    .post-art img{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
    .post-art img.portrait{{object-fit:contain}}
    .post-shots img{{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:12px}}

    </style>
    <main class="post-page">
        <div class="cinema">
        <nav class="post-tools" aria-label="Post actions">
            <a href="/posts" aria-label="Back to posts" title="Back to posts" onclick="return backToPosts(event)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12H4m7-7-7 7 7 7"/></svg>
            </a>
            {admin_actions}
        </nav>
        <script>
        function playVersion(button){{
            const previous = document.querySelector('.ep-btn.playing');
            if(previous) previous.classList.remove('playing');
            button.classList.add('playing');
            document.querySelector('.cinema-play span').textContent = button.textContent;
            openInlinePlayer(button.dataset.fid, button.dataset.title);
        }}
        function backToPosts(event){{
            if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey||event.button!==0)return true;
            // Prefer the actual previous entry. Direct links always have a real href.
            const nav=window.navigation;
            const previous=nav?.entries?.()[nav.currentEntry.index-1];
            const url=nav ? previous?.url : document.referrer;
            if(url && history.length>1){{
                const from=new URL(url);
                if(from.origin===location.origin && from.pathname==='/posts'){{
                    history.back();
                    return false;
                }}
            }}
            return true;
        }}
        </script>
        <article class="post-hero">
            {poster}
            <div class="post-info">
                {category}
                <h1>{title}</h1>
                {primary}
            </div>
        </article>
        </div>
        <div class="post-body">
            {video_buttons}
            <div class="post-tags">{tags}</div>
            <p>{description}</p>
        </div>
        {gallery_section}
    </main>
    '''
    return build_page(f"{post.get('title', 'Post')} - Catalog", flash_message(req) + page_body, "", "posts", role, preload_image=image_url)
