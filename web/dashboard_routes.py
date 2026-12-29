from aiohttp import web
from web.web_assets import build_page, get_auth, DEFAULT_MEDIA_MODE, DIRECTORY_FILTER_CSS
from utils import temp
from database.users_chats_db import web_db

dashboard_routes = web.RouteTableDef()

SEARCH_PANEL_CSS = """
<style>

.search-zone{padding:16px 20px 0;max-width:1400px;margin:0 auto}
.search-row1{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.search-row2{display:flex;align-items:center;justify-content:center;gap:10px}
.home-search-panel{margin-bottom:0}
.actor-search-panel{margin-bottom:16px}
@media(min-width:768px){
  .search-zone{padding:24px 24px 10px}
  .home-search-panel,.actor-search-panel{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-areas:'search search search' 'group collection mode';gap:10px}
  .home-search-panel .search-row1,.home-search-panel .search-row2,
  .actor-search-panel .search-row1,.actor-search-panel .search-row2{display:contents}
  .home-search-panel #qWrap,.actor-search-panel #actMovieWrap{grid-area:search}
  .home-search-panel #cddGfWrap,.actor-search-panel #cddGfWrapActor{grid-area:group}
  .home-search-panel #cddColWrap,.actor-search-panel #cddColWrapActor{grid-area:collection}
  .home-search-panel #cddModeWrap,.actor-search-panel #cddModeWrapActor{grid-area:mode}
}
@media(max-width:767px){.search-row2 .cdd-wrap{flex:1 1 0;min-width:0}.search-row1 .gf-wrap{flex:0 0 100px}}

.search-wrap{flex:1;min-width:0;display:flex;align-items:center;background:var(--bg3);border:1px solid var(--border);border-radius:10px;padding:0 10px 0 15px;gap:8px;overflow:hidden;min-height:42px;transition:border-color .18s,box-shadow .18s,background-color .18s}
.search-wrap:focus-within{border-color:var(--accent);background:var(--bg2);box-shadow:0 0 0 3px var(--focus-ring)}
.search-clear{display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;flex-shrink:0;border:0;border-radius:999px;background:transparent;color:var(--muted);font-size:16px;line-height:1;cursor:pointer;transition:background .15s,color .15s}
.search-clear[hidden]{display:none}
.search-clear:hover{background:var(--bg4);color:var(--text)}
.search-clear:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.search-spinner{display:none;width:15px;height:15px;flex-shrink:0;border:2px solid var(--border);border-top-color:var(--accent);border-radius:50%;animation:searchSpin .6s linear infinite}
.search-wrap.loading .search-spinner{display:inline-block}
@keyframes searchSpin{to{transform:rotate(360deg)}}
.search-input{flex:1;min-width:0;width:100%;background:transparent;border:none;outline:none;color:var(--text);caret-color:var(--accent);font-size:14px;font-weight:600;padding:8px 0;font-family:inherit;-webkit-tap-highlight-color:transparent}
.search-wrap .search-input:focus{box-shadow:none}
.search-input::placeholder{color:var(--muted);font-weight:400}
.search-input:-webkit-autofill,
.search-input:-webkit-autofill:hover,
.search-input:-webkit-autofill:focus,
.search-input:-webkit-autofill:active{
  -webkit-box-shadow:0 0 0 100px var(--bg3) inset !important;
  box-shadow:0 0 0 100px var(--bg3) inset !important;
  -webkit-text-fill-color:var(--text) !important;
  caret-color:var(--accent) !important;
  border-radius:999px;
  transition:background-color 9999s ease-in-out 0s;
}

.home-search-panel .cdd-btn,.actor-search-panel .cdd-btn{background:none;border:0;padding:0;color:inherit;font:inherit;text-align:left;min-width:0;flex:1;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;display:flex;align-items:center}
.home-search-panel .cdd-kicker,.actor-search-panel .cdd-kicker{font-size:11px;font-weight:600;color:var(--muted);margin-right:6px;flex-shrink:0}
@media(max-width:767px){.home-search-panel .cdd-kicker,.actor-search-panel .cdd-kicker{display:none}}
.home-search-panel .cdd-wrap.filter-active,.actor-search-panel .cdd-wrap.filter-active{border-color:rgba(229,9,20,.55);background:rgba(229,9,20,.08)}
.home-search-panel .gf-wrap,.actor-search-panel .gf-wrap{background:var(--accent);border-color:var(--accent);color:#fff;box-shadow:none}
.home-search-panel .gf-wrap:hover,.actor-search-panel .gf-wrap:hover{background:var(--accent-hover);border-color:var(--accent-hover)}
.home-search-panel .gf-wrap .cdd-kicker,.actor-search-panel .gf-wrap .cdd-kicker,.home-search-panel .gf-wrap .cdd-arrow,.actor-search-panel .gf-wrap .cdd-arrow{color:rgba(255,255,255,.88)}
.home-search-panel .gf-wrap.filter-active,.actor-search-panel .gf-wrap.filter-active{background:var(--accent-hover);border-color:#ff5b66;box-shadow:0 0 0 2px rgba(229,9,20,.2)}
.home-search-panel .gf-wrap .cdd-btn:focus-visible,.actor-search-panel .gf-wrap .cdd-btn:focus-visible{outline-color:#fff}
.home-search-panel .gf-wrap .cdd-menu,.actor-search-panel .gf-wrap .cdd-menu{color:var(--text)}
.home-search-panel .cdd-btn:focus-visible,.actor-search-panel .cdd-btn:focus-visible{outline:2px solid var(--accent);outline-offset:3px;border-radius:4px}
.home-search-panel .cdd-arrow,.actor-search-panel .cdd-arrow{pointer-events:none;margin-left:8px}
.home-search-panel button.cdd-item,.actor-search-panel button.cdd-item{display:block;width:100%;background:none;border:0;color:var(--text);font:inherit;text-align:left;cursor:pointer}
.home-search-panel button.cdd-item:last-child,.actor-search-panel button.cdd-item:last-child{border-bottom:0}
.home-search-panel button.cdd-item:hover,.actor-search-panel button.cdd-item:hover{background:var(--bg3);color:var(--accent)}
.home-search-panel button.cdd-item.selected,.actor-search-panel button.cdd-item.selected{color:var(--accent)}
.home-search-panel button.cdd-item:focus-visible,.actor-search-panel button.cdd-item:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
</style>
"""

