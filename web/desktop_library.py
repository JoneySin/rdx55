"""Desktop rules for the shared navigation and the dashboard's top-level rows."""

DESKTOP_CSS = r'''
.desk-nav,.library-heading,.library-columns{display:none}
.row-details,.row-versions{display:contents}
@media(min-width:960px){
  body:has(.desk-nav){font-family:"DM Sans",system-ui,sans-serif}
  body:has(.library-heading){
    --gutter:max(4vw,calc((100vw - 1420px)/2));
    --title-width:39%;--details-width:21%;--source-width:15%;
    --versions-width:calc(100% - var(--title-width) - var(--details-width) - var(--source-width));
    --row-inset:20px;
    --subtle:color-mix(in srgb,var(--text) 8%,transparent);
    --calm:color-mix(in srgb,var(--text) 72%,var(--bg));
    --rose:#ff5367;--iris:#b69bff;--sky:#7eb6ff;
    background:var(--bg)
  }
  html.light body:has(.library-heading),body.light:has(.library-heading){
    --rose:#c3193d;--iris:#7346c4;--sky:#2564b5
  }
  .topbar:has(.desk-nav){height:72px;padding-inline:max(4vw,calc((100vw - 1420px)/2));box-shadow:none;gap:clamp(26px,4vw,68px)}
  .sidebar,.nav-edge{--edge-y:-2px}
  #navEdge{left:calc(max(4vw,calc((100vw - 1420px)/2)) - 7px);top:17px;width:38px;height:38px;border-radius:9px;color:var(--muted)}
  #navEdge:hover{background:var(--subtle,var(--bg3));color:var(--text)}
  #navEdge::before{width:19px;height:2px;border-radius:4px;background:currentColor;box-shadow:0 6px,0 -6px;margin:auto;opacity:1}
  #navEdge.open{left:10px;background:var(--card);color:var(--text)}
  #navEdge.open::before,#navEdge.open::after{content:"";position:absolute;top:18px;left:9px;transform:rotate(45deg);box-shadow:none;width:20px;height:2px;background:currentColor}
  #navEdge.open::after{transform:rotate(-45deg)}
  .topbar:has(.desk-nav) .logo{flex:none;margin-left:48px}
  .desk-nav{height:100%;display:flex;gap:clamp(18px,2.55vw,42px)}
  .desk-nav a{display:flex;align-items:center;gap:8px;font:600 14px "DM Sans",system-ui,sans-serif;
    color:var(--muted);text-decoration:none;position:relative}
  .desk-nav a:is(:hover,[aria-current]){color:var(--text)}
  .desk-nav a[aria-current]::after{content:"";position:absolute;inset:auto 0 -1px;height:3px;background:#f3233f;border-radius:4px 4px 0 0}
  .desk-nav .sb-icon{width:18px;height:18px}
  .desk-nav a[aria-current] .sb-icon{color:#fa3049}
  .topbar:has(.desk-nav) .topbar-right{display:flex;gap:10px;align-items:center}
  .desk-nav+.topbar-right .theme-btn{border-radius:9px;font:600 13px "DM Sans",system-ui,sans-serif;height:37px;padding:0 14px}
  .desk-nav+.topbar-right .sel-fab{color:white;background:#e41935;border:1px solid #f43450;gap:8px}
  .desk-nav+.topbar-right .sel-fab:hover{background:#cb132d}
  .desk-nav+.topbar-right .theme-btn:not(.sel-fab){width:38px;padding:0;display:grid;place-items:center;font-size:0;background:var(--card)}
  .desk-nav+.topbar-right .theme-btn:not(.sel-fab) span{display:none}
  .desk-nav+.topbar-right .theme-btn:not(.sel-fab)::before{content:"";width:19px;height:19px;background:var(--text);
    mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' stroke='black' stroke-width='1.8' fill='none' stroke-linecap='round'%3E%3Ccircle cx='12' cy='12' r='4'/%3E%3Cpath d='M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5'/%3E%3C/svg%3E") center/contain no-repeat}
  .light .desk-nav+.topbar-right .theme-btn:not(.sel-fab)::before{
    mask-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M20 15A9 9 0 0 1 9 3a9.4 9.4 0 1 0 11 12Z' fill='none' stroke='black' stroke-width='2'/%3E%3C/svg%3E")}
  body .search-zone:has(.library-heading),.search-zone+.main{padding-inline:var(--gutter);max-width:none}
  body .search-zone:has(.library-heading){padding-block:32px 19px}
  .search-zone+.main>div:first-child{padding-inline:0!important}
  .library-heading{display:flex;align-items:center;gap:16px;margin-bottom:21px}
  .library-heading h1{font-size:clamp(28px,2.15vw,34px);font-weight:750;letter-spacing:-.04em;line-height:1.2}
  #libraryCount{font-size:13px;color:var(--muted);padding-left:16px;border-left:1px solid var(--border)}
  body:not(:has(#results>.grp-card,#results>.file-card)) #libraryCount{display:none}
  .search-zone .home-search-panel.search-box{display:flex;align-items:center;gap:10px}
  .home-search-panel #qWrap{flex:1;background:var(--bg);border-width:1px}
  .home-search-panel #q{font-size:14px}
  .home-search-panel .cdd-wrap{flex:none;width:clamp(145px,14vw,180px)}
  .home-search-panel #cddColWrap{width:clamp(171px,15vw,198px)}
  .home-search-panel #cddGfWrap:not(.filter-active){background:var(--bg3);color:var(--text);border-color:var(--border);box-shadow:none}
  .home-search-panel #cddGfWrap:not(.filter-active) :is(.cdd-kicker,.cdd-arrow){color:var(--muted)}
  .home-search-panel #cddGfWrap:not(.filter-active) .cdd-btn:focus-visible{outline-color:var(--accent)}
  .home-search-panel .cdd-wrap .cdd-arrow{font-size:0;width:7px;height:7px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:translateY(-2px) rotate(45deg)}
  .home-search-panel .cdd-btn[aria-expanded=true]+.cdd-arrow{transform:rotate(225deg)}
  .home-search-panel .cdd-wrap:hover{border-color:var(--muted)}
  .home-search-panel .cdd-btn .cdd-kicker{font-size:12px;font-weight:500}
  .home-search-panel .cdd-wrap .cdd-btn{font-size:13px}
  .library-columns:has(+ #results.mode-none>:is(.grp-card,.file-card)){
    display:grid;grid-template-columns:var(--title-width) var(--details-width) var(--versions-width) 1fr;
    padding:0 calc(var(--row-inset) + 1px) 12px;text-transform:uppercase;color:var(--muted);font-size:11px;font-weight:700;letter-spacing:.1em}
  #results.res-grid.mode-none{grid-template-columns:minmax(0,1fr);gap:8px}
  #results.res-grid.mode-tg{grid-template-columns:repeat(auto-fill,minmax(min(290px,100%),1fr));gap:18px}
  #results.mode-tg>:is(.grp-card,.file-card) :is(.grp-body,.fc-body){padding:15px 16px}
  #results.mode-tg>:is(.file-card,.grp-card:not(.open)) :is(.poster-top,.grp-bottom){gap:5px;padding:10px}
  #results.mode-tg>:is(.file-card,.grp-card:not(.open)) :is(.poster-top,.grp-bottom)>span{
    background:rgba(12,14,19,.84);color:#fff;border:1px solid #ffffff30;border-radius:6px;font-size:10px}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)){
    border:1px solid var(--subtle);border-radius:12px;background:var(--card);min-width:0;
    transition:border-color .16s,background-color .16s;transform:none;box-shadow:none}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)):hover{
    border-color:color-mix(in srgb,var(--text) 19%,transparent);background:color-mix(in srgb,var(--text) 3%,var(--card));box-shadow:none;transform:none}
  #results.mode-none>.file-card,#results.mode-none>.grp-card>.grp-master>.grp-body{
    display:grid;grid-template-columns:var(--title-width) minmax(0,1fr);align-items:center;padding:13px var(--row-inset);min-height:80px}
  #results.mode-none>.file-card>.fc-body{grid-column:1;grid-row:1;min-width:0}
  #results.mode-none>.file-card:has(>.fc-text-info)>.fc-body{padding:6px 0}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) :is(.fc-name,.grp-title-button){
    display:flex;align-items:center;gap:14px;overflow-wrap:anywhere;padding-right:16px;
    font-size:15px;line-height:1.4;letter-spacing:-.01em;font-weight:650;min-height:44px}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) :is(.fc-name,.grp-title-button):before{
    --symbol:var(--sky);--art:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%237eb6ff' stroke-width='1.8' stroke-linejoin='round'%3E%3Crect x='3' y='3' width='18' height='18' rx='5'/%3E%3Cpath d='M10 8.5v7l5.5-3.5z'/%3E%3C/svg%3E");
    content:"";width:44px;height:44px;border-radius:11px;margin:0;clip-path:none;flex:none;
    background:var(--art) center/24px no-repeat,color-mix(in srgb,var(--symbol) 12%,transparent)}
  #results.mode-none>.grp-card:not(.open) .grp-title-button:before{
    --symbol:var(--rose);--art:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23ff5367' stroke-width='1.7' stroke-linejoin='round' stroke-linecap='round'%3E%3Cpath d='m3 8 9-5 9 5-9 5zM3 12l9 5 9-5M3 16l9 5 9-5'/%3E%3C/svg%3E")}
  #results.mode-none>.grp-card:not(.open):has(.episode-chip) .grp-title-button:before{
    --symbol:var(--iris);--art:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23b69bff' stroke-width='1.7' stroke-linejoin='round' stroke-linecap='round'%3E%3Crect x='2.5' y='6' width='19' height='15' rx='3'/%3E%3Cpath d='m8 2 4 4 4-4m-6 9.5v-5l4.5 2.5z'/%3E%3C/svg%3E")}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) :is(.grp-textinfo,.fc-text-info){
    grid-column:2;grid-row:1;display:grid;grid-template-columns:minmax(0,21fr) minmax(0,25fr) minmax(0,15fr);
    margin:0;padding:0;min-height:50px;align-items:center;gap:0;position:relative}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) :is(.row-details,.row-versions){
    display:flex;gap:5px;flex-wrap:wrap;align-items:center;padding-right:14px;min-width:0}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) .row-details span{
    font-size:12px;font-weight:500;line-height:1.4;padding:0;background:none;border:0;color:var(--calm);
    white-space:normal;overflow-wrap:anywhere}
  #results.mode-none .row-details .grp-badge{text-transform:lowercase}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) .row-details :is(.tc-size,.group-id-chip){width:100%;color:var(--muted);font-variant-numeric:tabular-nums;text-transform:none}
  #results.mode-none>.grp-card:not(.open) .row-details .group-id-chip{letter-spacing:.035em;font-size:11px;font-weight:650}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) .row-details :is(.dur-chip,.tc-dur)::before{content:none}
  #results.mode-none>.grp-card:not(.open) .row-details .grp-badge+:is(.dur-chip,.grp-file-count)::before{
    content:"·";display:inline;margin-right:5px;color:var(--muted);font-weight:800}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) .row-versions :is(.tc-res,.grp-chip,.episode-chip){font-size:12px;padding:4px 8px;border-radius:6px;font-weight:600;
    color:var(--sky);background:color-mix(in srgb,currentColor 10%,transparent);border:0}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) .row-versions .episode-chip{color:var(--iris)}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) .row-versions:empty::before{content:"—";color:var(--muted)}
  #results.mode-none>:is(.file-card,.grp-card:not(.open)) .source-pill{
    margin:0;justify-self:start;border:none;padding:0;font-size:11px;font-weight:650;color:var(--calm);background:none;gap:7px}
  #results.mode-none>.file-card .source-pill .source-dot{width:7px;height:7px;box-shadow:none}
  #results.mode-none:not(.sel-mode)>.file-card.text-file-trigger>.fc-text-info::after,
  #results.mode-none>.grp-card:not(.open) .grp-textinfo[role=button]::after{
    position:absolute;right:0;content:"";width:4px;height:4px;background:currentColor;border-radius:50%;color:var(--muted);box-shadow:0 -6px,0 6px}
  #results.mode-none>.file-card>.text-admin-row,#results.mode-none>.grp-card>.grp-master .grp-textadmin{
    grid-column:1/-1;border-top:1px solid var(--border);margin-top:12px;padding:12px 0 0;gap:8px;flex-wrap:wrap}
  #results.mode-none>.file-card.sel{border-color:#22c55e;background:color-mix(in srgb,#22c55e 8%,var(--card))}
  #results.mode-none.sel-mode>.file-card::after{top:calc(50% - 12px);right:12px}
  #results.mode-none>.grp-card:not(.open) .grp-title-button::after{
    content:"";width:6px;height:6px;flex:none;transform:rotate(45deg);border:solid var(--muted);border-width:0 1.5px 1.5px 0;margin-top:-3px}
  #results.mode-none>.grp-card:not(.open) .grp-title-button:hover::after{border-color:var(--rose)}
  #results.mode-tg .poster-box{
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 48 48' fill='none' stroke='%23959cba' stroke-width='2' stroke-linejoin='round' opacity='.55'%3E%3Crect x='5' y='9' width='38' height='30' rx='5'/%3E%3Cpath d='M12 9v30m24-30v30M5 17h7m-7 7h7m-7 7h7m24-14h7m-7 7h7m-7 7h7M21 19l8 5-8 5Z'/%3E%3C/svg%3E"),linear-gradient(135deg,#191d2c,#292333);
    background-size:52px,cover;background-repeat:no-repeat;background-position:center}
  #results.mode-tg .grp-card:nth-child(3n+2) .poster-box,
  #results.mode-tg .file-card:nth-child(3n+2) .poster-box{background-color:#1b303a;background-blend-mode:normal,screen}
  #results.mode-none>.grp-card.open{border-color:var(--rose)}
}
'''
