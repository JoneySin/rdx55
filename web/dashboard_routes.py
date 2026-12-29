from aiohttp import web
from web.web_assets import build_page, get_auth, DEFAULT_MEDIA_MODE, DIRECTORY_FILTER_CSS
from web.library_components import CARD_CSS, GROUP_ENGINE_JS
from utils import temp
from database.users_chats_db import web_db

dashboard_routes = web.RouteTableDef()


JS_ENGINE = ("""
var curOff=0,nextOff='',curCol='all',curPage=1;
var lastSearchResult=null;
var qLiveTimer, searchReqId=0, nextPagePrefetch=null, activeSearch=null;

var pMode=MediaView.media('__DEFAULT_MEDIA_MODE__');

var CDDS={col:['cddColMenu','cddColBtn'],mode:['cddModeMenu','cddModeBtn'],gf:['cddGfMenu','cddGfBtn']};
function closeCdds(){
    Object.keys(CDDS).forEach(function(k){
        var m=document.getElementById(CDDS[k][0]),b=document.getElementById(CDDS[k][1]);
        if(m)m.style.display='none';if(b){b.classList.remove('open');b.setAttribute('aria-expanded','false');}
    });
}
function toggleCdd(which,e){
    if(e){e.stopPropagation();}
    var menu=document.getElementById(CDDS[which][0]);
    var btn=document.getElementById(CDDS[which][1]);
    var isOpen=menu.style.display!=='none';
    closeCdds();
    if(!isOpen){menu.style.display='block';btn.classList.add('open');btn.setAttribute('aria-expanded','true');}
}
var curGF='all';
function applyFilter(kind,val,label,el){
    var prefix='cdd'+kind;
    document.getElementById(prefix+'Label').textContent=label;
    document.getElementById(prefix+'Btn').setAttribute('aria-label',(kind==='Col'?'Collection':'Group')+' filter: '+label);
    document.getElementById(prefix+'Wrap').classList.toggle('filter-active',val!=='all');
    document.querySelectorAll('#'+prefix+'Menu .cdd-item').forEach(function(item){item.classList.toggle('selected',item===el);});
}
function pickGF(val,label,el,e){
    if(e)e.stopPropagation();
    curGF=val;
    applyFilter('Gf',val,label,el);
    closeCdds();
    if(e&&e.detail===0)document.getElementById('cddGfBtn').focus();
    doSearch(0,true);
}
function pickCol(val,label,el,e){
    if(e)e.stopPropagation();
    curCol=val;
    applyFilter('Col',val,label,el);
    document.getElementById('cddGfWrap').style.display=val==='all'?'':'none';
    closeCdds();
    if(e&&e.detail===0)document.getElementById('cddColBtn').focus();
    doSearch(0,true);
}
function syncDashboardMode(){
    var text=pMode==='none';
    document.getElementById('cddModeBtn').setAttribute('aria-label','View mode filter: '+(text?'Text':'Poster'));
    document.getElementById('cddModeLabel').textContent=text?'📄 Text':'🖼️ Poster';
    document.querySelectorAll('#cddModeMenu .cdd-item').forEach(function(i){i.classList.toggle('selected',i.dataset.val===pMode);});
}
syncDashboardMode();
function pickMode(val,label,el,e){
    if(e){e.stopPropagation();}
    if(pMode===val){closeCdds();return;}
    pMode=val;
    MediaView.set(pMode);
    syncDashboardMode();
    closeCdds();
    if(e&&e.detail===0)document.getElementById('cddModeBtn').focus();
    repaintMediaRows('results');
}
document.addEventListener('click',function(e){
    if(!e.target.closest('.cdd-wrap')){closeCdds();}
});
document.addEventListener('keydown',function(e){
    if(e.key==='Escape'){var open=document.querySelector('.home-search-panel .cdd-btn[aria-expanded="true"]');if(open){closeCdds();open.focus();}}
});
document.querySelectorAll('.cdd-menu').forEach(function(m){
    m.addEventListener('click',function(e){e.stopPropagation();});
});
""".replace("__DEFAULT_MEDIA_MODE__", DEFAULT_MEDIA_MODE)) + GROUP_ENGINE_JS + ("""
function searchFailure(message,offset){
    var grid=document.getElementById('results');
    var panel=document.createElement('div');panel.className='empty';panel.setAttribute('role','alert');
    var copy=document.createElement('p');copy.textContent=message;
    var retry=document.createElement('button');retry.type='button';retry.className='pg-btn';
    retry.textContent='Try again';retry.style.marginTop='14px';
    retry.onclick=function(){retry.disabled=true;doSearch(offset,true);};
    panel.append(copy,retry);grid.replaceChildren(panel);
    var pages=document.getElementById('pageBox');
    pages.style.display=curPage>1?'flex':'none';
    document.getElementById('pBtn').disabled=curPage<=1;
    document.getElementById('nBtn').disabled=true;
    document.getElementById('pgInfo').textContent='Page '+curPage;
    nextOff='';
}
async function doSearch(o,allowEmpty,fresh,fromEnter){
    if(typeof closeGroupPreview==='function')closeGroupPreview(false);
    

    var q=document.getElementById('q').value.trim();
    if(!q && !allowEmpty){showToast('Please enter a movie name','error');return;}
    clearTimeout(qLiveTimer);
    var url='/api/search?q='+encodeURIComponent(q)+'&offset='+encodeURIComponent(o)+'&col='+curCol+'&mode=tg&group=1&gf='+curGF+(fresh?'&fresh=1':'');
    if(!fresh&&activeSearch&&activeSearch.url===url)return;
    // Enter often follows a completed live search. Keep explicit refresh and retry available.
    if(fromEnter&&lastSearchResult?.url===url&&performance.now()-lastSearchResult.at<1500)return;
    lastSearchResult=null;
    curOff=o;if(o===0){curPage=1;offHist=[];pageGroups={};}
    if(q){sessionStorage.setItem('ff_dash_q',q);}else{sessionStorage.removeItem('ff_dash_q');}

    var myReq=++searchReqId;
    document.getElementById("results").inert=true;
    document.getElementById('results').setAttribute('aria-busy','true');
    var resDiv=document.getElementById('results');
    var qWrap=document.getElementById('qWrap');
    var loadTimer=setTimeout(function(){
        if(myReq!==searchReqId)return;
        if(qWrap)qWrap.classList.add('loading');
    },150);

    try{
        var pref=nextPagePrefetch;nextPagePrefetch=null;
        if(activeSearch)activeSearch.abort();
        var reuse=!fresh&&pref&&pref.request&&pref.url===url&&Date.now()-pref.started<5000;
        if(pref&&pref.controller&&!reuse)pref.controller.abort();
        var controller=reuse?pref.controller:new AbortController();
        controller.url=url;activeSearch=controller;
        var fetchPage=function(){return fetch(url,{cache:'no-store',signal:controller.signal});};
        var r=reuse?await pref.request.catch(function(err){
            if(controller.signal.aborted)throw err;
            return fetchPage();
        }):await fetchPage();
        if(myReq!==searchReqId)return;
        var d=null;
        try{d=await r.json();}catch(parseErr){d=null;}
        if(myReq!==searchReqId)return;
        // A normal edit keeps its page. Only discard a cursor rejected by the server.
        if(r.status===400&&/^g[12]_/.test(o)&&d&&/expired pagination cursor/i.test(d.error||'')){
            showToast('Page expired. Showing the first page.','error');
            return doSearch(0,true,true);
        }
        if(!r.ok||!d||d.error||!Array.isArray(d.results)){
            searchFailure(d&&d.error||('Could not load files (HTTP '+r.status+').'),o);
            return;
        }
        // Selection stores its own file objects across pages. Discard old render data.
        FILE_DATA=Object.create(null);GROUP_DATA=Object.create(null);
        isAdminView=!!d.is_admin;
        if(!d.results||!d.results.length){
            nextOff=d.next_offset;pageGroups[o]=[];
            resDiv.innerHTML = q
                ? '<div class="empty"><div class="empty-icon">&#9888;</div><p>No results for "'+esc(q)+'" on this page.</p>'+(nextOff?'<p>More results may be on the next page.</p>':'')+'</div>'
                : '<div class="empty"><div class="empty-icon">&#8981;</div><p>No files found on this page.</p>'+(nextOff?'<p>More results may be on the next page.</p>':'')+'</div>';
            var emptyPage=document.getElementById('pageBox');emptyPage.style.display=(nextOff||curPage>1)?'flex':'none';
            document.getElementById('pBtn').disabled=(o===0);
            document.getElementById('nBtn').disabled=!nextOff;
            document.getElementById('pgInfo').textContent='Page '+curPage;
            renderSelBar();lastSearchResult={url:url,at:performance.now()};return;
        }
        var earlier={};
        offHist.forEach(function(oo){(pageGroups[oo]||[]).forEach(function(k){earlier[k]=1;});});
        var rows=d.results.filter(function(f){return !(f.group&&earlier[f.key]);});
        // Search relevance can change after renaming. Keep surviving cards in place
        // for this edit refresh without retaining stale data or removed results.
        if(fresh&&resDiv.dataset.page===String(o)){
            var positions=new Map();
            Array.from(resDiv.children).forEach(function(el,i){
                if(el.dataset.gk)positions.set('g:'+el.dataset.gk,i);
                else if(el.dataset.fid)positions.set('f:'+el.dataset.fid,i);
            });
            var rank=function(row){
                var key=row.group?'g:'+row.key:'f:'+row.file_id;
                return positions.has(key)?positions.get(key):positions.size;
            };
            rows.sort(function(a,b){return rank(a)-rank(b);});
        }
        resDiv.dataset.page=String(o);
        pageGroups[o]=rows.filter(function(f){return f.group;}).map(function(f){return f.key;});
        paintMediaRows(resDiv,rows);
        lastSearchResult={url:url,at:performance.now()};

        nextOff=d.next_offset;
        document.getElementById('pageBox').style.display='flex';
        document.getElementById('pBtn').disabled=(o===0);
        document.getElementById('nBtn').disabled=!nextOff;
        document.getElementById('pgInfo').textContent='Page '+curPage;

        if(nextOff) {
            var nextUrl='/api/search?q='+encodeURIComponent(q)+'&offset='+encodeURIComponent(nextOff)+'&col='+curCol+'&mode=tg&group=1&gf='+curGF;
            nextPagePrefetch={url:nextUrl};
        }
    }catch(e){
        if(myReq===searchReqId)searchFailure('Connection failed. Check your network.',o);
    }finally{
        clearTimeout(loadTimer);
        if(activeSearch===controller){resDiv.inert=false;activeSearch=null;resDiv.setAttribute('aria-busy','false');if(qWrap)qWrap.classList.remove('loading');}
    }
}

var offHist=[],pageGroups={};
// Only speculate on explicit navigation intent, never on every search result.
function prepareNextPage(){
    var pref=nextPagePrefetch;
    const net=navigator.connection;
    if(!pref||pref.request||activeSearch||document.hidden||net?.saveData||/2g$/.test(net?.effectiveType||''))return;
    pref.controller=new AbortController();
    pref.started=Date.now();
    pref.request=fetch(pref.url,{cache:'no-store',signal:pref.controller.signal}).then(function(response){
        if(!response.ok)throw new Error('Prefetch failed');
        return response;
    });
    pref.request.catch(function(){});
}
// On touch screens wait for an actual downward scroll close to pagination.
let previousY=window.scrollY;
window.addEventListener('scroll',function(){
    const y=window.scrollY, down=y>previousY;
    previousY=y;
    if(!down||!nextPagePrefetch||nextPagePrefetch.request||activeSearch)return;
    if(document.documentElement.scrollHeight-y-window.innerHeight<320)prepareNextPage();
},{passive:true});
document.getElementById('nBtn').addEventListener('pointerenter',prepareNextPage);
document.getElementById('nBtn').addEventListener('focus',prepareNextPage);
function next(){if(nextOff&&!activeSearch){offHist.push(curOff);curPage++;doSearch(nextOff,true);scrollTo(0,0);}}
function prev(){if(curPage>1&&!activeSearch){curPage--;doSearch(offHist.length?offHist.pop():0,true);scrollTo(0,0);}}

document.addEventListener('DOMContentLoaded',function(){
    var q=document.getElementById('q'),qClear=document.getElementById('qClear');
    function syncQClear(){if(qClear&&q)qClear.hidden=!q.value.length;}
    if(q){
        if(qClear){
            qClear.addEventListener('click',function(){
                clearTimeout(qLiveTimer);
                q.value='';syncQClear();
                var qw=document.getElementById('qWrap');if(qw)qw.classList.remove('loading');
                var pb=document.getElementById('pageBox');if(pb)pb.style.display='none';
                q.focus();
                doSearch(0,true);
            });
        }
        q.addEventListener('input',function(){
            syncQClear();
            clearTimeout(qLiveTimer);
            // Invalidate the old response immediately, before the typing delay.
            ++searchReqId;
            if(activeSearch){activeSearch.abort();activeSearch=null;}
            nextPagePrefetch?.controller?.abort();
            nextPagePrefetch=null;
            document.getElementById('pageBox').style.display='none';
            document.getElementById('qWrap')?.classList.remove('loading');
            var val=q.value.trim();
            if(!val){
                doSearch(0,true);
                return;
            }
            qLiveTimer=setTimeout(function(){doSearch(0);},150);
        });
        q.addEventListener('keydown',function(e){if(e.key==='Enter'&&!e.isComposing){clearTimeout(qLiveTimer);doSearch(0,false,false,true);}});
    }
    MediaView.subscribe(function(value){
        var mode=value==='text'?'none':'tg';if(mode===pMode)return;
        pMode=mode;
        syncDashboardMode();
        repaintMediaRows('results');
    });
    var savedQ=sessionStorage.getItem('ff_dash_q');
    if(savedQ && q){q.value=savedQ;syncQClear();doSearch(0);}else{syncQClear();doSearch(0,true);}
});
""")

