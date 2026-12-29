"""Shared streaming-inspired palette for the web app and Telegram Mini App."""

FOCUS_STYLE = ':focus-visible{outline:2px solid var(--accent);outline-offset:2px}'

THEME_TOKENS = r'''
:root {
  color-scheme: dark;
  --archive-color:#a477ee; --archive-ink:#e6d6ff; --archive-bg:#361860;
  --id-bg:#410e1d; --id-ink:#ffadbd;
  --brand:#e00818; --on-brand:#ffffff; --brand-ink:#ff6874; --brand-action:#ce0518;
  --bg:#07070b; --bg2:#101015; --bg3:#24242d; --bg4:#35353e;
  --card:#19191f; --text:#fff; --muted:#c2c2cc; --border:#393942;
  --accent:var(--brand); --accent-hover:#b80715;
  --header-bg:#07070b; --surface-wash:rgba(255,255,255,.025);
  --surface-shadow:0 12px 32px rgba(0,0,0,.28); --focus-ring:rgba(224,8,24,.24);
}
html.light, body.light {
  color-scheme:light;
  --brand-ink:#b30819; --accent:var(--brand-action); --accent-hover:#a00816;
  --bg:#f8f8fb; --bg2:#fff; --bg3:#eeeef4; --bg4:#e6e6ed;
  --card:#fff; --text:#111117; --muted:#595963; --border:#dcdce4;
  --header-bg:#fff; --surface-wash:rgba(0,0,0,.025);
  --surface-shadow:0 10px 26px rgba(18,18,28,.08); --focus-ring:rgba(224,8,24,.18);
}

@keyframes cardEnter{
  0%  {opacity:0;transform:translateY(36px) scale(0.93)}
  55% {opacity:1;transform:translateY(-5px) scale(1.015)}
  75% {transform:translateY(2px) scale(0.998)}
  100%{opacity:1;transform:translateY(0) scale(1)}
}
.card-enter{opacity:0}
.card-enter.card-visible{animation:cardEnter .6s cubic-bezier(.34,1.2,.64,1) forwards}
@keyframes libraryEnter{
  0%{opacity:0;transform:scale(.90)}
  58%{opacity:1;transform:scale(1.022)}
  80%{opacity:1;transform:scale(.993)}
  100%{opacity:1;transform:none}
}
.scroll-entries>.card-enter.card-visible{
  transform-origin:center bottom;
  animation:libraryEnter .54s cubic-bezier(.25,.65,.35,1) both;
}
.scroll-entries>.entry-top.card-visible{transform-origin:center top}
.scroll-entries>:is(.entry-top,.entry-bottom).card-visible{animation-duration:.48s}
@media(prefers-reduced-motion:reduce){.card-enter{opacity:1}.card-enter.card-visible,.scroll-entries>.card-enter.card-visible{animation:none}}


#qWrap:before{content:"";flex:none;width:17px;height:17px;background:var(--muted);
  mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='2.3' stroke-linecap='round'%3E%3Ccircle cx='10' cy='10' r='7'/%3E%3Cpath d='m15 15 6 6'/%3E%3C/svg%3E") center/contain no-repeat}
#qWrap:focus-within:before{background:var(--accent)}
@media(max-width:359px){#qWrap:before{display:none}}

/* Shared option colours for the web and Telegram filter menus. */
:where(.cdd-item,.cat-cdd-opt,.ci,.yx-option){--stripe:#e53748}
:where(.cdd-item,.cat-cdd-opt,.ci,.yx-option):nth-of-type(6n+2){--stripe:#3987ed}
:where(.cdd-item,.cat-cdd-opt,.ci,.yx-option):nth-of-type(6n+3){--stripe:var(--archive-color)}
:where(.cdd-item,.cat-cdd-opt,.ci,.yx-option):nth-of-type(6n+4){--stripe:#16ae91}
:where(.cdd-item,.cat-cdd-opt,.ci,.yx-option):nth-of-type(6n+5){--stripe:#9963ec}
:where(.cdd-item,.cat-cdd-opt,.ci,.yx-option):nth-of-type(6n){--stripe:#db518e}
:is(.cdd-item,.ci,.yx-option):is([data-val=all i],[data-val=delete],[data-val=failed]){--stripe:#ed3348}
:is(.cdd-item,.ci,.yx-option)[data-val=primary]{--stripe:#22b866}
:is(.cdd-item,.ci,.yx-option):is([data-val=cloud],[data-val=bin],[data-val=text],[data-val=none]){--stripe:#3987ed}
:is(.cdd-item,.ci,.yx-option):is([data-val=archive],[data-val=single]){--stripe:var(--archive-color)}
:is(.cdd-item,.ci,.yx-option):is([data-val=group],[data-val=short]){--stripe:#16ae91}
:is(.cdd-item,.ci,.yx-option):is([data-val=tg],[data-val=poster]){--stripe:#9963ec}
body :is(.cdd-menu,.cat-cdd-menu,.cm){padding:4px;border-radius:12px}
body :is(.cdd-menu,.cat-cdd-menu,.cm) :is(.cdd-item,.cat-cdd-opt,.ci){
 position:relative;box-sizing:border-box;min-height:40px;padding:9px 21px 9px 11px;
 border:0;border-radius:8px;box-shadow:inset 4px 0 var(--stripe);
 overflow-wrap:anywhere;white-space:normal;line-height:1.35
}
body :is(.cdd-menu,.cat-cdd-menu,.cm) :is(.cdd-item,.cat-cdd-opt,.ci)+*{margin-top:4px}
body :is(.cdd-menu,.cat-cdd-menu,.cm) :is(.cdd-item,.cat-cdd-opt,.ci):is(.selected,.sel){
 background:var(--focus-ring);color:var(--text)
}
body :is(.cdd-item.selected,.cat-cdd-opt.selected,.ci.sel)::after{
 content:'✓';position:absolute;right:6px;top:50%;transform:translateY(-50%);font-size:14px;color:var(--accent);font-weight:900
}
body .gf-wrap .cdd-menu{min-width:118px;left:auto;right:0}
body .cm .ci .cr,body .cat-cdd-menu .cat-cdd-dot{display:none}
'''

