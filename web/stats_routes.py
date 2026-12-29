import asyncio
from aiohttp import web
from web.web_assets import build_page, get_auth
from database.ia_filterdb import (
    db_count_documents, get_directory_counts, get_post_category_counts,
    get_saved_group_counts, recycle_file_count,
)
from database.users_chats_db import db as user_db

stats_routes = web.RouteTableDef()

_STATS_CSS = """<style>
.stats-page{max-width:1160px;margin:auto;padding:28px clamp(14px,4vw,40px) 56px;color:var(--text);font-variant-numeric:tabular-nums;--green:#10b981;--blue:#3b82f6;--gold:#f59e0b;--violet:#8b5cf6}
.stats-page *{box-sizing:border-box;min-width:0}
.stats-page :is(h1,h2,h3,h4,p){margin:0;line-height:1.25;letter-spacing:-.02em}
.stats-page svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.85;stroke-linecap:round;stroke-linejoin:round}
.stats-head,.card-top,.card-title,.operation-line,.collection-meta,.legend-item,.legend-label,.bin-summary{display:flex;align-items:center;justify-content:space-between;gap:8px}
.stats-head{margin-bottom:20px}.stats-head h1{font-size:clamp(22px,3.6vw,32px);font-weight:900}
.stats-eyebrow{color:var(--accent);font-size:10.5px;font-weight:800;letter-spacing:.14em;text-transform:uppercase;margin-bottom:5px}
.stats-page :is(button,.stats-refresh){display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:40px;padding:9px 15px;font-family:inherit;font-size:13px;font-weight:750;border:1px solid var(--border);border-radius:11px;text-decoration:none;background:var(--bg2);color:var(--text);cursor:pointer;flex-shrink:0;transition:border-color .15s,background-color .15s}
.stats-page :is(button,a):hover{border-color:var(--accent);background:var(--bg3)}
.stats-page :focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.overview-panel{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:28px;padding:clamp(20px,3vw,32px);border-radius:20px;background:radial-gradient(ellipse 75% 90% at 0% 0%,rgba(229,9,20,.14),transparent 60%),var(--card);color:var(--text);border:1px solid var(--border);box-shadow:var(--surface-shadow)}
.light .overview-panel{background:radial-gradient(ellipse 70% 85% at 0% 0%,rgba(229,9,20,.07),transparent 60%),var(--card)}
.overview-label{font-size:12px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.overview-value{font-size:clamp(38px,6vw,58px);letter-spacing:-.045em;font-weight:900;line-height:1.12;overflow-wrap:anywhere;margin-top:6px}
.overview-note{color:var(--muted);font-size:13px;margin-top:6px}
.overview-side{display:flex;align-items:center;gap:clamp(18px,3vw,32px)}
.distribution-ring{--diameter:clamp(98px,12vw,144px);width:var(--diameter);height:var(--diameter);border-radius:50%;display:grid;place-items:center;flex:none;background:conic-gradient(var(--green) var(--p),var(--blue) var(--p) var(--pc),var(--gold) var(--pc));box-shadow:inset 0 0 0 1px rgba(255,255,255,.06)}
.distribution-ring.empty{background:var(--bg4)}
.distribution-ring span{width:76%;height:76%;border-radius:50%;background:var(--card);display:grid;place-items:center;color:var(--text);border:1px solid var(--border)}
.distribution-ring svg{width:34%;height:34%}
.distribution-legend{flex:1;display:grid;gap:11px;font-size:13px}
.legend-label{justify-content:start;color:var(--muted);font-weight:600}.legend-value{font-weight:800;color:var(--text)}
.legend-dot{width:9px;height:9px;border-radius:50%;background:var(--tone)}
.dist-primary{--tone:var(--green)}.dist-cloud{--tone:var(--blue)}.dist-archive{--tone:var(--gold)}.dist-master{--tone:var(--violet)}
.section-heading{margin:28px 0 14px}.section-heading h2{font-size:19px;font-weight:850}
.collection-grid,.detail-grid,.operations-grid,.breakdown{display:grid;gap:14px;grid-template-columns:repeat(2,minmax(0,1fr))}
.collection-grid{grid-template-columns:repeat(4,minmax(0,1fr))}
.stats-card{border:1px solid var(--border);background:var(--card);padding:20px;border-radius:16px;box-shadow:var(--surface-shadow);overflow-wrap:anywhere}
.collection-card{background:linear-gradient(150deg,color-mix(in srgb,var(--tone) 8%,transparent),transparent 52%),var(--card)}
.card-title{justify-content:start}.card-title h3{font-size:14.5px;font-weight:800}
.stat-icon,.section-icon{width:34px;height:34px;border-radius:10px;display:grid;place-items:center;background:color-mix(in srgb,var(--tone,var(--accent)) 16%,transparent);color:var(--tone,var(--accent));flex:none}
.collection-number,.detail-number{font-size:clamp(24px,3vw,32px);line-height:1.18;font-weight:850;letter-spacing:-.035em;margin:14px 0 4px}
.card-caption,.collection-meta,.bin-summary small,.detail-description,.cache-status,.operation-line,.stats-footnote,.breakdown-label{font-size:12px;line-height:1.5;color:var(--muted)}
.collection-meta strong,.operation-line strong{color:var(--text)}
.meter{height:6px;background:var(--bg3);overflow:hidden;border-radius:99px;margin:13px 0}
.meter span,.meter-fill{display:block;height:100%;border-radius:inherit;background:var(--tone,var(--accent))}
.bin-summary{margin-top:14px;padding:16px 20px;flex-wrap:wrap}.bin-summary small{display:block}.bin-summary strong{font-size:22px;font-weight:850;margin-left:auto}
.stats-page .bin-summary a{background:var(--bg3);margin-left:8px}
.detail-grid{grid-template-columns:repeat(3,minmax(0,1fr))}
#saved-group-stats{grid-column:1/-1;display:grid;grid-template-columns:1fr 1fr;gap:0 28px;--tone:var(--violet)}
#saved-group-stats>:not(.group-scan){grid-column:1}
.group-scan{grid-column:2;grid-row:1/5;align-self:center}
.detail-card:nth-child(2){--tone:var(--green)}.detail-card:nth-child(3){--tone:var(--blue)}.detail-card:nth-child(4){--tone:var(--gold)}
.breakdown{gap:8px;margin-top:14px}.breakdown-item{background:var(--bg3);border:1px solid var(--border);border-radius:12px;padding:11px 13px}.breakdown-wide,.breakdown-item:only-child{grid-column:1/-1}
.breakdown-value{font-size:19px;font-weight:800;margin-top:2px}
.group-scan,.operation-card{display:flex;flex-direction:column;gap:10px;align-items:flex-start}
.operation-card>*{width:100%}.operation-card .meter,.operation-card .detail-number,.operation-card .breakdown{margin:0}
.meter-fill{width:0;background:var(--green)}.storage-warning{color:var(--accent)}
.operation-card:has(.storage-warning) .meter-fill{background:var(--accent)}
.stats-page .storage-retry:not(.visible),.cache-status:empty{display:none}
.stats-page #group-rescan{background:var(--accent);color:#fff;border:none}
.stats-page #group-rescan:hover{background:var(--accent-hover)}
.stats-page #flushBtn{background:var(--bg3)}.stats-page button:disabled{opacity:.65;cursor:wait}
.cache-status.error{color:var(--accent)}.stats-footnote{margin-top:18px}
@media(max-width:860px){
.collection-grid{grid-template-columns:repeat(2,minmax(0,1fr))}
.detail-grid{grid-template-columns:1fr 1fr}.detail-card:last-child{grid-column:1/-1}
}
@media(max-width:650px){
.overview-panel,.operations-grid,.detail-grid,#saved-group-stats{grid-template-columns:1fr}
.overview-panel{gap:18px}.overview-side{border-top:1px solid var(--border);padding-top:18px;gap:22px}
.group-scan{grid-area:auto;margin-top:16px;padding-top:14px;border-top:1px solid var(--border)}
.stats-page #group-rescan{width:100%}.stats-card{padding:16px}
.collection-grid,.detail-grid,.operations-grid{gap:10px}.collection-card{padding:14px}
.stat-icon{width:28px;height:28px;border-radius:8px}.stat-icon svg{width:16px}
.collection-card h3{font-size:14px}.collection-meta{flex-wrap:wrap;gap:4px}
.bin-summary small{max-width:155px}.stats-page .bin-summary a{margin:0;padding:8px 12px}
}
@media(max-width:390px){
.stats-page .stats-head a{font-size:0;gap:0;padding:10px}
.stats-page .bin-summary a{width:100%}.collection-meta{font-size:11px}
}
</style>"""

