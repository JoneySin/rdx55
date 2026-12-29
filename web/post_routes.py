import io, time, html, re, hashlib
from urllib.parse import urlencode, urlsplit
import asyncio
import aiohttp
from aiohttp import web
from bson.objectid import ObjectId
from pymongo.errors import DuplicateKeyError
from utils import temp
from info import MEDIA_STORAGE_CHANNEL
from database.ia_filterdb import posts as posts_col, _strict_text_query
from web.web_assets import build_page, get_auth, fast_json, DIRECTORY_CSS, DEFAULT_CATALOG_MODE
from web.post_editor import build_post_editor, post_image_src
from web.catalog_cards import render_catalog_card
from web.search_api import catalog_image
from web.catalog_search import CATALOG_PAGE_SIZE, catalog_page, parse_catalog_offset
from web import search_api
from web.grouping import group_type, order_series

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


async def _post_group_snapshot(group):
    """Build the same editable snapshot for single and bulk post creation."""
    gid = str(group['_id'])
    ids = list(dict.fromkeys(str(fid) for fid in (group.get('file_ids') or []) if fid))
    if len(ids) > 1000:
        raise ValueError('This group has more than 1000 files; add files manually instead.')
    remaining, docs, doc_sources = set(ids), {}, {}
    columns = search_api.FILE_COLLECTIONS
    # Prefer the canonical Master record, then find any missing source copies.
    for name in sorted(columns, key=lambda value: value != 'master'):
        if not remaining:
            break
        async for doc in columns[name].find({'_id': {'$in': list(remaining)}}, search_api.FILE_PROJECTION):
            docs[doc['_id']] = doc
            doc_sources[doc['_id']] = name
            remaining.discard(doc['_id'])
    live = [{'file_id': fid, 'name': str(docs[fid].get('file_name') or 'Untitled file')}
            for fid in ids if fid in docs]
    kind = group_type(group)
    if kind == 'series':
        live = order_series(live, group)
    else:
        live.sort(key=lambda row: (search_api._switch_quality(docs[row['file_id']])[0], row['name'].casefold()))
    files = []
    for row in live:
        _, quality = search_api._switch_quality(docs[row['file_id']])
        heading = (row.get('episode_label') or row['name']) if kind == 'series' else 'Download Links'
        files.append({'file_id': row['file_id'], 'name': row['name'], 'heading': heading,
                      'label': quality or ('Play' if kind == 'series' else row['name'])})
    cover = str(group.get('thumb_url') or '')
    if not post_image_src(cover):
        cover = ''
        selected_fid, selected_col = group.get('thumb_fid'), group.get('thumb_col')
        if selected_fid in docs and selected_col in columns:
            # Respect the selected collection: its poster can differ from Master.
            selected_doc = await columns[selected_col].find_one(
                {'_id': selected_fid}, search_api.FILE_PROJECTION)
            if selected_doc:
                cover = str(selected_doc.get('thumb_url') or '')
                if not post_image_src(cover):
                    params = urlencode({'file_id': selected_fid, 'col': selected_col,
                                        'v': search_api._thumb_version(selected_doc)})
                    cover = '/api/thumb?' + params
        if not cover and live:
            # Match the dashboard's representative: first series item or
            # highest-quality version. The thumbnail endpoint can warm it later.
            if kind == 'series':
                choices = live
            else:
                known = [row for row in live if search_api._switch_quality(docs[row['file_id']])[0] < 10 ** 9]
                unknown = [row for row in live if search_api._switch_quality(docs[row['file_id']])[0] >= 10 ** 9]
                choices = list(reversed(known)) + unknown
            for row in choices:
                fid = row['file_id']
                doc = docs[fid]
                thumb = str(doc.get('thumb_url') or '')
                if post_image_src(thumb):
                    cover = thumb
                    break
                if thumb != 'NO_THUMB':
                    params = urlencode({'file_id': fid, 'col': doc_sources[fid],
                                        'v': search_api._thumb_version(doc)})
                    cover = '/api/thumb?' + params
                    break
    return {'group': {'id': gid, 'name': search_api._display_group_name(group, docs.values()),
                      'type': kind, 'cover': cover}, 'videos': files, 'missing': len(remaining)}


