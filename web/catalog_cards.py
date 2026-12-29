import html
from urllib.parse import quote
from web.post_editor import post_image_src


def render_catalog_card(item, kind, mode='poster'):
    ident = quote(str(item.get('_id', '')), safe='')
    if kind == 'actor':
        category = str(item.get('category') or 'actor')
        icon = {'actor': '🎭', 'app': '📱'}.get(category, '🌐')
        label = html.escape(category.capitalize())
        title = html.escape(str(item.get('name') or ''))
        revision = item.get('photo_revision') or int(item.get('photo_updated_at') or item.get('created_at') or 0)
        image = f'/api/actor/photo?id={ident}&v={quote(str(revision), safe="")}'
        path = 'actor'
    elif kind == 'post':
        label = html.escape(str(item.get('category') or 'Uncategorized'))
        title = html.escape(str(item.get('title') or 'Untitled'))
        image = html.escape(post_image_src(item.get('cover_image', '')), quote=True)
        icon, path = '🎬', 'post'
    else:
        raise ValueError('Unknown catalogue card kind')
    target = f'/{path}/{ident}'
    link = f'''href="{target}" onclick="event.preventDefault();openCatalogCard(this,'{target}',event)"'''
    badge = f'<div class="catalog-tag">{icon} {label}</div>'
    name = f'<div class="act-name">{title}</div>'
    if kind == 'actor' and mode == 'text':
        return f'''<a class="act-text-card" {link}>
            <span class="initial" aria-hidden="true">{html.escape(html.unescape(title)[:1].upper())}</span>
            {name}{badge}</a>'''
    return f'''<a class="act-card card-enter" {link}>
        <div class="poster-wrap">
            <img src="{image}" alt="" class="act-poster" loading="lazy" decoding="async">
            {badge}
            <div class="catalog-poster-title" data-kind="{kind}">{name}</div>
        </div>
        <div class="card-body">{name}<div class="catalog-meta">{label}</div></div>
    </a>'''