_STATS_JS = """<script>
(function(){
  var retry = document.getElementById('storage-retry');
  var value = document.getElementById('db-used-val');
  var bar = document.getElementById('db-prog-bar');
  var pct = document.getElementById('db-pct-val');
  var limit = document.getElementById('db-limit-val');
  var pending = false;
  async function loadDbStats(){
    if(pending)return;
    pending=true;retry.classList.remove('visible');value.textContent='Loading…';
    try{
      var r=await fetch('/api/db_stats');
      var d=await r.json();
      if(!r.ok || !d.used || typeof d.percent !== 'number' || !Number.isFinite(d.percent))throw new Error('Storage unavailable');
      var n=Math.max(0,Math.min(100,Number(d.percent)));
      value.textContent=d.used;limit.textContent=d.total || '512.0 MB';
      pct.textContent=n+'%';bar.style.width=n+'%';
      value.classList.toggle('storage-warning',n>85);pct.classList.toggle('storage-warning',n>85);
    }catch(e){value.textContent='Unavailable';pct.textContent='—';bar.style.width='0%';value.classList.remove('storage-warning');pct.classList.remove('storage-warning');retry.classList.add('visible');}
    finally{pending=false;}
  }
  retry.addEventListener('click',loadDbStats);
  loadDbStats();
})();
(function(){
  var button=document.getElementById('group-rescan'),status=document.getElementById('group-scan-status');
  var timer=null, generation=0;
  function message(text,error){status.textContent=text;status.classList.toggle('error',!!error);}
  function schedule(id,delay){timer=setTimeout(function(){poll(id);},delay);}
  async function poll(id){
    try{
      var r=await fetch('/api/group/scan_status',{cache:'no-store'});
      var s=await r.json();
      if(!r.ok||!s||typeof s.running!=='boolean')throw new Error('Status unavailable');
      if(id!==generation)return;
      if(s.running){
        button.disabled=true;button.textContent='Scanning…';
        message((s.total?'Scan in progress · ':'')+(s.phase==='starting'||!s.phase?'Starting scan':s.phase)+(s.total?' ('+(s.scanned||0)+' / '+s.total+' files)':'…'),false);
        schedule(id,2000);
      }else{
        button.disabled=false;button.textContent='Rescan auto groups';
        if(s.error)message('Scan failed or stopped: '+s.error+'. You can retry.',true);
        else if(s.finished)message('Scan complete: '+(s.created||0)+' groups created, '+(s.added||0)+' files added'+(s.skipped_big?' · '+s.skipped_big+' oversized groups skipped':'')+'. Refresh this page to update counts.',false);
        else message('Ready to scan.',false);
      }
    }catch(e){
      if(id!==generation)return;
      button.disabled=false;button.textContent='Rescan auto groups';
      message('Could not check scan status. Retrying; a running scan will not be started twice.',true);
      schedule(id,5000);
    }
  }
  button.addEventListener('click',async function(){
    if(button.disabled||!await appConfirm('Start scan', 'Scan the Master collection for automatic groups? This may take several minutes.'))return;
    var id=++generation;clearTimeout(timer);button.disabled=true;button.textContent='Starting…';message('Starting scan…',false);
    try{
      var r=await fetch('/api/group/scan_all',{method:'POST'}),d=await r.json().catch(function(){return {};});
      if(!r.ok||d.error||(!d.started&&!d.running))throw new Error(d.error||'Could not start scan');
      if(id!==generation)return;
      message(d.started?'Scan started.':'A scan is already running.',false);
      poll(id);
    }catch(e){
      if(id!==generation)return;
      button.disabled=false;button.textContent='Rescan auto groups';
      message('Could not start scan: '+(e.message||'Please try again')+'. Checking status again shortly.',true);
      schedule(id,5000);
    }
  });
  poll(generation);
})();
async function triggerCacheFlush(){
  var btn=document.getElementById('flushBtn'),status=document.getElementById('flush-status');
  if(btn.disabled)return;
  btn.disabled=true;status.textContent='Clearing cache…';
  try{
    var r=await fetch('/api/flush_cache',{method:'POST'}),d=await r.json().catch(()=>({}));
    if(!r.ok||!d.success||d.error)throw new Error('Cache clear failed');
    status.textContent='Cache cleared successfully.';
  }catch(e){status.textContent='Could not clear cache. Please try again.';}
  finally{btn.disabled=false;}
}
</script>"""

