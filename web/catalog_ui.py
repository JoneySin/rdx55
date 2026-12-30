"""Shared profile and post directory controls. Card markup stays in catalog_cards."""
from html import escape

from web.catalog_search import CATALOG_PAGE_SIZE
from web.web_assets import DEFAULT_CATALOG_MODE, DIRECTORY_CSS


def _menu(prefix, kind, choices):
    name = f"{prefix}_{kind}"
    items = ''.join(f'<div class="cdd-item" data-val="{escape(key)}">{escape(label)}</div>'
                    for key, label in choices)
    return (f'<div class="cdd-wrap" data-filter="{kind}">'
            f'<span id="{name}_lbl"></span> <span class="cdd-arrow" aria-hidden="true">▼</span>'
            f'<div class="cdd-menu" id="{name}_menu">{items}</div></div>')


def catalog_controls(prefix, categories, placeholder, actions):
    category = _menu(prefix, 'cat', categories)
    mode = _menu(prefix, 'mode' if prefix == 'dir' else 'view',
                 [('poster', '🖼️ Poster'), ('text', '📄 Text')])
    return f'''{DIRECTORY_CSS}
    <div class="search-box" id="{prefix}_controls">
        <div class="s-row-1" id="{prefix}SearchRow">
            <input type="text" id="{prefix}_q" class="s-input" placeholder="{escape(placeholder)}">
            <span class="s-spinner" id="{prefix}Spinner"></span>
        </div>
        <div class="s-row-2">{category + mode if prefix == 'dir' else mode + category}{actions}</div>
    </div>'''


def catalog_navigation(prefix, has_next):
    return f'''<div class="pg-bar" id="{prefix}_pg_box" style="display:none;">
        <button class="pg-btn" id="{prefix}_pBtn" disabled>Previous</button>
        <span class="pg-info" id="{prefix}_pgInfo">Page 1</span>
        <button class="pg-btn" id="{prefix}_nBtn">Next</button>
    </div>
    <script>{_DIRECTORY_JS}
    initCatalog('{prefix}',{CATALOG_PAGE_SIZE},{str(has_next).lower()},'{DEFAULT_CATALOG_MODE}');
    </script>'''


