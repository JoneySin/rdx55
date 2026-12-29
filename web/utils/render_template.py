import asyncio, urllib.parse, html, json, logging
from info import URL
from web.utils.custom_dl import TGCustomYield
from web.utils.media_info import get_media_info
from web.brand import BRAND_MARKUP, BRAND_CSS, FAVICON_LINKS
from web.theme import THEME_TOKENS, WATCH_SKIN
from web.player_assets import PLAYER_CSS, PLAYER_JS, build_player_card_html

logger = logging.getLogger(__name__)

watch_tmplt = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"><title>{heading}</title>
__FAVICON_LINKS__
__TELEGRAM_SCRIPT__
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700;900&display=swap" rel="stylesheet" media="print" onload="this.media='all'">
<style>
:root{{
--bg:#0b0c10;--bg2:#12141a;--bg3:#1a1d26;--card:#141519;--border:#272a36;--text:#f5f6fa;--muted:#9ea3b4;--accent:#e50914;
--nav1:rgba(11,12,16,.92);--nav2:rgba(11,12,16,.5);
}}
html.light{{
--bg:#f4f5f8;--bg2:#ffffff;--bg3:#eef0f5;--card:#ffffff;--border:#dcdfe8;--text:#12151f;--muted:#5c6476;--accent:#e50914;
--nav1:rgba(255,255,255,.94);--nav2:rgba(255,255,255,.45);
}}
*{{margin:0;padding:0;box-sizing:border-box;}}
body{{background:radial-gradient(ellipse 80% 45% at 50% 0%,rgba(229,9,20,.10),transparent 55%),var(--bg);font-family:'DM Sans',system-ui,-apple-system,sans-serif;color:var(--text);min-height:100vh;transition:background-color .2s,color .2s;-webkit-font-smoothing:antialiased;}}
html.light body{{background:radial-gradient(ellipse 80% 45% at 50% 0%,rgba(229,9,20,.05),transparent 55%),var(--bg);}}
.navbar{{width:100%;height:64px;padding:0 clamp(14px,4vw,40px);display:flex;align-items:center;justify-content:space-between;position:fixed;top:0;z-index:999;background:var(--nav1);border-bottom:1px solid var(--border);backdrop-filter:blur(16px) saturate(140%);-webkit-backdrop-filter:blur(16px) saturate(140%);transition:background-color .2s;}}
.logo{{font-size:20px;font-weight:900;letter-spacing:.5px;color:var(--accent);display:flex;align-items:center;gap:8px;text-decoration:none;transition:.2s;}}
.logo:hover{{opacity:.92;}}
.theme-btn{{background:var(--bg3);border:1px solid var(--border);color:var(--text);padding:7px 14px;border-radius:10px;font-family:inherit;font-weight:700;font-size:12.5px;cursor:pointer;transition:background-color .16s,border-color .16s;}}
.theme-btn:hover{{border-color:var(--muted);background:var(--card);}}
.hero-container{{width:100%;max-width:744px;margin:auto;padding:86px 16px 44px;}}
#toast{{visibility:hidden;min-width:200px;background:var(--bg2);color:var(--text);border:1px solid var(--border);border-left:4px solid var(--accent);text-align:center;border-radius:12px;padding:12px 18px;position:fixed;right:20px;bottom:20px;z-index:9999;font-size:13px;font-weight:700;box-shadow:0 16px 40px rgba(0,0,0,.42);}}
#toast.show{{visibility:visible;animation:fi .3s,fo .3s 2.4s;}}
@keyframes fi{{from{{opacity:0;transform:translateY(12px);}}to{{opacity:1;transform:translateY(0);}}}}
@keyframes fo{{from{{opacity:1;transform:translateY(0);}}to{{opacity:0;transform:translateY(12px);}}}}
@media(max-width:768px){{.logo{{font-size:18px;}}}}
@media(max-width:500px){{.hero-container{{padding:78px 10px 30px;}}}}
__THEME_TOKENS__
__BRAND_CSS__
__PLAYER_CSS__
__WATCH_SKIN__
</style>
</head>
<body>
<div class="navbar">
    <a href="/" class="logo watch-brand" aria-label="YourX home">__BRAND_MARKUP__</a>
    <button class="theme-btn" id="theme-btn">Theme</button>
</div>
<div class="hero-container">
__PLAYER_CARD__
</div>
<div id="toast">Link Copied!</div>

