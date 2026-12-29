"""Shared streaming-inspired palette for the web app and Telegram Mini App."""

FOCUS_STYLE = ':focus-visible{outline:2px solid var(--accent);outline-offset:2px}'

THEME_TOKENS = r'''
:root {
  color-scheme: dark;
  --bg:#0b0c10; --bg2:#12141a; --bg3:#1a1d26; --bg4:#252935;
  --card:#141519; --text:#f5f6fa; --muted:#9ea3b4; --border:#272a36;
  --accent:#e50914; --accent-hover:#b20710;
  --header-bg:rgba(11,12,16,.88); --surface-wash:rgba(255,255,255,.025);
  --surface-shadow:0 12px 32px rgba(0,0,0,.34); --focus-ring:rgba(229,9,20,.22);
}
html.light, body.light {
  color-scheme: light;
  --bg:#f4f5f8; --bg2:#ffffff; --bg3:#eef0f5; --bg4:#e2e5ed;
  --card:#ffffff; --text:#12151f; --muted:#5c6476; --border:#dcdfe8;
  --header-bg:rgba(255,255,255,.90); --surface-wash:rgba(18,21,31,.02);
  --surface-shadow:0 8px 24px rgba(15,20,35,.07); --focus-ring:rgba(229,9,20,.16);
}

@keyframes cardEnter{
  0%  {opacity:0;transform:translateY(28px) scale(0.95)}
  60% {opacity:1;transform:translateY(-3px) scale(1.01)}
  100%{opacity:1;transform:translateY(0) scale(1)}
}
.card-enter{opacity:0}
.card-enter.card-visible{animation:cardEnter .52s cubic-bezier(.25,.9,.35,1) forwards}
@keyframes libraryEnter{
  0%{opacity:0;transform:scale(.94)}
  65%{opacity:1;transform:scale(1.012)}
  100%{opacity:1;transform:none}
}
.scroll-entries>.card-enter.card-visible{
  transform-origin:center bottom;
  animation:libraryEnter .46s cubic-bezier(.25,.65,.35,1) both;
}
.scroll-entries>.entry-top.card-visible{transform-origin:center top}
.scroll-entries>:is(.entry-top,.entry-bottom).card-visible{animation-duration:.42s}
@media(prefers-reduced-motion:reduce){.card-enter{opacity:1}.card-enter.card-visible,.scroll-entries>.card-enter.card-visible{animation:none}}

#qWrap:before{content:"";flex:none;width:16px;height:16px;background:var(--muted);
  mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2.3' stroke-linecap='round'%3E%3Ccircle cx='10' cy='10' r='7'/%3E%3Cpath d='m15 15 6 6'/%3E%3C/svg%3E") center/contain no-repeat}
#qWrap:focus-within:before{background:var(--accent)}
@media(max-width:359px){#qWrap:before{display:none}}

/* Refined filter option menus for web and Telegram Mini App */
:where(.cdd-item,.cat-cdd-opt,.ci,.yx-option){--stripe:transparent}
:is(.cdd-item,.ci,.yx-option):is([data-val=all i],[data-val=delete]){--stripe:#e50914}
:is(.cdd-item,.ci,.yx-option)[data-val=primary]{--stripe:#10b981}
:is(.cdd-item,.ci,.yx-option):is([data-val=cloud],[data-val=bin],[data-val=text],[data-val=none]){--stripe:#3b82f6}
:is(.cdd-item,.ci,.yx-option):is([data-val=archive],[data-val=failed],[data-val=single]){--stripe:#f59e0b}
:is(.cdd-item,.ci,.yx-option):is([data-val=group],[data-val=short]){--stripe:#14b8a6}
:is(.cdd-item,.ci,.yx-option):is([data-val=tg],[data-val=poster]){--stripe:#ef4444}
body :is(.cdd-menu,.cat-cdd-menu,.cm){padding:5px;border-radius:12px;border:1px solid var(--border);box-shadow:0 14px 36px rgba(0,0,0,.32)}
body :is(.cdd-menu,.cat-cdd-menu,.cm) :is(.cdd-item,.cat-cdd-opt,.ci){
 position:relative;box-sizing:border-box;min-height:38px;padding:8px 26px 8px 12px;
 border:0;border-radius:8px;box-shadow:inset 3px 0 var(--stripe);
 overflow-wrap:anywhere;white-space:normal;line-height:1.35;font-weight:600;transition:background-color .14s,color .14s
}
body :is(.cdd-menu,.cat-cdd-menu,.cm) :is(.cdd-item,.cat-cdd-opt,.ci)+*{margin-top:3px}
body :is(.cdd-menu,.cat-cdd-menu,.cm) :is(.cdd-item,.cat-cdd-opt,.ci):is(.selected,.sel){
 background:var(--focus-ring);color:var(--text);font-weight:700
}
body :is(.cdd-item.selected,.cat-cdd-opt.selected,.ci.sel)::after{
 content:'✓';position:absolute;right:9px;top:50%;transform:translateY(-50%);font-size:13px;color:var(--accent);font-weight:900
}
body .gf-wrap .cdd-menu{min-width:128px;left:auto;right:0}
body .cm .ci .cr,body .cat-cdd-menu .cat-cdd-dot{display:none}
'''