WEB_SKIN = r'''
/* Restrained cinematic surfaces; page-specific layouts remain unchanged. */
.topbar{background:var(--header-bg);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);box-shadow:0 4px 18px rgba(0,0,0,.18)}
.topbar .topbar-right{margin-left:auto}
.sidebar,.nav-edge{--drawer-width:min(74vw,268px);--edge-y:min(42vh,200px)}
.sidebar{position:fixed;inset:0 auto auto 0;max-height:100vh;max-height:100dvh;width:var(--drawer-width);z-index:802;display:flex;flex-direction:column;overflow:hidden;background:var(--bg2);padding-top:env(safe-area-inset-top);visibility:hidden;transform:translateX(-100%);transition:transform .26s cubic-bezier(.2,.8,.2,1),visibility 0s .26s}
.sidebar.open{visibility:visible;transform:translateX(0);transition-delay:0s}
.nav-shade{position:fixed;inset:0;z-index:801;background:rgba(0,0,0,.5);opacity:0;pointer-events:none;transition:opacity .26s}
.sidebar.open+.nav-shade{opacity:1;pointer-events:auto}
.nav-edge{position:fixed;left:0;top:var(--edge-y);z-index:150;width:18px;height:76px;border:0;background:transparent;padding:0;cursor:pointer;touch-action:pan-y}
.nav-edge::before{content:'';display:block;width:4px;height:46px;background:var(--accent);opacity:.68;border-radius:0 5px 5px 0}
.nav-edge.open{transform:translateX(var(--drawer-width));z-index:803}
@media (hover:hover) and (pointer:fine){
 .sidebar{transform-origin:0 calc(var(--edge-y) + 38px);transform:scale(.015,.1);opacity:0;transition:transform .3s cubic-bezier(.22,.8,.24,1),opacity .16s ease .12s,visibility 0s .3s}
 .sidebar.open{transform:scale(1);opacity:1;transition-delay:0s}
 .sidebar.dragging{opacity:1}
 .nav-edge{transition:transform .3s cubic-bezier(.22,.8,.24,1)}
 .nav-edge::before{opacity:1;transition:background-color .2s,width .18s}
 .nav-edge:hover::before{width:7px}
}
.nav-edge.open::before{background:white}
.sidebar.dragging,.sidebar.dragging+.nav-shade{visibility:visible;transition:none}
.sidebar{touch-action:pan-y pinch-zoom}
.nav-shade{touch-action:pinch-zoom;overscroll-behavior:none}
.sidebar{border-radius:0 22px 22px 0;box-shadow:12px 0 48px #0002}
.sb-brand{display:flex;align-items:center;gap:10px;padding:18px 23px 9px;font-size:18px}
.sb-nav{flex:0 1 auto;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:4px 14px}
.sb-link,.sb-logout{display:flex;align-items:center;gap:11px;min-height:44px;padding:8px 12px;border-radius:14px;font-size:15px;font-weight:600;text-decoration:none}
.sb-link{color:var(--text);margin-bottom:0}
.sb-icon{width:21px;height:21px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.sb-link:not(.active) .sb-icon{color:var(--muted)}
.sb-link:hover{background:var(--bg3)}
#sidebar:focus,.sidebar .sb-link:not(:focus-visible){outline:none}
.sidebar .sb-link.active{background:var(--focus-ring);color:var(--brand-ink);font-weight:750}
.sb-footer{padding:10px 18px max(16px,env(safe-area-inset-bottom))}
.sb-logout{justify-content:center;gap:10px;background:var(--brand);color:var(--on-brand);font-weight:700;transition:background-color .18s}
@media(max-height:540px){.sb-brand{padding:12px 24px;font-size:15px}.sb-footer{padding-block:8px}}
.sb-logout:hover{background:#a80816;border-color:#a80816}
.theme-btn{border-radius:6px;transition:background .18s,border-color .18s}
.theme-btn:hover{border-color:var(--muted)}
.search-box{background:linear-gradient(145deg,var(--surface-wash),transparent 70%),var(--card);box-shadow:var(--surface-shadow)}
.search-input:focus,.s-input:focus,.login-card input:focus,.em-input:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--focus-ring)}
.search-btn,.s-btn,.submit-btn,.em-save-btn{transition:background .18s,box-shadow .18s}
.search-btn:hover,.s-btn:hover,.submit-btn:hover,.em-save-btn:hover{box-shadow:0 5px 18px rgba(224,8,24,.25)}
.scard,.big-stat,.file-card,.act-card{box-shadow:var(--surface-shadow)}
.file-card:hover,.act-card:hover{box-shadow:0 16px 34px rgba(0,0,0,.35)}
.login-bg{background:radial-gradient(ellipse at 75% 15%,rgba(224,8,24,.18),transparent 38%),linear-gradient(145deg,#090909 0%,#1b1b1b 52%,#090909 100%);background-attachment:fixed}
.light .login-bg{background:radial-gradient(ellipse at 75% 15%,rgba(224,8,24,.08),transparent 38%),linear-gradient(145deg,#f8f8f8,#e9e9e9);background-attachment:fixed}
.login-card{box-shadow:0 22px 64px rgba(0,0,0,.28)}
body :is(.em-save-btn,.gm-btn:not(.alt),.pg-btn:not(:disabled):hover,.pl-btn.primary,.actor-btn:not(.ghost),.btn-primary,.auth-btn){background-color:var(--brand-action);color:#fff}
body .nav-edge:before{background:var(--brand)}
''' + FOCUS_STYLE + r'''
@media(prefers-reduced-motion:reduce){.topbar,.theme-btn,.sidebar,.sidebar.open,.nav-shade,.nav-edge,.nav-edge::before,.sb-logout,.file-card,.act-card{transition:none}}

:is(#results,#actor_video_results).mode-none .grp-chip i{color:inherit}
.search-zone{padding-inline:clamp(14px,4vw,50px);padding-bottom:12px}
.search-zone .home-search-panel{padding:12px}
.home-search-panel :is(.search-wrap,.cdd-wrap){min-height:42px;border-radius:8px}
.home-search-panel .gf-wrap{box-shadow:none}
:is(#results,#actor_video_results).res-grid{gap:12px}
:is(#results,#actor_video_results) :is(.file-card,.grp-card):not(.sel){border-radius:12px;box-shadow:none}
:is(#results,#actor_video_results) :is(.fc-name,.grp-title){font-size:15px;font-weight:700;letter-spacing:-.015em}
:is(#results,#actor_video_results).mode-none .file-card:has(>.fc-text-info)>.fc-body{order:-1;padding:13px 13px 4px;flex:none}
:is(#results,#actor_video_results).mode-none .fc-text-info{padding:5px 13px 13px;margin:0}
/* Text view: retain the compact badge sizes, distinguish each kind by colour. */
:is(#results,#actor_video_results).mode-none .group-id-chip{--ink:var(--id-ink);--wash:var(--id-bg);--day:var(--brand-ink);--tint:#ffe8ed}
:is(#results,#actor_video_results).mode-none .grp-badge{--ink:#ffa3af;--wash:#411923;--day:#a71332;--tint:#ffe8ed}
:is(#results,#actor_video_results).mode-none :is(.grp-file-count,.tc-size){--ink:#91caff;--wash:#102d49;--day:#11519d;--tint:#e6f2ff}
:is(#results,#actor_video_results).mode-none .episode-chip{--ink:#d6b4ff;--wash:#301d4b;--day:#7020ac;--tint:#f3eaff}
:is(#results,#actor_video_results).mode-none :is(.dur-chip,.tc-dur){--ink:#64e2d4;--wash:#0a3436;--day:#00675f;--tint:#def9f4}
:is(#results,#actor_video_results).mode-none :is(.grp-chip,.tc-res){--ink:#90e9ac;--wash:#103523;--day:#106333;--tint:#e4f8e9}
:is(#results,#actor_video_results).mode-none :is(.tc-size,.tc-dur,.tc-res,.grp-chip,.dur-chip,.episode-chip,.grp-badge,.group-id-chip){
  background:var(--wash);color:var(--ink);border:1px solid transparent;
  border-color:color-mix(in srgb,currentColor 32%,transparent);text-shadow:none;
  font-size:11px;line-height:1.35;font-weight:700;letter-spacing:0;padding:3px 6px;border-radius:6px;
  font-variant-numeric:tabular-nums;max-width:100%;overflow-wrap:anywhere}
.light :is(#results,#actor_video_results).mode-none :is(.tc-size,.tc-dur,.tc-res,.grp-chip,.dur-chip,.episode-chip,.grp-badge,.group-id-chip){
  background:var(--tint);color:var(--day)}
:is(#results,#actor_video_results).mode-none .source-pill{background:transparent;border-color:var(--border);color:var(--muted)}
:is(#results,#actor_video_results) .source-pill.master{background:#480b10;color:#ffaaaa;border-color:#f04750}
.light :is(#results,#actor_video_results).mode-none .source-pill.master{background:#fff0f0;color:#b0000b;border-color:#ef777d}
:is(#results,#actor_video_results) .source-pill.master .source-dot{background:#ff2635;box-shadow:0 0 4px #ff263580}
:is(#results,#actor_video_results) :is(.poster-box,.pb){background-color:var(--bg3)}
.pagination .pg-btn:not(:disabled){min-height:40px;border-radius:8px}
@media(min-width:600px) and (max-width:899px){:is(#results,#actor_video_results).res-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(hover:hover) and (prefers-reduced-motion:no-preference){
  :is(#results,#actor_video_results) :is(.file-card,.grp-card,.fc):hover{border-color:#ce0518;box-shadow:0 8px 24px #0003}
  :is(#results,#actor_video_results) :is(.fc-poster,.fp){transition:transform .32s ease}
  :is(#results,#actor_video_results) :is(.poster-box,.pb):hover :is(.fc-poster,.fp){transform:scale(1.04)}
}
'''