GROUP_CARD_CSS = """
<style>
.source-pill.master{background:rgba(229,9,20,.16);color:#fda4af;border:1px solid rgba(229,9,20,.4)}
.source-pill.master .source-dot{background:#f43f5e}

.grp-card{background:var(--card);border:1px solid var(--border);border-radius:14px;overflow:hidden;display:flex;flex-direction:column;position:relative;cursor:pointer;box-shadow:var(--surface-shadow);transition:transform .24s cubic-bezier(.22,.8,.26,1),border-color .2s,box-shadow .22s}
.grp-card.open{border-color:rgba(229,9,20,.55)}

.grp-card:not(.open):hover{transform:translateY(-4px);border-color:rgba(229,9,20,.55);box-shadow:0 16px 34px rgba(0,0,0,.32);z-index:2}
.light .grp-card:not(.open):hover{box-shadow:0 14px 28px rgba(15,20,35,.12)}
.grp-card:not(.open):active{transform:scale(.98);transition:transform .1s}
.grp-card:not(.open) .grp-title{transition:color .16s;text-decoration:none}
.grp-card:not(.open) .grp-title:hover{color:var(--accent);text-decoration:underline;text-decoration-color:var(--accent);text-underline-offset:2px}
.grp-card:not(.open):hover .grp-master .fc-poster{transform:scale(1.04)}
.grp-card.open{grid-column:1/-1;box-shadow:0 14px 36px rgba(0,0,0,.32);cursor:default}
.light .grp-card.open{box-shadow:0 12px 28px rgba(15,20,35,.10)}
.poster-top{flex-wrap:wrap;align-content:flex-start}
.group-id-chip{display:inline-flex;align-items:center;gap:3px;background:rgba(15,17,24,.78);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);color:#fcd34d;border:1px solid rgba(252,211,77,.42);border-radius:7px;padding:3px 7px;font-size:10px;font-weight:800;letter-spacing:.3px;line-height:1.35;white-space:nowrap;font-variant-numeric:tabular-nums}
.group-id-chip.pending{background:rgba(30,32,42,.82);color:#d8dce8;border-color:rgba(255,255,255,.22)}
.episode-chip{background:rgba(15,17,24,.78);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);color:#c4b5fd;border:1px solid rgba(196,181,253,.42);border-radius:7px;padding:3px 7px;font-size:10px;font-weight:800;line-height:1.35;font-variant-numeric:tabular-nums}
.grp-badge{background:rgba(229,9,20,.90);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px);color:#fff;border-radius:7px;padding:3px 8px;font-size:10px;font-weight:800;letter-spacing:.35px;border:1px solid rgba(255,255,255,.16);line-height:1.35;white-space:nowrap;font-variant-numeric:tabular-nums}
.grp-bottom{position:absolute;left:0;right:0;bottom:0;display:flex;flex-wrap:wrap;gap:5px;padding:18px 8px 8px;background:linear-gradient(to top,rgba(8,10,14,.84),transparent);z-index:3}
.grp-chip{background:rgba(15,17,24,.78);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);color:#e2e8f0;border:1px solid rgba(255,255,255,.2);border-radius:6px;font-size:10px;font-weight:700;padding:2px 7px;line-height:1.45;text-shadow:none;max-width:100%;min-width:0;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.grp-chip i{font-style:normal;color:#93c5fd;opacity:1;margin-left:2px}
.grp-body{padding:12px 13px 13px}
.grp-title{color:var(--text);font-size:13px;font-weight:600;line-height:1.45;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.grp-title-button{width:fit-content;max-width:100%;padding:0;border:0;background:none;font-family:inherit;text-align:left;cursor:pointer}
.grp-title-button:focus-visible{outline:2px solid var(--accent);outline-offset:4px;border-radius:4px}
.grp-card.open>.grp-openhead .grp-title{-webkit-line-clamp:unset}
.grp-textinfo{display:none;align-items:center;gap:6px;flex-wrap:wrap;margin-top:8px}
.res-grid.mode-none .grp-textinfo{display:flex}
.grp-openhead{display:none;align-items:center;gap:10px;flex-wrap:wrap;padding:14px 16px;cursor:pointer;background:var(--bg2)}
.grp-openhead .grp-title{min-width:0}
.grp-arrow{margin-left:auto;color:var(--muted);font-size:12px;transform:rotate(180deg);width:28px;height:28px;display:grid;place-items:center;border-radius:8px;background:var(--bg3)}
.grp-card.open>.grp-openhead{display:flex}
.grp-card.open>.grp-master{display:none}
.grp-textadmin{display:none;gap:6px;padding-top:10px;flex-wrap:wrap}
.res-grid.mode-none .grp-card.grp-active .grp-master .grp-textadmin{display:flex}
.res-grid.mode-none .grp-openhead .grp-oadmin{display:none}
.res-grid.mode-none .grp-card.grp-active .grp-openhead .grp-oadmin{display:flex}
.grp-open-title{flex:0 1 auto;width:fit-content;max-width:100%;padding:0;border:0;background:none;color:var(--text);font:inherit;text-align:left;cursor:pointer}
.grp-card.open .grp-open-title{color:#ff6b78;font-weight:750;background:rgba(229,9,20,.12);border-left:3px solid var(--accent);padding:5px 11px;border-radius:8px}
body.light .grp-card.open .grp-open-title{color:#c40814;background:rgba(229,9,20,.08);border-left-color:#c40814}
.grp-open-title:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.grp-card.grp-active .grp-master .poster-admin{opacity:1;visibility:visible;transform:translateY(0);pointer-events:all}
.grp-title{cursor:pointer}
.grp-openhead .grp-oadmin{display:flex;gap:6px}
.grp-openhead .grp-oadmin button{flex:none;padding:6px 12px;border-radius:8px}
/* Tinted poster controls stay legible over bright covers in both themes. */
:is(.file-card,.grp-master) .poster-admin .btn-del{--tint:166,18,40;--edge:#ff8c9e}
:is(.file-card,.grp-master) .poster-admin .action-group{--tint:15,92,98;--edge:#5eead4}
:is(.file-card,.grp-master) .poster-admin .action-remove{--tint:140,52,18;--edge:#fdba74}
:is(.file-card,.grp-master) .poster-admin .show-group-btn{--tint:68,42,140;--edge:#c4b5fd}
:is(.file-card,.grp-master) .poster-admin .action-merge{--tint:118,74,10;--edge:#fcd34d}
:is(.file-card,.grp-master) .poster-admin .playlist-thumb-add{--tint:10,92,60;--edge:#6ee7b7}
:is(.file-card,.grp-master) .poster-admin button:is(.btn-edit,.btn-del,.show-group-btn){
 background:rgba(var(--tint,22,26,38),.86);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);border:1px solid var(--edge,rgba(255,255,255,.35));
 color:#fff;text-shadow:0 1px 2px rgba(0,0,0,.45);box-shadow:0 4px 12px rgba(0,0,0,.28);
 border-radius:9px;font-style:normal;transition:background-color .15s,transform .1s
}
:is(.file-card,.grp-master) .poster-admin button:is(:hover,:focus-visible,:active){background-color:rgb(var(--tint,22,26,38))}
:is(.file-card,.grp-master) .poster-admin button:focus-visible{outline:2px solid #fff;outline-offset:1px}
:is(.file-card,.grp-master) .poster-admin button:active{transform:scale(.97)}
.grp-variants .poster-admin{flex-wrap:wrap}
.grp-variants .poster-admin .btn-edit,.grp-variants .poster-admin .btn-del,.grp-variants .text-admin-row button{flex:1 1 45%}
.grp-variants .text-admin-row{flex-wrap:wrap}
.sg-preview-note{padding:10px 14px;color:var(--muted);font-size:12px;line-height:1.45;border-top:1px solid var(--border)}
.grp-card.open>.grp-variants{transform-origin:top center;min-height:0}
.grp-card.closing>.grp-variants{pointer-events:none}
.grp-variants{display:none;border-top:1px solid var(--border);background:var(--bg)}
.episode-edit{background:var(--ep-bg);color:var(--ep);border:1px solid color-mix(in srgb,var(--ep) 30%,transparent);border-radius:9px;padding:8px 12px;font-size:12.5px;font-weight:700;cursor:pointer}
#mergeNewEpisode:not([hidden]){display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:12px}
#mergeNewEpisode label{min-width:0;font-size:12px;color:var(--text)}
#mergeNewEpisode input{margin-top:5px}
.episode-row{min-width:0;--ep:#2dd4bf;--ep-bg:rgba(20,184,166,.14)}
body.light .episode-row,html.light .episode-row{--ep:#0f766e;--ep-bg:#ccfbf1}
.grp-card.episode-row.open,.grp-card.episode-row:not(.open):hover{border-color:var(--ep);box-shadow:none}
.grp-card.episode-row.open>.grp-openhead .grp-open-title,.episode-row>.grp-openhead .grp-file-count,.episode-row>.grp-master .grp-file-count{color:var(--ep);background:var(--ep-bg);border-color:var(--ep)}
.grp-card.open>.grp-variants{display:grid;grid-template-columns:1fr;gap:10px;padding:12px}
@media(min-width:600px){.grp-card.open>.grp-variants{grid-template-columns:repeat(3,minmax(0,1fr))}}

@keyframes groupFileEnter{0%{opacity:0;transform:translateY(14px) scale(.96)}100%{opacity:1;transform:none}}
.grp-card.open .grp-variants .file-card:nth-child(-n+12){animation:groupFileEnter .34s cubic-bezier(.22,.8,.28,1)}
@media(hover:hover){.grp-variants .file-card:hover{transform:translateY(-2px)}}
.grp-variants .file-card:active{transform:scale(.98)}
@media(prefers-reduced-motion:reduce){.grp-card.open .grp-variants .file-card:nth-child(-n+12){animation:none}.grp-variants .file-card,.grp-variants .fc-poster{transition:none}.grp-variants .file-card:hover,.grp-variants .file-card:active,.grp-variants .file-card:hover .fc-poster{transform:none}}

.sel-mode .file-card{cursor:pointer}
.sel-mode .file-card::after{content:'';position:absolute;top:8px;right:8px;width:22px;height:22px;border-radius:50%;border:2px solid #fff;background:rgba(10,12,18,.62);z-index:7;display:flex;align-items:center;justify-content:center;color:#fff;font-size:12px;font-weight:900}
.file-card.sel{outline:2px solid #10b981;outline-offset:-2px}
.sel-mode .file-card.sel::after{content:'✓';background:#10b981;border-color:#10b981}
.sel-bar{position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:150;background:var(--bg2);border:1px solid var(--border);border-radius:16px;padding:10px 14px;display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:8px;box-shadow:0 16px 44px rgba(0,0,0,.45);backdrop-filter:blur(16px);-webkit-backdrop-filter:blur(16px);width:max-content;max-width:96vw}
.sel-bar span{font-size:12.5px;font-weight:700;color:var(--text);white-space:nowrap}
.sel-bar button,.gm-btn{border:none;border-radius:10px;padding:8px 13px;font-size:12.5px;font-weight:750;cursor:pointer;color:#fff;background:var(--accent);transition:background-color .15s}
.sel-bar button:hover,.gm-btn:hover{background:var(--accent-hover)}
.sel-bar button.alt,.sel-bar button.sel-scan,.gm-btn.alt{background:var(--bg3);color:var(--text);border:1px solid var(--border)}
.sel-bar button.alt:hover,.sel-bar button.sel-scan:hover,.gm-btn.alt:hover{background:var(--bg4);border-color:var(--accent);color:var(--accent)}
.topbar-right:has(.sel-fab){display:flex;align-items:center;gap:8px}
.topbar-right .sel-fab{display:inline-flex;align-items:center;justify-content:center;gap:6px;margin:0;padding:7px 12px;min-width:34px;border-radius:10px}
.sel-fab:hover{border-color:var(--accent)}
@media(max-width:767px){.sel-fab span{display:none}}

.gm-card{max-width:620px!important}
.gm-saving .gm-card{pointer-events:none}
.gm-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}
.gm-eyebrow{font-size:10px;font-weight:800;letter-spacing:1.2px;color:var(--accent);text-transform:uppercase;margin-bottom:5px}
.gm-title{font-size:20px;font-weight:800;color:var(--text)}
.gm-sub{font-size:12px;line-height:1.5;color:var(--muted);margin-top:5px}
.gm-close{border:1px solid var(--border);border-radius:10px;background:var(--bg3);color:var(--text);font-size:19px;line-height:1;width:34px;height:34px;cursor:pointer}
.gm-label{font-size:11px;font-weight:800;color:var(--muted);letter-spacing:.5px;margin:18px 0 7px}
.gm-input{width:100%;background:var(--bg);border:1px solid var(--border);color:var(--text);padding:11px 12px;border-radius:10px;font-size:13.5px;font-family:inherit;outline:none}
.gm-chips{display:flex;flex-wrap:wrap;gap:6px;margin:2px 0 0}
.gm-chip{display:inline-flex;align-items:center;gap:6px;padding:5px 6px 5px 11px;border-radius:999px;background:rgba(229,9,20,.12);border:1px solid rgba(229,9,20,.28);color:var(--text);font-size:12px;font-weight:700}
.gm-chip button{border:0;background:transparent;color:inherit;cursor:pointer;font-size:15px;line-height:1;padding:1px 3px}
.gm-actor-wrap{position:relative}
.gm-suggest{position:absolute;top:calc(100% + 4px);left:0;right:0;z-index:60;background:var(--card);border:1px solid var(--border);border-radius:12px;max-height:210px;overflow:auto;box-shadow:0 14px 36px rgba(0,0,0,.38)}
.gm-suggest-item{display:block;width:100%;text-align:left;padding:10px 12px;border:0;background:transparent;color:var(--text);font-size:13px;font-weight:600;cursor:pointer;font-family:inherit}
.gm-suggest-item:hover{background:var(--bg3)}
.gm-input:focus,.gm-episode-input:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--focus-ring)}
.gm-type-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;border:0;padding:0;margin:0}
.gm-type-grid label{cursor:pointer;min-width:0}
.gm-type-grid input{position:absolute;opacity:0;pointer-events:none}
.gm-type-option{display:block;height:100%;border:1px solid var(--border);border-radius:12px;background:var(--bg3);padding:12px;transition:border-color .15s,background-color .15s}
.gm-type-option strong{display:block;color:var(--text);font-size:12.5px;margin-bottom:4px}
.gm-type-option small{display:block;color:var(--muted);font-size:11px;line-height:1.4}
.gm-type-grid input:checked+.gm-type-option{border-color:var(--accent);background:rgba(229,9,20,.09);box-shadow:inset 0 0 0 1px var(--accent)}
.gm-type-grid input:focus-visible+.gm-type-option{outline:2px solid var(--accent);outline-offset:2px}
.gm-note{font-size:11px;color:var(--muted);line-height:1.5;margin-top:8px}
.gm-join-note{color:#fcd34d;background:rgba(245,158,11,.10);border:1px solid rgba(245,158,11,.28);padding:10px 12px;border-radius:10px}
.light .gm-eyebrow{color:#b91c1c}
.light .gm-join-note{color:#92400e;background:#fffbeb}
.light .merge-warning{color:#92400e;background:#fffbeb}
.light .gm-mem b{color:#0369a1}
.gm-thumbs{display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:8px;}
.gm-th{position:relative;border:2px solid var(--border);border-radius:10px;overflow:hidden;cursor:pointer;background:var(--bg3);aspect-ratio:16/9}
.gm-th img{width:100%;height:100%;object-fit:cover;display:block}
.gm-th.on{border-color:#10b981}
.gm-th em{white-space:nowrap;text-overflow:ellipsis;overflow:hidden;position:absolute;left:0;right:0;bottom:0;font-style:normal;font-size:10px;font-weight:800;color:#fff;background:rgba(10,12,18,.78);padding:3px 6px}
.gm-auto{display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:800;color:var(--muted)}
.gm-mem{display:flex;align-items:center;gap:8px;padding:9px 0;border-bottom:1px solid var(--border);font-size:12px;color:var(--text)}
.gm-mem b{max-width:60px;overflow-wrap:anywhere;color:#93c5fd;font-size:10px;min-width:28px;text-align:center}
.gm-mem-main{flex:1;min-width:0}
.gm-mem-name{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.gm-episode-input{width:100%;max-width:220px;margin-top:6px;background:var(--bg);border:1px solid var(--border);color:var(--text);border-radius:8px;padding:6px 9px;font:inherit;outline:none}
.gm-mem-actions{display:flex;gap:4px;flex-shrink:0}
.gm-mem-actions button{min-width:30px;min-height:30px;background:var(--bg3);border:1px solid var(--border);color:var(--text);border-radius:8px;padding:4px 7px;font-size:12px;font-weight:800;cursor:pointer}
.gm-mem-actions button:disabled{opacity:.35;cursor:not-allowed}
.gm-mem-actions button.gm-remove{background:var(--accent);color:#fff;border-color:var(--accent)}
.gm-mem-actions button.gm-remove:hover{background:var(--accent-hover);border-color:var(--accent-hover)}
.gm-row{display:flex;gap:8px;margin-top:18px}
.gm-row .gm-btn{flex:1;padding:12px}
#gmGroupList{max-height:180px;overflow-y:auto}
.gm-pick{width:100%;text-align:left;background:var(--bg3);padding:10px 12px;border:1px solid var(--border);border-radius:10px;margin-top:6px;font-size:12px;font-weight:700;color:var(--text);cursor:pointer;display:flex;justify-content:space-between;gap:10px}
.gm-pick span:first-child{min-width:0;overflow-wrap:anywhere}.gm-pick span:last-child{color:var(--muted);font-size:10px;white-space:nowrap}
.gm-pick.on{border-color:#10b981;color:#10b981}
.gm-btn:disabled{opacity:.45;cursor:not-allowed}

.merge-card{max-width:560px!important;padding:24px!important}
.merge-source,.merge-warning{border:1px solid var(--border);border-radius:12px;background:var(--bg3);padding:12px 14px;margin-top:14px;color:var(--text);font-size:12px;line-height:1.5;overflow-wrap:anywhere}
.merge-source small{display:block;color:var(--muted);font-size:10px;font-weight:800;letter-spacing:.7px;text-transform:uppercase;margin-bottom:4px}
.merge-warning{color:#fcd34d;background:rgba(245,158,11,.09);border-color:rgba(245,158,11,.28)}
.merge-id-row{display:flex;gap:8px}.merge-id-row .gm-input{min-width:0;flex:1}.merge-id-row button{flex-shrink:0;padding:0 16px}
.merge-status{min-height:18px;margin-top:8px;font-size:12px;line-height:1.45;color:var(--muted)}
.merge-status.error,.target-error{color:#fda4af}
.light .merge-status.error,.light .target-error{color:#be123c}
.target-confirm{display:flex;align-items:flex-start;gap:9px;color:var(--text);font-size:12px;font-weight:700;line-height:1.45;margin-top:12px;cursor:pointer}
.target-confirm input{width:18px;height:18px;flex:none;accent-color:#10b981;margin:0}
.target-confirm[hidden],#mergePreview[hidden]{display:none!important}
.merge-row{display:flex;gap:8px;margin-top:16px}.merge-row .gm-btn{flex:1;padding:12px}
#gmPickNote .target-preview{margin-top:8px}#gmPickStatus:empty{display:none}
@media(max-width:480px){.merge-card{padding:18px!important}.gm-type-option{padding:10px}.grp-openhead .grp-oadmin{width:100%;flex-wrap:wrap}}
</style>
"""
CARD_CSS = SEARCH_PANEL_CSS + GROUP_CARD_CSS