WEB_SKIN = r'''
/* Editorial Cinema UI Layer */
.topbar{background:var(--header-bg);backdrop-filter:blur(18px) saturate(140%);-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:0 1px 0 var(--border),0 8px 24px rgba(0,0,0,.14);border-bottom:1px solid var(--border)}
.topbar .topbar-right{margin-left:auto;display:flex;align-items:center;gap:8px}
.sidebar,.nav-edge{--drawer-width:min(74vw,268px);--edge-y:min(42vh,200px)}
.sidebar{position:fixed;inset:0 auto auto 0;max-height:100vh;max-height:100dvh;width:var(--drawer-width);z-index:802;display:flex;flex-direction:column;overflow:hidden;background:var(--bg2);border-right:1px solid var(--border);padding-top:env(safe-area-inset-top);visibility:hidden;transform:translateX(-100%);transition:transform .26s cubic-bezier(.2,.8,.2,1),visibility 0s .26s}
.sidebar.open{visibility:visible;transform:translateX(0);transition-delay:0s}
.nav-shade{position:fixed;inset:0;z-index:801;background:rgba(6,8,14,.58);backdrop-filter:blur(3px);-webkit-backdrop-filter:blur(3px);opacity:0;pointer-events:none;transition:opacity .26s}
.sidebar.open+.nav-shade{opacity:1;pointer-events:auto}
.nav-edge{position:fixed;left:0;top:var(--edge-y);z-index:150;width:18px;height:76px;border:0;background:transparent;padding:0;cursor:pointer;touch-action:pan-y}
.nav-edge::before{content:'';display:block;width:4px;height:46px;background:var(--accent);opacity:.78;border-radius:0 6px 6px 0;box-shadow:0 2px 10px rgba(229,9,20,.35)}
.nav-edge.open{transform:translateX(var(--drawer-width));z-index:803}
@media (hover:hover) and (pointer:fine){
 .sidebar{transform-origin:0 calc(var(--edge-y) + 38px);transform:scale(.015,.1);opacity:0;transition:transform .3s cubic-bezier(.22,.8,.24,1),opacity .16s ease .12s,visibility 0s .3s}
 .sidebar.open{transform:scale(1);opacity:1;transition-delay:0s}
 .sidebar.dragging{opacity:1}
 .nav-edge{transition:transform .3s cubic-bezier(.22,.8,.24,1)}
 .nav-edge::before{opacity:1;transition:background-color .2s,width .18s}
 .nav-edge:hover::before{width:7px}
}
.nav-edge.open::before{background:#fff}
.sidebar.dragging,.sidebar.dragging+.nav-shade{visibility:visible;transition:none}
.sidebar{touch-action:pan-y pinch-zoom}
.nav-shade{touch-action:pinch-zoom;overscroll-behavior:none}
.sidebar{border-radius:0 22px 22px 0;box-shadow:16px 0 48px rgba(0,0,0,.32)}
.sb-brand{display:flex;align-items:center;gap:10px;padding:18px 20px 14px;font-size:18px;border-bottom:1px solid var(--border);margin-bottom:6px}
.sb-nav{flex:0 1 auto;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:6px 12px}
.sb-link,.sb-logout{display:flex;align-items:center;gap:11px;min-height:44px;padding:9px 13px;border-radius:12px;font-size:14.5px;font-weight:600;text-decoration:none}
.sb-link{color:var(--text);margin-bottom:2px;border-bottom:0;transition:background-color .15s,color .15s}
.sb-link::after{content:none}
.sb-icon{width:20px;height:20px;flex:none;fill:none;stroke:currentColor;stroke-width:1.85;stroke-linecap:round;stroke-linejoin:round}
.sb-link:not(.active) .sb-icon{color:var(--muted)}
.sb-link:hover{background:var(--bg3)}
#sidebar:focus,.sidebar .sb-link:not(:focus-visible){outline:none}
.sidebar .sb-link.active{background:rgba(229,9,20,.12);color:#ff6b78;font-weight:750;box-shadow:inset 0 0 0 1px rgba(229,9,20,.2)}
.light .sidebar .sb-link.active{background:rgba(229,9,20,.08);color:#c40814;box-shadow:inset 0 0 0 1px rgba(229,9,20,.18)}
.sb-footer{padding:12px 14px max(16px,env(safe-area-inset-bottom));border-top:1px solid var(--border);margin-top:auto}
.sb-logout{justify-content:center;gap:10px;background:var(--accent);color:#fff;font-weight:700;transition:background-color .18s}
@media(max-height:540px){.sb-brand{padding:12px 20px;font-size:15px}.sb-footer{padding-block:8px}}
.sb-logout:hover{background:var(--accent-hover);border-color:var(--accent-hover)}
.theme-btn{border-radius:10px;padding:7px 13px;background:var(--bg3);border:1px solid var(--border);font-weight:700;font-size:12.5px;display:inline-flex;align-items:center;gap:6px;transition:background .16s,border-color .16s}
.theme-btn:hover{border-color:var(--muted);background:var(--bg4)}
.search-box{background:var(--card);border:1px solid var(--border);border-radius:12px;box-shadow:var(--surface-shadow)}
.search-input:focus,.s-input:focus,.login-card input:focus,.em-input:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--focus-ring)}
.search-btn,.s-btn,.submit-btn,.em-save-btn{transition:background .16s,box-shadow .16s,transform .1s}
.search-btn:hover,.s-btn:hover,.submit-btn:hover,.em-save-btn:hover{box-shadow:0 6px 18px rgba(229,9,20,.26)}
.scard,.big-stat,.file-card,.act-card{box-shadow:var(--surface-shadow)}
.file-card:hover,.act-card:hover{box-shadow:0 14px 30px rgba(0,0,0,.28)}
.light .file-card:hover,.light .act-card:hover{box-shadow:0 12px 26px rgba(15,20,35,.12)}
.login-bg{background:radial-gradient(ellipse 80% 50% at 80% 10%,rgba(229,9,20,.16),transparent 52%),radial-gradient(ellipse 60% 50% at 10% 90%,rgba(59,130,246,.08),transparent 50%),var(--bg);background-attachment:fixed;min-height:100vh;display:flex;flex-direction:column}
.light .login-bg{background:radial-gradient(ellipse 80% 50% at 80% 10%,rgba(229,9,20,.08),transparent 52%),radial-gradient(ellipse 60% 50% at 10% 90%,rgba(15,23,42,.05),transparent 50%),var(--bg);background-attachment:fixed}
.login-card{background:var(--card);border:1px solid var(--border);border-radius:20px;box-shadow:0 24px 64px rgba(0,0,0,.32)}
.light .login-card{box-shadow:0 20px 56px rgba(15,20,35,.10)}
''' + FOCUS_STYLE + r'''
@media(prefers-reduced-motion:reduce){.topbar,.theme-btn,.sidebar,.sidebar.open,.nav-shade,.nav-edge,.nav-edge::before,.sb-logout,.sb-link,.file-card,.act-card{transition:none}}

#results.mode-none .grp-chip i{color:inherit}
.search-zone{padding-inline:clamp(14px,4vw,50px);padding-bottom:14px}
.search-zone .home-search-panel{padding:14px}
.home-search-panel :is(.search-wrap,.cdd-wrap){min-height:42px;border-radius:8px}
.home-search-panel .gf-wrap{box-shadow:none}
#results.res-grid{gap:14px}
#results :is(.file-card,.grp-card):not(.sel){border-radius:14px;box-shadow:var(--surface-shadow)}
#results :is(.fc-name,.grp-title){font-size:14.5px;font-weight:700;letter-spacing:-.015em}
#results.mode-none .file-card:has(>.fc-text-info)>.fc-body{order:-1;padding:13px 14px 4px;flex:none}
#results.mode-none .fc-text-info{padding:6px 14px 13px;margin:0}
#results.mode-none :is(.fc-name,.grp-title-button):before{
  content:"";display:inline-block;margin-right:9px;width:9px;height:11px;
  background:var(--accent);clip-path:polygon(0 0,100% 50%,0 100%);vertical-align:-1px}
#results.mode-none .grp-title-button:before{clip-path:polygon(0 22%,50% 65%,100% 22%,100% 51%,50% 94%,0 51%)}
/* Text view: compact tabular badges */
#results.mode-none .group-id-chip{--ink:#fcd34d;--wash:rgba(245,158,11,.13);--day:#92400e;--tint:#fef3c7}
#results.mode-none .grp-badge{--ink:#fda4af;--wash:rgba(229,9,20,.15);--day:#b91c1c;--tint:#ffe4e6}
#results.mode-none :is(.grp-file-count,.tc-size){--ink:#93c5fd;--wash:rgba(59,130,246,.14);--day:#1d4ed8;--tint:#dbeafe}
#results.mode-none .episode-chip{--ink:#c4b5fd;--wash:rgba(139,92,246,.15);--day:#6d28d9;--tint:#ede9fe}
#results.mode-none :is(.dur-chip,.tc-dur){--ink:#5eead4;--wash:rgba(20,184,166,.14);--day:#0f766e;--tint:#ccfbf1}
#results.mode-none :is(.grp-chip,.tc-res){--ink:#86efac;--wash:rgba(34,197,94,.14);--day:#15803d;--tint:#dcfce7}
#results.mode-none :is(.tc-size,.tc-dur,.tc-res,.grp-chip,.dur-chip,.episode-chip,.grp-badge,.group-id-chip){
  background:var(--wash);color:var(--ink);border:1px solid color-mix(in srgb,currentColor 26%,transparent);
  text-shadow:none;font-size:11px;line-height:1.35;font-weight:700;letter-spacing:0;padding:3px 7px;border-radius:7px;
  font-variant-numeric:tabular-nums;max-width:100%;overflow-wrap:anywhere}
.light #results.mode-none :is(.tc-size,.tc-dur,.tc-res,.grp-chip,.dur-chip,.episode-chip,.grp-badge,.group-id-chip){
  background:var(--tint);color:var(--day)}
#results.mode-none .source-pill{background:var(--bg3);border-color:var(--border);color:var(--muted)}
#results .source-pill.master{background:rgba(229,9,20,.16);color:#fda4af;border-color:rgba(229,9,20,.4)}
.light #results.mode-none .source-pill.master{background:#fff1f2;color:#be123c;border-color:#fda4af}
#results .source-pill.master .source-dot{background:#f43f5e;box-shadow:0 0 4px rgba(244,63,94,.55)}
#results :is(.poster-box,.pb){background-color:var(--bg3)}
.pagination .pg-btn:not(:disabled){min-height:40px;border-radius:10px}
@media(min-width:600px) and (max-width:899px){#results.res-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(hover:hover) and (prefers-reduced-motion:no-preference){
  #results :is(.file-card,.grp-card,.fc):hover{border-color:rgba(229,9,20,.55);box-shadow:0 12px 28px rgba(0,0,0,.22)}
  #results :is(.fc-poster,.fp){transition:transform .34s cubic-bezier(.22,.7,.3,1)}
  #results :is(.poster-box,.pb):hover :is(.fc-poster,.fp){transform:scale(1.04)}
}
'''

