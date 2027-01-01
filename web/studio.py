"""Responsive design system for the web workspace."""

EDITOR_CSS = r'''
/* Editor surfaces */
:is(main.profile-studio,main.post-studio,#grpModal,#editCombinedModal){
 --ink:var(--text);--paper:var(--card);--rubine:var(--brand-action);
 --tint:color-mix(in srgb,var(--rubine) 8%,var(--paper));--hair:color-mix(in srgb,var(--ink) 12%,transparent);
 --field:color-mix(in srgb,var(--ink) 3%,var(--paper));--mark:color-mix(in srgb,var(--brand-ink) 74%,var(--ink))}
/* Keep primary actions red and distinguish sections by their icons. */
main.post-studio .post-section:first-child .post-step,#grpModal .gm-symbol,#editCombinedModal .file-editor-group .file-editor-number,main.profile-studio .profile-section:last-of-type .profile-section-head>span{--hue:var(--brand-ink)}
main.profile-studio .profile-photo,main.post-studio .post-section:nth-child(3) .post-step,#editCombinedModal .file-editor-section:nth-child(2) .file-editor-number{--hue:#11af95}
main.profile-studio .profile-section-head>span,main.post-studio .post-section:nth-child(2) .post-step,#editCombinedModal .file-editor-section:first-child .file-editor-number{--hue:#3989ed}
main.post-studio .post-section:nth-child(4) .post-step{--hue:var(--brand-ink)}
:is(main.post-studio,main.profile-studio,#grpModal,#editCombinedModal) :is(.post-step,.profile-photo,.profile-section-head>span,.gm-symbol,.file-editor-number){
 --tint:color-mix(in srgb,var(--hue,var(--rubine)) 14%,var(--paper));
 --mark:color-mix(in srgb,var(--hue,var(--brand-ink)) 64%,var(--ink))}
#grpModal .gm-type-grid label:first-child{--mark:color-mix(in srgb,#3989ed 63%,var(--ink))}
#grpModal .gm-type-grid label:last-child{--mark:color-mix(in srgb,var(--brand-ink) 66%,var(--ink))}
#grpModal .gm-thumbs .gm-auto.on{--mark:color-mix(in srgb,#11af95 60%,var(--ink));--tint:color-mix(in srgb,#11af95 12%,var(--paper))}
.editor-symbol{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linejoin:round;stroke-linecap:round;flex:none}
main:is(.post-studio,.profile-studio) :is(.post-studio-header,.profile-studio-head){display:flex;align-items:center;gap:13px;margin:0 0 18px}
main:is(.post-studio,.profile-studio) header .back-pill-btn{display:grid;place-items:center;width:auto;min-width:74px;height:40px;font-size:13px;flex:none;border-radius:24px;background:var(--paper);border:1px solid var(--hair);padding:0;color:var(--ink)}
main:is(.post-studio,.profile-studio) header h1,#grpModal .gm-title,#editCombinedModal #fileEditorTitle{font-size:clamp(23px,3vw,29px);line-height:1.18;margin:0;color:var(--ink);letter-spacing:-.045em;font-weight:800}
main:is(.post-studio,.profile-studio) :is(.post-section,.profile-section,.post-summary){border-radius:20px;border:1px solid var(--hair);background:var(--paper);padding:clamp(16px,2vw,24px);box-shadow:0 3px 9px #13192305;margin-bottom:14px}
main.post-studio .post-section-heading,main.profile-studio .profile-section-head,#editCombinedModal .file-editor-section-head{display:flex;align-items:center;gap:10px;margin:0 0 16px}
main.post-studio .post-section-heading h2,main.profile-studio .profile-section-head h2,#editCombinedModal .file-editor-section-head h3{margin:0;font-size:17px;letter-spacing:-.025em;line-height:1.3}
main.post-studio .post-step,main.profile-studio .profile-section-head>span,#editCombinedModal .file-editor-number,#grpModal .gm-symbol,#editCombinedModal .file-symbol{display:grid;place-items:center;flex:none;width:35px;height:35px;background:var(--tint);border-radius:12px;color:var(--mark);border:0}
main.post-studio .post-section:first-child{background:var(--paper);border:1px solid color-mix(in srgb,var(--rubine) 19%,var(--hair))}
main.post-studio .post-section:first-child .post-section-heading{margin-bottom:11px}
main.post-studio #postGroupBrowse,#grpModal #gmSave,#editCombinedModal #emSaveBtn,main.profile-studio .em-save-btn{background:var(--rubine);color:#fff;border:0;border-radius:12px;font-weight:700;min-height:44px}
main.post-studio .post-group-tools{gap:8px}
main.profile-studio .profile-media{display:flex;gap:20px;align-items:center}
main.profile-studio .profile-photo{position:relative;display:grid;place-items:center;border-radius:50%;width:88px;height:88px;background:var(--tint);color:var(--mark);border:3px solid var(--paper);box-shadow:0 0 0 1px var(--hair);cursor:pointer;overflow:visible}
main.profile-studio .profile-photo img{border-radius:50%}
.profile-photo span .editor-symbol{width:40px;height:40px;display:block;stroke-width:1.4}
.profile-photo .photo-badge{position:absolute;right:-3px;bottom:0;background:var(--rubine);color:white;border-radius:50%;border:3px solid var(--paper);display:grid;place-items:center;width:33px;height:33px}
.photo-badge .editor-symbol{width:16px;height:16px}
main.profile-studio .profile-media-copy h2{margin:0 0 5px;font-size:17px}
main.profile-studio .profile-media-copy .profile-help{margin:0;font-size:12px}
.photo-choice{display:inline-flex;position:relative;align-items:center;justify-content:center;border-radius:10px;background:var(--field);color:var(--ink);border:1px solid var(--hair);padding:9px 14px;margin-top:10px;font-weight:700;font-size:13px;overflow:hidden}
main.profile-studio #newProfilePhoto{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer;margin:0}
.photo-choice:focus-within{outline:2px solid var(--mark)}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal) :is(.post-field,.profile-field,.file-editor-field,.gm-label){font-size:13px;font-weight:700;color:var(--ink);letter-spacing:0}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal) :is(.post-input,.em-input,.gm-input,.gm-episode-input){font-family:inherit;font-size:14px;min-height:45px;border:1px solid var(--hair);border-radius:12px;background:var(--field);max-width:100%;color:var(--ink)}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal) :is(.post-input,.em-input,.gm-input,.gm-episode-input):focus{outline:0;border-color:var(--mark);box-shadow:0 0 0 3px var(--tint);background:var(--paper)}
html:has(.edit-modal.open,#playlistPicker:not([hidden]),#rbConflict:not([hidden])),
body:has(.edit-modal.open,#playlistPicker:not([hidden]),#rbConflict:not([hidden])){overflow:hidden}
:is(#grpModal,#editCombinedModal,#actorEditModal,#mergeModal){overflow:hidden;overscroll-behavior:none;padding:10px}
#mergeModal .merge-card{max-height:100%;overflow-y:auto;overscroll-behavior:contain}
#actorEditModal .profile-modal-card,#editCombinedModal .file-editor{display:flex;flex-direction:column;overflow:hidden;max-height:100%;min-height:0;background:var(--paper,var(--card));border-radius:23px}
#actorEditModal .profile-modal-card{padding:0!important}
#actorEditModal .em-title{margin:0;padding:18px 56px 16px 18px;border-bottom:1px solid var(--border)}
#actorEditModal .profile-edit-body{padding:14px}
#actorEditModal .profile-edit-body,#editCombinedModal .file-editor-body{min-height:0;overflow-y:auto;overscroll-behavior:contain;scroll-padding-block:12px}
#actorEditModal .em-title,#editCombinedModal .file-editor-head,#editCombinedModal .file-editor-footer{flex:none}
#editCombinedModal .file-editor-footer{position:static}
.rb-conflict-card,.delete-dialog-card,.playlist-picker-card{overscroll-behavior:contain}
@media(max-height:480px){
 #editCombinedModal .file-editor .file-editor-head,#grpModal .gm-card .gm-heading{padding-block:5px}
 #editCombinedModal .file-editor .file-editor-footer,#grpModal .gm-card .gm-row{padding-block:5px}
 #editCombinedModal .file-editor .em-close{top:8px}
}
#grpModal .gm-card{display:flex;flex-direction:column;padding:0;background:var(--paper);border-radius:23px;overflow:hidden;max-height:100%;min-height:0}
#grpModal .gm-body{min-height:0;overflow-y:auto;overscroll-behavior:none;padding:0 18px 16px;scroll-padding-block:12px}
#grpModal .gm-heading,#grpModal .gm-row{flex:none}
#grpModal .gm-heading>div{min-width:0}
#grpModal .gm-title{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
#grpModal .gm-heading,#editCombinedModal .file-editor-head{display:flex;gap:12px;align-items:center;justify-content:flex-start;background:var(--paper);padding:18px;border-bottom:1px solid var(--hair)}
#grpModal .gm-heading{margin:0}
#grpModal .gm-symbol,#editCombinedModal .file-symbol{width:44px;height:44px;border-radius:15px}
#grpModal .gm-title,#editCombinedModal #fileEditorTitle{font-size:21px;overflow-wrap:anywhere}
#grpModal .gm-sub{margin:2px 0 0;font-size:12px}
#grpModal .gm-close,#editCombinedModal .file-editor .em-close{margin-left:auto;background:var(--field);border-radius:50%;border:1px solid var(--hair);width:36px;height:36px;flex:none;color:var(--ink)}
#editCombinedModal .file-editor-head{padding-right:59px}
#grpModal .gm-label{margin:15px 0 7px}
#grpModal .gm-type-grid{padding:4px;border-radius:14px;background:var(--bg3);gap:3px}
#grpModal .gm-type-option{background:transparent;padding:10px 4px;border:0;text-align:center;display:grid;place-items:center}
#grpModal .gm-type-option strong{font-size:12px;margin:0;font-weight:700}
#grpModal .gm-type-grid input:checked+.gm-type-option{background:var(--paper);box-shadow:0 2px 7px #1417201a}
#grpModal .gm-type-grid input:checked+.gm-type-option strong{color:var(--mark)}
#grpModal .gm-thumbs{grid-template-columns:repeat(2,minmax(0,1fr))}
#grpModal .gm-th{border-radius:12px}
#grpModal .gm-auto{grid-row:1;aspect-ratio:auto;min-height:44px;font-size:13px;text-transform:none;gap:7px;border:1px solid var(--hair);background:var(--field);font-family:inherit}
#grpModal .gm-th.on{border-color:var(--mark);box-shadow:inset 0 0 0 1px var(--mark)}
#grpModal .gm-auto.on{color:var(--mark);background:var(--tint)}
#editCombinedModal .file-editor-content{padding:18px;gap:20px}
#editCombinedModal .file-editor-art{border:0;padding:0}
#editCombinedModal .file-editor-art .em-upload-btn{border-radius:11px;color:var(--mark);background:var(--tint);border:1px dashed var(--mark)}
#editCombinedModal .file-editor-group{padding:18px}
#editCombinedModal .file-editor-field:last-child{margin-bottom:0}
#grpModal .gm-row,#editCombinedModal .file-editor-footer{position:sticky;bottom:0;z-index:5;background:var(--paper);border-top:1px solid var(--hair);padding:12px 16px;gap:8px;box-shadow:0 -5px 16px #181a2406}
#grpModal .gm-row{position:static;margin:0}
#grpModal .gm-row button{font-family:inherit;font-size:13px;min-height:44px;padding:9px 5px;border-radius:12px;font-weight:700}
#grpModal .gm-row #gmSave{flex:1.35}
#grpModal .gm-row button:nth-child(2):not(#gmSave){background:var(--tint)!important;color:var(--mark)}
@media(max-width:600px){
 main:is(.profile-studio,.post-studio){padding:18px 12px 44px}
 #editCombinedModal .file-editor-content{padding:16px}
 #editCombinedModal .file-editor-section+section{border-top:1px solid var(--hair);padding-top:16px}
 #grpModal .gm-body{padding-inline:14px}
 #grpModal .gm-heading,#grpModal .gm-row{padding:10px 12px;gap:6px}
 #grpModal .gm-row .gm-btn{min-width:0;padding-inline:3px}
 #grpModal .gm-row button{font-size:12px}
}
'''