_DIRECTORY_JS = r"""
var catalogController=null;
function initCatalog(prefix,limit,hasNext,defaultMode){
    const profiles=prefix==='dir', viewKey=profiles?'mode':'view';
    const el=suffix=>document.getElementById(prefix+'_'+suffix);
    const grid=el('grid_container'), input=el('q'), pages=el('pg_box');
    const row=document.getElementById(prefix+'SearchRow');
    const storageKey='ff_'+prefix+'_', stored=key=>searchSession.getItem(storageKey+key);
    const all=profiles?'all':'All';
    const categories=new Map([...el('cat_menu').children].map(item=>[item.dataset.val,item.textContent]));
    let category=all, mode=MediaView.get(defaultMode), offset=0, views=null, shown=null;
    if(stored('state')){
        input.value=stored('q')||'';
        const saved=Number(stored('off'));
        if(categories.has(stored('cat'))){
            category=stored('cat');
            if(Number.isSafeInteger(saved)&&saved>=0&&saved%limit===0)offset=saved;
        }
    }

    function updatePages(){
        pages.style.display=offset||hasNext?'flex':'none';
        el('pBtn').disabled=!offset||!!catalogController;
        el('nBtn').disabled=!hasNext||!!catalogController;
        el('pgInfo').textContent='Page '+(1+offset/limit);
    }
    function nodes(html){
        const template=document.createElement('template');
        template.innerHTML=html;
        return Array.from(template.content.children);
    }
    function display(switching=false){
        el(viewKey+'_lbl').textContent=mode==='text'?'📄 Text':'🖼️ Poster';
        if(!views)return;
        if(profiles){
            grid.style.display=mode==='text'?'flex':'grid';
            grid.style.flexDirection=mode==='text'?'column':'';
            grid.style.gap=mode==='text'?'10px':'';
        }else grid.classList.toggle('grid-text-mode',mode==='text');
        if(profiles||!switching)grid.replaceChildren(...views[mode]);
        animateLibrary(grid,null,switching);
    }
    function cancel(){
        if(catalogController)catalogController.abort();
        catalogController=null;
        row.classList.remove('loading');
        grid.setAttribute('aria-busy','false');
    }
    function requestKey(q,start){return JSON.stringify([q,category,start]);}
    async function search(start=0){
        const q=input.value.trim(), key=requestKey(q,start);
        cancelInput();
        if(catalogController?.key===key)return;
        cancel();
        if(shown===key){updatePages();return;}
        const request=new AbortController();
        request.key=key;
        catalogController=request;
        grid.setAttribute('aria-busy','true');
        el('pBtn').disabled=el('nBtn').disabled=true;
        const spinner=setTimeout(()=>{if(catalogController===request)row.classList.add('loading');},150);
        const params=new URLSearchParams({q,offset:start});
        if(profiles){params.set('cat',category);params.set('views','both');params.set('mode',mode);}
        else params.set('category',category);
        try{
            const path=profiles?'/api/directory/search':'/api/posts/search';
            const response=await fetch(path+'?'+params,{signal:request.signal});
            if(!response.ok)throw Error('Search failed');
            const data=await response.json();
            if(catalogController!==request)return;
            if(typeof data.html!=='string')throw Error('Invalid results');
            const cards=nodes(data.html);
            views={text:cards,poster:cards};
            if(data.alternate)views[data.mode==='text'?'poster':'text']=nodes(data.alternate);
            display();
            // Only commit the page and restore state after a successful response.
            shown=key;offset=start;hasNext=!!data.has_next;
            for(const [field,value] of Object.entries({q,cat:category,off:offset,state:1}))
                searchSession.setItem(storageKey+field,value);
        }catch(error){
            if(catalogController!==request)return;
            shown=views=null;
            stopLibraryAnimation(grid);
            const message=document.createElement('div');
            message.className='empty';message.role='alert';
            message.textContent=profiles?'Search error! Please retry. ':'Error loading posts! Please retry. ';
            const retry=document.createElement('button');
            retry.type='button';retry.className='pg-btn';retry.textContent='Try again';
            retry.onclick=()=>search(start);
            message.append(retry);grid.replaceChildren(message);
            pages.style.display='none';
        }finally{
            clearTimeout(spinner);
            if(catalogController===request){
                catalogController=null;row.classList.remove('loading');
                grid.setAttribute('aria-busy','false');
                if(shown)updatePages();
            }
        }
    }
    function navigate(delta){
        if(catalogController||!shown||pages.style.display==='none')return;
        if(delta<0?!offset:!hasNext)return;
        search(offset+delta*limit);
        window.scrollTo(0,50);
    }
    el('pBtn').onclick=()=>navigate(-1);
    el('nBtn').onclick=()=>navigate(1);
    const cancelInput=bindLiveSearch(input,null,()=>{
        cancel();pages.style.display='none';
    },()=>search());
    window[profiles?'searchDirectory':'searchPosts']=()=>search();

    const menus=el('controls').querySelectorAll('.cdd-menu');
    function closeMenus(){menus.forEach(menu=>menu.style.display='none');}
    document.addEventListener('click',closeMenus);
    document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenus();});
    for(const menu of menus){
        const wrapper=menu.parentElement, filter=wrapper.dataset.filter;
        wrapper.onclick=e=>{
            e.stopPropagation();
            const open=menu.style.display==='block', item=e.target.closest('.cdd-item');
            closeMenus();
            if(item){
                const value=item.dataset.val;
                if(filter==='cat'){category=value;el('cat_lbl').textContent=categories.get(value);search();}
                else if(mode!==value){mode=MediaView.set(value);display(true);}
            }else if(!open){
                for(const option of menu.children)
                    option.classList.toggle('selected',option.dataset.val===(filter==='cat'?category:mode));
                menu.style.display='block';
            }
        };
    }
    MediaView.subscribe(value=>{if(value!==mode){mode=value;display(true);}});
    el('cat_lbl').textContent=categories.get(category);
    const initial=profiles?['dir_initial_text','dir_initial_poster']:['postInitial'];
    const templates=initial.map(id=>document.getElementById(id));
    if(input.value.trim()||category!==all||offset){display();search(offset);}
    else{
        const cards=templates.map(t=>Array.from(t.content.children));
        views={text:cards[0],poster:cards[1]||cards[0]};
        if(!cards[0].length)views.text=views.poster=nodes('<div class="empty">📇 No profiles found.</div>');
        shown=requestKey('',0);
        display();updatePages();
    }
    templates.forEach(t=>t.remove());
}
"""
