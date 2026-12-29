"""Responsive design system for the web workspace."""

EDITOR_CSS = r'''
/* Editor surfaces */
:is(main.profile-studio,main.post-studio,#grpModal,#editCombinedModal){
 --ink:var(--text);--paper:var(--card);--rubine:#dc1736;
 --tint:color-mix(in srgb,var(--rubine) 8%,var(--paper));--hair:color-mix(in srgb,var(--ink) 12%,transparent);
 --field:color-mix(in srgb,var(--ink) 3%,var(--paper));--mark:color-mix(in srgb,#f82748 74%,var(--ink))}
/* Keep primary actions red and distinguish sections by their icons. */
main.post-studio .post-section:first-child .post-step,#grpModal .gm-symbol,#editCombinedModal .file-editor-group .file-editor-number,main.profile-studio .profile-section:last-of-type .profile-section-head>span{--hue:#9761ef}
main.profile-studio .profile-photo,main.post-studio .post-section:nth-child(3) .post-step,#editCombinedModal .file-editor-section:nth-child(2) .file-editor-number{--hue:#11af95}
main.profile-studio .profile-section-head>span,main.post-studio .post-section:nth-child(2) .post-step,#editCombinedModal .file-editor-section:first-child .file-editor-number{--hue:#3989ed}
main.post-studio .post-section:nth-child(4) .post-step{--hue:#ef971d}
:is(main.post-studio,main.profile-studio,#grpModal,#editCombinedModal) :is(.post-step,.profile-photo,.profile-section-head>span,.gm-symbol,.file-editor-number){
 --tint:color-mix(in srgb,var(--hue,var(--rubine)) 14%,var(--paper));
 --mark:color-mix(in srgb,var(--hue,#f82748) 64%,var(--ink))}
#grpModal .gm-type-grid label:first-child{--mark:color-mix(in srgb,#3989ed 63%,var(--ink))}
#grpModal .gm-type-grid label:last-child{--mark:color-mix(in srgb,#9761ef 66%,var(--ink))}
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
    #post_grid_container:not(.grid-text-mode){grid-template-columns:repeat(auto-fill,minmax(min(100%,260px),1fr));gap:16px}
    #post_grid_container .poster-wrap{padding-top:0!important;aspect-ratio:16/9}
    #post_grid_container .act-poster{object-position:center 32%}
    #post_grid_container .catalog-poster-title{display:none}
    #post_grid_container:not(.grid-text-mode) .card-body{display:block;padding:12px 14px}
    #post_grid_container:not(.grid-text-mode) .card-body>div+div{display:none}
    #post_grid_container.grid-text-mode{grid-template-columns:minmax(0,1fr);gap:10px}
    #post_grid_container.grid-text-mode .card-body{min-width:0}
    #post_grid_container .act-card{min-width:0;border-radius:14px}
    #post_grid_container .poster-wrap>div:first-of-type{max-width:85%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
:root{
 --studio-shadow:0 2px 3px #10193506,0 6px 18px #10193508;
 --ruby:#ff7789;--iris:#b7a2ff;--ocean:#74bdff;--mint:#4ddbc0;
}
html.light,body.light{--ruby:#c4163b;--iris:#6542bd;--ocean:#1264b5;--mint:#087563}
body .topbar{border-bottom:1px solid var(--border);box-shadow:0 2px 12px #0b152308;backdrop-filter:none;-webkit-backdrop-filter:none}
.topbar .theme-btn,.studio-nav a,.studio-actions a{
 display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:38px;
 font:inherit;font-size:13px;font-weight:700;text-decoration:none;border-radius:11px;padding:0 13px;
 color:var(--text);background:var(--card);border:1px solid var(--border)
}
.topbar .sb-icon{width:17px;height:17px}
.studio-nav{display:none}
@media(min-width:1000px){
 .studio-nav{display:flex;gap:4px}
 .studio-nav a{color:var(--muted);background:transparent;border-color:transparent}
 .studio-nav a:hover,.topbar .theme-btn:hover{background:var(--bg3);color:var(--text)}
 .studio-nav a[aria-current=page]{color:var(--ruby);background:color-mix(in srgb,currentColor 10%,transparent)}
}
main.catalog{padding:20px;max-width:1100px;margin:auto}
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
.studio-actions a.primary{background:#d7153c;border-color:transparent;color:white}
.studio-actions a:hover{box-shadow:0 0 0 3px var(--focus-ring)}
.catalog button.cdd-item{display:block;text-align:left;width:100%;background:transparent;color:var(--text);font:inherit;border:0}
.catalog button.cdd-item.selected,.catalog button.cdd-item:hover{background:var(--bg3);color:var(--ruby)}
.catalog .dir-grid.grid-text-mode{grid-template-columns:minmax(0,1fr);gap:9px}
.catalog .act-text-card,.catalog .act-card{color:var(--text);text-decoration:none;min-width:0}
.catalog .act-text-card,.catalog .grid-text-mode .act-card{
 display:flex;align-items:center;gap:12px;padding:12px 14px;background:var(--card);border:1px solid var(--border)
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
@media(max-width:767px){body .search-zone{padding-inline:14px}}
body :is(#results,#actor_video_results).mode-none :is(.file-card,.grp-card):not(.sel){border-radius:12px}
body :is(#results,#actor_video_results).mode-none :is(.fc-name,.grp-title-button):before{
 --tone:var(--ocean);display:inline-grid;place-items:center;color:var(--tone);
 background:color-mix(in srgb,currentColor 13%,transparent);clip-path:none;
 margin-right:9px;width:27px;height:27px;vertical-align:middle;border-radius:9px;content:"\25B6\FE0E";font:700 11px system-ui
}
body :is(#results,#actor_video_results).mode-none .grp-title-button:before{--tone:var(--iris);content:"⌄";font:700 20px/1 system-ui;padding-bottom:5px;box-sizing:border-box}
body :is(#results,#actor_video_results).mode-none .grp-title-button[aria-expanded=true]:before{transform:rotate(180deg)}
body :is(#results,#actor_video_results).mode-none :is(.grp-title-button,.fc-name){line-height:1.45;letter-spacing:-.02em}
body :is(#results,#actor_video_results).mode-none :is(.fc-text-info,.grp-body){row-gap:9px}
:is(.post-studio,.profile-studio) section:is(.post-section,.profile-section){--tone:var(--ocean);border-top:3px solid color-mix(in srgb,var(--tone) 65%,var(--card))}
:is(.post-studio,.profile-studio) section:nth-of-type(3n+1){--tone:var(--iris)}
:is(.post-studio,.profile-studio) section:nth-of-type(3n){--tone:var(--mint)}
body :is(#grpModal .gm-heading,#editCombinedModal .file-editor-head,.pl-detail-head,.stats-page .detail-card,.login-card){
 background:linear-gradient(115deg,color-mix(in srgb,var(--iris) 7%,var(--card)),var(--card) 65%)
}
body :is(.stats-page,.pl-page,.post-studio,.profile-studio,.rb-head) h2{letter-spacing:-.025em}
@media(max-width:600px){
 main.catalog{padding:16px 14px}
 .studio-head{gap:6px;margin-bottom:12px}
 .studio-head h1{font-size:21px;gap:7px}
 .studio-head .sb-icon{width:32px;height:32px;padding:6px}
 .studio-actions{gap:6px}
 .studio-actions a{padding:0 9px;font-size:12px}
 .catalog .act-text-card{gap:9px;padding:10px 12px}
}
'''