GROUP_ENGINE_JS = """
var isAdminView=false;
var openGroups={};



function dashboardFileAction(button, action){
    var card=button.closest('.file-card'), f=card&&FILE_DATA[card.dataset.fid];
    if(!f)return;
    if(action==='edit')editFile(f.file_id,f.raw_collection,encodeURIComponent(f.name||'').replace(/'/g,'%27'),encodeURIComponent(f.caption||'').replace(/'/g,'%27'));
    else if(action==='delete')deleteFile(f.file_id,f.raw_collection);
    else if(action==='merge')mergeFile(f.file_id);
    else if(action==='group')quickGroup(f.file_id);
    else if(action==='remove'&&f.gid)removeFromGroup(f.gid,f.file_id);
}
function cardHtml(f,nested,readOnly){
    if(readOnly){
        var preview=Object.assign({},f,{gid:'',group_num:''});
        return renderMediaFile(preview,pMode,{nested:true,play:"sgWatch(this.closest('.file-card').dataset.fid)"});
    }
    FILE_DATA[f.file_id]=f;
    var actions='';
    if(isAdminView){
        var bEdit=`<button class="btn-edit" onclick="event.stopPropagation();dashboardFileAction(this,'edit')">&#9999; Edit</button>`;
        var bMerge=`<button class="btn-edit action-merge" onclick="event.stopPropagation();dashboardFileAction(this,'merge')">&#128256; Merge</button>`;
        var bDel=`<button class="btn-del" onclick="event.stopPropagation();dashboardFileAction(this,'delete')">&#128465; Delete</button>`;
        var bGroup=`<button class="btn-edit action-group" onclick="event.stopPropagation();dashboardFileAction(this,'group')">&#128279; Group</button>`;
        var bRemove=f.gid?`<button class="btn-edit action-remove" onclick="event.stopPropagation();dashboardFileAction(this,'remove')">&#10006; Remove</button>`:'';
        if(f.gid||f.group_num)actions=bEdit+bDel+bGroup+bRemove+'<!--row-->__SG__'+bMerge;
        else actions=bEdit+bMerge+bDel+bGroup;
    }
    return renderMediaFile(f,pMode,{nested:nested,selected:!!SEL[f.file_id],admin:isAdminView,actions:actions,play:"playDashboardFile(this.closest('.file-card').dataset.fid,this.closest('.file-card'))"});
}

var GROUP_DATA={},FILE_DATA={},SEL={},selMode=false;
function playDashboardFile(fid,card){if(selMode){if(card)toggleSel(card);return;}var f=FILE_DATA[fid];if(f)openInlinePlayer(f.file_id,f.name);}
function esc(x){return String(x==null?'':x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
function unesc(x){var t=document.createElement('textarea');t.innerHTML=String(x||'');return t.value;}
function groupIdChip(id,pending){
    if(!id&&!pending)return '';
    return '<span class="group-id-chip'+(!id?' pending':'')+'" title="'+(id?'Saved group ID':'Group could not be saved')+'">'+(id?'GROUP #'+esc(id):'ID PENDING')+'</span>';
}
function qlabel(f){
    if(f.ql)return f.ql;
    var value=String(f.res||'');
    var m=value.match(/^(\\d{3,5})\\s*[x×]\\s*(\\d{3,5})(?=$|\\s|·)/i);
    if(!m)return value||'?';
    var w=+m[1],h=+m[2],edge=Math.max(Math.min(w,h),Math.floor(Math.max(w,h)*9/16));
    var L=[[4000,'8K'],[2000,'2160p'],[1300,'1440p'],[1000,'1080p'],[650,'720p'],[450,'480p'],[330,'360p'],[220,'240p']];
    for(var i=0;i<L.length;i++){if(edge>=L[i][0])return L[i][1]+value.slice(m[0].length);}
    return edge+'p'+value.slice(m[0].length);
}


function seriesRows(variants){
    var rows=new Map();
    variants.forEach(function(v){
        var key=v.episode_detected_label||('file:'+v.file_id);
        if(!rows.has(key))rows.set(key,{label:v.episode_label||('File '+(rows.size+1)),items:[]});
        var row=rows.get(key);
        if(v.episode_custom_label&&!row.custom){row.label=v.episode_custom_label;row.custom=true;}
        row.items.push(v);
    });
    return Array.from(rows.values());
}
function episodeHtml(parent,row){
    var items=row.items;
    items.sort(function(a,b){return (b.quality_height||0)-(a.quality_height||0);});
    if(!items[0].episode_detected_label)return cardHtml(items[0],true,!!parent.read_only_group);
    var counts=new Map();
    items.forEach(function(v){
        var label=qlabel(v);
        counts.set(label,(counts.get(label)||0)+1);
    });
    var key=items[0].episode_detected_label;
    var meta=(parent.episode_meta||{})[key]||{};
    var member=items.find(function(v){return v.file_id===meta.thumb_fid;});
    var cover=member||items.find(function(v){return v.tg_thumb;});
    var thumb=meta.custom_thumb?'/api/group/thumb?gid='+encodeURIComponent(parent.gid)+'&episode='+encodeURIComponent(key)+'&v='+encodeURIComponent(meta.revision):cover&&cover.tg_thumb;
    var defaultTitle=(unesc(parent.title)+' '+key).trim();
    var codeOnly=/^(?:S[0-9]{1,2})?E?[0-9]{1,3}$/i.test(row.label);
    var title=row.custom&&(!codeOnly||gmEpisodeCode(row.label)!==key)?row.label:defaultTitle;
    // Episodes are views of the series, never separately saved group IDs.
    return groupHtml({
        key:parent.key+'-ep-'+encodeURIComponent(items[0].episode_detected_label),
        episode:true,parentId:parent.gid,episodeKey:key,group_type:'quality',title:esc(title),count:items.length,
        manual:!!parent.gid,gid:parent.gid,num:parent.num,defaultTitle:defaultTitle,
        custom_thumb:meta.custom_thumb,thumb_fid:member&&member.file_id,actors:meta.actors,caption:meta.caption,
        tg_thumb:thumb||'',duration:items[0].duration,
        chips:Array.from(counts,function(pair){return {label:pair[0],count:pair[1]};}),
        variants:items,read_only_group:parent.read_only_group
    });
}
function groupContents(g,episodes){
    if(episodes&&((isAdminView&&g.gid&&!g.read_only_group)||episodes.some(function(row){return row.items.length>1;}))){
        return episodes.map(function(row){return episodeHtml(g,row);}).join('');
    }
    return g.variants.map(function(v){return cardHtml(v,true,!!g.read_only_group);}).join('');
}
// Keep only this page. The search response includes thumbnail URLs even in text view.
function paintMediaRows(grid,rows,switching=false){
    grid._modeRows=rows;
    grid.className='res-grid mode-'+pMode+(selMode?' sel-mode':'');
    grid.innerHTML=rows.map(f=>f.group?groupHtml(f):cardHtml(f,false)).join('');
    renderSelBar();
    animateLibrary(grid,null,switching);
}
function repaintMediaRows(id){
    const grid=document.getElementById(id);
    if(!grid?._modeRows||!grid.querySelector(':scope > .file-card,:scope > .grp-card'))return;
    paintMediaRows(grid,grid._modeRows,true);
}
function groupHtml(g){
    GROUP_DATA[g.key]=g;
    if(!g.read_only_group)g.variants.forEach(function(v){FILE_DATA[v.file_id]=v;});
    var canManage=isAdminView&&!g.read_only_group&&!g.episode;
    var open=openGroups[g.key]?' open':'';
    var series=g.group_type==='series',chips='';
    if(series){
        var episodes=seriesRows(g.variants);
        episodes.slice(0,3).forEach(function(row){
            chips+='<span class="episode-chip">'+esc(row.label)+'</span>';
        });
        if(episodes.length>3)chips+='<span class="episode-chip">+'+(episodes.length-3)+' more</span>';
    }else{
        (g.chips||[]).forEach(function(c){
            chips+='<span class="grp-chip">'+esc(c.label)+(c.count>1?' <i>×'+c.count+'</i>':'')+'</span>';
        });
    }
    var pill=\'<span class="source-pill master"><span class="source-dot"></span>ALL</span>\';
    var dur=!series&&g.duration?'<span class="dur-chip">'+esc(g.duration)+'</span>':'';
    var idChip=g.episode?'':groupIdChip(g.num||g.gid,true);
    var badge=series?'<span class="grp-badge">'+(g.episode_count==null?g.count:g.episode_count)+' EPISODES</span>':'';
    badge+='<span class="grp-badge grp-file-count">'+g.count+(g.count===1?' FILE':' FILES')+'</span>';
    var rename=isAdminView&&g.parentId&&g.episode&&!g.read_only_group?
        '<button class="episode-edit" type="button" aria-label="Edit episode group" onclick="event.stopPropagation();editGroup(this.closest(&quot;.episode-row&quot;).dataset.gk)">✎ Edit Group</button>':'';
    var adm='';
    if(canManage){
        adm='<button class="btn-edit" onclick="event.stopPropagation();editGroup(\\''+g.key+'\\')">&#9999; '+(g.manual?'Edit Group':'Save / Edit')+'</button>'+
            '<button class="btn-edit action-merge" onclick="event.stopPropagation();mergeGroup(\\''+g.key+'\\')">&#128256; Merge</button>'+
            (g.manual?'<button class="btn-del" onclick="event.stopPropagation();ungroup(\\''+g.gid+'\\')">&#128465; Ungroup</button>':'');
    }
    var poster='';
    if(pMode!=='none'){
        poster='<div class="poster-box">'+
            (g.tg_thumb?'<img src="'+esc(g.tg_thumb)+'" class="fc-poster" onerror="this.style.display=\\'none\\'" loading="lazy" decoding="async">':'')+
            '<div class="poster-top">'+idChip+badge+dur+pill+'</div>'+
            '<div class="grp-bottom">'+chips+'</div>'+
            '<button type="button" class="group-poster-trigger" aria-label="'+(canManage?'Show group editing options':'Open group')+'" aria-expanded="'+(!canManage&&open?'true':'false')+'" onclick="grpPoster(this,event)"></button>'+
            (canManage?'<div class="poster-admin">'+adm+'</div>':'')+
        '</div>';
    }
    var textTrigger=canManage&&pMode==='none'?' role="button" tabindex="0" aria-label="Show group editing options" aria-expanded="false" onkeydown="textGroupKey(this.closest(\\'.grp-card\\'),event)"':'';
    var textInfo='<div class="grp-textinfo"'+textTrigger+'>'+idChip+badge+dur+chips+pill+'</div>'+
        ((canManage&&pMode==='none')?'<div class="grp-textadmin">'+adm+'</div>':'');
    var inner=g.episode&&!open?'':groupContents(g,episodes);
    var textCard=canManage&&pMode==='none';
    var textCardClick=textCard?' onclick="textGroupClick(this,event)"':'';
    var headControl=textCard?' data-text-trigger role="button" tabindex="0" aria-label="Show group editing options" aria-expanded="false" onkeydown="textGroupKey(this.closest(\\'.grp-card\\'),event)"':' role="button" tabindex="0" aria-label="Collapse group" onclick="toggleGroup(this.parentNode)" onkeydown="if(event.target===this &amp;&amp; (event.key===\\'Enter\\' || event.key===\\' \\')){event.preventDefault();toggleGroup(this.parentNode)}"';
    return '<div class="grp-card'+(g.episode?' episode-row':'')+open+'" data-gk="'+g.key+'"'+textCardClick+'>'+
        '<div class="grp-master">'+poster+
            '<div class="grp-body"><button type="button" class="grp-title grp-title-button" aria-expanded="'+(open?'true':'false')+'" aria-controls="gv-'+esc(g.key)+'" onclick="event.stopPropagation();toggleGroup(this.closest(\\'.grp-card\\'))">'+g.title+'</button>'+textInfo+'</div>'+
        '</div>'+
        '<div class="grp-openhead"'+headControl+'>'+idChip+badge+dur+'<button type="button" class="grp-title grp-open-title" onclick="event.stopPropagation();toggleGroup(this.closest(\\'.grp-card\\'))">'+g.title+'</button>'+rename+(canManage?'<span class="grp-oadmin">'+adm+'</span>':'')+'<span class="grp-arrow">&#9662;</span></div>'+
        (g.read_only_group&&!g.episode?'<div class="sg-preview-note">'+(g.truncated?'Only part of this group is shown. ':'')+'File preview only. To edit or merge, open the saved group in search.</div>':'')+
        '<div class="grp-variants" id="gv-'+esc(g.key)+'">'+inner+'</div>'+
    '</div>';
}

function grpPoster(el,e){
    var card=el.closest('.grp-card');
    e.stopPropagation();
    if(!isAdminView||card.classList.contains('episode-row')||(GROUP_DATA[card.dataset.gk]||{}).read_only_group){toggleGroup(card);return;}
    var was=card.classList.contains('grp-active');
    document.querySelectorAll('.grp-card.grp-active').forEach(function(c){setGroupMenu(c,false);});
    document.querySelectorAll('.file-card.admin-active').forEach(function(c){setFileMenu(c,false);});
    if(!was)setGroupMenu(card,true);
}
function textGroupClick(card,e){
    if(e.target.closest('.episode-row,.file-card,.grp-title-button,.grp-open-title,.grp-textadmin,.grp-oadmin'))return;
    grpPoster(card,e);
}
function textGroupKey(card,e){
    if(e.target!==e.currentTarget||!(e.key==='Enter'||e.key===' '))return;
    e.preventDefault();grpPoster(card,e);
}
document.addEventListener('click',function(){
    document.querySelectorAll('.grp-card.grp-active').forEach(function(c){setGroupMenu(c,false);});
});
function groupMotion(el,opening){
    var panel=el.querySelector(':scope > .grp-variants');
    if(!panel||!panel.animate||window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)return false;
    var height=panel.getBoundingClientRect().height;
    if(el._groupMotion)el._groupMotion.cancel();
    // Keep the full list at its natural height once the transition ends.
    var folded={maxHeight:'0px',opacity:0,transform:'translateY(-10px) scale(.96)',paddingBlock:'0px'};
    var expanded={maxHeight:panel.scrollHeight+'px',opacity:1,transform:'none'};
    var frames=opening?[folded,expanded]:[{...expanded,maxHeight:height+'px'},folded];
    var motion=el._groupMotion=panel.animate(frames,{
        duration:opening?350:210,easing:opening?'cubic-bezier(.2,.75,.25,1)':'cubic-bezier(.4,0,.7,1)'
    });
    motion.onfinish=function(){
        if(el._groupMotion!==motion)return;
        el._groupMotion=null;
        if(!opening){
            setGroupExpanded(el);
            if(!el.isConnected)return;
            el.querySelector(':scope > .grp-master').animate([
                {opacity:.45,transform:'scale(.94)'},{opacity:1,transform:'scale(1.018)',offset:.64},{transform:'none'}
            ],{duration:280,easing:'ease-out'});
        }
    };
    return true;
}
function toggleGroup(el){
    if(el._groupMotion&&el.classList.contains('closing')){
        el._groupMotion.cancel();el._groupMotion=null;
        el.classList.remove('closing');
        groupMotion(el,true);return;
    }
    if(el.classList.contains('open')&&groupMotion(el,false)){
        el.classList.add('closing');return;
    }
    setGroupExpanded(el);
    if(el.isConnected&&el.classList.contains('open'))groupMotion(el,true);
}
function setGroupExpanded(el){
    el.classList.remove('closing');
    var preview=el.parentElement;
    if(preview&&preview.classList.contains('sg-inline')&&preview._closePreview){
        preview._closePreview();return;
    }
    var k=el.getAttribute('data-gk'),title=el.querySelector('.grp-title-button'),head=el.querySelector('.grp-openhead');
    var openTitle=el.querySelector('.grp-open-title');
    var focusWasTitle=document.activeElement===title,focusWasHead=document.activeElement===head||document.activeElement===openTitle;
    var group=GROUP_DATA[k];
    var manages=isAdminView&&group&&!group.episode&&!group.read_only_group;
    if(manages)setGroupMenu(el,false);
    el.querySelectorAll('.file-card.admin-active').forEach(function(c){setFileMenu(c,false);});
    var isOpen=el.classList.toggle('open');
    if(title)title.setAttribute('aria-expanded',isOpen?'true':'false');
    if(isOpen&&group&&group.episode){
        var box=el.querySelector('.grp-variants');
        if(!box.childElementCount)box.innerHTML=groupContents(group);
    }
    if(!manages){var poster=el.querySelector('.group-poster-trigger');if(poster)poster.setAttribute('aria-expanded',isOpen?'true':'false');}
    if(isOpen){openGroups[k]=1;if(focusWasTitle&&head)(head.hasAttribute('data-text-trigger')?openTitle:head).focus();}
    else{delete openGroups[k];if(focusWasHead&&title)title.focus();}
}


async function grpPost(url,body){
    var r=await fetch(url,{method:'POST',body:JSON.stringify(body),headers:{'Content-Type':'application/json'}});
    var d={};try{d=await r.json();}catch(e){}
    if(!r.ok||d.error){var err=new Error(d.error||('HTTP '+r.status));err.status=r.status;err.code=d.code||'';throw err;}
    return d;
}
function selCount(){return Object.keys(SEL).length;}
var scanTimer=null,scanPollBusy=false;
async function scanAllGroups(e){
    if(e)e.stopPropagation();
    if(typeof closeCdds==='function')closeCdds();
    if(!await appConfirm('Start scan', 'Scan the entire library and save matching groups? This may take several minutes.'))return;
    try{
        var r=await fetch('/api/group/scan_all',{method:'POST'}),d=await r.json();
        if(d.error)throw new Error(d.error);
        showToast(d.started?'Scan started…':'A scan is already running.');
        clearInterval(scanTimer);
        scanTimer=setInterval(async function(){
            if(scanPollBusy||document.hidden)return;
            scanPollBusy=true;
            try{
                var s=await (await fetch('/api/group/scan_status')).json();
                if(s.running){showToast(s.phase+(s.total?' ('+s.scanned+' / '+s.total+' files)':'…'));}
                else{
                    clearInterval(scanTimer);
                    if(s.error){showToast('Scan error: '+s.error,'error');}
                    else{showToast('Scan complete: '+s.created+' new groups, '+s.added+' files added');refreshGridAfterEdit();}
                }
            }catch(x){}finally{scanPollBusy=false;}
        },3000);
    }catch(err){showToast(err.message,'error');}
}
function renderSelBar(){
    var bar=document.getElementById('selBar'),fab=document.getElementById('selFab');
    if(!isAdminView){if(bar)bar.remove();if(fab)fab.remove();return;}
    if(typeof hideSelFab!=='undefined'&&hideSelFab){if(fab)fab.remove();}
    else{
        var actions=document.querySelector('.topbar-right');
        if(!fab && actions){
            fab=document.createElement('button');
            fab.type='button';fab.id='selFab';fab.className='theme-btn sel-fab';
            fab.onclick=function(){toggleSelMode();};
            fab.title='Group Mode';fab.setAttribute('aria-label','Group Mode');
            fab.innerHTML='<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="4"/><path d="m7 12 3 3 7-7"/></svg><span>Group Mode</span>';
            actions.prepend(fab);
        }
        if(fab)fab.style.display=selMode?'none':'inline-flex';
    }
    if(!selMode){if(bar)bar.remove();return;}
    if(!bar){bar=document.createElement('div');bar.id='selBar';bar.className='sel-bar';document.body.appendChild(bar);}
    var n=selCount();
    bar.innerHTML='<span>'+n+' selected</span>'+
        '<button onclick="openSelectedGroup()"'+(n?'':' disabled style="opacity:.5"')+'>&#128279; Group</button>'+
        '<button class="sel-scan" type="button" aria-label="Scan all and build groups" title="Scan all and build groups" onclick="scanAllGroups(event)">&#9881; Scan</button>'+
        '<button class="alt" onclick="toggleSelMode()">Cancel</button>';
}
function toggleSelMode(on){
    selMode=(typeof on==='boolean')?on:!selMode;
    var rd=document.getElementById('results')||document.getElementById('actor_video_results');
    if(rd)rd.classList.toggle('sel-mode',selMode);
    if(!selMode){SEL={};document.querySelectorAll('.file-card.sel').forEach(function(c){c.classList.remove('sel');});}
    renderSelBar();
}
function toggleSel(card){
    var fid=card.getAttribute('data-fid');if(!fid)return;
    if(SEL[fid]){delete SEL[fid];card.classList.remove('sel');}
    else{SEL[fid]=FILE_DATA[fid]||{file_id:fid};card.classList.add('sel');}
    renderSelBar();
}
function quickGroup(fid){
    toggleSelMode(true);
    var c=document.querySelector('.file-card[data-fid="'+fid+'"]');
    if(c&&!SEL[fid])toggleSel(c);
}
document.addEventListener('click',function(e){
    if(!selMode)return;
    var c=e.target.closest&&e.target.closest('.file-card[data-fid]');
    if(!c)return;
    e.preventDefault();e.stopPropagation();
    if(c.closest('.sg-inline'))return;
    toggleSel(c);
},true);

function openSelectedGroup(){
    var m=Object.keys(SEL).map(function(k){return FILE_DATA[k]||SEL[k];});
    if(!m.length)return;
    var nm=String(m[0].name||'').replace(/[.](mp4|mkv|avi|mov|webm|m4v|ts)$/i,'').replace(/(^|[^A-Za-z0-9])(240|360|480|540|576|720|1080|1440|2160)[pP]([^A-Za-z0-9]|$)/g,' ').replace(/ +/g,' ').trim();
    openGroupModal({mode:'create',name:nm,files:m});
}
function gmChipsHtml(){
    return GM.actors.map(function(a,i){
        return '<span class="gm-chip">'+esc(a)+'<button type="button" aria-label="Remove actor" onclick="gmActorRemove('+i+')">&times;</button></span>';
    }).join('');
}
function gmActorRender(){var box=document.getElementById('gmActorChips');if(box)box.innerHTML=gmChipsHtml();}
function gmActorAdd(name){
    name=(name||'').trim();if(!name)return;
    var low=name.toLowerCase();
    if(GM.actors.some(function(a){return a.toLowerCase()===low;}))return;
    GM.actors.push(name);gmActorRender();
    var i=document.getElementById('gmActorInput');if(i){i.value='';i.focus();}
}
function gmActorRemove(i){GM.actors.splice(i,1);gmActorRender();}
function gmActorPick(el){gmActorAdd(el.getAttribute('data-name'));gmSuggestHide();}
function gmActorKey(e){
    if(e.key==='Enter'){
        e.preventDefault();
        var box=document.getElementById('gmActorSuggest');
        var first=box&&!box.hidden?box.querySelector('.gm-suggest-item'):null;
        if(first){gmActorPick(first);}else{gmActorAdd((document.getElementById('gmActorInput')||{}).value||'');}
    }else if(e.key==='Backspace'){
        var i=document.getElementById('gmActorInput');
        if(i&&!i.value&&GM.actors.length){gmActorRemove(GM.actors.length-1);}
    }
}
var gmSuggestTimer=null,gmSuggestSeq=0,gmSuggestAbort=null;
function gmSuggestHide(){var box=document.getElementById('gmActorSuggest');if(box){box.hidden=true;box.innerHTML='';}}
function gmActorSuggestDebounced(){clearTimeout(gmSuggestTimer);gmSuggestTimer=setTimeout(gmActorSuggestRun,180);}
async function gmActorSuggestRun(){
    var inp=document.getElementById('gmActorInput');if(!inp)return;
    var q=(inp.value||'').trim(),seq=++gmSuggestSeq;
    if(gmSuggestAbort){try{gmSuggestAbort.abort();}catch(e){}}
    if(!q){gmSuggestHide();return;}
    var box=document.getElementById('gmActorSuggest');
    try{
        gmSuggestAbort=(window.AbortController)?new AbortController():null;
        var r=await fetch('/api/actor_suggest?q='+encodeURIComponent(q),gmSuggestAbort?{signal:gmSuggestAbort.signal}:undefined);
        var d=await r.json();
        if(seq!==gmSuggestSeq||!box)return;
        var items=(d&&d.items)||[];
        if(!items.length){gmSuggestHide();return;}
        box.innerHTML=items.map(function(it){
            return '<button type="button" class="gm-suggest-item" data-name="'+esc(it.name)+'" onclick="gmActorPick(this)">'+esc(it.name)+'</button>';
        }).join('');
        box.hidden=false;
    }catch(e){}
}
function editGroup(key){
    var g=GROUP_DATA[key];if(!g||g.read_only_group)return;
    openGroupModal({mode:g.manual?'edit':'create',gid:g.gid,num:g.num,name:unesc(g.title),
        episodeKey:g.episodeKey,defaultTitle:g.defaultTitle,
        files:g.variants.slice(),groupType:g.group_type||'quality',thumbFid:g.thumb_fid||'',custom:!!g.custom_thumb,
        actors:(g.actors||[]).slice(),caption:g.caption||''});
}
var MERGE=null,mergeTimer=null,mergeSeq=0,mergeAbort=null;
function closeMergeModal(force){
    if(MERGE&&MERGE.saving&&!force){showToast('Please wait for the move to finish.');return;}
    clearTimeout(mergeTimer);++mergeSeq;if(mergeAbort){mergeAbort.abort();mergeAbort=null;}
    var previous=MERGE&&MERGE.returnFocus;MERGE=null;
    var modal=document.getElementById('mergeModal');if(modal)modal.remove();
    if(previous&&previous.isConnected)previous.focus();
}
function mergeModalKey(e){
    if(e.key==='Escape'){e.preventDefault();closeMergeModal();return;}
    if(e.key!=='Tab')return;
    var modal=document.getElementById('mergeModal');if(!modal)return;
    var controls=Array.from(modal.querySelectorAll('button:not([disabled]),input:not([disabled]),select:not([disabled])')).filter(function(el){return el.getClientRects().length;});
    if(!controls.length)return;
    var first=controls[0],last=controls[controls.length-1];
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
}
function openMergeModal(source){
    if(MERGE&&MERGE.saving)return;
    if(MERGE)closeMergeModal(true);
    MERGE={source:source,target:null,saving:false,returnFocus:document.activeElement};
    var isGroup=source.kind==='group';
    var sourceLabel=isGroup?'GROUP TO MOVE':'FILE TO MOVE';
    var sourceMeta=isGroup?((source.gid?'Group #'+source.gid+' · ':'')+source.items.length+' files'):
        (source.gid?'Currently in group #'+source.gid:'Not in a saved group');
    var warning=isGroup?(source.manual?'All files will move and the original group will be removed. The destination group keeps its ID and type.':
        'All listed files will join the destination group, which keeps its ID and type.'):
        'The file will move from any previous group to the destination group.';
    var h='<div class="edit-modal open" id="mergeModal" role="dialog" aria-modal="true" aria-labelledby="mergeTitle" onclick="if(event.target===this)closeMergeModal()" onkeydown="mergeModalKey(event)">'+
        '<div class="em-card merge-card"><div class="gm-heading"><div><div class="gm-eyebrow">Move to a group</div><div class="gm-title" id="mergeTitle">Review before merging</div>'+
        '<div class="gm-sub">Enter a group ID and check its details before continuing.</div></div><button type="button" class="gm-close" id="mergeClose" aria-label="Close" onclick="closeMergeModal()">&times;</button></div>'+
        '<div class="merge-source"><small>'+sourceLabel+'</small><strong>'+esc(source.name||'Untitled')+'</strong><div>'+esc(sourceMeta)+'</div></div>'+
        '<div class="merge-warning">'+esc(warning)+'</div><label class="gm-label" for="mergeId" style="display:block">DESTINATION GROUP ID</label>'+
        '<div class="merge-id-row"><input class="gm-input" id="mergeId" type="text" inputmode="numeric" maxlength="65" autocomplete="off" placeholder="e.g. 17" oninput="mergeLookup(false)" onkeydown="mergeInputKey(event)">'+
        '<button type="button" id="mergeCheck" class="gm-btn alt" onclick="mergeLookup(true)">Check</button></div>'+
        '<div class="merge-status" id="mergeStatus" role="status" aria-live="polite">Enter the number shown on the destination group.</div><div id="mergePreview" role="region" aria-label="Destination group details" aria-live="polite" hidden></div>'+
        '<label id="mergeConfirmWrap" class="target-confirm" hidden><input type="checkbox" id="mergeConfirm" onchange="mergeConfirmChanged()">'+
        '<span>I checked the destination group and want to move here.</span></label>'+
        '<div class="merge-row"><button type="button" class="gm-btn alt" id="mergeCancel" onclick="closeMergeModal()">Cancel</button>'+
        '<button type="button" class="gm-btn" id="mergeSubmit" onclick="submitMerge()" disabled>Confirm &amp; move</button></div></div></div>';
    document.body.insertAdjacentHTML('beforeend',h);
    document.getElementById('mergeId').focus();
}
function mergeGroup(key){
    var g=GROUP_DATA[key];if(!g||g.read_only_group)return;
    openMergeModal({kind:'group',name:unesc(g.title),gid:g.manual?String(g.gid||''):'',manual:!!g.manual,
        items:g.variants.map(function(f){return {id:f.file_id,name:f.name};})});
}
function mergeFile(fid){
    var f=FILE_DATA[fid];if(!f)return;
    openMergeModal({kind:'file',name:f.name||'Unknown file',gid:String(f.gid||''),manual:false,
        items:[{id:f.file_id,name:f.name}]});
}
function mergeTargetId(){return String(document.getElementById('mergeId').value||'').trim().replace(/^#/,'').trim();}
function mergeInputKey(e){if(e.key==='Enter'){e.preventDefault();mergeLookup(true);}}
function mergeStatus(text,error){
    var el=document.getElementById('mergeStatus');if(el){el.textContent=text;el.classList.toggle('error',!!error);}
}
function mergeEpisodeOptions(state,preview){
    var group=state.target;
    if(state.source.kind!=='file'||group.group_type!=='series')return;
    var label=document.createElement('label'),select=document.createElement('select');
    label.className='gm-label';label.style.display='block';label.htmlFor='mergeEpisode';
    label.textContent='DESTINATION EPISODE';
    select.id='mergeEpisode';select.className='gm-input';
    select.add(new Option('Select episode…',''));
    (group.episodes||[]).forEach(function(ep){
        var title=ep.label===ep.key?ep.key:ep.key+' · '+ep.label;
        select.add(new Option(title+' ('+ep.count+' files)',ep.key));
    });
    select.add(new Option('＋ Add New Episode','new'));
    if(state.source.gid!==group.id)select.add(new Option('Auto · Use file name','auto'));
    var fields=document.createElement('div');
    fields.id='mergeNewEpisode';fields.hidden=true;
    fields.innerHTML='<label>Season (optional)<input id="newSeason" class="gm-input" type="number" min="0" max="99" inputmode="numeric"></label>'+
        '<label>Episode number<input id="newEpisode" class="gm-input" type="number" min="1" max="999" inputmode="numeric" required></label>';
    preview.append(label,select,fields);
    var season=document.getElementById('newSeason'),number=document.getElementById('newEpisode');
    var keys=(group.episodes||[]).map(function(ep){return ep.key;});
    var match=/(?:^|[^a-z0-9])(?:s(?:eason)?[ ._-]*([0-9]{1,2})[ ._-]*)?(?:e(?:p(?:isode)?)?|part)[ ._-]*([0-9]{1,3})(?![a-z0-9])/i.exec(state.source.name);
    var last=keys.slice().sort(function(a,b){return a.localeCompare(b,'en',{numeric:true});}).pop()||'';
    season.value=match&&match[1]!==undefined?Number(match[1]):last.startsWith('S')?Number(last.slice(1,3)):'';
    function suggest(){
        var prefix=season.value===''?'E':'S'+String(Number(season.value)).padStart(2,'0')+'E';
        var nums=keys.filter(function(k){return k.startsWith(prefix);}).map(function(k){return Number(k.slice(prefix.length));});
        var next=nums.length?Math.max(1,Math.min(...nums)):1;
        while(nums.includes(next))next++;
        number.value=match&&Number(match[2])&&!nums.includes(Number(match[2]))?Number(match[2]):next;
    }
    suggest();
    season.oninput=suggest;
    function changed(){
        fields.hidden=select.value!=='new';
        document.getElementById('mergeConfirm').checked=false;
        if(!fields.hidden){
            var key=newEpisodeKey();
            mergeStatus(!key?'Enter a valid episode number.':keys.includes(key)?'Already exists. Select '+key+' above.':'Create '+key,!key||keys.includes(key));
        }else mergeStatus('Review the destination and confirm.');
        mergeConfirmChanged();
    }
    select.onchange=fields.oninput=changed;
}
function newEpisodeKey(){
    var s=document.getElementById('newSeason'),n=document.getElementById('newEpisode');
    if(!s||!n||!s.validity.valid||!n.validity.valid)return '';
    return (s.value===''?'':'S'+String(Number(s.value)).padStart(2,'0'))+'E'+String(Number(n.value)).padStart(2,'0');
}
function validMergeEpisode(select){
    if(!select)return true;
    if(select.value!=='new')return !!select.value;
    var key=newEpisodeKey();
    return !!key&&!(MERGE.target.episodes||[]).some(function(ep){return ep.key===key;});
}
function mergeConfirmChanged(){
    var btn=document.getElementById('mergeSubmit'),check=document.getElementById('mergeConfirm');
    var episode=document.getElementById('mergeEpisode');
    if(btn)btn.disabled=!(validMergeEpisode(episode)&&MERGE&&!MERGE.saving&&MERGE.target&&MERGE.target.id===mergeTargetId()&&check&&check.checked);
}
function mergeLookup(immediate,notice){
    var state=MERGE;if(!state||state.saving)return;
    clearTimeout(mergeTimer);if(mergeAbort){mergeAbort.abort();mergeAbort=null;}
    var seq=++mergeSeq,id=mergeTargetId(),raw=document.getElementById('mergeId').value.trim();
    state.target=null;document.getElementById('mergeConfirm').checked=false;
    document.getElementById('mergeConfirmWrap').hidden=true;
    var preview=document.getElementById('mergePreview');preview.hidden=true;preview.innerHTML='';mergeConfirmChanged();
    if(!raw||raw==='#'){mergeStatus('Enter the number shown on the destination group.');return;}
    if(!/^[0-9]{1,64}$/.test(id)){mergeStatus('Enter a valid numeric group ID.',true);return;}
    if(state.source.kind==='group'&&state.source.gid===id){
        mergeStatus('Choose a different group; this is the source group.',true);return;
    }
    mergeStatus('Looking up group #'+id+'...');
    mergeTimer=setTimeout(async function(){
        var controller=new AbortController();mergeAbort=controller;
        try{
            var group=await fetchGroupPreview(id,controller.signal);
            if(MERGE!==state||seq!==mergeSeq||mergeTargetId()!==id)return;
            if(state.source.gid===id&&(group.group_type!=='series'||!group.episodes?.length)){
                mergeStatus('This file is already in group #'+id+'.',true);return;
            }
            state.target=group;preview.innerHTML=targetPreviewHtml(group);
            mergeEpisodeOptions(state,preview);preview.hidden=false;
            document.getElementById('mergeConfirmWrap').hidden=false;
            mergeStatus(notice||'Check the name, type and file count below, then confirm.');mergeConfirmChanged();
        }catch(e){
            if(e.name==='AbortError'||MERGE!==state||seq!==mergeSeq)return;
            mergeStatus(e.message||'Could not load the group. Try again.',true);
        }finally{if(mergeAbort===controller)mergeAbort=null;}
    },immediate?0:250);
}
function mergeSetBusy(busy){
    ['mergeId','mergeCheck','mergeEpisode','newSeason','newEpisode','mergeConfirm','mergeClose','mergeCancel'].forEach(function(id){var el=document.getElementById(id);if(el)el.disabled=busy;});
    var btn=document.getElementById('mergeSubmit');if(btn){btn.textContent=busy?'Moving...':'Confirm & move';if(busy)btn.disabled=true;else mergeConfirmChanged();}
}
async function submitMerge(){
    var state=MERGE,check=document.getElementById('mergeConfirm');
    if(!state||state.saving||!state.target||!check||!check.checked||mergeTargetId()!==state.target.id)return;
    var target=state.target,source=state.source;
    var payload={group_id:target.id,items:source.items,expected_target:target.signature};
    if(source.kind==='file'&&target.group_type==='series'){
        var episode=document.getElementById('mergeEpisode');
        if(!episode||!validMergeEpisode(episode))return;
        if(episode.value==='new')payload.episode={key:newEpisodeKey(),create:true};
        else if(episode.value!=='auto')payload.episode={key:episode.value};
    }
    state.saving=true;mergeSetBusy(true);
    try{
        var d=source.kind==='group'&&source.manual?
            await grpPost('/api/group/merge',{source:source.gid,target:target.id,expected_target:target.signature}):
            await grpPost('/api/group/save',payload);
        state.saving=false;closeMergeModal(true);
        showToast('Moved to group #'+(d.num||target.id)+' · '+(d.group_name||target.name));refreshGridAfterEdit();
    }catch(e){
        if(MERGE!==state)return;
        state.saving=false;mergeSetBusy(false);
        var message=e.code==='target_changed'?'Destination changed. Please review the updated group again.':
            ('Move failed: '+e.message+'. Check the latest group information before retrying.');
        
        
        if(e.code!=='target_changed')refreshGridAfterEdit();
        mergeLookup(true,message);
    }
}
async function ungroup(gid){
    if(!await appConfirm('Ungroup', 'Ungroup these files? The files will be kept and excluded from automatic grouping. You can group them manually later.'))return false;
    try{await grpPost('/api/group/delete',{group_id:gid});showToast('Group removed');refreshGridAfterEdit();return true;}
    catch(e){showToast(e.message,'error');return false;}
}
async function gmUngroup(){if(await ungroup(GM.gid))closeGroupModal();}
async function removeFromGroup(gid,fid){
    if(!await appConfirm('Remove file', 'Remove this file from the group?'))return;
    try{await grpPost('/api/group/remove_file',{group_id:gid,file_id:fid});showToast('File removed from group');refreshGridAfterEdit();}
    catch(e){showToast(e.message,'error');refreshGridAfterEdit();}
}

var GM={},gmCropper=null,gmSaveInProgress=false,gmImageReading=false,gmPickRequest=0,gmPickAbort=null;
function gmSetBusy(busy){
    var modal=document.getElementById('grpModal');if(!modal)return;
    modal.classList.toggle('gm-saving',busy);modal.setAttribute('aria-busy',busy?'true':'false');
    modal.querySelectorAll('button,input,select,textarea').forEach(function(el){
        if(busy){el.setAttribute('data-gm-was-disabled',el.disabled?'1':'0');el.disabled=true;}
        else if(el.hasAttribute('data-gm-was-disabled')){el.disabled=el.getAttribute('data-gm-was-disabled')==='1';el.removeAttribute('data-gm-was-disabled');}
    });
}
function gmCancelPickLookup(){++gmPickRequest;if(gmPickAbort){gmPickAbort.abort();gmPickAbort=null;}}
function closeGroupModal(){if(gmSaveInProgress){showToast('Please wait for the save to finish.');return;}clearTimeout(gmSearchTimer);++gmSearchRequest;gmCancelPickLookup();if(gmCropper){gmCropper.destroy();gmCropper=null;}var m=document.getElementById('grpModal');if(m)m.remove();}
function gmThumbUrl(f){return '/api/thumb?file_id='+encodeURIComponent(f.file_id)+'&col='+encodeURIComponent(f.raw_collection||'primary')+'&v='+encodeURIComponent(GM.ts);}
function openGroupModal(o){
    if(gmSaveInProgress)return;
    gmImageReading=false;
    var mode0=o.custom?'custom':(o.thumbFid?'member':'auto');
    GM={mode:o.mode,episodeKey:o.episodeKey,defaultTitle:o.defaultTitle,gid:o.gid||'',num:o.num||'',files:(o.files||[]).map(function(f){return Object.assign({},f,{originalLabel:f.episode_custom_label||''});}),
        type:o.groupType==='series'?'series':'quality',seriesOrdered:o.groupType==='series',thumbFid:o.thumbFid||'',thumbMode:mode0,
        hasCustom:!!o.custom,actors:(o.actors||[]).filter(function(a){return !!a;}).slice(),caption:String(o.caption||''),
        pick:null,pickTarget:null,pickConfirmed:false,savedGid:'',ts:Date.now()+'-'+Math.random().toString(36).slice(2)};
    closeGroupModal();
    var edit=o.mode==='edit';
    var h='<div class="edit-modal open" id="grpModal" role="dialog" aria-modal="true" aria-label="Group editor" onclick="if(event.target===this)closeGroupModal()"><div class="em-card gm-card">'+
        '<div class="gm-heading"><span class="gm-symbol"><svg class="editor-symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/></svg></span><div><div class="gm-title">'+(GM.episodeKey?'Edit episode · '+esc(GM.episodeKey):edit?'Edit group #'+esc(GM.num):'Create a group')+'</div>'+
        '<div class="gm-sub"><span id="gmFileCount" aria-live="polite"></span> · '+(GM.episodeKey?'Changes apply to this episode only.':'Details and artwork')+'</div></div>'+
        '<button class="gm-close" aria-label="Close group editor" onclick="closeGroupModal()">&times;</button></div>';
    h+='<div class="gm-body"><div class="gm-label">Group name</div><input class="gm-input" id="gmName" value="'+esc(o.name||'')+'" placeholder="e.g. The Last Story">';
    h+='<div class="gm-label">Actors</div>'+
       '<div class="gm-chips" id="gmActorChips">'+gmChipsHtml()+'</div>'+
       '<div class="gm-actor-wrap"><input class="gm-input" id="gmActorInput" autocomplete="off" placeholder="Type an actor name, Enter to add..." oninput="gmActorSuggestDebounced()" onkeydown="gmActorKey(event)" onblur="setTimeout(gmSuggestHide,180)">'+
       '<div class="gm-suggest" id="gmActorSuggest" hidden></div></div>'+
       '<div class="gm-label">Search tags / caption</div>'+
       '<input class="gm-input" id="gmCaption" value="'+esc(GM.caption||'')+'" placeholder="romantic, 2019, dual audio...">';
    if(!edit){
        h+='<div class="gm-label">Add to an existing group <span style="font-weight:500">(optional)</span></div>'+
           '<input class="gm-input" id="gmSearch" placeholder="Search by group name or number" oninput="gmSearchGroups(this.value)">'+
           '<div id="gmGroupList"></div><div id="gmPickStatus" class="gm-note" role="status" aria-live="polite"></div>'+
           '<div id="gmPickNote" class="gm-note gm-join-note" role="region" aria-label="Destination group details" style="display:none"></div>';
    }
    if(!GM.episodeKey)h+='<div id="gmTypeSection"><div class="gm-label">Group type</div><fieldset class="gm-type-grid" aria-label="Group type">'+
       '<label><input type="radio" name="gmType" value="quality"'+(GM.type==='quality'?' checked':'')+' onchange="gmChangeType(this.value)">'+
       '<span class="gm-type-option"><strong>Quality versions</strong></span></label>'+
       '<label><input type="radio" name="gmType" value="series"'+(GM.type==='series'?' checked':'')+' onchange="gmChangeType(this.value)">'+
       '<span class="gm-type-option"><strong>Series / episodes</strong></span></label></fieldset>'+
       '</div>';
    h+='<div class="gm-label">Cover image</div><div class="gm-thumbs" id="gmThumbs"></div>'+
       '<input type="file" id="gmFile" accept="image/*" style="display:none" onchange="gmLocalPreview(this)">'+
       '<div id="gmCropWrap" class="cropper-container-box" style="display:none;margin-top:10px"></div>';
    h+='<div class="gm-label" id="gmMembersLabel">FILES</div><div id="gmMemberHint" class="gm-note"></div><div id="gmMembers"></div></div>';
    h+='<div class="gm-row"><button class="gm-btn alt" onclick="closeGroupModal()">Cancel</button>'+
       (edit&&!GM.episodeKey?'<button class="gm-btn" style="background:rgba(160,8,8,.85)" onclick="gmUngroup()">Ungroup</button>':'')+
       '<button class="gm-btn" id="gmSave" onclick="saveGroupModal()">Save group</button></div>';
    h+='</div></div>';
    document.body.insertAdjacentHTML('beforeend',h);
    if(GM.episodeKey){
        var nameInput=document.getElementById('gmName');
        nameInput.placeholder=GM.defaultTitle;
        nameInput.maxLength=Math.max(80,GM.defaultTitle.length);
    }
    gmRenderThumbs();gmRenderMembers();
    if(!edit)gmSyncSaveButton();
}
function gmChangeType(type){
    if(type==='series'&&!GM.seriesOrdered){
        GM.files.sort(function(a,b){return (a.episode_position||999999)-(b.episode_position||999999);});
        GM.seriesOrdered=true;
    }
    GM.type=type==='series'?'series':'quality';
    gmRenderMembers();gmRenderThumbs();
}

function gmRenderThumbs(){
    var tm=GM.thumbMode;
    var h='<button type="button" class="gm-th gm-auto'+(tm==='auto'?' on':'')+'" onclick="gmPickThumb(\\'auto\\',\\'\\')"><svg class="editor-symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="M10 3l2.5 7L20 12l-7.5 2.5L10 22l-2.5-7.5L1 12l6.5-2zM19 2v5M16.5 4.5h5"/></svg>Auto</button>';
    if(GM.hasCustom){
        h+='<div class="gm-th'+(tm==='custom'?' on':'')+'" onclick="gmPickThumb(\\'custom\\',\\'\\')"><img src="/api/group/thumb?gid='+encodeURIComponent(GM.gid)+(GM.episodeKey?'&episode='+encodeURIComponent(GM.episodeKey):'')+'&v='+GM.ts+'"><em>CUSTOM</em></div>';
    }
    h+='<button type="button" class="gm-th gm-auto'+(tm==='newupload'?' on':'')+'" onclick="document.getElementById(\\'gmFile\\').click()"><svg class="editor-symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="M12 16V3M6 9l6-6 6 6M3 15v6h18v-6"/></svg>Upload</button>';
    GM.files.forEach(function(f,i){
        var label=GM.type==='series'?(f.episode_custom_label||f.episode_detected_label||('File '+(i+1))):gmQualityLabel(f);
        h+='<div class="gm-th'+(tm==='member'&&GM.thumbFid===f.file_id?' on':'')+'" data-fid="'+esc(f.file_id)+'" onclick="gmPickThumb(\\'member\\',this.dataset.fid)">'+
           '<img src="'+gmThumbUrl(f)+'" loading="lazy"><em id="gmThumbLabel'+i+'">'+esc(label)+'</em></div>';
    });
    var el=document.getElementById('gmThumbs');if(el)el.innerHTML=h;
}
function gmPickThumb(mode,fid){
    GM.thumbMode=mode;GM.thumbFid=(mode==='member')?fid:'';
    if(mode!=='newupload'){
        gmImageReading=false;
        if(gmCropper){gmCropper.destroy();gmCropper=null;}
        var w=document.getElementById('gmCropWrap');if(w){w.style.display='none';w.innerHTML='';}
        var fi=document.getElementById('gmFile');if(fi)fi.value='';
    }
    gmRenderThumbs();
}
function gmLocalPreview(input){
    if(!input.files||!input.files[0])return;
    var selected=input.files[0],reader=new FileReader();gmImageReading=true;
    GM.thumbMode='newupload';GM.thumbFid='';gmRenderThumbs();
    reader.onload=function(e){
        if(!input.isConnected||!input.files||input.files[0]!==selected)return;
        gmImageReading=false;
        if(gmCropper){gmCropper.destroy();gmCropper=null;}
        var w=document.getElementById('gmCropWrap');if(!w)return;
        var img=document.createElement('img');img.id='gmCropImg';img.alt='Selected group cover';img.style.maxWidth='100%';img.style.display='block';img.src=e.target.result;
        w.style.display='block';w.replaceChildren(img);
        if(window.Cropper&&typeof window.Cropper.Cropper==='function')gmCropper=createThumbCropper(img);
    };
    reader.onerror=function(){if(input.isConnected&&input.files&&input.files[0]===selected){gmImageReading=false;input.value='';GM.thumbMode='auto';gmRenderThumbs();showToast('Could not read the selected image.','error');}};
    reader.readAsDataURL(selected);
}
function gmEpisodeCode(value){
    var m=String(value||'').trim().match(/^(?:(?:s(?:eason)?[ ._-]*([0-9]{1,2})[ ._-]*)?(?:episode|ep|e|part|pt|chapter|ch|bts)[ ._-]*)?([0-9]{1,3})$/i);
    if(!m||!Number(m[2]))return '';
    return (m[1]?'S'+String(Number(m[1])).padStart(2,'0'):'')+'E'+String(Number(m[2])).padStart(2,'0');
}
function gmUpdateCount(){
    var count=document.getElementById('gmFileCount');
    if(!count)return;
    var text=GM.files.length+(GM.files.length===1?' File':' Files');
    if(GM.type==='series'&&!GM.pick){
        var keys=new Set(GM.files.map(function(f){
            var value=(f.episode_custom_label||'').trim(),old=f.originalLabel||'';
            if(!value&&old)return f.episode_hint||('file:'+f.file_id);
            if(value!==old&&gmEpisodeCode(value))return gmEpisodeCode(value);
            return f.episode_detected_label||gmEpisodeCode(value)||f.episode_hint||('file:'+f.file_id);
        }));
        text=keys.size+(keys.size===1?' Episode':' Episodes')+' · '+text;
    }
    count.textContent=text;
}
function gmRenderMembers(){
    gmUpdateCount();
    var series=GM.type==='series'&&!GM.pick,h='';
    var label=document.getElementById('gmMembersLabel'),hint=document.getElementById('gmMemberHint');
    if(label)label.textContent=series?'SERIES FILES & EPISODE ORDER':GM.pick?'FILES':'FILES & QUALITY LABELS';
    if(hint)hint.textContent=series?'Use the same number for every quality (E01, Episode 1 or Part 1). Use S01E01 for seasons. Clear a label to use the filename.':GM.pick?'Review the files to add.':'Set a label for each thumbnail. Leave blank to use the original quality.';
    GM.files.forEach(function(f,i){
        var input=series?'<input class="gm-episode-input" maxlength="80" aria-label="Episode label for file '+(i+1)+'" placeholder="'+esc(f.episode_hint||f.episode_detected_label||'e.g. S01E01 or Episode 1')+'" value="'+esc(f.episode_custom_label||'')+'" oninput="gmSetEpisodeLabel('+i+',this.value)">':'';
        if(!series&&!GM.pick)input='<input class="gm-episode-input gm-quality-input" maxlength="32" aria-label="Quality label for file '+(i+1)+'" placeholder="'+esc(gmDefaultQuality(f))+'" value="'+esc(f.quality_custom_label||'')+'" oninput="gmSetQualityLabel('+i+',this.value)">';
        var arrows=series?'<button type="button" aria-label="Move file up" onclick="gmMoveMember('+i+',-1)"'+(i===0?' disabled':'')+'>&uarr;</button>'+
                          '<button type="button" aria-label="Move file down" onclick="gmMoveMember('+i+',1)"'+(i===GM.files.length-1?' disabled':'')+'>&darr;</button>':'';
        h+='<div class="gm-mem"><b>'+esc(series?String(i+1).padStart(2,'0'):gmDefaultQuality(f))+'</b><div class="gm-mem-main">'+
           '<span class="gm-mem-name" title="'+esc(f.name||'')+'">'+esc(f.name||'Unknown file')+'</span>'+input+'</div>'+
           '<div class="gm-mem-actions">'+arrows+'<button type="button" class="gm-remove" aria-label="Remove file" onclick="gmRemoveMember('+i+')">&times;</button></div></div>';
    });
    var el=document.getElementById('gmMembers');if(el)el.innerHTML=h;
}
function gmDefaultQuality(f){return f.quality_default||qlabel(f);}
function gmQualityLabel(f){return (f.quality_custom_label||'').trim()||gmDefaultQuality(f);}
function gmSetQualityLabel(i,value){
    var f=GM.files[i];if(!f)return;
    f.quality_default=gmDefaultQuality(f);
    f.quality_custom_label=value;
    f.qualityEdited=true;
    var badge=document.getElementById('gmThumbLabel'+i);
    if(badge)badge.textContent=gmQualityLabel(f);
}
function gmSetEpisodeLabel(i,value){if(GM.files[i]){GM.files[i].episode_custom_label=value;gmUpdateCount();}}
function gmMoveMember(i,direction){
    var j=i+direction;if(j<0||j>=GM.files.length)return;
    var tmp=GM.files[i];GM.files[i]=GM.files[j];GM.files[j]=tmp;
    gmRenderMembers();gmRenderThumbs();
}
async function gmRemoveMember(i){
    var f=GM.files[i];if(!f||gmSaveInProgress)return;
    var dissolved=false;
    if(GM.mode==='edit'){
        if(!await appConfirm('Remove file', GM.episodeKey?'Remove this file from the series? The file stays in the library.':GM.files.length<=2?'A group needs at least 2 files. Removing this file will dissolve the group, not delete its files. Continue?':'Remove this file from the group?'))return;
        gmSaveInProgress=true;gmSetBusy(true);
        try{var result=await grpPost('/api/group/remove_file',{group_id:GM.gid,file_id:f.file_id});dissolved=!!result.group_deleted;}
        catch(e){showToast(e.message,'error');refreshGridAfterEdit();return;}
        finally{gmSaveInProgress=false;gmSetBusy(false);}
    }
    var index=GM.files.indexOf(f);
    if(index<0){refreshGridAfterEdit();return;}
    GM.files.splice(index,1);
    if(GM.thumbFid===f.file_id){GM.thumbFid='';GM.thumbMode='auto';}
    gmRenderThumbs();gmRenderMembers();
    if(GM.mode==='edit'){
        showToast(dissolved?'Group dissolved; files were kept':'File removed from group');
        if(dissolved||!GM.files.length)closeGroupModal();
        refreshGridAfterEdit();
    }
}

var gmSearchTimer,gmSearchRequest=0;
function gmSyncSaveButton(){
    var btn=document.getElementById('gmSave');if(!btn||gmSaveInProgress)return;
    var search=document.getElementById('gmSearch'),searching=GM.mode==='create'&&search&&search.value.trim()&&!GM.pick;
    btn.disabled=!!searching||!!(GM.pick&&(!GM.pickTarget||!GM.pickConfirmed));
}
function gmPickStatus(text,error){
    var el=document.getElementById('gmPickStatus');if(el){el.textContent=text||'';el.classList.toggle('target-error',!!error);}
}
function gmSearchGroups(q){
    clearTimeout(gmSearchTimer);gmCancelPickLookup();
    GM.pick=null;GM.pickTarget=null;GM.pickConfirmed=false;
    var section=document.getElementById('gmTypeSection'),note=document.getElementById('gmPickNote'),list=document.getElementById('gmGroupList');
    if(section)section.style.display='';if(note){note.style.display='none';note.innerHTML='';}
    q=q.trim();
    if(list)list.innerHTML=q?'<div class="gm-note">Searching groups...</div>':'';
    gmPickStatus(q?'Select a destination below, or clear the search to create a new group.':'');
    gmRenderMembers();gmSyncSaveButton();
    var request=++gmSearchRequest;
    if(!q)return;
    gmSearchTimer=setTimeout(async function(){
        try{
            var r=await fetch('/api/group/list?q='+encodeURIComponent(q||''),{cache:'no-store'}),d=await r.json(),h='';
            if(request!==gmSearchRequest||!document.getElementById('grpModal'))return;
            if(!r.ok||d.error)throw new Error(d.error||'Could not search groups.');
            (d.groups||[]).forEach(function(g){
                h+='<button type="button" class="gm-pick" data-gid="'+esc(g.id)+'" aria-pressed="false" onclick="gmPickGroup(this)"><span>#'+esc(g.num||g.id)+' '+esc(g.name)+'</span><span>'+esc(g.group_type==='series'?'SERIES':'QUALITY')+' · '+esc(g.count)+' files</span></button>';
            });
            var el=document.getElementById('gmGroupList');if(el)el.innerHTML=h||'<div class="gm-note">No matching groups.</div>';
        }catch(e){
            if(request!==gmSearchRequest||!document.getElementById('grpModal'))return;
            var el=document.getElementById('gmGroupList');if(el)el.innerHTML='';
            gmPickStatus(e.message||'Could not search groups.',true);
        }
    },250);
}
function gmPickGroup(el){
    var id=el.getAttribute('data-gid'),same=(GM.pick===id);
    gmCancelPickLookup();GM.pick=same?null:id;GM.pickTarget=null;GM.pickConfirmed=false;
    document.querySelectorAll('#gmGroupList .gm-pick').forEach(function(x){x.classList.remove('on');x.setAttribute('aria-pressed','false');});
    if(!same){el.classList.add('on');el.setAttribute('aria-pressed','true');}
    var section=document.getElementById('gmTypeSection'),note=document.getElementById('gmPickNote');
    if(section)section.style.display=same?'':'none';
    if(note){note.style.display='none';note.innerHTML='';}
    gmRenderMembers();gmSyncSaveButton();
    if(same){gmPickStatus((document.getElementById('gmSearch').value||'').trim()?'Select a destination, or clear the search to create a group.':'');}
    else gmLoadPick(id);
}
async function gmLoadPick(id,notice){
    gmCancelPickLookup();var request=gmPickRequest,state=GM,controller=new AbortController();gmPickAbort=controller;
    state.pickTarget=null;state.pickConfirmed=false;gmSyncSaveButton();
    var note=document.getElementById('gmPickNote');if(note){note.style.display='none';note.innerHTML='';}
    gmPickStatus('Looking up group #'+id+'...');
    try{
        var group=await fetchGroupPreview(id,controller.signal);
        if(GM!==state||request!==gmPickRequest||GM.pick!==id||!document.getElementById('grpModal'))return;
        state.pickTarget=group;
        note=document.getElementById('gmPickNote');
        note.innerHTML='<strong>Check the destination before joining.</strong>'+targetPreviewHtml(group)+
            '<label class="target-confirm"><input type="checkbox" id="gmConfirmTarget" onchange="gmConfirmPick(this.checked)">'+
            '<span>I checked this destination group. Its existing type and episode order will be kept.</span></label>';
        note.style.display='block';gmPickStatus(notice||'Confirm the selected group below.');gmSyncSaveButton();
    }catch(e){
        if(e.name==='AbortError'||GM!==state||request!==gmPickRequest||!document.getElementById('grpModal'))return;
        gmPickStatus(e.message||'Could not load the group. Try again.',true);
        note=document.getElementById('gmPickNote');if(note){note.style.display='block';note.innerHTML='<button type="button" class="gm-btn alt" onclick="gmRetryPick()">Retry group lookup</button>';}
    }finally{if(gmPickAbort===controller)gmPickAbort=null;}
}
function gmRetryPick(){if(GM.pick)gmLoadPick(GM.pick);}
function gmConfirmPick(checked){GM.pickConfirmed=!!checked;gmSyncSaveButton();}

async function saveGroupModal(){
    if(gmSaveInProgress)return;
    if(gmImageReading){showToast('Please wait for the image to load.','error');return;}
    var btn=document.getElementById('gmSave');
    var name=(document.getElementById('gmName').value||'').trim();
    var create=(GM.mode==='create'),joining=create&&!!GM.pick;
    var search=document.getElementById('gmSearch');
    if(create&&!joining&&search&&search.value.trim()){showToast('Select a destination or clear the group search.','error');return;}
    if(joining&&(!GM.pickTarget||!GM.pickConfirmed||GM.pickTarget.id!==GM.pick)){showToast('Please review and confirm the destination group.','error');return;}
    if(!joining&&!name&&!GM.episodeKey){showToast('Enter a group name','error');return;}
    if(create&&!joining&&GM.files.length<2){showToast('Select at least two files','error');return;}
    if(!GM.files.length){showToast('Select a file','error');return;}
    var episodes=GM.type==='series'?{
        episode_order:GM.files.map(function(f){return f.file_id;}),
        episode_labels:GM.files.filter(function(f){return (f.episode_custom_label||'').trim();}).map(function(f){return {id:f.file_id,label:f.episode_custom_label.trim()};})
    }:{};
    if(GM.type==='quality'&&!joining){
        episodes.quality_labels=GM.files.filter(f=>f.qualityEdited).map(f=>({id:f.file_id,label:f.quality_custom_label.trim()}));
    }
    gmSaveInProgress=true;gmSetBusy(true);btn.textContent='Saving...';
    var savedAny=false,gid=GM.gid,num=GM.num,tm=GM.thumbMode,blob=null;
    try{
        if(tm==='newupload'){
            var fi=document.getElementById('gmFile'),file=fi&&fi.files&&fi.files[0];
            blob=gmCropper?await exportThumbCrop(gmCropper):file;
            if(!blob)throw new Error('Could not prepare the group cover');
        }
        if(create){
            var body={items:GM.files.map(function(f){return {id:f.file_id,name:f.name};}),group_id:GM.pick||'',name:name};
            if(joining)body.expected_target=GM.pickTarget.signature;
            else Object.assign(body,{group_type:GM.type},episodes);
            var d=await grpPost('/api/group/save',body);
            gid=d.group_id;num=d.num;GM.savedGid=gid;savedAny=true;
        }
        var upd={group_id:gid};
        if(!joining){upd.name=name;upd.group_type=GM.type;Object.assign(upd,episodes);
            upd.actors=GM.actors.slice();upd.caption=(document.getElementById('gmCaption')||{}).value||'';}
        if(tm==='member'){
            var tf=GM.files.filter(function(f){return f.file_id===GM.thumbFid;})[0];
            upd.thumb_file_id=GM.thumbFid;upd.thumb_col=(tf&&tf.raw_collection)||'primary';upd.clear_custom=true;
        }else if(tm==='auto'){
            if(!joining){upd.thumb_file_id='';upd.clear_custom=true;}
        }else if(tm==='newupload'){
            upd.thumb_file_id='';
        }
        if(GM.episodeKey){
            var change={quality_labels:episodes.quality_labels||[],key:GM.episodeKey,label:name===GM.defaultTitle?'':name,actors:upd.actors,caption:upd.caption};
            if(tm==='auto'||tm==='member')change.thumb_file_id=upd.thumb_file_id;
            upd={group_id:gid,rename_episode:change};
        }
        await grpPost('/api/group/update',upd);savedAny=true;
        if(tm==='newupload'){
            if(blob){
                showToast('Uploading thumbnail…');
                var fd=new FormData();fd.append('group_id',gid);if(GM.episodeKey)fd.append('episode',GM.episodeKey);fd.append('image',blob,'group.jpg');
                var ur=await fetch('/api/group/upload_thumb',{method:'POST',body:fd}),ud={};
                try{ud=await ur.json();}catch(e){}
                if(!ur.ok||ud.error){throw new Error(ud.error||'Thumbnail upload failed');}
            }
        }
        showToast(GM.episodeKey?'Episode saved':'Group #'+num+' saved');
        gmSaveInProgress=false;closeGroupModal();
        toggleSelMode(false);
        refreshGridAfterEdit();
    }catch(e){
        gmSaveInProgress=false;gmSetBusy(false);
        if(joining&&!savedAny&&!GM.savedGid){
            if(e.code!=='target_changed')refreshGridAfterEdit();
            btn.textContent='Save group';
            gmLoadPick(GM.pick,e.code==='target_changed'?'Destination changed. Please review it again.':
                'The move did not finish: '+e.message+'. Check the latest destination before retrying.');
            return;
        }
        if(savedAny||GM.savedGid){
            showToast('Group #'+(num||gid)+' saved, but '+e.message+'. Please retry the remaining changes.','error');
        }else{showToast(e.message,'error');}
        
        
        refreshGridAfterEdit();
        if(GM.savedGid){closeGroupModal();toggleSelMode(false);}
        else{btn.disabled=false;btn.textContent='Save group';gmSyncSaveButton();}
    }
}
"""