<script>
const docEl=document.documentElement, themeBtn=document.getElementById('theme-btn');
if(localStorage.getItem('theme')==='light') docEl.classList.add('light');
themeBtn.addEventListener('click',()=>{{
    let isLight = docEl.classList.toggle('light');
    localStorage.setItem('theme', isLight ? 'light' : 'dark');
}});
function showToast(msg){{
    var t=document.getElementById('toast');
    if(!t)return;
    t.textContent=msg||'Link Copied!';
    t.classList.add('show');
    setTimeout(function(){{t.classList.remove('show');}},2800);
}}
__PLAYER_JS__
inlinePlayerInitWatch(__WATCH_CONFIG__);
document.addEventListener('DOMContentLoaded',function(){{
if(window.Telegram&&window.Telegram.WebApp&&typeof window.Telegram.WebApp.initData==='string'&&window.Telegram.WebApp.initData.length>0){{
    try{{window.Telegram.WebApp.ready();window.Telegram.WebApp.expand();}}catch(_){{}}
    inlinePlayerAdaptCopyButton();
}}
}},{{once:true}});
</script>
</body></html>"""


async def media_watch(message_id, query="", *, public=False):
    try:
        info = await get_media_info(message_id)

        if not info:
            return "<h2 style='color:#fff;text-align:center;padding:50px;'>❌ File Not Found</h2>"

        TGCustomYield.warm_media_session(getattr(info, "file_id_obj", None))

        path = 'share/download' if public else 'download'
        src = urllib.parse.urljoin(URL, f'{path}/{message_id}')
        if query:
            src += f'?{query}'
        mime = info.mime_type or 'video/mp4'

        if mime.split('/')[0].strip() == 'video':
            qs = urllib.parse.parse_qs(query or "")
            raw_name = info.file_name or "YourX Movie"
            watch_config = {
                "mid": int(message_id),
                "e": (qs.get("e") or [""])[0],
                "s": (qs.get("s") or [""])[0],
                "fileId": "",
                "downloadUrl": src,
                "switches": None,
            }
            raw_fid = getattr(info, "file_id", None)
            if raw_fid and not public:
                try:
                    from database.ia_filterdb import unpack_new_file_id, get_files_by_ids
                    from web.search_api import _switches_for
                    origin_fid = unpack_new_file_id(raw_fid)
                    if origin_fid:
                        watch_config["fileId"] = origin_fid
                        switches, docs = await asyncio.gather(
                            _switches_for(origin_fid),
                            get_files_by_ids([origin_fid]),
                        )
                        if switches and switches.get("group"):
                            watch_config["switches"] = switches
                        if docs and docs[0].get("file_name"):
                            raw_name = docs[0]["file_name"]
                except Exception:
                    logger.debug("watch switches lookup skipped", exc_info=True)

            fn = html.escape(raw_name)
            card_html = build_player_card_html(mode="watch", title=fn, src=html.escape(src, quote=True), mime_type=html.escape(mime, quote=True))
            config_json = json.dumps(watch_config).replace("<", "\\u003c")
            return (watch_tmplt.format(heading=f"Watch {fn}")
                    .replace("__TELEGRAM_SCRIPT__", "" if public else '<script defer src="https://telegram.org/js/telegram-web-app.js"></script>')
                    .replace("__THEME_TOKENS__", THEME_TOKENS)
                    .replace("__WATCH_SKIN__", WATCH_SKIN)
                    .replace("__BRAND_CSS__", BRAND_CSS)
                    .replace("__BRAND_MARKUP__", BRAND_MARKUP)
                    .replace("__FAVICON_LINKS__", FAVICON_LINKS)
                    .replace("__PLAYER_CSS__", PLAYER_CSS)
                    .replace("__PLAYER_JS__", PLAYER_JS)
                    .replace("__WATCH_CONFIG__", config_json)
                    .replace("__PLAYER_CARD__", card_html))

        safe_src = html.escape(src, quote=True)
        return f'<body style="background:#000;color:#fff;display:flex;align-items:center;justify-content:center;height:100vh;font-family:\'DM Sans\',sans-serif;"><div style="text-align:center;background:#141414;padding:40px;border-radius:12px;border:1px solid rgba(255,255,255,.08);"><h2>⚠️ Unsupported File</h2><br><a href="{safe_src}" style="background:#e50914;color:#fff;padding:12px 24px;border-radius:6px;text-decoration:none;font-weight:bold;">Download Direct</a></div></body>'

    except Exception as e:
        logger.error(f"Watch Error: {e}")
        return "<h2 style='color:red;text-align:center;'>Server Error</h2>"