MINI_SKIN = r'''
:root,body.light{--ac:var(--accent);--txt:var(--text);--mu:var(--muted);--br:var(--border)}
.tb{background:var(--header-bg);border-bottom:1px solid var(--border);box-shadow:0 2px 14px rgba(0,0,0,.16);-webkit-backdrop-filter:blur(16px) saturate(140%);backdrop-filter:blur(16px) saturate(140%)}
.sw:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px var(--focus-ring)}
.cm{box-shadow:var(--surface-shadow)}
.fc:hover{box-shadow:0 12px 26px rgba(0,0,0,.24)}
''' + FOCUS_STYLE + r'''
@media(prefers-reduced-motion:reduce){.fc,.fp{transition:none}}

.sz :is(.sw,.cb){border-radius:10px;min-height:42px;box-shadow:none}
.sz .si{min-width:0;font-size:15.5px}
.main .rg{gap:12px}
.rg .fc{border-radius:14px;box-shadow:var(--surface-shadow)}
.rg .fn{font-size:14.5px;line-height:1.4;font-weight:700}
.rg.mn .fc{display:flex;flex-direction:column}
.rg.mn .fb{order:-1;padding:12px 12px 4px}
.rg.mn .ti{padding:6px 12px 12px}
'''

WATCH_SKIN = r'''
.navbar{background:linear-gradient(to bottom,var(--header-bg),transparent);border-bottom:1px solid rgba(255,255,255,.06)}
.light .navbar{border-bottom:1px solid rgba(18,21,31,.07)}
.theme-btn{border-radius:10px;padding:7px 14px}
.inline-player-card{box-shadow:var(--surface-shadow);border-radius:18px}
''' + FOCUS_STYLE + r'''
'''