JS_ENGINE = ("""
var curOff=0,nextOff='',curCol='all',curPage=1;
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
var _dashSearchCache=new Map(),_DASH_CACHE_TTL=25000;
async function doSearch(o,allowEmpty,fresh){
    if(typeof closeGroupPreview==='function')closeGroupPreview(false);
    

    var q=document.getElementById('q').value.trim();
    if(!q && !allowEmpty){showToast('Please enter a movie name','error');return;}
    clearTimeout(qLiveTimer);
    var url='/api/search?q='+encodeURIComponent(q)+'&offset='+encodeURIComponent(o)+'&col='+curCol+'&mode=tg&group=1&gf='+curGF+(fresh?'&fresh=1':'');
    if(!fresh&&activeSearch&&activeSearch.url===url)return;
    if(fresh)_dashSearchCache.clear();
    curOff=o;if(o===0){curPage=1;offHist=[];pageGroups={};}
    if(q){sessionStorage.setItem('ff_dash_q',q);}else{sessionStorage.removeItem('ff_dash_q');}

    var myReq=++searchReqId;
    var resDiv=document.getElementById('results');
    var qWrap=document.getElementById('qWrap');
    var cached=!fresh&&q?_dashSearchCache.get(url):null;
    var useCache=cached&&Date.now()-cached.ts<_DASH_CACHE_TTL;
    var controller=null,loadTimer=null;
    if(useCache){
        var oldPref=nextPagePrefetch;nextPagePrefetch=null;
        if(oldPref&&oldPref.controller)oldPref.controller.abort();
        if(activeSearch){activeSearch.abort();activeSearch=null;}
        resDiv.setAttribute('aria-busy','false');
        if(qWrap)qWrap.classList.remove('loading');
    }else{
        resDiv.setAttribute('aria-busy','true');
        loadTimer=setTimeout(function(){
            if(myReq!==searchReqId)return;
            if(qWrap)qWrap.classList.add('loading');
        },150);
    }

    try{
        var d=null;
        if(useCache){
            d=cached.data;
        }else{
            var pref=nextPagePrefetch;nextPagePrefetch=null;
            if(activeSearch)activeSearch.abort();
            var reuse=!fresh&&pref&&pref.request&&pref.url===url&&Date.now()-pref.started<5000;
            if(pref&&pref.controller&&!reuse)pref.controller.abort();
            controller=reuse?pref.controller:new AbortController();
            controller.url=url;activeSearch=controller;
            var fetchPage=function(){return fetch(url,{cache:'no-store',signal:controller.signal});};
            var r=reuse?await pref.request.catch(function(err){
                if(controller.signal.aborted)throw err;
                return fetchPage();
            }):await fetchPage();
            if(myReq!==searchReqId)return;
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
            if(q){
                _dashSearchCache.set(url,{ts:Date.now(),data:d});
                if(_dashSearchCache.size>30)_dashSearchCache.delete(_dashSearchCache.keys().next().value);
            }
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
            renderSelBar();return;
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
        if(activeSearch===controller){activeSearch=null;resDiv.setAttribute('aria-busy','false');if(qWrap)qWrap.classList.remove('loading');}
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
            qLiveTimer=setTimeout(function(){doSearch(0);},250);
        });
        q.addEventListener('keydown',function(e){if(e.key==='Enter'){clearTimeout(qLiveTimer);doSearch(0);}});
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
      '<div class="search-box home-search-panel">'
        '<div class="search-row1">'
            '<div class="search-wrap" id="qWrap">'
                '<input class="search-input" id="q" aria-label="Search library" placeholder="Titles, people, genres\u2026">'
                '<button type="button" class="search-clear" id="qClear" aria-label="Clear search" hidden>&times;</button>'
                '<span class="search-spinner" id="qSpinner"></span>'
            '</div>'
            '<div class="cdd-wrap gf-wrap" id="cddGfWrap" onclick="toggleCdd(\'gf\',event)">'
                '<button type="button" class="cdd-btn" id="cddGfBtn" aria-label="Group filter: All" aria-expanded="false" aria-controls="cddGfMenu">'
                    '<span class="cdd-kicker">Group:</span><span id="cddGfLabel">All</span>'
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
                    '<span class="cdd-kicker">Source:</span><span id="cddColLabel">All</span>'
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
                    '<span class="cdd-kicker">View:</span><span id="cddModeLabel"></span>'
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


    return build_page("Home - YourX", DASHBOARD_BODY, "", "dash", role)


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