STUDIO_CSS = r'''
:root{--page-gutter:clamp(12px,2vw,16px)}
    #post_grid_container .poster-wrap{padding-top:0!important;aspect-ratio:16/9}
    #post_grid_container .act-poster{object-position:center 32%}
    #post_grid_container .catalog-poster-title{display:none}
    #post_grid_container:not(.grid-text-mode) .card-body{display:block;padding:12px 14px}
    #post_grid_container:not(.grid-text-mode) .card-body>div+div{display:none}
    #post_grid_container.grid-text-mode .card-body{min-width:0}
    #post_grid_container .act-card{min-width:0;border-radius:14px}
    #post_grid_container .poster-wrap>div:first-of-type{max-width:85%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
:root{
 --studio-shadow:0 2px 3px #10193506,0 6px 18px #10193508;
 --ruby:var(--brand-ink);--iris:var(--brand-ink);--ocean:#74bdff;--mint:#4ddbc0;
}
html.light,body.light{--ruby:var(--brand-ink);--iris:var(--brand-ink);--ocean:#1264b5;--mint:#087563}
body .topbar{border-bottom:1px solid var(--border);box-shadow:0 2px 12px #0b152308;backdrop-filter:none;-webkit-backdrop-filter:none}
.topbar .theme-btn,.studio-nav a,.studio-actions a{
 display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:38px;
 font:inherit;font-size:13px;font-weight:700;text-decoration:none;border-radius:11px;padding:0 13px;
 color:var(--text);background:var(--card);border:1px solid var(--border)
}
.topbar .sb-icon{width:17px;height:17px}
.studio-nav{display:none}
@media(min-width:768px){
 body .topbar:has(.studio-nav){gap:12px;padding-inline:clamp(14px,1.6vw,28px)}
 .topbar:has(.studio-nav) .logo{flex:0 0 auto}
 .studio-nav{display:flex;align-items:center;justify-content:flex-end;margin-left:auto;gap:clamp(2px,.35vw,8px)}
 .studio-nav+.topbar-right{flex:none;margin-left:0}
 .studio-nav a{white-space:nowrap;padding-inline:clamp(4px,calc(4vw - 42px),13px);gap:5px;color:var(--muted);background:transparent;border-color:transparent}
 .studio-nav a:hover,.topbar .theme-btn:hover{background:var(--bg3);color:var(--text)}
 .studio-nav a[aria-current=page]{color:var(--ruby);background:color-mix(in srgb,currentColor 12%,transparent)}
 .studio-nav a:focus-visible{outline:2px solid var(--ruby);outline-offset:1px}
}
@media(min-width:768px) and (max-width:959px){
 .studio-nav a{width:42px;min-height:42px}
 .studio-nav a span{display:none}
 .studio-nav .sb-icon{width:20px;height:20px}
}
@media(min-width:960px) and (max-width:1199px){
 .studio-nav a{font-size:12px}
 .studio-nav .sb-icon{display:none}
}
main.catalog{padding:20px var(--page-gutter) 40px;max-width:none;margin:auto}
/* Home, profile videos and Posts share both breakpoints and track sizes. */
.catalog .dir-grid,body :is(#results,#actor_video_results).res-grid{
 --columns:1;grid-template-columns:repeat(var(--columns),minmax(0,1fr));gap:12px
}
#dir_grid_container{--columns:2}
@media(min-width:768px){
 .catalog .dir-grid,body :is(#results,#actor_video_results).res-grid{--columns:4}
 #dir_grid_container{--columns:5}
}
.catalog .act-text-card{display:grid;grid-template-columns:auto minmax(0,1fr);gap:5px 9px}
.catalog .act-text-card .initial{grid-row:span 2}
.catalog .act-text-card .catalog-tag{margin:0;justify-self:start;max-width:100%;overflow:hidden;text-overflow:ellipsis}
@media(max-width:400px){
 .catalog .act-text-card .initial{display:none}
 .catalog .act-text-card{grid-template-columns:minmax(0,1fr)}
}
.studio-head,.studio-head h1,.studio-actions{display:flex;align-items:center;gap:10px}
.studio-head{justify-content:space-between;margin:0 0 16px;--tone:var(--ruby);flex-wrap:wrap}
.studio-head.actors{--tone:var(--iris)}
.studio-head.posts{--tone:var(--ocean)}
.studio-head.playlists{--tone:var(--mint)}
.pl-page .studio-head h1{margin:0}
.rb-head .studio-head{margin-bottom:8px}
.pl-page .pl-choice{border-radius:16px;box-shadow:var(--studio-shadow)}
.pl-page .pl-cover{background:linear-gradient(120deg,color-mix(in srgb,var(--mint) 16%,var(--card)),var(--bg3));color:var(--mint)}
body .inline-player-card .inline-player-head{background:linear-gradient(110deg,color-mix(in srgb,var(--ruby) 12%,var(--card)),var(--card))}
body .inline-player-card .inline-player-action-btn{border-radius:12px}
.catalog-trigger{display:flex;align-items:center;justify-content:space-between;width:100%;font:inherit;color:inherit;border:0;padding:0;background:none;cursor:pointer}
.studio-head h1,.pl-page .pl-side-head h1,.stats-page .stats-head h1,.rb-head h1{
 margin:0;font-size:clamp(22px,2.5vw,30px);line-height:1.2;letter-spacing:-.045em;font-weight:800
}
.studio-head .sb-icon,.initial,.catalog .grid-text-mode .act-card:before{
 color:var(--tone);background:color-mix(in srgb,currentColor 12%,transparent);
 border-radius:12px;width:38px;height:38px;padding:8px;box-sizing:border-box
}
.studio-actions a.primary{background:var(--brand-action);border-color:transparent;color:white}
.studio-actions a:hover{box-shadow:0 0 0 3px var(--focus-ring)}
.catalog button.cdd-item{display:block;text-align:left;width:100%;background:transparent;color:var(--text);font:inherit;border:0}
.catalog button.cdd-item.selected,.catalog button.cdd-item:hover{background:var(--bg3);color:var(--ruby)}
.catalog .act-text-card,.catalog .act-card{color:var(--text);text-decoration:none;min-width:0}
.catalog .act-text-card,.catalog .grid-text-mode .act-card{
 align-items:center;padding:12px 14px;background:var(--card);border:1px solid var(--border)
}
.catalog .initial,.catalog .grid-text-mode .act-card:before{
 --tone:var(--iris);flex:none;display:grid;place-items:center;font-size:16px;font-weight:800
}
.catalog .grid-text-mode .act-card:before{content:"\25B6\FE0E";--tone:var(--ocean);font-size:13px}
.catalog .grid-text-mode .card-body{padding:0!important}
.catalog .act-name{font-weight:750;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.catalog-meta{font-size:12px;color:var(--muted);margin-top:3px}
.catalog-tag{margin-left:auto;white-space:nowrap;font-size:11px;font-weight:750;background:var(--bg3);color:var(--muted);padding:5px 9px;border-radius:8px}
.catalog .poster-wrap{position:relative;padding-top:135%;overflow:hidden;background:var(--bg3)}
.poster-wrap .catalog-tag{position:absolute;top:10px;left:10px;background:#0a1325dc;color:white;z-index:2}
body :is(.catalog .act-text-card,.catalog .act-card,.stats-page .stats-card,.rb-card,.pl-section,.profile-section,.post-section,.login-card,.rb-toolbar),
body :is(#results,#actor_video_results) :is(.file-card,.grp-card):not(.sel){
 border-radius:16px;box-shadow:var(--studio-shadow)
}
body :is(.catalog .act-text-card,.catalog .act-card,.rb-card):hover{border-color:var(--ocean)}
body :is(.search-box,.rb-toolbar,.pl-create){box-shadow:var(--studio-shadow);background:var(--card)}
body .search-zone{padding-bottom:10px}

body :is(#results,#actor_video_results).mode-none :is(.file-card,.grp-card):not(.sel){border-radius:12px}
body :is(#results,#actor_video_results).mode-none :is(.grp-title-button,.fc-name){line-height:1.45;letter-spacing:-.02em}
body :is(#results,#actor_video_results).mode-none :is(.fc-text-info,.grp-body){row-gap:9px}
:is(.post-studio,.profile-studio) section:is(.post-section,.profile-section){--tone:var(--ocean);border-top:3px solid color-mix(in srgb,var(--tone) 65%,var(--card))}
:is(.post-studio,.profile-studio) section:nth-of-type(3n+1){--tone:var(--iris)}
:is(.post-studio,.profile-studio) section:nth-of-type(3n){--tone:var(--mint)}
body :is(#editCombinedModal .file-editor-head,.pl-detail-head,.stats-page .detail-card,.login-card){
 background:linear-gradient(115deg,color-mix(in srgb,var(--iris) 7%,var(--card)),var(--card) 65%)
}
body :is(.stats-page,.pl-page,.post-studio,.profile-studio,.rb-head) h2{letter-spacing:-.025em}
@media(max-width:600px){
 main.catalog{padding-top:16px}
 .studio-head{gap:6px;margin-bottom:12px}
 .studio-head h1{font-size:21px;gap:7px}
 .studio-head .sb-icon{width:32px;height:32px;padding:6px}
 .studio-actions{gap:6px}
 .studio-actions a{padding:0 9px;font-size:12px}
 .catalog .act-text-card{gap:9px;padding:10px 12px}
}

body .topbar{background:var(--bg);box-shadow:none;border:0}
body .topbar .theme-btn{border-radius:50%;width:39px;height:39px;font-size:0;gap:0;padding:0;background:var(--bg3);border:none}
.topbar .theme-btn svg{width:19px;height:19px}
body .search-zone{padding-top:5px}
body .discovery,body .pl-page .search-box{
 display:flex;flex-wrap:wrap;gap:10px 6px;padding:0;background:transparent;border:0;box-shadow:none;border-radius:0
}

body .discovery .search-wrap,body .pl-page .search-box .s-row-1{flex:1 0 100%;box-sizing:border-box;margin:0}
body .discovery .search-wrap,body .pl-page .s-input{background:var(--bg3);border-color:transparent;border-radius:24px;min-height:48px}
body .discovery .cdd-wrap{
 min-width:0;flex:1;display:flex;align-items:center;justify-content:space-between;min-height:40px;
 padding:0 12px;gap:4px;border:1px solid var(--border);color:var(--text);background:var(--card);border-radius:20px;box-shadow:none;font-size:12px
}
body .discovery .cdd-wrap .cdd-btn{justify-content:center;gap:4px}
body .discovery .cdd-wrap .cdd-kicker{display:inline;color:var(--muted);margin:0;font-weight:500}
body .discovery #cddModeWrap .cdd-kicker,body .discovery .filter-active .cdd-kicker{display:none}
body .discovery .cdd-wrap .cdd-arrow{color:var(--muted);font-size:9px}
body .discovery .cdd-wrap:is(.filter-active,:focus-within){background:color-mix(in srgb,var(--iris) 12%,var(--bg));border-color:var(--iris);color:var(--iris)}
body .discovery .cdd-menu{min-width:145px}
.catalog .discovery{margin-bottom:14px}
.catalog .discovery .cdd-wrap:last-child .cdd-menu{left:auto;right:0}
body .discovery #cddGfMenu{left:0;right:auto}
body .discovery #cddColMenu{left:50%;transform:translateX(-50%)}
body .discovery .search-wrap:focus-within{border-color:var(--iris);box-shadow:0 0 0 3px color-mix(in srgb,var(--iris) 22%,transparent)}
body .discovery .cdd-wrap .cdd-btn{font-size:12px}
body .discovery .cdd-wrap .cdd-btn>span:last-child{overflow:hidden;text-overflow:ellipsis}
body .discovery .cdd-wrap .cdd-kicker{flex-shrink:0}
@media(max-width:359px){body .discovery .cdd-wrap .cdd-kicker{font-size:10px}}

#cddModeWrap .cdd-menu{left:auto;right:0}
@media(max-width:359px){body .discovery .cdd-wrap{padding-inline:6px}}
@media(min-width:900px){
 body .discovery .search-wrap{flex:3 1 300px}
 body .discovery .cdd-wrap{flex:1;max-width:180px}
 body .search-zone{padding-top:18px}
}

/* Compact track list, with vector folders and a single metadata baseline. */
body :is(#results,#actor_video_results).mode-none{gap:0 24px}
body :is(#results,#actor_video_results).mode-none>:is(.file-card,.grp-card):not(.sel,.open),

.mode-none .grp-master{position:relative;--folder:#b8a0ff}
.mode-none .grp-card:nth-child(5n+2)>.grp-master{--folder:#65d8c6}
.mode-none .grp-card:nth-child(5n+3)>.grp-master{--folder:#ff899b}
.mode-none .grp-card:nth-child(5n+4)>.grp-master{--folder:#83bbff}
.mode-none .grp-card:nth-child(5n)>.grp-master{--folder:#f495be}
.collection-art{position:absolute;top:13px;left:0;width:49px;color:var(--folder);pointer-events:none}
body :is(#results,#actor_video_results).mode-none .grp-body{padding:15px 0 15px 62px;min-height:86px;box-sizing:border-box}
body :is(#results,#actor_video_results).mode-none .grp-title-button{display:block;width:100%;padding-right:20px;font-size:16px;font-weight:750;line-height:1.35;overflow-wrap:anywhere}
.mode-none .grp-title-button:after{content:"";position:absolute;right:5px;top:21px;width:7px;height:7px;border:solid var(--muted);border-width:0 1.7px 1.7px 0;transform:rotate(45deg)}
body :is(#results,#actor_video_results).mode-none :is(.grp-textinfo,.fc-text-info){gap:5px 9px;align-items:center}
body :is(#results,#actor_video_results).mode-none :is(.grp-textinfo,.fc-text-info)>:is(.group-id-chip,.grp-badge,.dur-chip,.tc-size,.tc-dur,.tc-res,.grp-chip,.episode-chip,.source-pill){
 border:0;box-shadow:none;background:none;padding:0;font-size:11px;letter-spacing:0;font-weight:650;line-height:1.5;text-shadow:none
}
body :is(#results,#actor_video_results).mode-none .grp-textinfo .group-id-chip{position:absolute;left:0;top:60px;width:49px;justify-content:center;font-size:0;color:var(--muted)}
body :is(#results,#actor_video_results).mode-none .grp-textinfo .group-id-chip:before{content:attr(data-short);font-size:10px;font-variant-numeric:tabular-nums}
body :is(#results,#actor_video_results).mode-none .grp-textinfo .grp-file-count{color:var(--muted);text-transform:lowercase}
body :is(#results,#actor_video_results).mode-none .grp-textinfo .dur-chip{color:var(--muted);font-variant-numeric:tabular-nums}
body :is(#results,#actor_video_results).mode-none .grp-textinfo .grp-chip{background:color-mix(in srgb,var(--mint) 10%,transparent);color:var(--mint);padding:1px 6px;border-radius:5px}
body :is(#results,#actor_video_results).mode-none .grp-textinfo .source-pill{font-size:10px;margin-left:auto}
body :is(#results,#actor_video_results).mode-none .grp-textadmin{margin-left:-62px}
body :is(#results,#actor_video_results).mode-none .file-card:has(>.fc-text-info)>.fc-body{padding:16px 0 0 62px}
body :is(#results,#actor_video_results).mode-none .file-card>.fc-text-info{padding:6px 0 17px 62px}
body .mode-none .fc-text-info>.show-group-btn{margin-left:auto;flex:0 0 auto;max-width:100%;font-size:11px;border-radius:18px;padding-inline:10px}
body :is(#results,#actor_video_results).mode-none .file-card:has(>.fc-text-info):before{content:"";background:var(--bg3) center/21px no-repeat url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath fill='%23ed1020' d='M6 4q0-2 2-1l13 8q2 1 0 2L8 21q-2 1-2-1Z'/%3E%3C/svg%3E");color:var(--iris);border-radius:16px;position:absolute;left:2px;top:14px;width:44px;height:44px;display:grid;place-items:center;pointer-events:none}
body #results:not(.mode-none) :is(.grp-card,.file-card):not(.open,.sel){background:transparent;border:0;box-shadow:none}
body #results:not(.mode-none) .poster-box{border-radius:18px;overflow:hidden}
body #results:not(.mode-none) :is(.grp-body,.fc-body){padding:10px 3px 18px}
/* Editing workspace */
#grpModal .gm-card,#mergeModal .merge-card{border:0;border-radius:24px;background:var(--card)}
#grpModal .gm-heading,#mergeModal .gm-heading{
 background:linear-gradient(115deg,#130a10,#64101e 65%,#ab0716);color:white;
 padding:17px 18px;align-items:center;border:0
}
#grpModal .gm-heading .gm-title,#mergeModal .gm-title{color:white;font-size:20px;letter-spacing:-.035em}
#grpModal .gm-heading .gm-sub,#mergeModal .gm-eyebrow{color:#ffd3d6}
#grpModal .gm-heading .gm-symbol,#grpModal .gm-heading .gm-close,#mergeModal .gm-close{
 background:#ffffff20;color:white;border:none;border-radius:14px
}
#grpModal .gm-jump{display:flex;background:var(--card);padding:6px;gap:5px}
#grpModal .gm-jump button{flex:1;font:inherit;font-size:13px;font-weight:700;border:0;border-radius:10px;padding:10px 0;color:var(--iris);background:color-mix(in srgb,currentColor 9%,transparent);cursor:pointer}
#grpModal .gm-jump button:nth-child(2){color:var(--mint)}
#grpModal .gm-jump button:last-child{color:var(--ocean)}
#grpModal .gm-jump button:hover{background:var(--bg4)}
#grpModal .gm-body{background:var(--bg);padding:10px}
#grpModal .gm-block{background:var(--card);border:1px solid var(--border);border-radius:17px;padding:14px;min-width:0}
#grpModal .gm-block+.gm-block{margin-top:10px}
#grpModal .gm-block>.gm-label:first-child{display:block;margin-top:0;font-size:15px;text-transform:none;letter-spacing:0}
#grpModal .gm-block .gm-input,#mergeModal .gm-input{background:var(--bg);border-radius:12px;min-height:44px}
#grpModal .gm-block .gm-input:focus,#mergeModal .gm-input:focus{border-color:var(--iris);box-shadow:0 0 0 3px color-mix(in srgb,var(--iris) 15%,transparent)}
#grpModal .gm-type-grid input:checked+.gm-type-option,#grpModal .gm-row #gmSave,#mergeModal #mergeSubmit{background:var(--brand-action);color:white}
#grpModal .gm-type-grid input:checked+.gm-type-option strong{color:white}
#grpModal #gmThumbs{grid-template-columns:repeat(auto-fit,minmax(min(100%,108px),1fr));gap:7px}
#grpModal .gm-row button,#mergeModal .gm-btn{font:inherit;font-weight:700;font-size:13px;border-radius:13px;min-height:44px}
#mergeModal .merge-card{padding:0 16px 16px!important;overflow:auto;max-height:90dvh}
#mergeModal .gm-heading{margin:0 -16px 16px}
#mergeModal .move-route{position:relative;padding-left:32px;background:linear-gradient(var(--border),var(--border)) 11px 18px/2px calc(100% - 45px) no-repeat}
#mergeModal .merge-source,#mergeModal .move-route label[for=mergeId]{position:relative}
#mergeModal .merge-source:before,#mergeModal label[for=mergeId]:before{
 content:"1";position:absolute;left:-33px;top:8px;display:grid;place-items:center;background:var(--brand-action);color:white;width:24px;height:24px;border-radius:50%;font:bold 12px system-ui
}
#mergeModal label[for=mergeId]:before{content:"2";top:-3px;left:-32px;background:#097968}
#mergeModal .merge-source{background:color-mix(in srgb,var(--iris) 10%,var(--card));border:0;border-radius:14px}
#mergeModal .merge-source strong{font-size:16px}
#mergeModal label[for=mergeId]{text-transform:none;font-size:14px;letter-spacing:0;margin:18px 0 8px}
#mergeModal #mergeCheck{background:#097968;color:white}
#mergeModal .merge-warning{border:0;border-left:3px solid var(--brand);border-radius:6px;padding:9px 12px}
#grpModal .gm-mem b{border-radius:8px;background:color-mix(in srgb,var(--ocean) 10%,transparent);color:var(--ocean);padding:5px}
#grpModal .gm-mem .gm-episode-input{border-radius:10px;max-width:none;min-height:38px}
#grpModal .gm-mem-actions button{border-radius:50%}
@media(max-width:460px){
 #grpModal .gm-mem{display:grid;grid-template-columns:auto 1fr}
 #grpModal .gm-mem-main{grid-row:2;grid-column:1/-1}
 #grpModal .gm-mem-actions{justify-self:end}
}
@media(max-height:430px){
 #grpModal .gm-jump{display:none}
 #grpModal .gm-heading .gm-sub{display:none}
}
/* Detail pages share an artwork stage and floating controls. */
main.actor-page,main.post-page{position:relative;max-width:1050px;margin:auto;padding:0 0 60px;color:var(--text);overflow-wrap:anywhere;--gutter:clamp(16px,5vw,38px)}
main.actor-page .actor-top-bar,.cinema .post-tools{
 position:absolute;inset:14px 14px auto;z-index:4;display:flex;align-items:center;gap:8px;margin:0
}
.cinema .post-tools a:first-child{margin-right:auto}
main.actor-page .actor-top-bar :is(a,button),.cinema .post-tools :is(a,button){
 display:grid;place-items:center;height:42px;width:42px;min-width:0;padding:0;margin:0;cursor:pointer;border-radius:50%;
 background:#101119b8;color:white;border:1px solid #ffffff42;box-shadow:none;backdrop-filter:blur(8px)
}
main.actor-page .actor-top-bar :is(a,button):hover,.cinema .post-tools :is(a,button):hover{background:var(--brand-action)}
:is(.post-tools,.actor-top-bar,.avatar-zoom-pill) svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.9;stroke-linejoin:round;stroke-linecap:round}
.cinema,main.actor-page .actor-header-wrap{
 position:relative;isolation:isolate;overflow:hidden;color:#fff;
 background:radial-gradient(ellipse at 85% -20%,#8d0716,transparent 68%),#0a0a10;
 border:0;border-radius:0 0 28px 28px;box-shadow:none;padding:0;margin:0
}
.cinema .post-hero{padding-top:78px}
.cinema .post-hero:has(.post-art:not([hidden])){padding-top:0}
.cinema .post-hero:has(.post-art:not([hidden])){background:#0a0a10}
.cinema .post-art:not([hidden]){aspect-ratio:16/11}
.cinema .post-art:after,main.actor-page .avatar-box-master:after{
 content:"";position:absolute;inset:0;pointer-events:none;
 background:linear-gradient(#08091669,transparent 36%,transparent 52%,#0a0a10 99%)
}
.cinema .post-info{position:relative;padding:0 var(--gutter) 25px}
.cinema .post-art:not([hidden])+.post-info{margin-top:-42px}
.cinema .post-category,main.actor-page .actor-category{display:block;width:fit-content;background:none;color:#ff818a;letter-spacing:.19em;font-size:11px;font-weight:800;text-transform:uppercase;padding:0;margin:0 0 8px;border:0}
.cinema h1,main.actor-page .actor-identity h1{margin:0;font-size:clamp(30px,7.8vw,52px);color:white;line-height:1.06;letter-spacing:-.045em;font-weight:850;text-wrap:balance;text-shadow:0 2px 12px #0006}
.cinema-play{display:flex;align-items:center;justify-content:center;gap:10px;font:inherit;font-weight:800;font-size:16px;cursor:pointer;margin-top:19px;padding:14px;width:100%;border-radius:14px;border:0;color:#fff;background:linear-gradient(110deg,#b00011,var(--brand));color:var(--on-brand)}
.cinema-play span{max-width:46%;font-size:12px;border-left:1px solid #ffffff50;padding-left:12px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.cinema-play svg{width:20px;height:20px}
.post-body,.post-page>section,.profile-story{padding:0 var(--gutter)}
.post-page section,.post-body p,.post-tags{margin-top:24px}
.post-page h2,.profile-story h2{font-size:18px;font-weight:800;letter-spacing:-.025em;margin:0 0 12px}
.post-actions,.post-tags{display:flex;flex-wrap:wrap;gap:9px}
.post-actions .ep-btn{flex:1 1 76px;max-width:220px;min-height:46px;border-radius:12px;background:var(--card);color:var(--text);font:inherit;font-size:14px;font-weight:750;border:1px solid var(--border);cursor:pointer;padding:9px;overflow-wrap:anywhere}
.post-actions .ep-btn:is(:hover,:focus-visible),.post-actions .ep-btn.playing{background:var(--text);color:var(--card)}
.post-body p{white-space:pre-line;line-height:1.65}
.post-body :is(p,.post-tags):empty{display:none}
.post-tags span{background:var(--bg3);padding:6px 12px;border-radius:20px;font-size:13px}
.post-shots{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,225px),1fr));gap:10px}
main.actor-page .actor-header-wrap{display:grid;grid-template-columns:100%;gap:0;background:linear-gradient(135deg,#691021,#101018 76%)}
main.actor-page .avatar-box-master,main.actor-page .actor-identity{grid-area:1/1}
main.actor-page .avatar-box-master{position:relative;width:100%;max-width:none;aspect-ratio:auto;height:clamp(300px,101vw,485px);margin:0;border:0;border-radius:0;background:transparent;padding:0;transition:height .24s ease}
main.actor-page .avatar-box-master img{object-position:center 35%}
main.actor-page .avatar-box-master:after{background:linear-gradient(#080a1559,transparent 33%,transparent 44%,#08080ced)}
main.actor-page .avatar-zoom-pill{bottom:24px;right:18px;padding:10px;border-radius:50%;z-index:1;background:#10111988}
main.actor-page .actor-identity{align-self:end;padding:82px 72px 26px var(--gutter);pointer-events:none;z-index:2}
main.actor-page .actor-category{color:#ff818a}
main.actor-page .avatar-box-master.no-photo{height:270px;pointer-events:none}
main.actor-page .no-photo>*{display:none}
main.actor-page .no-photo:before{content:attr(data-initial);position:absolute;right:4%;bottom:-.24em;font-size:265px;color:#ffffff23;font-weight:900;line-height:1}
main.actor-page.browsing .avatar-box-master{height:150px}
main.actor-page.browsing .actor-identity h1{font-size:24px}
main.actor-page .actor-tab-bar{margin:8px var(--gutter) 22px;border-bottom:1px solid var(--border);justify-content:space-between}
main.actor-page .actor-tab{flex:1;padding:15px 0;font-size:14px;gap:0}
main.actor-page .actor-tab-ico{display:none}
main.actor-page .actor-tab.active{color:var(--text)!important}
main.actor-page .actor-tab.active:after{background:var(--brand);height:3px}
main.actor-page .actor-tab.active .actor-tab-badge{background:var(--brand-ink);color:var(--bg);border:0}
main.actor-page .actor-panel:not(#tab-info){padding:0 var(--gutter)}
.profile-story .actor-bio-copy{font-size:16px;color:var(--muted)}
.profile-story .actor-tag{color:var(--mint);padding:7px 13px;border:none;font-size:13px}
@media(min-width:800px){
 main.actor-page,main.post-page{width:94%;margin-top:18px}
 main.actor-page .actor-header-wrap,.cinema{border-radius:26px}
 .cinema .post-hero:has(.post-art:not([hidden])){display:grid;grid-template-columns:53% 47%;align-items:center}
 .cinema .post-art:not([hidden]){height:100%;min-height:365px;aspect-ratio:auto}
 .cinema .post-art:after{background:linear-gradient(90deg,transparent 64%,#0a0a10)}
 .cinema .post-hero .post-info{margin:0;padding:80px 34px 38px}
 .cinema .post-hero:not(:has(.post-art:not([hidden]))){padding-top:0}
 .cinema-play{max-width:365px}
 main.actor-page:not(.browsing) .actor-header-wrap{grid-template-columns:43% 57%;background:radial-gradient(ellipse at 80% 115%,#85081b,transparent 65%),#14141c}
 main.actor-page:not(.browsing) .actor-identity{grid-column:2;align-self:center;padding:78px 32px 58px}
 main.actor-page .avatar-box-master{height:420px}
 main.actor-page:not(.browsing) .avatar-box-master{clip-path:polygon(0 0,100% 0,85% 100%,0 100%)}
 main.actor-page:not(.browsing) .avatar-zoom-pill{left:22px;right:auto}
 main.actor-page .avatar-box-master img{object-position:50% 30%}
}
@media(prefers-reduced-motion:reduce){main.actor-page .avatar-box-master{transition:none}}
'''
