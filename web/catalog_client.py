"""Shared controller for directory and post grids, served in the cached UI bundle."""

CATALOG_JS = r"""
function mountCatalog(prefix, fallback, limit, more) {
    const profiles = prefix === 'dir';
    const get = key => document.getElementById(prefix + '_' + key);
    const grid = get('grid_container'), input = get('q');
    const row = get('qWrap');
    const storage = 'ff_' + prefix + '_';
    const view = profiles ? 'mode' : 'view';
    const all = profiles ? 'all' : 'All';
    let mode = MediaView.get(fallback), category = all, offset = 0;
    let controller, cards, key = JSON.stringify(['', all, 0]);

    function select(name, value) {
        const items = Array.from(get(name + '_menu').children);
        const choice = items.find(item => item.dataset.val === value) || items[0];
        get(name + '_lbl').textContent = choice.textContent;
        for (const item of items) {
            item.classList.toggle('selected', item === choice);
            item.setAttribute('aria-pressed', item === choice);
        }
        return choice.dataset.val;
    }
    function display(switching = false) {
        select(view, mode);
        grid.classList.toggle('grid-text-mode', mode === 'text');
        if (!cards) return;
        if (profiles || !switching) grid.replaceChildren(...cards[mode]);
        if (!grid.childElementCount) grid.textContent = profiles ? 'No profiles found.' : 'No posts found.';
        animateLibrary(grid, null, switching);
    }
    function changeMode(value) {
        if (mode === value) return;
        mode = value;
        display(true);
    }
    MediaView.subscribe(changeMode);

    function pagination() {
        get('pg_box').style.display = offset || more ? 'flex' : 'none';
        get('pBtn').disabled = !offset || !!controller;
        get('nBtn').disabled = !more || !!controller;
        get('pgInfo').textContent = 'Page ' + (1 + offset / limit);
    }
    function parse(html) {
        const template = document.createElement('template');
        template.innerHTML = html;
        return Array.from(template.content.children);
    }
    async function search(start = 0) {
        cancelSearch();
        const q = input.value.trim();
        const next = JSON.stringify([q, category, start]);
        if (next === key) return;
        key = next;
        offset = start;
        try {
            for (const [field, value] of Object.entries({state:1, q, cat:category, off:offset}))
                sessionStorage.setItem(storage + field, value);
        } catch {} // Storage may be disabled in private tabs.
        controller?.abort();
        const request = controller = new AbortController();
        pagination();
        grid.setAttribute('aria-busy', 'true');
        const spinner = setTimeout(() => {
            if (controller === request) row.classList.add('loading');
        }, 150);
        const url = profiles ? '/api/directory/search' : '/api/posts/search';
        const params = new URLSearchParams(profiles ? {q, cat:category, views:'both', mode, offset}
                                                    : {q, offset, category});
        try {
            const response = await fetch(url + '?' + params, {signal:request.signal});
            if (!response.ok) throw Error(response.status);
            const data = await response.json();
            if (controller !== request) return;
            const nodes = parse(data.html);
            cards = {text:nodes, poster:nodes};
            if (data.alternate) cards[data.mode === 'text' ? 'poster' : 'text'] = parse(data.alternate);
            more = data.has_next;
            display();
        } catch (error) {
            if (controller !== request) return;
            key = cards = null;
            more = false;
            grid.innerHTML = '<button class="pg-btn">Search failed. Please retry.</button>';
            grid.firstElementChild.onclick = () => search(start);
        } finally {
            clearTimeout(spinner);
            if (controller === request) {
                controller = null;
                row.classList.remove('loading');
                grid.removeAttribute('aria-busy');
                pagination();
            }
        }
    }
    window[profiles ? 'searchDirectory' : 'searchPosts'] = () => search();

    for (const [id, step] of [['pBtn', -limit], ['nBtn', limit]]) {
        get(id).onclick = () => { search(offset + step); window.scrollTo(0, 0); };
    }
    for (const name of ['cat', view]) {
        const menu = get(name + '_menu'), wrap = menu.parentElement;
        const trigger = wrap.querySelector('.catalog-trigger');
        function toggle(open) {
            menu.style.display = open ? 'block' : 'none';
            trigger.setAttribute('aria-expanded', open);
        }
        document.addEventListener('click', e => { if (!wrap.contains(e.target)) toggle(false); });
        wrap.onfocusout = e => { if (e.relatedTarget && !wrap.contains(e.relatedTarget)) toggle(false); };
        wrap.onkeydown = e => {
            if (e.key === 'Escape') { toggle(false); trigger.focus(); }
            if (e.target === trigger && e.key === 'ArrowDown') {
                e.preventDefault(); toggle(true); menu.querySelector('.selected').focus();
            }
        };
        wrap.onclick = e => {
            const item = e.target.closest('.cdd-item');
            if (!item) return toggle(menu.style.display !== 'block');
            toggle(false);
            trigger.focus({preventScroll:true});
            if (name === view) changeMode(MediaView.set(item.dataset.val));
            else { category = select(name, item.dataset.val); search(); }
        };
    }
    try {
        if (sessionStorage.getItem(storage + 'state')) {
            input.value = sessionStorage.getItem(storage + 'q') || '';
            category = sessionStorage.getItem(storage + 'cat');
            const start = Number(sessionStorage.getItem(storage + 'off'));
            if (Number.isSafeInteger(start) && start > 0 && start % limit === 0) offset = start;
        }
    } catch {}
    const cancelSearch = bindLiveSearch(input, get('qClear'), () => {
        if (!controller) return;
        controller.abort();
        controller = key = null;
        row.classList.remove('loading');
        grid.removeAttribute('aria-busy');
        pagination();
    }, () => search());
    category = select('cat', category);
    select(view, mode);
    const restore = input.value.trim() || category !== all || offset;
    const initial = {};
    for (const layout of ['text','poster']) {
        const template = get('initial_' + layout);
        if (!template) continue;
        if (!restore) initial[layout] = Array.from(template.content.children);
        template.remove();
    }
    if (restore) search(offset);
    else {
        cards = {poster:initial.poster, text:initial.text || initial.poster};
        display();
        pagination();
    }
}
"""