@post_routes.get('/api/post/group')
async def api_post_group(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.json_response({'error': 'Admin only.'}, status=403, dumps=fast_json)
    gid = str(req.query.get('id') or '').strip().lstrip('#')
    if not re.fullmatch(r'[0-9]{1,64}', gid):
        return web.json_response({'error': 'Invalid group number.'}, status=400, dumps=fast_json)
    try:
        group = await search_api.groups.find_one({'_id': gid})
        if not group:
            return web.json_response({'error': 'Group not found. Search again.'}, status=404, dumps=fast_json)
        data = await _post_group_snapshot(group)
        return web.json_response(data, dumps=fast_json, headers={'Cache-Control': 'no-store'})
    except ValueError as exc:
        return web.json_response({'error': str(exc)}, status=400, dumps=fast_json)
    except Exception:
        search_api.logger.exception('Could not prepare post group')
        return web.json_response({'error': 'Could not load the group. Please retry.'}, status=503, dumps=fast_json)

BULK_POST_PAGE_SIZE = 50
BULK_POST_LIMIT = 25
POST_CATEGORIES = {'Movies', 'Web Series', 'App Video', 'Porn'}


def _group_post_id(gid):
    # The Mongo _id unique index makes simultaneous attempts and retries safe,
    # without depending on a separately-created index or a process-local lock.
    return ObjectId(hashlib.sha256(('group-post-v1:' + gid).encode()).digest()[:12])


@post_routes.get('/admin/bulk_posts')
async def bulk_posts_page(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.HTTPFound('/dashboard')
    from web.bulk_post_editor import build_bulk_post_editor
    return build_page('Group posts', build_bulk_post_editor(), '', 'posts', role)


@post_routes.get('/api/post/bulk/groups')
async def api_bulk_post_groups(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.json_response({'error': 'Admin only.'}, status=403, dumps=fast_json)
    after = str(req.query.get('after') or '')
    if after and not re.fullmatch(r'[0-9]{1,64}', after):
        return web.json_response({'error': 'Invalid cursor.'}, status=400, dumps=fast_json)
    try:
        flt = {'_id': {'$gt': after}} if after else {}
        groups = await search_api.groups.find(flt).sort('_id', 1).limit(BULK_POST_PAGE_SIZE + 1).to_list(length=BULK_POST_PAGE_SIZE + 1)
        page = groups[:BULK_POST_PAGE_SIZE]
        ids = [_group_post_id(str(group['_id'])) for group in page]
        existing = {p['_id']: p async for p in posts_col.find({'_id': {'$in': ids}}, {'source_group_id': 1})}
        rows = []
        for group in page:
            gid = str(group['_id'])
            prior = existing.get(_group_post_id(gid))
            rows.append({'id': gid, 'name': search_api._display_group_name(group), 'type': group_type(group),
                         'count': len(set(group.get('file_ids') or [])),
                         'signature': search_api._group_preview_signature(group),
                         'published': bool(prior and prior.get('source_group_id') == gid),
                         'conflict': bool(prior and prior.get('source_group_id') != gid)})
        return web.json_response({'groups': rows, 'next': str(page[-1]['_id']) if len(groups) > BULK_POST_PAGE_SIZE and page else ''},
                                 dumps=fast_json, headers={'Cache-Control': 'no-store'})
    except Exception:
        search_api.logger.exception('Could not list groups for bulk posts')
        return web.json_response({'error': 'Could not load groups. Please retry.'}, status=503, dumps=fast_json)


@post_routes.post('/api/post/bulk/publish')
async def api_bulk_post_publish(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.json_response({'error': 'Admin only.'}, status=403, dumps=fast_json)
    try:
        data = await req.json()
        items = data.get('groups') if isinstance(data, dict) else None
        if not isinstance(items, list) or not 1 <= len(items) <= BULK_POST_LIMIT:
            raise ValueError('Select 1 to 25 groups per request.')
        seen = set()
        for item in items:
            if not isinstance(item, dict):
                raise ValueError('Invalid group details.')
            gid, title, signature = (item.get(k) for k in ('id', 'title', 'signature'))
            category, description = item.get('category', ''), item.get('description', '')
            if not isinstance(gid, str) or not re.fullmatch(r'[0-9]{1,64}', gid) or gid in seen:
                raise ValueError('Invalid or duplicate group number.')
            if not isinstance(title, str) or not title.strip() or len(title) > 250:
                raise ValueError('Every group needs a title (up to 250 characters).')
            if not isinstance(category, str) or (category and category not in POST_CATEGORIES):
                raise ValueError('Invalid category.')
            if not isinstance(description, str) or len(description) > 4000:
                raise ValueError('Invalid description.')
            if not isinstance(signature, str) or not re.fullmatch(r'[0-9a-f]{64}', signature):
                raise ValueError('Group review expired. Reload and review the group again.')
            seen.add(gid)
    except (ValueError, TypeError):
        return web.json_response({'error': 'Invalid selection. Check the selected groups and titles.'}, status=400, dumps=fast_json)
    except Exception:
        return web.json_response({'error': 'Invalid request.'}, status=400, dumps=fast_json)

    async def publish_one(item):
        gid = item['id']
        oid = _group_post_id(gid)
        try:
            prior = await posts_col.find_one({'_id': oid}, {'source_group_id': 1})
            if prior:
                if prior.get('source_group_id') != gid:
                    raise ValueError('Post ID conflict. Create this post manually.')
                return {'id': gid, 'status': 'exists', 'post_id': str(oid)}
            group = await search_api.groups.find_one({'_id': gid})
            if not group or search_api._group_preview_signature(group) != item['signature']:
                raise ValueError('Group changed or was deleted. Reload and review it again.')
            snapshot = await _post_group_snapshot(group)
            if snapshot['missing'] or not snapshot['videos']:
                raise ValueError('Group has missing files or no available videos. Review it manually.')
            # Re-read before writing so a group edited during file lookup is not silently used.
            fresh = await search_api.groups.find_one({'_id': gid})
            if not fresh or search_api._group_preview_signature(fresh) != item['signature']:
                raise ValueError('Group changed while loading. Reload and review it again.')
            post_data = {'_id': oid, 'source_group_id': gid, 'title': item['title'].strip(),
                         'description': item.get('description', '').strip(), 'category': item.get('category', ''),
                         'cover_image': snapshot['group']['cover'], 'screenshots': [], 'tags': [],
                         'videos': [{'file_id': v['file_id'], 'heading': v['heading'], 'custom_name': v['label']}
                                    for v in snapshot['videos']], 'created_at': int(time.time())}
            try:
                await posts_col.insert_one(post_data)
            except DuplicateKeyError:
                prior = await posts_col.find_one({'_id': oid}, {'source_group_id': 1})
                if not prior or prior.get('source_group_id') != gid:
                    raise ValueError('Post ID conflict. Create this post manually.')
                return {'id': gid, 'status': 'exists', 'post_id': str(oid)}
            else:
                return {'id': gid, 'status': 'created', 'post_id': str(oid)}
        except ValueError as exc:
            return {'id': gid, 'status': 'error', 'error': str(exc)}
        except Exception:
            search_api.logger.exception('Could not create post for group %s', gid)
            return {'id': gid, 'status': 'error', 'error': 'Could not create post. Retry this group.'}

    # Preserve review order and keep the pool available for interactive requests.
    results = []
    for start in range(0, len(items), 3):
        batch = items[start:start + 3]
        results.extend(await asyncio.gather(*(publish_one(item) for item in batch)))
    return web.json_response({'results': results}, dumps=fast_json, headers={'Cache-Control': 'no-store'})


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


async def _upload_post_images(post_data, pending_uploads):
    cover_bytes = pending_uploads.get("cover_bytes")
    if cover_bytes is not None:
        with io.BytesIO(cover_bytes) as img_buf:
            img_buf.name = "cover.jpg"
            msg = await temp.BOT.send_photo(chat_id=MEDIA_STORAGE_CHANNEL, photo=img_buf)
        if not msg or not msg.photo:
            raise RuntimeError('Cover image upload failed. Please retry.')
        tg_id = msg.photo.sizes[-1].file_id if hasattr(msg.photo, "sizes") and msg.photo.sizes else msg.photo.file_id
        post_data["cover_image"] = f"TG_ID:{tg_id}"

    for img_bytes in pending_uploads.get("screenshot_bytes", ()):
        with io.BytesIO(img_bytes) as img_buf:
            img_buf.name = f"ss_{int(time.time())}.jpg"
            msg = await temp.BOT.send_photo(chat_id=MEDIA_STORAGE_CHANNEL, photo=img_buf)
        if not msg or not msg.photo:
            raise RuntimeError('Screenshot upload failed. Please retry.')
        tg_id = msg.photo.sizes[-1].file_id if hasattr(msg.photo, "sizes") and msg.photo.sizes else msg.photo.file_id
        post_data["screenshots"].append(f"TG_ID:{tg_id}")


async def process_multipart_post(req, action="publish", *, pending_uploads=None):
    reader = await req.multipart()
    post_data = {"title": "", "description": "", "cover_image": "", "category": "Movies", "screenshots": [], "videos": [], "tags": []}
    if action == "publish": post_data["created_at"] = int(time.time())

    screenshot_urls_raw = ""
    cover_uploaded = False
    cover_bytes = None
    screenshot_bytes = []
    temp_v_ids, temp_v_headings, temp_v_names = [], [], []
    post_id = None

    while True:
        part = await reader.next()
        if part is None: break
        p_name = part.name

        if p_name == 'post_id': post_id = (await part.read()).decode().strip()
        elif p_name == 'title': post_data["title"] = (await part.read()).decode().strip()
        elif p_name == 'description': post_data["description"] = (await part.read()).decode().strip()
        elif p_name == 'category': post_data["category"] = (await part.read()).decode().strip()
        elif p_name == 'tags': post_data["tags"] = [t.strip() for t in (await part.read()).decode().strip().split(",") if t.strip()]

        elif p_name == 'video_id': temp_v_ids.append((await part.read()).decode().strip())
        elif p_name == 'video_heading': temp_v_headings.append((await part.read()).decode().strip())
        elif p_name == 'video_name': temp_v_names.append((await part.read()).decode().strip())

        elif p_name == 'cover_url':
            url = (await part.read()).decode().strip()
            if url and not cover_uploaded: post_data["cover_image"] = url
        elif p_name == 'cover_file' and part.filename:
            img_bytes = await part.read()
            if not img_bytes:
                raise ValueError('The selected cover image is empty.')
            cover_bytes = img_bytes
            cover_uploaded = True
        elif p_name == 'screenshot_urls': screenshot_urls_raw = (await part.read()).decode().strip()
        elif p_name == 'screenshot_files' and part.filename:
            img_bytes = await part.read()
            if not img_bytes:
                raise ValueError('A selected screenshot is empty.')
            screenshot_bytes.append(img_bytes)

    category = post_data["category"]
    if category and category not in POST_CATEGORIES:
        raise ValueError('Choose a valid category.')
    if action == 'publish' and not category:
        raise ValueError('Choose a valid category.')

    if not post_data["title"] or (action == 'publish' and not post_data["description"]):
        raise ValueError('Title and description are required.')
    if not (len(temp_v_ids) == len(temp_v_headings) == len(temp_v_names)):
        raise ValueError('A selected video is incomplete. Check its episode and label.')
    for vid, vheading, vname in zip(temp_v_ids, temp_v_headings, temp_v_names):
        if not vid or not vname:
            raise ValueError('Each selected video needs a file and button label.')
        post_data["videos"].append({"file_id": vid, "heading": vheading or "Download Links", "custom_name": vname})

    uploads = {"cover_bytes": cover_bytes, "screenshot_bytes": screenshot_bytes}
    if pending_uploads is not None:
        pending_uploads.update(uploads)

    tasks = []
    if not cover_uploaded and post_data["cover_image"] and "ibb.co" in post_data["cover_image"]:
        tasks.append(convert_all_ibb_links([post_data["cover_image"]]))

    raw_urls = []
    if screenshot_urls_raw:
        raw_urls = [u.strip() for u in screenshot_urls_raw.split('\n') if u.strip()]
        tasks.append(convert_all_ibb_links(raw_urls))

    if tasks:
        all_results = await asyncio.gather(*tasks)
        if len(tasks) == 1 and screenshot_urls_raw:
             post_data["screenshots"].extend(all_results[0])
        elif len(tasks) == 2:
             if all_results[0]: post_data["cover_image"] = all_results[0][0]
             post_data["screenshots"].extend(all_results[1])
        elif len(tasks) == 1 and not screenshot_urls_raw:
             if all_results[0]: post_data["cover_image"] = all_results[0][0]

    if pending_uploads is None:
        await _upload_post_images(post_data, uploads)

    return post_data, post_id

def _post_result(req, destination, error=None, status=400):
    if 'application/json' in req.headers.get('Accept', ''):
        return web.json_response({'error': error} if error else {'success': True, 'redirect': destination},
                                 status=status if error else 200, dumps=fast_json)
    if error:
        return web.HTTPFound(destination + '?' + urlencode({'err': error}))
    return web.HTTPFound(destination)


@post_routes.post('/api/post/publish')
async def api_publish_post(req):
    role, _ = await get_auth(req)
    if role != 'admin': return web.json_response({"error": "Unauthorized"}, status=403, dumps=fast_json)
    try:
        pending = {}
        post_data, _ = await process_multipart_post(req, "publish", pending_uploads=pending)
        await _upload_post_images(post_data, pending)
        await posts_col.insert_one(post_data)
        return _post_result(req, '/posts?msg=Post+published+successfully!')
    except ValueError as e:
        return _post_result(req, '/admin/create_post', str(e), 400)
    except Exception as e:
        return _post_result(req, '/admin/create_post', str(e) or 'Could not publish the post.', 500)


@post_routes.post('/api/post/update')
async def api_update_post(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        if 'application/json' in req.headers.get('Accept', ''):
            return _post_result(req, '/dashboard', 'Unauthorized', 403)
        return web.HTTPFound('/dashboard')
    try:
        pending = {}
        post_data, post_id = await process_multipart_post(req, "update", pending_uploads=pending)
        if not post_id or not ObjectId.is_valid(post_id):
            return _post_result(req, '/posts', 'Missing or invalid post ID.')
        oid = ObjectId(post_id)
        old_post = await posts_col.find_one({"_id": oid})
        if not old_post: return _post_result(req, '/posts', 'Post not found.', 404)
        if not old_post.get('source_group_id') and not post_data.get('description'):
            return _post_result(req, '/posts', 'Title and description are required.')
        if not old_post.get('source_group_id') and not post_data.get('category'):
            return _post_result(req, '/posts', 'Choose a valid category.')
        await _upload_post_images(post_data, pending)
        if not post_data.get("cover_image") and old_post.get("cover_image"):
            post_data["cover_image"] = old_post["cover_image"]
        result = await posts_col.update_one({"_id": oid}, {"$set": post_data})
        if not result.matched_count:
            return _post_result(req, '/posts', 'Post not found.', 404)
        return _post_result(req, f'/post/{post_id}?msg=Post+updated+successfully!')
    except ValueError as e:
        return _post_result(req, '/posts', str(e), 400)
    except Exception as e:
        return _post_result(req, '/posts', str(e) or 'Could not update the post.', 500)

@post_routes.post('/api/post/delete')
async def api_delete_post(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.json_response({"success": False, "error": "Unauthorized"}, status=403, dumps=fast_json)
    try:
        data = await req.json()
        post_id = data.get('post_id') if isinstance(data, dict) else None
        if not isinstance(post_id, str) or not ObjectId.is_valid(post_id):
            return web.json_response({"success": False, "error": "Invalid post ID"}, status=400, dumps=fast_json)
        result = await posts_col.delete_one({"_id": ObjectId(post_id)})
        if not result.deleted_count:
            return web.json_response({"success": False, "error": "Post not found"}, status=404, dumps=fast_json)
        return web.json_response({"success": True}, dumps=fast_json)
    except Exception:
        return web.json_response({"success": False, "error": "Could not delete post"}, status=500, dumps=fast_json)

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

    all_posts, has_next_init = await catalog_page(posts_col, {})

    admin_btn = '''<button onclick="window.location.href='/admin/create_post'" style="background:var(--accent); color:#fff; border:none; padding:10px 16px; border-radius:10px; font-weight:750; font-family:inherit; cursor:pointer; font-size:13px; flex:1; min-width:130px; box-shadow:0 4px 14px rgba(229,9,20,0.26); transition:background-color .16s;">➕ Create</button>''' if role == 'admin' else ""
    if role == 'admin':
        admin_btn += '<button onclick="window.location.href=\'/admin/bulk_posts\'" style="background:var(--bg3);color:var(--text);border:1px solid var(--border);padding:10px 16px;border-radius:10px;font-weight:750;font-family:inherit;cursor:pointer;font-size:13px;flex:1;min-width:130px;transition:border-color .16s;">⚡ Group posts</button>'


    needs_details_option = ('<div class="cdd-item" data-val="__needs_details" onclick="pickPostCat(\'__needs_details\', \'Needs details\', event)">Needs details</div>'
                            if role == 'admin' else '')
    search_ui = f'''
    {DIRECTORY_CSS}
    
    <div class="search-box">
        <div class="s-row-1" id="postSearchRow">
            <input type="text" id="post_q" class="s-input" placeholder="Search movies, series, posts...">
            <span class="s-spinner" id="postSpinner"></span>
        </div>
        <div class="s-row-2">
            <div class="cdd-wrap" onclick="togglePostCDD('view', event)">
                <span id="post_view_lbl"></span> <span class="cdd-arrow" aria-hidden="true">▼</span>
                <div class="cdd-menu" id="post_view_menu">
                    <div class="cdd-item" data-val="poster" onclick="pickPostView('poster', '🖼️ Poster', event)">🖼️ Poster</div>
                    <div class="cdd-item" data-val="text" onclick="pickPostView('text', '📄 Text', event)">📄 Text</div>
                </div>
            </div>
            <div class="cdd-wrap" onclick="togglePostCDD('cat', event)">
                <span id="post_cat_lbl">All</span> <span class="cdd-arrow" aria-hidden="true">▼</span>
                <div class="cdd-menu" id="post_cat_menu">
                    <div class="cdd-item" data-val="All" onclick="pickPostCat('All', 'All', event)">All</div>
                    <div class="cdd-item" data-val="Movies" onclick="pickPostCat('Movies', '🎬 Movies', event)">🎬 Movies</div>
                    <div class="cdd-item" data-val="Web Series" onclick="pickPostCat('Web Series', '📺 Web Series', event)">📺 Web Series</div>
                    <div class="cdd-item" data-val="App Video" onclick="pickPostCat('App Video', '📱 App Video', event)">📱 App Video</div>
                    <div class="cdd-item" data-val="Porn" onclick="pickPostCat('Porn', '🔞 Porn', event)">🔞 Porn</div>
                    <div class="cdd-item" data-val="Uncategorized" onclick="pickPostCat('Uncategorized', 'Uncategorized', event)">Uncategorized</div>
                    {needs_details_option}
                </div>
            </div>
            {admin_btn}
        </div>
    </div>
    '''

    post_items = ''.join(render_catalog_card(p, 'post') for p in all_posts)

    empty_grid = '<div style="grid-column:1/-1;text-align:center;padding:60px 20px;color:var(--muted);">No posts found.</div>'
    initial_grid = '''<style>
    #post_grid_container:not(.grid-text-mode){grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr));gap:16px}
    #post_grid_container .poster-wrap{padding-top:0!important;aspect-ratio:16/9}
    #post_grid_container .act-poster{object-position:center 32%}
    #post_grid_container .catalog-poster-title{display:none}
    #post_grid_container:not(.grid-text-mode) .card-body{display:block;padding:12px 14px}
    #post_grid_container:not(.grid-text-mode) .card-body>div+div{display:none}
    #post_grid_container.grid-text-mode{grid-template-columns:minmax(0,1fr);gap:10px}
    #post_grid_container.grid-text-mode .card-body{min-width:0}
    #post_grid_container .act-card{min-width:0;border-radius:14px}
    #post_grid_container .poster-wrap>div:first-of-type{max-width:85%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    </style>''' + f'<div id="post_grid_container" class="dir-grid"></div><template id="postInitial">{post_items or empty_grid}</template>'

    has_nxt_str = "true" if has_next_init else "false"

    js_logic = f'''
    <div class="pg-bar" id="post_pg_box" style="display:none;">
        <button class="pg-btn" id="post_pBtn" onclick="prevPost()" disabled>Previous</button>
        <span class="pg-info" id="post_pgInfo">Page 1</span>
        <button class="pg-btn" id="post_nBtn" onclick="nextPost()">Next</button>
    </div>

    <script>
    var pOff = 0, pLim = {CATALOG_PAGE_SIZE}, pPage = 1;
    var postReqId = 0, catalogController=null;
    var pNext = {has_nxt_str};
    var currentPCat = 'All'; var currentPView = MediaView.get('{DEFAULT_CATALOG_MODE}');
    var lastPQ = "", lastPCat = "All", lastPView = currentPView, lastPOff = 0;

    (function initPosts() {{
        if(sessionStorage.getItem('ff_post_state')) {{
            document.getElementById('post_q').value = sessionStorage.getItem('ff_post_q') || "";
            currentPCat = sessionStorage.getItem('ff_post_cat') || "All";
            pOff = parseInt(sessionStorage.getItem('ff_post_off') || "0");
            pPage = parseInt(sessionStorage.getItem('ff_post_page') || "1");

            const catMap = {{'All':'All', 'Movies':'🎬 Movies', 'Web Series':'📺 Web Series', 'App Video':'📱 App Video', 'Porn':'🔞 Porn', 'Uncategorized':'Uncategorized', '__needs_details':'Needs details'}};
            document.getElementById('post_cat_lbl').innerText = catMap[currentPCat] || 'All';
        }}
        document.getElementById('post_view_lbl').textContent=currentPView==='text'?'📄 Text':'🖼️ Poster';
        applyPostViewMode();
        var initial=document.getElementById('postInitial');
        if(!pOff && !document.getElementById('post_q').value && currentPCat==='All'){{
            var grid=document.getElementById('post_grid_container');
            grid.appendChild(initial.content);
            updatePgUI();
            animateLibrary(grid);
        }}else searchPosts(true);
        initial.remove();
    }})();

    MediaView.subscribe(function(value) {{
        if(value===currentPView)return;
        currentPView=value;document.getElementById('post_view_lbl').innerText=value==='text'?'📄 Text':'🖼️ Poster';
        lastPView=currentPView;applyPostViewMode();
    }});

    function closeAllPostCDD() {{ document.getElementById('post_view_menu').style.display='none'; document.getElementById('post_cat_menu').style.display='none'; }}
    document.addEventListener('click', closeAllPostCDD);

    function togglePostCDD(type, e) {{
        e.stopPropagation();
        var menu = document.getElementById('post_' + type + '_menu');
        const selected=type==='cat'?currentPCat:currentPView;
        menu.querySelectorAll('.cdd-item').forEach(item=>item.classList.toggle('selected',item.dataset.val===selected));
        var isVis = menu.style.display === 'block';
        closeAllPostCDD();
        if (!isVis) menu.style.display = 'block';
    }}

    function pickPostView(val, lbl, e) {{ e.stopPropagation(); currentPView = MediaView.set(val); lastPView = currentPView; document.getElementById('post_view_lbl').innerText = lbl; closeAllPostCDD(); applyPostViewMode(); }}
    function pickPostCat(val, lbl, e) {{ e.stopPropagation(); currentPCat = val; document.getElementById('post_cat_lbl').innerText = lbl; closeAllPostCDD(); resetPost(); searchPosts(); }}

    function applyPostViewMode() {{
        var grid = document.getElementById('post_grid_container');
        const text=currentPView==='text';
        if(grid.classList.contains('grid-text-mode')===text)return;
        grid.classList.toggle('grid-text-mode',text);
        if(grid.childElementCount)animateLibrary(grid,null,true);
    }}


    async function searchPosts(forceRestore = false) {{
        var q = document.getElementById('post_q').value.trim();

        if (!forceRestore && q === lastPQ && currentPCat === lastPCat && currentPView === lastPView && pOff === lastPOff) {{ return; }}

        lastPQ = q; lastPCat = currentPCat; lastPView = currentPView; lastPOff = pOff;

        sessionStorage.setItem('ff_post_state', '1');
        sessionStorage.setItem('ff_post_q', q);
        sessionStorage.setItem('ff_post_cat', currentPCat);
        sessionStorage.setItem('ff_post_view', currentPView);
        sessionStorage.setItem('ff_post_off', pOff);
        sessionStorage.setItem('ff_post_page', pPage);

        var myReq = ++postReqId;
        var grid = document.getElementById('post_grid_container');
        var row = document.getElementById('postSearchRow');
        var loadTimer = setTimeout(function() {{
            if (myReq !== postReqId) return;
            if (row) row.classList.add('loading');
        }}, 150);
        try {{
            if(catalogController)catalogController.abort();
            catalogController=new AbortController();
            var res = await fetch(`/api/posts/search?q=${{encodeURIComponent(q)}}&offset=${{pOff}}&category=${{encodeURIComponent(currentPCat)}}`,{{signal:catalogController.signal}});
            if (myReq !== postReqId) {{ clearTimeout(loadTimer); return; }}
            clearTimeout(loadTimer);
            if (row) row.classList.remove('loading');
            if (!res.ok) throw new Error("HTTP " + res.status);
            var data = await res.json();
            if (myReq !== postReqId) return;
            grid.innerHTML = data.html;
            animateLibrary(grid);
            pNext = data.has_next;
            applyPostViewMode();
            updatePgUI();
        }} catch(e) {{ clearTimeout(loadTimer); if (myReq !== postReqId) return; if (row) row.classList.remove('loading'); lastPQ = null; grid.innerHTML = '<div style="grid-column:1/-1; text-align:center; color:var(--accent);">Error loading posts! Please retry.</div>'; }}
    }}
    function updatePgUI() {{ var box = document.getElementById('post_pg_box'); box.style.display = (pOff === 0 && !pNext) ? 'none' : 'flex'; document.getElementById('post_pBtn').disabled = (pOff === 0); document.getElementById('post_nBtn').disabled = !pNext; document.getElementById('post_pgInfo').innerText = 'Page ' + pPage; }}
    function resetPost() {{ pOff = 0; pPage = 1; }}
    function nextPost() {{ if(pNext) {{ pOff += pLim; pPage++; searchPosts(); window.scrollTo(0, 50); }} }}
    function prevPost() {{ if(pOff > 0) {{ pOff = Math.max(0, pOff - pLim); pPage--; searchPosts(); window.scrollTo(0, 50); }} }}
    document.getElementById('post_q').addEventListener('keydown', function(e) {{ if(e.key === 'Enter') {{ clearTimeout(postLiveTimer); resetPost(); searchPosts(); }} }});
    var postLiveTimer;
    document.getElementById('post_q').addEventListener('input', function() {{
        clearTimeout(postLiveTimer);
        postLiveTimer = setTimeout(function() {{ resetPost(); searchPosts(); }}, 350);
    }});
    </script>'''

    flash = (
        (f'<div class="err-box" role="alert">{html.escape(req.query["err"])}</div>' if req.query.get('err') else '')
        + (f'<div class="success-box" role="status">{html.escape(req.query["msg"])}</div>' if req.query.get('msg') else '')
    )
    return build_page("Posts Catalog", f'<div class="main" style="padding-top:20px; max-width:1100px; margin:0 auto; padding-left:20px; padding-right:20px;">{flash}{search_ui}{initial_grid}{js_logic}</div>', "", "posts", role)

@post_routes.get('/api/posts/search')
async def api_posts_search(req):
    role, tg_id = await get_auth(req)
    if not role:
        return web.json_response({"error": "Access denied."}, status=403, dumps=fast_json)
    q = req.query.get("q", "").strip()
    category = req.query.get("category", "All").strip()

    offset = req.query.get("offset", 0)
    parsed_offset = parse_catalog_offset(offset)

    base_query = {}
    if category == "__needs_details" and role == 'admin':
        base_query["$and"] = [{"$or": [{"category": {"$in": ["", None, "Uncategorized"]}},
                                       {"description": {"$in": ["", None]}}]}]
    elif category == "Uncategorized":
        base_query["category"] = {"$in": ["", None, "Uncategorized"]}
    elif category and category != "All":
        base_query["category"] = category

    docs, has_next = [], False
    try:
        if q:
            strict = _strict_text_query(q)
            if strict:
                text_query = {**base_query, "$text": {"$search": strict}}
                try:
                    docs, has_next = await catalog_page(
                        posts_col, text_query, parsed_offset,
                        sort=[("score", {"$meta": "textScore"}), ("_id", -1)],
                        projection={"title": 1, "category": 1, "cover_image": 1,
                                    "score": {"$meta": "textScore"}},
                    )
                    if docs or (parsed_offset and await posts_col.find(text_query, {"_id": 1}).limit(1).to_list(length=1)):
                        pass
                    else:
                        docs = None
                except Exception:
                    docs = None
            else:
                docs = None
            if docs is None:
                safe_q = re.escape(q)
                regex_query = {**base_query, "$or": [{"title": {"$regex": safe_q, "$options": "i"}}, {"tags": {"$regex": safe_q, "$options": "i"}}]}
                docs, has_next = await catalog_page(posts_col, regex_query, parsed_offset)
        else:
            docs, has_next = await catalog_page(posts_col, base_query, parsed_offset)
    except Exception:
        return web.json_response({"error": "Post search temporarily unavailable."}, status=503, dumps=fast_json)

    if not docs: return web.json_response({"html": '<div style="grid-column:1/-1; text-align:center; color:var(--muted); padding:40px;">No posts matching your search.</div>', "has_next": False}, dumps=fast_json)

    html_out = ''.join(render_catalog_card(p, 'post') for p in docs)

    return web.json_response({"html": html_out, "has_next": has_next}, dumps=fast_json)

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
                video_buttons += f'<button type="button" class="ep-btn" data-fid="{vid_id}" data-title="{player_title}" onclick="openInlinePlayer(this.dataset.fid,this.dataset.title)">{v_name}</button>'

            video_buttons += '</div></section>'

    shots = []
    for ss in post.get("screenshots", []):
        src = html.escape(post_image_src(ss), quote=True)
        if src:
            shots.append(f'<a href="{src}" target="_blank" rel="noopener"><img loading="lazy" decoding="async" src="{src}" alt="Screenshot {len(shots) + 1}"></a>')
    gallery_section = f'<section><h2>Screenshots</h2><div class="post-shots">{"".join(shots)}</div></section>' if shots else ""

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

    post_flash = (
        (f'<div class="err-box" role="alert">{html.escape(req.query["err"])}</div>' if req.query.get('err') else '')
        + (f'<div class="success-box" role="status">{html.escape(req.query["msg"])}</div>' if req.query.get('msg') else '')
    )
    page_body = f'''
    <style>
    .post-page{{max-width:1120px;margin:auto;padding:14px clamp(14px,3.5vw,28px) 64px;color:var(--text);overflow-wrap:anywhere}}
    .post-tools{{display:flex;align-items:center;gap:8px;margin:0 0 12px}}
    .post-tools :is(a,button){{display:grid;place-items:center;width:42px;height:42px;background:var(--bg2);color:var(--text);border:1px solid var(--border);border-radius:12px;cursor:pointer;touch-action:manipulation;transition:border-color .15s,background-color .15s,color .15s}}
    .post-tools a:first-child{{margin-right:auto}}
    .post-tools svg{{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linecap:round;stroke-linejoin:round}}
    .post-tools a:first-child svg{{width:22px;height:22px}}
    .post-tools button{{color:var(--accent)}}
    .post-tools :is(a,button):is(:hover,:focus-visible,:active){{background:var(--bg3);border-color:var(--accent)}}
    .post-tools button:disabled{{opacity:.45;cursor:wait}}
    .post-hero{{position:relative;overflow:hidden;border-radius:20px;background:var(--card);box-shadow:var(--surface-shadow);border:1px solid var(--border)}}
    .post-art{{width:100%;aspect-ratio:16/9;position:relative;overflow:hidden;background:var(--bg3) center/cover}}
    .post-art:has(.portrait):before{{content:"";position:absolute;inset:-24px;background:inherit;filter:blur(18px) brightness(.62)}}
    .post-art img{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}}
    .post-art img.portrait{{object-fit:contain}}
    .post-info{{min-width:0;align-self:center;padding:clamp(18px,3.2vw,32px)}}
    .post-category{{font-size:10.5px;letter-spacing:.12em;text-transform:uppercase;font-weight:800;display:inline-flex;align-items:center;gap:7px;margin-bottom:8px;color:var(--accent)}}
    .post-category:before,.post-page h2:before{{content:"";display:block;flex:none;background:var(--accent);border-radius:99px;width:4px;height:1em}}
    .post-info h1{{font-size:clamp(24px,3.2vw,36px);font-weight:900;line-height:1.14;letter-spacing:-.035em;text-wrap:balance;margin:0}}
    .post-tags{{display:flex;flex-wrap:wrap;gap:6px;margin-top:14px}}
    .post-tags span{{border-radius:999px;background:var(--bg3);border:1px solid var(--border);color:var(--muted);padding:4px 11px;font-size:11.5px;font-weight:700;max-width:100%}}
    .post-info p{{margin-top:14px;white-space:pre-line;font-size:14.5px;line-height:1.65;color:var(--muted)}}
    .post-info :is(p,.post-tags):empty{{display:none}}
    .post-page section{{margin-top:26px}}
    .post-page h2{{display:flex;align-items:center;gap:9px;font-size:18px;font-weight:850;letter-spacing:-.02em;line-height:1.35;margin:0 0 12px}}
    .post-actions,.post-shots{{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr))}}
    .post-actions .ep-btn{{display:inline-flex;align-items:center;justify-content:center;font:inherit;font-weight:750;font-size:14px;min-height:46px;cursor:pointer;background:var(--card);color:var(--text);border-radius:12px;border:1px solid var(--border);padding:11px 16px;text-decoration:none;overflow-wrap:anywhere;box-shadow:var(--surface-shadow);transition:background-color .15s,border-color .15s,color .15s}}
    .post-actions .ep-btn:before{{content:"";display:inline-block;border-left:9px solid currentColor;border-block:5.5px solid transparent;margin-right:9px}}
    .post-actions .ep-btn:first-child,.post-actions .ep-btn:hover{{background:var(--accent);color:#fff;border-color:var(--accent)}}
    .post-actions .ep-btn:first-child:hover{{background:var(--accent-hover);border-color:var(--accent-hover)}}
    .post-actions .ep-btn:only-child{{max-width:360px}}
    .post-shots{{grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr))}}
    .post-shots img{{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:14px;border:1px solid var(--border)}}
    @media(min-width:820px){{.post-hero:has(.post-art:not([hidden])){{display:grid;grid-template-columns:58% 1fr;align-items:center}}}}
    </style>
    <main class="post-page">
        {post_flash}
        <nav class="post-tools" aria-label="Post actions">
            <a href="/posts" aria-label="Back to posts" title="Back to posts" onclick="return backToPosts(event)">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 12H4m7-7-7 7 7 7"/></svg>
            </a>
            {admin_actions}
        </nav>
        <script>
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
                <div class="post-tags">{tags}</div>
                <p>{description}</p>
            </div>
        </article>
        {video_buttons}
        {gallery_section}
    </main>
    '''
    return build_page(f"{post.get('title', 'Post')} - Catalog", page_body, "", "posts", role, preload_image=image_url)
