import html
from urllib.parse import quote
from web.post_editor import post_image_src


def profile_revision(item, *, gallery=False):
    # Legacy rows can hold a timestamp, datetime, or opaque revision string.
    rev = (item.get('gallery_revision') or item.get('gallery_updated_at')) if gallery else item.get('photo_revision')
    return quote(str(rev or item.get('photo_updated_at') or item.get('created_at') or 0), safe='')


def catalog_cards(items, kind):
    if not items:
        noun = 'profiles' if kind == 'actor' else 'posts'
        return f'<div class="empty" role="status">No {noun} found.</div>'
    return ''.join(render_catalog_card(item, kind) for item in items)


def render_catalog_card(item, kind):
    ident = quote(str(item.get('_id', '')), safe='')
    if kind == 'actor':
        category = str(item.get('category') or 'actor')
        icon = {'actor': '🎭', 'app': '📱'}.get(category, '🌐')
        label = html.escape(category.capitalize())
        title = html.escape(str(item.get('name') or ''))
        image = f'/api/actor/photo?id={ident}&v={profile_revision(item)}'
        path = 'actor'
    elif kind == 'post':
        label = html.escape(str(item.get('category') or 'Uncategorized'))
        title = html.escape(str(item.get('title') or 'Untitled'))
        image = html.escape(post_image_src(item.get('cover_image', '')), quote=True)
        icon, path = '🎬', 'post'
    else:
        raise ValueError('Unknown catalogue card kind')
    initial = html.escape(html.unescape(title)[:1].upper()) if kind == 'actor' else '▶︎'
    target = f'/{path}/{ident}'
    return f'''<a href="{target}" class="act-card card-enter" onclick="event.preventDefault();openCatalogCard(this,'{target}',event)">
        <div class="poster-wrap" aria-hidden="true" data-initial="{initial}">
            <img data-src="{image}" class="act-poster" onerror="this.hidden=true" loading="lazy" decoding="async" alt="">
        </div>
        <div class="card-body">
            <span class="catalog-initial" aria-hidden="true">{initial}</span>
            <div class="act-name">{title}</div>
            <div class="catalog-category">{icon} {label}</div>
        </div>
    </a>'''