_ICON = {
    'refresh': '<path d="M20 7v5h-5"/><path d="M4 17v-5h5"/><path d="M5.5 9a7 7 0 0 1 12-2L20 12M4 12l2.5 5a7 7 0 0 0 12-2"/>',
    'database': '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v7c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12v7c0 1.7 3.6 3 8 3s8-1.3 8-3v-7"/>',
    'groups': '<rect x="3" y="4" width="8" height="7" rx="1"/><rect x="13" y="4" width="8" height="7" rx="1"/><rect x="3" y="13" width="8" height="7" rx="1"/><rect x="13" y="13" width="8" height="7" rx="1"/>',
    'people': '<circle cx="9" cy="8" r="3"/><path d="M3 20v-2a6 6 0 0 1 12 0v2"/><path d="M16 5a3 3 0 0 1 0 6M17 14a5 5 0 0 1 4 5v1"/>',
    'directory': '<rect x="4" y="3" width="16" height="18" rx="2"/><circle cx="12" cy="9" r="2.5"/><path d="M7.5 17c.8-2.7 8.2-2.7 9 0"/>',
    'posts': '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
    'storage': '<path d="M5 4h14l2 7v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-8z"/><path d="M3 11h18M7 16h.01M11 16h.01"/>',
    'image': '<rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
}