MINI_SKIN = r'''
:root,body.light{--ac:var(--accent);--txt:var(--text);--mu:var(--muted);--br:var(--border)}
.tb{background:var(--header-bg);box-shadow:0 4px 18px rgba(0,0,0,.18);-webkit-backdrop-filter:blur(14px);backdrop-filter:blur(14px)}
.sw:focus-within{border-color:var(--accent);box-shadow:0 0 0 3px var(--focus-ring)}
.cm{box-shadow:var(--surface-shadow)}
.fc:hover{box-shadow:0 14px 28px rgba(0,0,0,.3)}
''' + FOCUS_STYLE + r'''
@media(prefers-reduced-motion:reduce){.fc,.fp{transition:none}}

.sz :is(.sw,.cb){border-radius:9px;min-height:42px;box-shadow:none}
.sz .si{min-width:0;font-size:16px}
.main .rg{gap:12px}
.rg .fc{border-radius:12px;box-shadow:none}
.rg .fn{font-size:15px;line-height:1.4;font-weight:700}
.rg.mn .fc{display:flex;flex-direction:column}
.rg.mn .fb{order:-1;padding:12px 12px 4px}
.rg.mn .ti{padding:6px 12px 12px}
'''

WATCH_SKIN = r'''
.navbar{background:linear-gradient(to bottom,var(--header-bg),transparent)}
.theme-btn{border-radius:6px}
.inline-player-card{box-shadow:var(--surface-shadow)}
''' + FOCUS_STYLE + r'''
'''