SEARCH_ZONE = (
    '<div class="search-zone">'
      '<div class="search-box home-search-panel discovery">'
        '<div class="search-row1">'
            '<div class="search-wrap" id="qWrap">'
                '<input class="search-input" id="q" aria-label="Search library" placeholder="Search titles, actors, tags\u2026">'
                '<button type="button" class="search-clear" id="qClear" aria-label="Clear search" hidden>&times;</button>'
                '<span class="search-spinner" id="qSpinner"></span>'
            '</div>'
            '<div class="cdd-wrap gf-wrap" id="cddGfWrap" onclick="toggleCdd(\'gf\',event)">'
                '<button type="button" class="cdd-btn" id="cddGfBtn" aria-label="Group filter: All" aria-expanded="false" aria-controls="cddGfMenu">'
                    '<span class="cdd-kicker">Type</span><span id="cddGfLabel">All</span>'
                '</button>'
                '<span class="cdd-arrow" aria-hidden="true">&#9660;</span>'
                '<div class="cdd-menu" id="cddGfMenu" style="display:none">'
                    '<button type="button" class="cdd-item selected" data-val="all" onclick="pickGF(\'all\',\'All\',this,event)">All</button>'
                    '<button type="button" class="cdd-item" data-val="group" onclick="pickGF(\'group\',\'Group\',this,event)">Group</button>'
                    '<button type="button" class="cdd-item" data-val="single" onclick="pickGF(\'single\',\'UnGroup\',this,event)">UnGroup</button>'
                '</div>'
            '</div>'
        '</div>'
        '<div class="search-row2">'
            '<div class="cdd-wrap" id="cddColWrap" onclick="toggleCdd(\'col\',event)">'
                '<button type="button" class="cdd-btn" id="cddColBtn" aria-label="Collection filter: All" aria-expanded="false" aria-controls="cddColMenu">'
                    '<span class="cdd-kicker">Source</span><span id="cddColLabel">All</span>'
                '</button>'
                '<span class="cdd-arrow" aria-hidden="true">&#9660;</span>'
                '<div class="cdd-menu" id="cddColMenu" style="display:none">'
                    '<button type="button" class="cdd-item selected" data-val="all" onclick="pickCol(\'all\',\'All\',this,event)">All</button>'
                    '<button type="button" class="cdd-item" data-val="primary" onclick="pickCol(\'primary\',\'\U0001f7e2 Primary\',this,event)">\U0001f7e2 Primary</button>'
                    '<button type="button" class="cdd-item" data-val="cloud" onclick="pickCol(\'cloud\',\'\U0001f535 Cloud\',this,event)">\U0001f535 Cloud</button>'
                    '<button type="button" class="cdd-item" data-val="archive" onclick="pickCol(\'archive\',\'\U0001f7e0 Archive\',this,event)">\U0001f7e0 Archive</button>'
                '</div>'
            '</div>'
            '<div class="cdd-wrap" id="cddModeWrap" onclick="toggleCdd(\'mode\',event)">'
                '<button type="button" class="cdd-btn" id="cddModeBtn" aria-label="View mode filter" aria-expanded="false" aria-controls="cddModeMenu">'
                    '<span class="cdd-kicker">View</span><span id="cddModeLabel"></span>'
                '</button>'
                '<span class="cdd-arrow" aria-hidden="true">&#9660;</span>'
                '<div class="cdd-menu" id="cddModeMenu" style="display:none">'
                    '<button type="button" class="cdd-item" data-val="tg" onclick="pickMode(\'tg\',\'\U0001f5bc\ufe0f Poster\',this,event)">\U0001f5bc\ufe0f Poster</button>'
                    '<button type="button" class="cdd-item" data-val="none" onclick="pickMode(\'none\',\'\U0001f4c4 Text\',this,event)">\U0001f4c4 Text</button>'
                '</div>'
            '</div>'
        '</div>'
      '</div>'
    '</div>'
    '<div class="main" style="padding-top:4px;">'
        '<div style="padding:0 2px">'
            '<div id="results" class="res-grid">'
                '<div class="empty"><div class="empty-icon">&#8981;</div>'
                '<p>Find your favorite movies and TV shows.</p></div>'
            '</div>'
            '<div class="pagination" id="pageBox" style="display:none;">'
                '<button class="pg-btn" id="pBtn" onclick="prev()" disabled>Previous</button>'
                '<span class="pg-info" id="pgInfo">Page 1</span>'
                '<button class="pg-btn" id="nBtn" onclick="next()">Next</button>'
            '</div>'
        '</div>'
    '</div>'
    '<div class="toast" id="toast"></div>'
)

DASHBOARD_BODY = DIRECTORY_FILTER_CSS + CARD_CSS + SEARCH_ZONE + f"<script>{JS_ENGINE}</script>"


@dashboard_routes.get('/dashboard')
async def dash(req):
    role, tg_id = await get_auth(req)
    if not role:
        return web.HTTPFound('/login')


    return build_page("Home - DeleteFlix", DASHBOARD_BODY, "", "dash", role)


@dashboard_routes.get('/logout')
async def logout(req):
    res = web.HTTPFound('/login')
    res.del_cookie('admin_return', path='/api/login')
    for name, prefix in (('user_session', ''), ('admin_media', 'media:')):
        token = req.cookies.get(name)
        if token and ':' not in token:
            sid = prefix + token
            temp.USER_SESSIONS.pop(sid, None)
            try:
                await web_db.delete_session(sid)
            except Exception:
                pass
        res.del_cookie(name, path='/')
    return res


@dashboard_routes.get('/health')
async def koyeb_health_check(req):
    return web.json_response({"status": "alive"})