def _icon(name):
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{_ICON[name]}</svg>'


def _collection_card(name, count, thumbs, pct, colour, badge=None):
    badge = f'{pct:g}% of files' if badge is None else badge
    return f'''<article class="stats-card collection-card {colour}">
      <div class="card-top"><div class="card-title"><span class="stat-icon">{_icon('database')}</span><h3>{name}</h3></div></div>
      <div class="collection-number">{count:,}</div><div class="card-caption">{badge}</div>
      <div class="meter" aria-hidden="true"><span class="{colour}" style="width:{pct}%"></span></div>
      <div class="collection-meta"><span>Thumbnails</span><strong>{thumbs:,}</strong></div>
    </article>'''


def _breakdown(label, count, wide=False):
    return f'''<div class="breakdown-item{' breakdown-wide' if wide else ''}"><div class="breakdown-label">{label}</div><div class="breakdown-value">{count:,}</div></div>'''


async def _get_total_plays():
    stats_doc = await user_db.settings.find_one({"id": "global_stream_stats"}, {"total_web_plays": 1})
    return stats_doc.get("total_web_plays", 0) if stats_doc else 0


@stats_routes.get('/stats')
async def stats(req):
    role, _ = await get_auth(req)
    if role != 'admin':
        return web.HTTPFound('/dashboard')

    default_s = {'total': 0, 'primary': 0, 'cloud': 0, 'archive': 0, 'master': 0,
                 'primary_thumb': 0, 'cloud_thumb': 0, 'archive_thumb': 0, 'master_thumb': 0, 'total_thumb': 0}

    async def _safe(coro, default):
        try:
            return await coro
        except Exception:
            return default

    (s, users, total_plays, logged_in_today,
     (tot_dir, act_dir, app_dir, web_dir), post_stats, group_stats, deleted) = await asyncio.gather(
        _safe(db_count_documents(), default_s),
        _safe(user_db.total_users_count(), 0),
        _safe(_get_total_plays(), 0),
        _safe(user_db.get_today_logged_in_users_count(), 0),
        _safe(get_directory_counts(), (0, 0, 0, 0)), _safe(get_post_category_counts(), (0, 0, 0, 0, 0)),
        _safe(get_saved_group_counts(), None),
        _safe(recycle_file_count(), None),
    )
    if not isinstance(s, dict):
        s = default_s
    post_total, post_movies, post_webseries, post_appvid, post_porn = post_stats
    post_other = post_total - post_movies - post_webseries - post_appvid - post_porn
    p_tot, c_tot, a_tot = s.get('primary', 0), s.get('cloud', 0), s.get('archive', 0)
    grand_total = s.get('total', 0)
    divisor = grand_total or 1
    p_pct, c_pct, a_pct = (round(n / divisor * 100, 1) for n in (p_tot, c_tot, a_tot))
    m_tot = s.get('master', 0)
    m_pct = int(m_tot / divisor * 100) if grand_total else 0

    def group_count_markup(key, delay):
        if group_stats is None:
            return '—' if key != 'total' else 'Unavailable'
        count = group_stats[key]
        return f'<span data-count="{count}" data-delay="{delay}">{count:,}</span>'

    bin_count = f"{deleted:,}" if deleted is not None else "Unavailable"
    post_other_markup = _breakdown('Other / Uncategorized', post_other, True) if post_other > 0 else ''
    body = f'''{_STATS_CSS}<main class="stats-page">
  <header class="stats-head">
    <div><div class="stats-eyebrow">Admin workspace</div><h1>Database overview</h1></div>
    <a href="/stats" aria-label="Refresh" class="stats-refresh">{_icon('refresh')} Refresh</a>
  </header>

  <section class="overview-panel" aria-label="File overview">
    <div class="overview-main"><div class="overview-label">Total Files</div><div class="overview-value">{grand_total:,}</div><div class="overview-note">Source copies · Master counted separately</div></div>
    <div class="overview-side">
      <div class="distribution-ring{' empty' if not grand_total else ''}" aria-hidden="true" style="--p:{100*p_tot/divisor:.3f}%;--pc:{100*(p_tot+c_tot)/divisor:.3f}%"><span>{_icon('database')}</span></div>
      <div class="distribution-legend"><div class="legend-item"><div class="legend-label"><span class="legend-dot dist-primary"></span>Primary</div><div class="legend-value">{p_pct:g}%</div></div><div class="legend-item"><div class="legend-label"><span class="legend-dot dist-cloud"></span>Cloud</div><div class="legend-value">{c_pct:g}%</div></div><div class="legend-item"><div class="legend-label"><span class="legend-dot dist-archive"></span>Archive</div><div class="legend-value">{a_pct:g}%</div></div></div>
    </div>
  </section>

  <section aria-labelledby="collections-title"><div class="section-heading"><h2 id="collections-title">File collections</h2></div>
    <div class="collection-grid">{_collection_card('Master', m_tot, s.get('master_thumb', 0), m_pct, 'dist-master', 'Unique files')}{_collection_card('Primary', p_tot, s.get('primary_thumb', 0), p_pct, 'dist-primary')}{_collection_card('Cloud', c_tot, s.get('cloud_thumb', 0), c_pct, 'dist-cloud')}{_collection_card('Archive', a_tot, s.get('archive_thumb', 0), a_pct, 'dist-archive')}</div>
    <aside class="stats-card bin-summary" aria-label="Recycle Bin">
      <div><b>🗑️ Recycle Bin</b><small>Deleted files · Excluded from Total Files</small></div>
      <strong id="recycle-bin-count">{bin_count}</strong>
      <a class="stats-refresh" href="/admin/recycle">Open bin →</a>
    </aside>
  </section>

  <section aria-labelledby="content-title"><div class="section-heading"><h2 id="content-title">Content &amp; community</h2></div>
    <div class="detail-grid">
      <article class="stats-card detail-card" id="saved-group-stats"><div class="card-top"><div class="card-title"><span class="section-icon">{_icon('groups')}</span><h3>Saved Groups · Total</h3></div></div>
        <div class="detail-number" id="saved-group-total">{group_count_markup('total', 0)}</div><div class="detail-description">Includes legacy groups</div>
        <div class="breakdown"><div class="breakdown-item"><div class="breakdown-label">Quality Groups</div><div class="breakdown-value" id="saved-quality-count">{group_count_markup('quality', 0)}</div></div><div class="breakdown-item"><div class="breakdown-label">Series Groups</div><div class="breakdown-value" id="saved-series-count">{group_count_markup('series', 0)}</div></div></div>
        <div class="group-scan"><h4>Automatic grouping</h4><div class="detail-description">Scan the Master collection (deduped union of Primary, Cloud and Archive) for compatible files. Quality groups require matching title, episode and duration; series groups require matching title and distinct episodes. Existing groups are not split. Large libraries may take several minutes.</div>
          <button class="cache-btn" id="group-rescan" type="button" disabled>Checking scan…</button><div class="cache-status" id="group-scan-status" role="status" aria-live="polite">Checking scan status…</div>
        </div>
      </article>
      <article class="stats-card detail-card"><div class="card-top"><div class="card-title"><span class="section-icon">{_icon('people')}</span><h3>System subscribers</h3></div></div>
        <div class="detail-number">{users:,}</div><div class="detail-description">Total user records</div><div class="breakdown">{_breakdown('Logged in today', logged_in_today)}</div>
      </article>
      <article class="stats-card detail-card"><div class="card-top"><div class="card-title"><span class="section-icon">{_icon('directory')}</span><h3>Directory profiles</h3></div></div>
        <div class="detail-number">{tot_dir:,}</div><div class="detail-description">Profiles across all categories</div><div class="breakdown">{_breakdown('Actors', act_dir)}{_breakdown('Apps', app_dir)}{_breakdown('Websites', web_dir, True)}</div>
      </article>
      <article class="stats-card detail-card"><div class="card-top"><div class="card-title"><span class="section-icon">{_icon('posts')}</span><h3>Content posts</h3></div></div>
        <div class="detail-number">{post_total:,}</div><div class="detail-description">Posts across all categories</div><div class="breakdown">{_breakdown('Movies', post_movies)}{_breakdown('Web Series', post_webseries)}{_breakdown('App Video', post_appvid)}{_breakdown('Porn', post_porn)}{post_other_markup}</div>
      </article>
    </div>
  </section>

  <section aria-labelledby="tools-title"><div class="section-heading"><h2 id="tools-title">Storage &amp; maintenance</h2></div>
    <div class="operations-grid">
      <article class="stats-card operation-card"><div class="card-top"><div class="card-title"><span class="section-icon">{_icon('storage')}</span><h3>Database storage</h3></div></div>
        <div class="detail-number" id="db-used-val" aria-live="polite">Loading…</div><div class="operation-line"><span>Used storage</span><strong id="db-pct-val">—</strong></div>
        <div class="meter" aria-hidden="true"><div class="meter-fill" id="db-prog-bar"></div></div><div class="operation-line"><span>Free tier reference</span><strong id="db-limit-val">512.0 MB</strong></div><button type="button" class="storage-retry" id="storage-retry">Retry storage check</button>
      </article>
      <article class="stats-card operation-card"><div class="card-top"><div class="card-title"><span class="section-icon">{_icon('image')}</span><h3>Cache &amp; activity</h3></div></div>
        <div class="breakdown"><div class="breakdown-item"><div class="breakdown-label">Thumbnail records</div><div class="breakdown-value">{s.get('total_thumb', 0):,}</div></div><div class="breakdown-item"><div class="breakdown-label">Video stream plays</div><div class="breakdown-value">{total_plays:,}</div></div></div>
        <div class="detail-description">Clear in-memory thumbnail and search caches when you need a fresh read.</div>
        <button class="cache-btn" id="flushBtn" type="button" onclick="triggerCacheFlush()">{_icon('refresh')} Clear RAM cache</button><div class="cache-status" id="flush-status" aria-live="polite"></div>
      </article>
    </div>
  </section>
  <p class="stats-footnote">File and thumbnail counts may be cached for up to a minute. Group counts include legacy records.</p>
</main>{_STATS_JS}'''
    return build_page("Stats - YourX", body, "", "stats", role)
