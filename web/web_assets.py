from web.media_cards import MEDIA_CARD_JS
from web.playlist_picker import PLAYLIST_PICKER
from web.brand import BRAND_MARKUP, BRAND_CSS, FAVICON_LINKS
from web.theme import THEME_TOKENS, WEB_SKIN
import time
import hashlib
from contextvars import ContextVar
import html
import ipaddress
import orjson
from aiohttp import web
from info import ADMINS, is_bot_admin
from utils import temp
from database.users_chats_db import web_db
from web.player_assets import PLAYER_UI

def fast_json(data):
    return orjson.dumps(data).decode('utf-8')


def fast_json_response(data, status=200, headers=None):
    body = orjson.dumps(data)
    res = web.Response(body=body, status=status, content_type="application/json", headers=headers)
    if len(body) >= 1024:
        res.enable_compression()
    return res


_INTERNAL_PROXY_NETS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)


def _is_public_ip(addr) -> bool:
    return not (addr.is_unspecified or addr.is_multicast or any(addr in net for net in _INTERNAL_PROXY_NETS))


def get_client_ip(req) -> str:
    remote = (getattr(req, "remote", None) or "").strip()
    if remote:
        try:
            remote_ip = ipaddress.ip_address(remote)
            if _is_public_ip(remote_ip):
                return str(remote_ip)
        except ValueError:
            pass

    headers = getattr(req, "headers", None) or {}
    fwd = (headers.get("X-Forwarded-For") or "").strip()
    if fwd:
        parsed = []
        for raw in fwd.split(","):
            tok = raw.strip()
            if not tok:
                continue
            try:
                parsed.append(ipaddress.ip_address(tok))
            except ValueError:
                continue
        for addr in reversed(parsed):
            if _is_public_ip(addr):
                return str(addr)
        if parsed:
            return str(parsed[-1])

    real_ip = (headers.get("X-Real-IP") or "").strip()
    if real_ip:
        try:
            return str(ipaddress.ip_address(real_ip))
        except ValueError:
            pass

    return remote or "unknown"

DEFAULT_VIEW_MODE = "text"
DEFAULT_CATALOG_MODE = DEFAULT_VIEW_MODE
DEFAULT_MEDIA_MODE = "none" if DEFAULT_VIEW_MODE == "text" else "tg"

DIRECTORY_FILTER_CSS = """<style>
        .cdd-wrap { position: relative; background: var(--bg3); border: 1px solid var(--border); border-radius: 8px; padding: 10px 14px; cursor: pointer; font-weight: 700; font-size: 13px; color: var(--text); flex: 1; min-width: 100px; display: flex; justify-content: space-between; align-items: center; user-select: none; transition: border-color .18s, background-color .18s; }
        .cdd-wrap:hover { border-color: var(--accent); background: var(--bg4); }
        .cdd-arrow { font-size:10px; color:var(--muted); transition: transform .18s; }
        .cdd-menu { position: absolute; top: calc(100% + 6px); left: 0; right: 0; background: var(--bg2); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; z-index: 100; display: none; box-shadow: 0 14px 36px rgba(0,0,0,0.34); }
        .cdd-item { padding: 10px 14px; border-bottom: 1px solid var(--border); transition: background-color .14s, color .14s; }
        .cdd-item:last-child { border-bottom: none; }
        .cdd-item:hover { background: var(--bg3); color: var(--accent); }
        .cdd-item.selected { color: var(--accent); }
</style>"""

DIRECTORY_CSS = """

    <style>
        .dir-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
        @media(min-width: 640px) { .dir-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; } }
        @media(min-width: 960px) { .dir-grid { grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 18px; } }

        .s-row-1 { display: flex; gap: 10px; margin-bottom: 12px; position: relative; }
        .s-input { flex: 1; min-width: 0; background:var(--bg3); border:1px solid var(--border); padding:11px 16px; color:var(--text); border-radius:10px; outline:none; font-family:inherit; font-weight:600; font-size:14px; transition:border-color .18s, box-shadow .18s, background-color .18s; }
        .s-input:focus { border-color:var(--accent); background:var(--bg2); box-shadow:0 0 0 3px var(--focus-ring); }
        .s-input::placeholder { color:var(--muted); font-weight:400; }
        .s-spinner { display:none; position:absolute; right:14px; top:50%; transform:translateY(-50%); width:16px; height:16px; border:2px solid var(--border); border-top-color:var(--accent); border-radius:50%; animation:sSpin .6s linear infinite; }
        .s-row-1.loading .s-spinner { display:block; }
        @keyframes sSpin { to { transform:translateY(-50%) rotate(360deg); } }
        .s-btn { background:var(--accent); color:#fff; border:none; padding:0 22px; border-radius:10px; font-weight:800; font-size:13px; cursor:pointer; transition:background-color .16s, transform .1s, box-shadow .16s; white-space:nowrap; }
        .s-btn:hover { background:var(--accent-hover); box-shadow:0 6px 18px rgba(229,9,20,.26); }
        .s-btn:active { transform:scale(.97); }

        .s-row-2 { display: flex; gap: 10px; flex-wrap:wrap; align-items:center; }
    </style>
""" + DIRECTORY_FILTER_CSS + """
    <style>

        .pg-bar { display:flex; justify-content:center; align-items:center; gap:10px; margin-top:28px; }
        .pg-btn { background:var(--bg3); color:var(--text); border:1px solid var(--border); padding:9px 20px; border-radius:10px; font-weight:700; cursor:pointer; font-size:13px; transition:background-color .16s, border-color .16s, color .16s, transform .1s; }
        .pg-btn:hover:not(:disabled) { background:var(--accent); color:#fff; border-color:var(--accent); box-shadow:0 4px 14px rgba(229,9,20,.25); }
        .pg-btn:disabled { opacity:0.4; cursor:not-allowed; }
        .pg-info { color:var(--text); font-weight:700; font-size:13px; background:var(--bg2); padding:7px 14px; border-radius:10px; border:1px solid var(--border); font-variant-numeric:tabular-nums; }

        .catalog-poster-title { position:absolute; bottom:0; left:0; right:0; z-index:2; padding:24px 12px 12px; text-align:center; pointer-events:none; background:linear-gradient(to top, rgba(9,10,14,.92) 0%, rgba(9,10,14,.55) 55%, transparent 100%); }
        .catalog-poster-title .act-name { font-size:14px; font-weight:800; color:#fff; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; letter-spacing:.01em; text-shadow:0 1px 4px rgba(0,0,0,.65); }
        .catalog-poster-title[data-kind="actor"] .act-name { text-shadow:0 1px 6px rgba(0,0,0,.85); }
        .card-body { display: none; }
        .grid-text-mode .poster-wrap { display: none !important; }
        .grid-text-mode .act-card { display:flex; align-items:center; padding:4px 8px; background:var(--card); border-radius:12px; }
        .grid-text-mode .card-body { display: block !important; text-align:left !important; padding:10px 14px !important; flex:1; }
    </style>
"""

CSS = """
/* Theme-aware delete dialogs shared by the catalogue and Recycle Bin. */
.delete-dialog{position:fixed;inset:0;z-index:12010;display:flex;align-items:center;justify-content:center;padding:16px;background:rgba(6,8,14,.58);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}
.delete-dialog[hidden]{display:none}
.delete-dialog-card{width:min(460px,100%);max-height:90dvh;overflow:auto;background:var(--bg2);color:var(--text);border:1px solid var(--border);border-radius:18px;padding:22px;box-shadow:0 24px 64px rgba(0,0,0,.42)}
.delete-dialog-card h2{font-size:19px;font-weight:800;letter-spacing:-.015em;line-height:1.3;margin:0 0 8px}
.delete-dialog-card p{font-size:13px;line-height:1.55;color:var(--muted);margin:0 0 12px;overflow-wrap:anywhere}
.delete-choice{display:flex;gap:10px;align-items:flex-start;padding:12px 13px;border:1px solid var(--border);border-radius:12px;cursor:pointer;margin:7px 0;background:var(--card);transition:border-color .15s,background-color .15s}
.delete-choice:has(input:checked){border-color:var(--accent);background:rgba(229,9,20,.08)}
.delete-choice input{margin-top:3px;accent-color:var(--accent)}
.delete-choice b{display:block;font-size:13.5px}.delete-choice small{display:block;color:var(--muted);font-size:12px;line-height:1.45;margin-top:3px}
.delete-select{width:100%;padding:10px 12px;margin:4px 0 6px;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:10px;font:inherit}
.delete-dialog-actions{display:flex;gap:8px;margin-top:16px}.delete-dialog-actions button{flex:1;min-height:42px;padding:9px 14px;border:1px solid var(--border);border-radius:10px;background:var(--bg3);color:var(--text);font:inherit;font-size:13px;font-weight:750;cursor:pointer;transition:background-color .15s,border-color .15s}.delete-dialog-actions button:hover:not(:disabled){border-color:var(--muted);background:var(--bg4)}.delete-dialog-actions .danger{background:var(--accent);border-color:var(--accent);color:#fff}.delete-dialog-actions .danger:hover:not(:disabled){background:var(--accent-hover);border-color:var(--accent-hover)}.delete-dialog-actions button:disabled{opacity:.55;cursor:wait}
.delete-dialog :focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.search-box{background:var(--card);border:1px solid var(--border);padding:14px;border-radius:12px;margin-bottom:22px;box-shadow:var(--surface-shadow)}
*{box-sizing:border-box;margin:0;padding:0}:root{--bg:#0b0c10;--bg2:#12141a;--bg3:#1a1d26;--bg4:#252935;--accent:#e50914;--accent-hover:#b20710;--text:#f5f6fa;--muted:#9ea3b4;--border:#272a36;--card:#141519;--primary-p:0%;--cloud-p:0%;--archive-p:0%}.light{--bg:#f4f5f8;--bg2:#ffffff;--bg3:#eef0f5;--bg4:#e2e5ed;--text:#12151f;--muted:#5c6476;--border:#dcdfe8;--card:#ffffff}body{font-family:'DM Sans',system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--text);min-height:100vh;overflow-x:hidden;transition:background-color .2s,color .2s;-webkit-font-smoothing:antialiased}.topbar{background:var(--bg2);padding:0 clamp(14px,4vw,40px);display:flex;align-items:center;height:64px;position:sticky;top:0;z-index:100;gap:14px;border-bottom:1px solid var(--border)}.logo{font-size:18px;font-weight:900;letter-spacing:.5px;color:var(--accent);display:flex;align-items:center;gap:8px;text-decoration:none;flex:1}.theme-btn{margin-left:auto;background:var(--bg3);border:1px solid var(--border);border-radius:10px;padding:7px 13px;font-size:12.5px;font-weight:700;color:var(--text);cursor:pointer;font-family:inherit}.theme-btn:hover{background:var(--bg4)}.search-zone{padding:20px 4%;background:var(--bg)}.search-row{display:flex;gap:10px;flex-wrap:wrap}.search-wrap{flex:1;position:relative;min-width:200px}.s-icon{position:absolute;left:15px;top:50%;transform:translateY(-50%);color:var(--muted)}.search-input{width:100%;background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:12px 15px 12px 42px;color:var(--text);font-size:14.5px;outline:0}.search-btn{background:var(--accent);color:#fff;border:0;border-radius:10px;padding:11px 22px;font-weight:750;font-family:inherit;cursor:pointer}.main{padding:0 clamp(14px,4vw,40px) 48px;max-width:1400px;margin:0 auto}.stats-row{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;margin-bottom:24px}.scard{background:var(--card);padding:24px;border-radius:18px;position:relative;box-shadow:var(--surface-shadow);border:1px solid var(--border);transition:border-color .2s,box-shadow .2s}.scard-label{font-size:11px;font-weight:800;color:var(--muted);margin-bottom:8px;text-transform:uppercase;letter-spacing:.08em}.scard-val{font-size:32px;font-weight:800;color:var(--text);margin-bottom:6px;font-variant-numeric:tabular-nums}.scard-sub{font-size:13px;color:var(--muted);display:flex;justify-content:space-between;align-items:center}.big-stat{background:var(--card);padding:36px 20px;border-radius:18px;text-align:center;margin-bottom:24px;border:1px solid var(--border);box-shadow:var(--surface-shadow)}.big-stat-val{font-size:56px;font-weight:900;color:var(--accent);margin-bottom:8px;letter-spacing:-.03em;font-variant-numeric:tabular-nums}.big-stat-label{font-size:12px;color:var(--muted);font-weight:800;letter-spacing:.14em;text-transform:uppercase}.custom-progress-container{width:100%;height:6px;background:var(--bg4);border-radius:99px;margin:12px 0 6px;overflow:hidden}.custom-progress-bar{height:100%;border-radius:99px;transition:width .8s cubic-bezier(0.4, 0, 0.2, 1)}.custom-progress-bar.primary-fill{background:#10b981;width:var(--primary-p)}.custom-progress-bar.cloud_fill{background:#3b82f6;width:var(--cloud-p)}.custom-progress-bar.archive-fill{background:#f59e0b;width:var(--archive-p)}.mode-none .poster-box{display:none}
.empty{text-align:center;padding:72px 20px;color:var(--muted);grid-column:1/-1;background:var(--card);border:1px dashed var(--border);border-radius:16px}.empty-icon{font-size:36px;margin-bottom:12px;opacity:.85}.toast{position:fixed;bottom:22px;right:22px;background:var(--bg2);color:var(--text);border:1px solid var(--border);border-left:4px solid #10b981;padding:12px 18px;border-radius:12px;font-size:13px;font-weight:700;z-index:300;box-shadow:0 16px 40px rgba(0,0,0,.38);transform:translateX(150%);transition:transform .28s cubic-bezier(.22,.8,.28,1)}.toast.show{transform:translateX(0)}.toast.error{background:var(--bg2);border-color:rgba(229,9,20,.45);border-left:4px solid var(--accent);color:var(--text)}.login-bg{background:var(--bg);min-height:100vh;display:flex;flex-direction:column}.light .login-bg{background:var(--bg)}.login-wrap{flex:1;display:flex;align-items:center;justify-content:center;padding:84px 18px 36px;min-height:100vh}.login-card{background:var(--card);padding:clamp(28px,6vw,44px);border-radius:20px;width:100%;max-width:430px;box-shadow:0 24px 64px rgba(0,0,0,.3);border:1px solid var(--border)}.login-card h2{font-size:28px;font-weight:900;letter-spacing:-.025em;margin-bottom:24px;color:var(--text)}.login-card input{width:100%;background:var(--bg);border:1px solid var(--border);padding:13px 14px;color:var(--text);margin-bottom:12px;border-radius:11px;font:inherit;font-size:14.5px;outline:none;transition:border-color .16s,box-shadow .16s}.login-card input:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--focus-ring)}.login-card .submit-btn{width:100%;background:var(--accent);color:#fff;border:0;padding:13px 18px;font:inherit;font-size:14.5px;font-weight:800;margin-top:16px;border-radius:11px;cursor:pointer;transition:background-color .16s,box-shadow .16s}.login-card .submit-btn:hover{background:var(--accent-hover)}.err-box{background:rgba(229,9,20,.14);border:1px solid rgba(229,9,20,.38);color:#fda4af;padding:11px 14px;border-radius:11px;margin-bottom:16px;font-size:13px;font-weight:600;line-height:1.45}.light .err-box{background:#fff1f2;color:#be123c;border-color:#fda4af}.success-box{background:rgba(16,185,129,.14);border:1px solid rgba(16,185,129,.38);color:#6ee7b7;padding:11px 14px;border-radius:11px;margin-bottom:16px;font-size:13px;font-weight:600;line-height:1.45}.light .success-box{background:#ecfdf5;color:#047857;border-color:#6ee7b7}.edit-modal{position:fixed;inset:0;background:rgba(6,8,14,.72);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);z-index:200;display:flex;align-items:center;justify-content:center;opacity:0;visibility:hidden;pointer-events:none;transition:opacity .2s,visibility 0s linear .2s;overflow-y:auto;padding:20px 10px}.edit-modal.open{opacity:1;visibility:visible;pointer-events:all;transition:opacity .2s,visibility 0s}.em-card{background:var(--card);border:1px solid var(--border);border-radius:18px;padding:24px;width:100%;max-width:480px;box-shadow:0 24px 64px rgba(0,0,0,.48);position:relative;margin:auto}.em-close{position:absolute;top:15px;right:18px;background:var(--bg3);border:1px solid var(--border);border-radius:10px;width:34px;height:34px;display:grid;place-items:center;color:var(--muted);font-size:18px;cursor:pointer;z-index:10}.em-title{font-size:18px;font-weight:800;margin-bottom:18px;display:flex;align-items:center;gap:8px}.em-input{width:100%;background:var(--bg);border:1px solid var(--border);padding:11px 12px;color:var(--text);margin-bottom:14px;border-radius:10px;outline:none;font:inherit;font-size:14px}.em-input:focus{border-color:var(--accent)}.thumb-preview-box{width:100%;aspect-ratio:16/9;background:var(--bg3);border:1px solid var(--border);border-radius:10px;margin-bottom:14px;overflow:hidden;position:relative;display:flex;align-items:center;justify-content:center}.t-prev-img{max-width:100%;max-height:100%;object-fit:contain}.em-upload-btn{display:block;text-align:center;background:var(--bg3);border:1px dashed var(--border);padding:12px;border-radius:10px;cursor:pointer;font-weight:700;font-size:13px;margin-bottom:18px;transition:border-color .16s,background-color .16s}.em-upload-btn:hover{background:var(--bg4);border-color:var(--muted)}.em-save-btn{width:100%;background:var(--accent);color:#fff;border:0;padding:13px;font-weight:800;border-radius:10px;cursor:pointer;font-size:14px;font-family:inherit;transition:background-color .16s}.em-save-btn:hover{background:var(--accent-hover)}.em-save-btn:disabled{opacity:.5;cursor:not-allowed}.cropper-container-box{width:100%;aspect-ratio:16/9;margin-bottom:14px;border-radius:10px;overflow:hidden;display:none;background:#000;position:relative}.cropper-container-box cropper-canvas{position:absolute;inset:0;width:100%;height:100%}

.target-preview{border:1px solid rgba(16,185,129,.42);border-radius:12px;background:var(--bg3);padding:12px;margin-top:10px;color:var(--text)}
.target-head{display:flex;align-items:flex-start;gap:12px;min-width:0}.target-image-wrap{flex:0 0 96px;min-width:0;text-align:center}
.target-image{position:relative;display:flex;align-items:center;justify-content:center;aspect-ratio:16/9;border-radius:8px;overflow:hidden;background:var(--bg4);color:var(--muted);font-size:22px}
.target-image img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.target-image-wrap small{display:block;color:var(--muted);font-size:10px;margin-top:4px}
.target-overline{display:block;color:var(--muted);font-size:10px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;margin-bottom:4px}
.target-meta{min-width:0;flex:1}.target-name{font-size:14.5px;font-weight:800;line-height:1.35;overflow-wrap:anywhere}.target-badges{display:flex;flex-wrap:wrap;gap:5px;margin-top:7px}
.target-badge{border-radius:6px;background:var(--bg4);color:var(--text);padding:3px 7px;font-size:10px;font-weight:800;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}.target-badge.id{background:rgba(245,158,11,.15);color:#fcd34d}.target-badge.kind{background:rgba(59,130,246,.15);color:#93c5fd}
.light .target-badge.id{background:#fef3c7;color:#92400e}.light .target-badge.kind{background:#dbeafe;color:#1d4ed8}
@media(max-width:480px){.target-image-wrap{flex-basis:76px}}

#editCombinedModal .file-editor{max-width:760px;max-height:calc(100dvh - 32px);overflow-y:auto;padding:0;border-radius:18px;background:var(--bg2);box-shadow:0 24px 70px rgba(0,0,0,.5)}
.file-editor-head{padding:24px 28px 20px;border-bottom:1px solid var(--border);background:var(--bg2)}
.file-editor-kicker{font-size:10px;letter-spacing:1.4px;text-transform:uppercase;font-weight:900;color:var(--accent)}
.file-editor-head .em-title{margin:6px 38px 4px 0;font-size:21px;line-height:1.2}.file-editor-head p,.file-editor-help{font-size:12px;line-height:1.55;color:var(--muted)}
#editCombinedModal .em-close{top:17px;right:18px;width:36px;height:36px;border:1px solid var(--border);border-radius:10px;background:var(--bg3);font-size:18px}
.file-editor-content{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:20px;padding:24px 28px}
.file-editor-section{min-width:0}.file-editor-section-head{display:flex;gap:10px;align-items:flex-start;margin-bottom:17px}.file-editor-number{display:grid;place-items:center;flex:none;width:29px;height:29px;border-radius:9px;background:rgba(229,9,20,.12);color:var(--accent);font-size:11px;font-weight:900}.file-editor-section-head h3{font-size:14px;line-height:1.3}.file-editor-section-head p{font-size:11px;color:var(--muted);margin-top:3px;line-height:1.4}
.file-editor-field{display:block;margin-bottom:15px;font-size:12px;font-weight:700;color:var(--text)}.file-editor-field .em-input{margin:7px 0 0;border-radius:9px;font-family:inherit;line-height:1.4}.file-editor-field small{display:block;margin-top:6px;color:var(--muted);font-weight:400;line-height:1.45}.file-editor-field select{cursor:pointer}
.file-editor-art{padding:16px;border:1px solid var(--border);border-radius:13px;background:var(--card)}.file-editor-art .thumb-preview-box,.file-editor-art .cropper-container-box{border-radius:9px;margin-bottom:12px}.file-editor-art .thumb-preview-box{color:var(--muted);font-size:12px;text-align:center}.file-editor-art .em-upload-btn{position:relative;overflow:hidden;margin:0;padding:11px;border-radius:9px;background:var(--bg3)}.file-editor-art .em-upload-btn:focus-within{outline:2px solid var(--accent);outline-offset:2px}.file-editor-art input[type=file]{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer}.file-editor-art .file-editor-help{margin-top:9px;overflow-wrap:anywhere}
.file-editor-group{border-top:1px solid var(--border);padding:20px 28px}.file-editor-group-row{display:flex;gap:8px;align-items:flex-end}.file-editor-group-row label{flex:1;min-width:0;margin:0}.file-editor-group button,.file-editor-retry{border:1px solid var(--border);border-radius:9px;background:var(--bg3);color:var(--text);padding:11px 14px;font-family:inherit;font-size:12px;font-weight:700;cursor:pointer}.file-editor-group button:disabled,.file-editor-retry:disabled{opacity:.5;cursor:not-allowed}.file-editor-group-status{font-size:12px;line-height:1.5;color:var(--muted);margin-top:9px;overflow-wrap:anywhere}.file-editor-group-status.error,.file-editor-load.error{color:#e75a64}.file-editor-group-confirm{display:flex;gap:8px;align-items:flex-start;font-size:12px;line-height:1.5;margin:10px 0}.file-editor-group-confirm input{margin-top:3px}.file-editor-group-preview[hidden],.file-editor-group-confirm[hidden],.file-editor-retry[hidden]{display:none}.file-editor-load{font-size:12px;color:var(--muted);margin-top:8px}.file-editor-retry{margin-top:8px}
.file-editor-footer{display:flex;align-items:center;justify-content:flex-end;gap:10px;padding:16px 28px;border-top:1px solid var(--border)}.file-editor-footer button{font-family:inherit}.file-editor-cancel{background:var(--bg3);border:1px solid var(--border);border-radius:9px;padding:12px 18px;color:var(--text);font-size:13px;font-weight:700;cursor:pointer}.file-editor-footer .em-save-btn{width:auto;min-width:150px;border-radius:9px;padding:12px 20px;font-size:13px}
@media(max-width:600px){#editCombinedModal .file-editor{max-height:calc(100dvh - 20px)}.file-editor-head{padding:21px 18px 17px}.file-editor-content{grid-template-columns:1fr;gap:8px;padding:20px 18px}.file-editor-group{padding:18px}.file-editor-footer{padding:14px 18px}.file-editor-footer .em-save-btn{flex:1;min-width:0}}

.poster-admin{position:absolute;bottom:0;left:0;right:0;display:flex;flex-wrap:wrap;gap:6px;padding:8px;background:linear-gradient(to top,rgba(8,10,14,.72),transparent);opacity:0;visibility:hidden;transform:translateY(8px);transition:opacity .18s ease,transform .2s ease;pointer-events:none;z-index:4}
.file-card.admin-active .poster-admin{opacity:1;visibility:visible;transform:translateY(0);pointer-events:all}
.text-admin-row{display:none;gap:6px;padding:6px 13px 10px;flex-wrap:wrap}
.admin-row{display:flex;gap:6px;width:100%}
.poster-admin .show-group-btn{display:block;position:static;transform:none;flex:1;min-width:0;padding:6px 0;border-radius:8px;font-size:11px;box-shadow:none;backdrop-filter:none;-webkit-backdrop-filter:none}
.file-card.admin-active .text-admin-row{display:flex}
.text-file-trigger:focus-visible,.grp-textinfo[role=button]:focus-visible,.grp-openhead[data-text-trigger]:focus-visible{outline:2px solid var(--accent);outline-offset:-3px}
.file-poster-trigger,.group-poster-trigger{position:absolute;inset:0;z-index:3;width:100%;height:100%;border:0;padding:0;background:transparent;cursor:pointer}
.file-poster-trigger:focus-visible,.group-poster-trigger:focus-visible{outline:3px solid var(--accent);outline-offset:-4px}
.fc-name:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.btn-edit,.btn-del{flex:1;min-width:0;padding:7px 4px;border-radius:8px;font-size:11px;font-weight:750;white-space:nowrap;cursor:pointer;transition:background-color .14s,border-color .14s,transform .1s;border:none;font-family:inherit}
.btn-edit{background:var(--bg3);color:var(--text);border:1px solid var(--border)}
.btn-edit:hover{background:var(--bg4);border-color:var(--accent);color:var(--accent)}
.btn-del{background:#d40813;color:#fff;border:1px solid rgba(255,255,255,.16)}
.btn-del:hover{background:#b20710;border-color:#b20710}
.light .btn-edit{background:#fff;color:var(--text);border-color:var(--border);box-shadow:0 1px 4px rgba(15,20,35,.06);text-shadow:none}
.light .btn-edit:hover{background:var(--bg3);color:var(--accent);border-color:var(--accent)}
.light .btn-del{background:var(--accent);color:#fff;border-color:var(--accent)}
.light .btn-del:hover{background:var(--accent-hover);border-color:var(--accent-hover)}

.res-grid{display:grid;grid-template-columns:1fr;gap:10px;margin-bottom:28px}
@media(min-width:600px){.res-grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}}
.res-grid.mode-none .poster-box{display:none}

.file-card{background:var(--card);border-radius:14px;overflow:hidden;border:1px solid var(--border);display:flex;flex-direction:column;transition:transform .24s cubic-bezier(.22,.8,.26,1),border-color .2s,box-shadow .22s;cursor:pointer;position:relative;box-shadow:var(--surface-shadow)}
.file-card:hover{transform:translateY(-4px);border-color:rgba(229,9,20,.55);box-shadow:0 16px 34px rgba(0,0,0,.32);z-index:2}
.light .file-card:hover{box-shadow:0 14px 28px rgba(15,20,35,.12)}
.file-card:active{transform:scale(.98);transition:transform .1s}

.poster-box{position:relative;padding-top:56.25%;background:var(--bg3);overflow:hidden;width:100%}
.fc-poster{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transition:transform .38s cubic-bezier(.22,.7,.3,1)}
.file-card:hover .fc-poster{transform:scale(1.04)}

.thumb-error{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:var(--bg3);z-index:2}
.poster-top{position:absolute;top:0;left:0;right:0;display:flex;align-items:center;gap:5px;padding:8px;z-index:3}
.type-chip{background:rgba(15,17,24,.78);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);color:#f9a8d4;border:1px solid rgba(244,114,182,.4);border-radius:6px;padding:3px 8px;font-size:10px;font-weight:800;letter-spacing:.6px;line-height:1.35}
.size-chip{background:rgba(15,17,24,.78);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);color:#c4b5fd;border:1px solid rgba(167,139,250,.4);border-radius:6px;padding:3px 7px;font-size:10px;font-weight:800;line-height:1.35;font-variant-numeric:tabular-nums}.dur-chip{background:rgba(15,17,24,.78);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);color:#5eead4;border:1px solid rgba(45,212,191,.4);border-radius:6px;padding:3px 7px;font-size:10px;font-weight:800;letter-spacing:.2px;line-height:1.35;font-variant-numeric:tabular-nums}.dur-chip::before{content:"\\23F1\\00a0";font-size:9px;opacity:.8}.tc-dur{background:rgba(20,184,166,.14);color:#5eead4;border:1px solid rgba(45,212,191,.32);border-radius:6px;padding:2px 7px;font-size:11px;font-weight:700;line-height:1.45;font-variant-numeric:tabular-nums}.tc-dur::before{content:"\\23F1\\00a0";font-size:10px}.res-chip{background:rgba(15,17,24,.78);backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px);color:#86efac;border-radius:6px;padding:3px 7px;font-size:10px;font-weight:800;letter-spacing:.2px;border:1px solid rgba(74,222,128,.4);line-height:1.35}.tc-res{background:rgba(34,197,94,.14);color:#86efac;border:1px solid rgba(74,222,128,.32);border-radius:6px;padding:2px 7px;font-size:11px;font-weight:700;line-height:1.45}
.res-chip,.tc-res{max-width:100%;min-width:0;overflow-wrap:anywhere}
.source-pill{margin-left:auto;border-radius:999px;padding:3px 8px;font-size:9.5px;font-weight:750;letter-spacing:.03em;display:inline-flex;align-items:center;gap:4px;backdrop-filter:blur(8px);-webkit-backdrop-filter:blur(8px)}
.source-pill.primary{background:rgba(10,32,22,.82);color:#6ee7b7;border:1px solid rgba(52,211,153,.42)}
.source-pill.cloud{background:rgba(12,28,50,.82);color:#93c5fd;border:1px solid rgba(96,165,250,.42)}
.source-pill.archive{background:rgba(48,24,10,.82);color:#fdba74;border:1px solid rgba(251,146,60,.42)}
.source-dot{width:5px;height:5px;border-radius:50%;flex-shrink:0}
.primary .source-dot{background:#34d399}
.cloud .source-dot{background:#60a5fa}
.archive .source-dot{background:#fb923c}
.source-pill.master{background:rgba(229,9,20,.18);color:#fda4af;border:1px solid rgba(229,9,20,.42)}
.master .source-dot{background:#f43f5e}
.show-group-btn{display:none;position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);z-index:3;padding:8px 14px;border-radius:10px;border:0;background:#4f46e5;color:#fff;font-size:12px;font-weight:700;cursor:pointer;box-shadow:0 6px 18px rgba(0,0,0,.45);white-space:nowrap}
.file-card.group-peek .show-group-btn{display:block}
.file-card.admin-active .show-group-btn{display:block;top:34%}
.sgm-title{font-size:17px;font-weight:800;margin:2px 0 8px;letter-spacing:-.01em}
.sgm-meta{display:flex;gap:8px;align-items:center;margin:0 0 12px;flex-wrap:wrap}
.sgm-gid{background:rgba(245,158,11,.14);color:#fcd34d;border:1px solid rgba(245,158,11,.35);border-radius:999px;padding:3px 10px;font-size:10px;font-weight:800;letter-spacing:.4px}
.sgm-count{background:rgba(59,130,246,.14);color:#93c5fd;border:1px solid rgba(59,130,246,.35);border-radius:999px;padding:3px 10px;font-size:10px;font-weight:800;letter-spacing:.4px}
.sgm-list{display:flex;flex-direction:column;gap:10px}
.sgm-item{border:1px solid var(--border);border-radius:14px;overflow:hidden;background:var(--bg2)}
.sgm-item .file-card{border:0;border-radius:0;box-shadow:none;margin:0}
.sgm-actions{display:flex;gap:8px;padding:8px 10px;border-top:1px solid var(--border)}
.sgm-actions a{flex:1;text-align:center;padding:9px 10px;border-radius:10px;font-size:12px;font-weight:750;text-decoration:none;cursor:pointer;font-family:inherit}
.sgm-watch{background:var(--accent);color:#fff}
.sgm-dl{background:var(--bg3);color:var(--text);border:1px solid var(--border)}
.sgm-close{width:100%;padding:11px;border-radius:12px;border:1px solid var(--border);background:var(--bg3);color:var(--text);cursor:pointer;font-size:13px;font-weight:750;font-family:inherit;margin-top:12px}
.sg-inline{grid-column:1/-1;width:100%;margin:8px 0}
.fc-text-info>.show-group-btn{display:inline-flex;align-items:center;justify-content:center;position:static;transform:none;z-index:auto;min-height:32px;padding:5px 11px;border-radius:8px;font:inherit;font-size:11.5px;font-weight:700;box-shadow:none;background:rgba(99,102,241,.18);color:#c7d2fe;border:1px solid rgba(99,102,241,.38)}
.light .fc-text-info>.show-group-btn{background:#eef2ff;color:#4338ca;border-color:#c7d2fe}
.show-group-btn[aria-busy=true]{cursor:progress;opacity:.8}
.show-group-btn:focus-visible{outline:2px solid var(--accent);outline-offset:2px}

.fc-body{padding:11px 13px 13px;flex:1;display:flex;flex-direction:column;justify-content:center}
.fc-name{color:var(--text);font-family:inherit;font-size:13px;font-weight:650;line-height:1.45;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;cursor:pointer;transition:color .16s;text-decoration:none;text-align:left;border:0;padding:0;background:none;width:fit-content;max-width:100%}
.fc-name:hover{color:var(--accent);text-decoration:underline;text-decoration-color:var(--accent);text-underline-offset:2px}

.fc-text-info{display:flex;align-items:center;gap:6px;padding:10px 13px 0;flex-wrap:wrap;margin-bottom:4px}
.tc-type{background:rgba(244,114,182,.14);color:#f9a8d4;border:1px solid rgba(244,114,182,.32);border-radius:6px;padding:2px 7px;font-size:10px;font-weight:800;letter-spacing:.6px}
.tc-size{background:rgba(59,130,246,.14);color:#93c5fd;border:1px solid rgba(59,130,246,.32);border-radius:6px;padding:2px 7px;font-size:11px;font-weight:700;line-height:1.45;font-variant-numeric:tabular-nums}

.spin-wrap{display:flex;flex-direction:column;align-items:center;gap:14px;padding:60px 20px;color:var(--muted);grid-column:1/-1}
.spinner{width:34px;height:34px;border:3px solid var(--border);border-top-color:var(--accent);border-radius:50%;animation:spin .75s linear infinite}
@keyframes spin{to{transform:rotate(360deg)}}

.pagination{display:none;align-items:center;justify-content:center;gap:10px;margin-top:8px;padding-bottom:24px}
.pg-btn{background:var(--bg3);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:8px 18px;font-size:12.5px;font-weight:750;cursor:pointer;transition:background-color .15s,border-color .15s,transform .1s}
.pg-btn:disabled{background:var(--bg3);color:var(--muted);cursor:not-allowed;opacity:.45}
.pg-btn:not(:disabled):hover{background:var(--accent);color:#fff;border-color:var(--accent);box-shadow:0 4px 14px rgba(229,9,20,.25)}
.pg-btn:not(:disabled):active{transform:scale(.95);box-shadow:none}
.pg-info{color:var(--muted);font-size:12.5px;font-weight:700;font-variant-numeric:tabular-nums}

.act-card{background:var(--card);border:1px solid var(--border);border-radius:14px;overflow:hidden;transition:transform .24s cubic-bezier(.22,.8,.26,1),border-color .2s,box-shadow .22s;cursor:pointer;box-shadow:var(--surface-shadow)}
.act-card:hover{transform:translateY(-4px);border-color:rgba(229,9,20,.55);box-shadow:0 16px 32px rgba(0,0,0,.28)}
.light .act-card:hover{box-shadow:0 14px 26px rgba(15,20,35,.12)}
@media(prefers-reduced-motion:no-preference){
  .act-card.zoom-source{position:relative;z-index:100;pointer-events:none;transform:var(--zoom-target)!important;transition:transform .29s cubic-bezier(.22,.75,.25,1)!important;box-shadow:0 0 0 160vmax var(--bg)!important;border-color:transparent!important}
  .act-card.zoom-wide .poster-wrap{clip-path:inset(29.16% 0 round 6px);transition:clip-path .29s ease-out}
  .act-card.zoom-source .poster-wrap>:not(img),.act-card.zoom-source .card-body{opacity:0;transition:opacity .09s}
  .act-card.zoom-source .act-poster{view-transition-name:catalog-photo;transform:none}
  .catalog-zoom::view-transition-group(catalog-photo){animation-duration:.26s;animation-timing-function:cubic-bezier(.22,.75,.25,1)}
  .catalog-zoom::view-transition-image-pair(catalog-photo){overflow:hidden;border-radius:14px}
  .catalog-zoom::view-transition-old(catalog-photo),.catalog-zoom::view-transition-new(catalog-photo){height:100%;width:100%;object-fit:cover;animation-duration:.26s}
  .catalog-wait::view-transition-old(catalog-photo){animation:catalogHold 1.6s both;mix-blend-mode:normal}
  .catalog-wait::view-transition-new(catalog-photo){opacity:0;animation:none}
  @keyframes catalogHold{from,to{opacity:1}}
}
.act-card:active{transform:scale(0.97);transition:transform .1s}

.act-poster{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;transition:transform .38s cubic-bezier(.22,.7,.3,1)}
.act-card:hover .act-poster{transform:scale(1.05)}
.act-text-card:active{transform:scale(0.98);transition:transform .06s}
.act-card:active,.act-card.is-opening,.act-text-card:active,.act-text-card.is-opening{border-color:var(--accent)!important;box-shadow:0 0 0 2px var(--focus-ring)!important}
.act-card:active .act-name,.act-card.is-opening .act-name,.act-text-card:active .act-name,.act-text-card.is-opening .act-name{color:var(--accent)!important}
.back-pill-btn{display:inline-flex;align-items:center;gap:7px;background:var(--bg2);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:8px 14px;font-size:13px;font-weight:750;font-family:inherit;text-decoration:none;cursor:pointer;white-space:nowrap;transition:border-color .15s,color .15s,background-color .15s}
.back-pill-btn:hover{border-color:var(--accent);color:var(--accent);background:var(--bg3)}
.back-pill-btn:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.back-pill-btn:active,.back-pill-btn.is-backing{color:#fff!important;background:var(--accent)!important;border-color:var(--accent)!important}
.cat-cdd{position:relative;width:100%}
.cat-native-select{position:absolute;width:1px;height:1px;opacity:0;pointer-events:none;margin:0;padding:0}
.cat-cdd-btn{width:100%;display:flex;align-items:center;justify-content:space-between;gap:10px;background:var(--bg);color:var(--text);border:1px solid var(--border);border-radius:10px;padding:11px 13px;font:inherit;font-size:14px;font-weight:600;line-height:1.4;cursor:pointer;text-align:left;transition:border-color .16s,box-shadow .16s,background-color .16s}
.cat-cdd-btn:hover,.cat-cdd.open .cat-cdd-btn{border-color:var(--accent)}
.cat-cdd-btn:focus-visible,.cat-cdd.open .cat-cdd-btn{outline:none;border-color:var(--accent);box-shadow:0 0 0 3px var(--focus-ring)}
.cat-cdd-val{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cat-cdd-arrow{font-size:10px;color:var(--muted);transition:transform .2s ease,color .16s;flex-shrink:0}
.cat-cdd.open .cat-cdd-arrow{transform:rotate(180deg);color:var(--accent)}
.cat-cdd-menu{position:absolute;top:calc(100% + 6px);left:0;right:0;z-index:80;background:var(--bg2);border:1px solid var(--border);border-radius:12px;padding:5px;box-shadow:0 14px 36px rgba(0,0,0,.38);display:none}
.cat-cdd.open .cat-cdd-menu{display:block}
.cat-cdd-opt{width:100%;display:flex;align-items:center;justify-content:space-between;gap:10px;padding:9px 12px;border:0;border-radius:8px;background:transparent;color:var(--text);font:inherit;font-size:13px;font-weight:650;text-align:left;cursor:pointer;transition:background-color .12s,color .12s}
.cat-cdd-opt:hover,.cat-cdd-opt:focus-visible{outline:none;background:var(--bg3);color:var(--accent)}
.cat-cdd-opt.selected{background:var(--focus-ring);color:var(--text)}
.cat-cdd-dot{width:15px;height:15px;border-radius:50%;border:2px solid var(--border);flex-shrink:0;display:grid;place-items:center}
.cat-cdd-opt.selected .cat-cdd-dot{border-color:var(--accent)}
.cat-cdd-opt.selected .cat-cdd-dot::after{content:'';width:6px;height:6px;border-radius:50%;background:var(--accent)}
"""

CSS += THEME_TOKENS + WEB_SKIN + r'''
dialog.yx-panel{position:fixed;inset:0;margin:auto;width:min(390px,92vw);max-height:82vh;max-height:82dvh;overflow:auto;overscroll-behavior:contain;padding:22px;border:1px solid var(--border);border-radius:20px;background:var(--card);color:var(--text);box-shadow:0 24px 64px rgba(0,0,0,.42);text-align:left}
.yx-panel::backdrop{background:rgba(6,8,14,.58);backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
.yx-panel h2{font-size:18px;font-weight:800;letter-spacing:-.015em;margin:0 0 14px;border-inline-start:3px solid var(--accent);padding-left:10px;color:var(--text)}
.yx-panel p{font-size:13.5px;line-height:1.55;color:var(--muted);margin:0 0 20px;overflow-wrap:anywhere}
.yx-panel footer{display:flex;gap:10px;margin-top:4px}
.yx-panel button{flex:1;min-height:42px;border:1px solid var(--border);border-radius:11px;background:var(--bg3);color:var(--text);font:inherit;font-size:13.5px;font-weight:700;padding:10px 14px;cursor:pointer;transition:border-color .14s,background-color .14s}
.yx-panel button:hover:not(:disabled){border-color:var(--muted)}
.yx-panel button.yx-accept{background:var(--accent);color:#fff;border-color:transparent}
.yx-panel button.yx-accept:hover{background:var(--accent-hover)}
.yx-panel button:active{transform:scale(.98)}
.yx-panel .yx-option{display:flex;align-items:center;justify-content:space-between;width:100%;text-align:left;margin-bottom:8px;background:var(--bg2);gap:8px;overflow-wrap:anywhere}
.yx-panel .yx-option[aria-pressed=true]{border-color:var(--accent);background:var(--focus-ring)}
.yx-option[aria-pressed=true]::after{content:'✓';color:var(--accent);font-size:16px;font-weight:900}
.yx-option:disabled{opacity:.55;cursor:default}
.yx-panel button.yx-option[data-val]{border-left:3px solid var(--stripe)}
body:has(.yx-panel[open]){overflow:hidden}
'''

JS = """
(function(){if(localStorage.getItem('theme')==='light')document.documentElement.classList.add('light')})();
// One themed dialog for confirmation and single-choice controls.
function appDialog(title,message,action,select){
    if(document.querySelector('dialog.yx-panel'))return Promise.resolve(false);
    return new Promise(resolve=>{
        const panel=document.createElement('dialog');
        panel.className='yx-panel';
        panel.setAttribute('aria-labelledby','yx-title');
        panel.innerHTML='<h2 id="yx-title"></h2><footer><button type="button" autofocus>Cancel</button></footer>';
        panel.querySelector('h2').textContent=title;
        const footer=panel.querySelector('footer');
        footer.firstChild.onclick=()=>panel.close();
        let choice=null;
        function button(text,cls){
            const b=document.createElement('button');
            b.type='button';b.className=cls;b.textContent=text;return b;
        }
        if(select){
            for(const opt of select.options){
                if(opt.hidden)continue;
                const b=button(opt.label,'yx-option');
                b.disabled=opt.disabled;
                b.setAttribute('aria-pressed',String(opt.selected));
                b.dataset.val=opt.value;
                if(select.id==='rbViewFilter')b.dataset.view=opt.value;
                b.onclick=()=>{choice=opt;panel.close();};
                panel.insertBefore(b,footer);
            }
        }else{
            const desc=document.createElement('p');
            desc.id='yx-message';desc.textContent=message;
            panel.setAttribute('aria-describedby',desc.id);
            panel.insertBefore(desc,footer);
            const ok=button(action,'yx-accept');
            ok.onclick=()=>panel.close('yes');
            footer.append(ok);
        }
        panel.addEventListener('keydown',e=>e.stopPropagation());
        panel.addEventListener('close',()=>{
            panel.remove();
            if(choice&&select.isConnected&&!select.disabled&&choice.index>=0&&!choice.selected){
                select.selectedIndex=choice.index;
                for(const type of ['input','change'])select.dispatchEvent(new Event(type,{bubbles:true}));
            }
            resolve(panel.returnValue==='yes');
        },{once:true});
        document.body.append(panel);
        panel.showModal();
        if(select)(panel.querySelector('[aria-pressed=true]:enabled')||panel.querySelector('button:enabled')).focus();
    });
}
function appConfirm(action,message){return appDialog(action,message,action);}
function appChoiceEvent(e){
    const field=e.target;
    if(!(field instanceof HTMLSelectElement)||field.disabled||field.multiple||field.size>1||field.classList.contains('cat-native-select'))return;
    if(e.type==='keydown'&&!['Enter',' ','ArrowDown','ArrowUp'].includes(e.key))return;
    if(e.type==='mousedown'&&e.button!==0)return;
    e.preventDefault();
    if(e.type==='mousedown')return;
    field.focus();
    const label=field.getAttribute('aria-label')||field.labels?.[0]?.firstChild?.textContent?.trim()||'Choose an option';
    appDialog(label,null,null,field);
}
for(const type of ['mousedown','click','keydown'])document.addEventListener(type,appChoiceEvent,true);
function toggleThemeFixed(){var l=document.documentElement.classList.toggle('light');localStorage.setItem('theme',l?'light':'dark');}
var sidebarPreviousFocus=null,sidebarPreviousOverflow='';
function openSidebar(fromSwipe=false){
    var sidebar=document.getElementById('sidebar'),button=document.getElementById('navEdge');
    if(!sidebar||!button||sidebar.classList.contains('open'))return;
    sidebarPreviousFocus=document.activeElement;sidebarPreviousOverflow=document.body.style.overflow;
    document.body.style.overflow='hidden';sidebar.inert=false;sidebar.setAttribute('aria-hidden','false');
    button.setAttribute('aria-expanded','true');button.setAttribute('aria-label','Close navigation menu');
    sidebar.classList.add('open');button.classList.add('open');
    var firstLink=fromSwipe?sidebar:sidebar.querySelector('.sb-link');
    if(firstLink)firstLink.focus({preventScroll:true});
}
function toggleSidebar(){
    var sidebar=document.getElementById('sidebar');
    if(sidebar)sidebar.classList.contains('open')?closeSidebar():openSidebar();
}
function closeSidebar(){
    var sidebar=document.getElementById('sidebar'),button=document.getElementById('navEdge');
    if(!sidebar||!button||!sidebar.classList.contains('open'))return;
    sidebar.classList.remove('open');button.classList.remove('open');
    button.setAttribute('aria-expanded','false');button.setAttribute('aria-label','Open navigation menu');
    document.body.style.overflow=sidebarPreviousOverflow;
    if(sidebarPreviousFocus&&sidebarPreviousFocus.isConnected)sidebarPreviousFocus.focus({preventScroll:true});
    sidebar.inert=true;sidebar.setAttribute('aria-hidden','true');sidebarPreviousFocus=null;
}
document.addEventListener('keydown',function(event){
    var sidebar=document.getElementById('sidebar');
    if(!sidebar||!sidebar.classList.contains('open'))return;
    if(event.key==='Escape'){event.preventDefault();closeSidebar();return;}
    if(event.key!=='Tab')return;
    var button=document.getElementById('navEdge');
    var items=(button?[button]:[]).concat(Array.from(sidebar.querySelectorAll('a[href]')));
    if(!items.length){event.preventDefault();return;}
    var index=items.indexOf(document.activeElement);
    var next=index<0?(event.shiftKey?items.length-1:0):(index+(event.shiftKey?-1:1)+items.length)%items.length;
    event.preventDefault();items[next].focus();
});

document.addEventListener('DOMContentLoaded',function(){
    const drawer=document.getElementById('sidebar');
    if(!drawer)return;
    const shade=drawer.nextElementSibling;
    let pan=null;
    function finish(cancel){
        const state=pan;pan=null;
        document.removeEventListener('touchmove',moveDrawer);
        if(!state||!state.dragging)return;
        drawer.classList.remove('dragging');
        drawer.style.removeProperty('transform');
        shade.style.removeProperty('opacity');
        if(cancel||state.open!==drawer.classList.contains('open'))return;
        const travel=state.open?-state.dx:state.dx;
        if(travel>=Math.min(65,state.width*.24)||(travel>32&&performance.now()-state.start<230)){
            if(state.open)closeSidebar();else openSidebar(true);
        }
    }
    document.addEventListener('touchstart',function(e){
        if(pan)finish(true);
        if(e.touches.length!==1||e.defaultPrevented)return;
        const t=e.touches[0],open=drawer.classList.contains('open');
        if(!open){
            if(document.body.style.overflow==='hidden'||(innerWidth>768&&t.clientX>260))return;
            if(e.target.closest('input,textarea,select,video,button:not(#navEdge,.grp-title,.group-poster-trigger,.file-poster-trigger,.text-file-trigger),[contenteditable],dialog,[role=dialog],.inline-player-backdrop,.cdd-menu,.cropper-container'))return;
            for(let el=e.target;el&&el!==document.body;el=el.parentElement){
                if(el.scrollWidth>el.clientWidth&&/auto|scroll/.test(getComputedStyle(el).overflowX))return;
            }
        }
        document.addEventListener('touchmove',moveDrawer,{passive:false});
        pan={open,onShade:e.target===shade,x:t.clientX,y:t.clientY,start:performance.now(),width:drawer.offsetWidth,dragging:false};
    },{passive:true});
    function moveDrawer(e){
        if(!pan)return;
        if(e.touches.length!==1){finish(true);return;}
        // Some mobile browsers deliver non-cancelable moves after passive touchstart.
        // We can still track the gesture without blocking native scrolling.
        if(trackDrawer(e.touches[0])&&e.cancelable)e.preventDefault();
    }
    function trackDrawer(t){
        const dx=t.clientX-pan.x,dy=t.clientY-pan.y;
        if(!pan.dragging){
            if(Math.max(Math.abs(dx),Math.abs(dy))<(pan.onShade?16:9))return;
            if(Math.abs(dx)<Math.abs(dy)*1.2||(pan.open?dx>0:dx<0)){finish(true);return;}
            pan.dragging=true;drawer.classList.add('dragging');
        }
        pan.dx=dx;
        const progress=Math.min(1,Math.max(0,(pan.open?1:0)+dx/pan.width));
        drawer.style.transform='translateX('+((progress-1)*100)+'%)';
        shade.style.opacity=String(progress);
        return true;
    }
    document.addEventListener('touchend',function(e){
        if(!pan)return;
        // A quick flick may have only one move before the final coordinate.
        if(e.changedTouches.length)trackDrawer(e.changedTouches[0]);
        finish(false);
    },{passive:true});
    document.addEventListener('touchcancel',()=>finish(true),{passive:true});
    window.addEventListener('pagehide',()=>{finish(true);closeSidebar();});
});

async function fetchGroupPreview(id,signal){
    var r=await fetch('/api/group/preview?id='+encodeURIComponent(id),{cache:'no-store',signal:signal});
    var d={};try{d=await r.json();}catch(e){}
    if(!r.ok||d.error){var err=new Error(d.error||('HTTP '+r.status));err.status=r.status;throw err;}
    var g=d.group;
    if(!g||String(g.id)!==id||!(/^[0-9a-f]{64}$/).test(g.signature||''))throw new Error('Could not verify this group. Please try again.');
    return g;
}
function targetEscape(value){
    return String(value == null ? '' : value).replace(/[&<>"']/g,function(c){return '&#'+c.charCodeAt(0)+';';});
}
function targetPreviewHtml(g){
    var url=String(g.cover||''),safe=url.indexOf('/api/thumb?')===0||url.indexOf('/api/group/thumb?')===0;
    var image=safe?'<img src="'+targetEscape(url)+'" alt="Group thumbnail" onerror="this.hidden=true;this.parentElement.nextElementSibling.textContent=&quot;No image&quot;">':'';
    var kind=g.group_type==='series'?'Series / episodes':'Quality versions';
    return '<div class="target-preview"><div class="target-head"><div class="target-image-wrap">'+
        '<div class="target-image"><span aria-hidden="true">&#127916;</span>'+image+'</div><small>'+targetEscape(safe?(g.cover_label||'Preview'):'No image')+'</small></div>'+
        '<div class="target-meta"><span class="target-overline">Destination group</span><div class="target-name">'+targetEscape(g.name||'Untitled group')+'</div>'+
        '<div class="target-badges"><span class="target-badge id">GROUP #'+targetEscape(g.id)+'</span><span class="target-badge kind">'+targetEscape(kind)+'</span>'+
        '<span class="target-badge">'+targetEscape(g.count)+' files</span></div></div></div></div>';
}
var activeFid = '', activeCol = '', cropperInstance = null, fileSaveInProgress = false, fileImageReading = false;
var fileEditorSeq=0,fileEditorLoaded=false,fileGroupReady=false,fileEditorGroup='',fileEditorTarget=null,fileGroupSeq=0,fileGroupAbort=null;

var _thumbRetries = {};
function handleThumbError(fileId) {
    var img = document.getElementById('img-poster-' + fileId);
    var tries = _thumbRetries[fileId] || 0;
    
    
    
    if (img && tries < 8) {
        _thumbRetries[fileId] = tries + 1;
        var oldErr = document.getElementById('thumb-err-' + fileId);
        if (oldErr) oldErr.remove();
        img.style.opacity = '0';
        var col = 'primary';
        try { col = new URL(img.src, window.location.origin).searchParams.get('col') || 'primary'; } catch (e) {}
        setTimeout(function () {
            var current = document.getElementById('img-poster-' + fileId);
            if (current) current.src = freshThumbUrl(fileId, col);
        }, Math.min(15000, 2000 + tries * 2000));
        return;
    }
    if (img) { img.style.opacity = '0'; }
    var errBox = document.getElementById('thumb-err-' + fileId);
    if (!errBox) {
        var box = document.getElementById('poster-box-' + fileId);
        if (box) {
            var div = document.createElement('div');
            div.id = 'thumb-err-' + fileId;
            div.className = 'thumb-error';
            div.innerHTML = '<div style=\"position:absolute; inset:0; display:flex; flex-direction:column; align-items:center; justify-content:center; background:#1f1f1f; padding:10px;\"><span style=\"font-size:11px; color:var(--muted); text-align:center;\">Thumbnail failed to load</span></div>';
            box.appendChild(div);
        }
    }
}

function freshThumbUrl(fileId, col) {
    return '/api/thumb?file_id='+encodeURIComponent(fileId)+'&col='+encodeURIComponent(col||'primary')+'&v='+Date.now()+'-'+Math.random().toString(36).slice(2);
}
function openSavedResult(path){
    if(typeof path!=='string'||path[0]!=='/'||path[1]==='/')throw new Error('Saved, but could not open the result.');
    window.location.assign(path);
}
var _tt;
function showToast(m,t){
    t=t||'success';
    var x=document.getElementById('toast');
    if(!x){x=document.createElement('div');x.id='toast';x.className='toast';document.body.appendChild(x);}
    x.textContent=m;x.className='toast '+t+' show';
    clearTimeout(_tt);
    _tt=setTimeout(function(){x.classList.remove('show');},3000);
}

function setFileMenu(card,open){
    card.classList.toggle('admin-active',open);
    var trigger=card.querySelector('.file-poster-trigger')||card.querySelector('.text-file-trigger')||(card.matches('.text-file-trigger')?card:null);
    if(trigger)trigger.setAttribute('aria-expanded',open?'true':'false');
}
function setGroupMenu(card,open){
    card.classList.toggle('grp-active',open);
    card.querySelectorAll(':scope > .grp-master .group-poster-trigger,:scope > .grp-master .grp-textinfo[role=button],:scope > .grp-openhead[data-text-trigger]').forEach(function(b){b.setAttribute('aria-expanded',open?'true':'false');});
}
function toggleAdminBtns(card,e){
    if(e)e.stopPropagation();if(!card)return;
    var isActive=card.classList.contains('admin-active');
    document.querySelectorAll('.grp-card.grp-active').forEach(function(c){setGroupMenu(c,false);});
    document.querySelectorAll('.file-card.admin-active').forEach(function(c){setFileMenu(c,false);});
    if(!isActive)setFileMenu(card,true);
}
function textFileClick(card,e){
    if(e.target.closest('.fc-name,.text-admin-row'))return;
    toggleAdminBtns(card,e);
}
function textFileKey(card,e){
    if(e.target!==card||!(e.key==='Enter'||e.key===' '))return;
    e.preventDefault();e.stopPropagation();
    if(typeof selMode!=='undefined'&&selMode&&typeof toggleSel==='function')toggleSel(card);
    else toggleAdminBtns(card,e);
}

function posterTap(card,e){
    if(e)e.stopPropagation();if(!card)return;
    if(card.querySelector('.poster-admin')){toggleAdminBtns(card,e);return;}
    var was=card.classList.contains('group-peek');
    document.querySelectorAll('.file-card.group-peek').forEach(function(c){c.classList.remove('group-peek');});
    if(!was)card.classList.add('group-peek');
}
function sgWatch(fid){
    window.open('/setup_stream?file_id='+encodeURIComponent(fid||'')+'&mode=watch','_blank','noopener');
}
function sgEsc(x){return String(x==null?'':x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');}
function sgThumbUrl(it){
    return '/api/thumb?file_id='+encodeURIComponent(it.file_id||'')+'&col='+encodeURIComponent(it.thumb_col||'master')+'&v='+encodeURIComponent(it.thumb_revision||'0');
}
function sgBuildGroup(d){
    
    var g0=d.group||{},isSeries=(g0.type==='series')||!!(d.episodes&&d.episodes.length);
    var raws=[];
    if(d.episodes&&d.episodes.length){
        d.episodes.forEach(function(ep,ei){
            var key=String(ep.key||'').replace(/^episode:/,'');
            if(!/^(?:S[0-9]{2})?E[0-9]{2,3}$/.test(key))key='preview-'+ei;
            (ep.items||[]).forEach(function(it){
                raws.push({it:it,epKey:key,epLabel:ep.custom||ep.label||('E'+(ei+1)),pos:ei+1});
            });
        });
    }else{
        (d.items||[]).forEach(function(it,ii){raws.push({it:it,epLabel:'',pos:ii+1});});
    }
    var variants=raws.map(function(r){
        var it=r.it,fid=String(it.file_id||'');
        return {
            file_id:fid,
            name:it.name||'Untitled',
            size:it.size||'',
            duration:it.duration||'',
            res:it.label||it.res||'',
            raw_collection:it.thumb_col||'master',
            tg_thumb:sgThumbUrl(it),
            gid:String(g0.id||''),
            group_type:isSeries?'series':String(g0.type||'quality'),
            episode_detected_label:r.epKey||'',
            episode_custom_label:r.epLabel!==r.epKey?r.epLabel:'',
            episode_label:r.epLabel,
            episode_position:r.pos
        };
    });
    var chips=Object.create(null);
    if(isSeries){
        raws.forEach(function(r){if(r.epLabel)chips[r.epLabel]=(chips[r.epLabel]||0)+1;});
    }else{
        (d.items||[]).forEach(function(it){var l=it.label||'';if(l)chips[l]=(chips[l]||0)+1;});
    }
    var common='';
    if(variants.length&&variants.every(function(v){return v.duration&&v.duration===variants[0].duration;}))common=variants[0].duration;
    return {
        key:'sg-'+String(g0.id||'0'),
        gid:String(g0.id||''),
        num:g0.num,episode_meta:g0.episode_meta||{},
        name:g0.name||'',
        title:sgEsc(g0.name||('Group '+(g0.num||g0.id||''))),
        group_type:isSeries?'series':String(g0.type||'quality'),
        count:variants.length,
        episode_count:isSeries?(g0.episode_count||(d.episodes||[]).length||variants.length):null,
        chips:Object.keys(chips).map(function(l){return {label:l,count:chips[l]};}),
        duration:common,
        tg_thumb:variants.length?variants[0].tg_thumb:'',
        variants:variants,
        manual:false,
        read_only_group:true,
        truncated:!!g0.truncated
    };
}
function sgRow(it,epLabel,group){
    
    var mode=(typeof pMode!=='undefined'&&pMode)?pMode:'tg';
    var raw=String(it.file_id||'');
    var f={
        file_id:raw,
        name:it.name||'Untitled',
        size:it.size||'',
        duration:it.duration||'',
        res:it.label||it.res||'',
        tg_thumb:sgThumbUrl(it),
        raw_collection:it.thumb_col||'master',
        gid:(group&&group.id)||'',
        group_type:(group&&group.type)||'',
        episode_label:epLabel||''
    };
    var card=(typeof renderMediaFile==='function')
        ? renderMediaFile(f,mode,{nested:true,play:"sgWatch(this.closest('.file-card').dataset.fid)"})
        : '<div style="padding:12px;font-size:13px;font-weight:600">'+sgEsc(f.name)+'</div>';
    var fid=encodeURIComponent(raw);
    return '<div class="sgm-item">'+card+'<div class="sgm-actions">'+
        '<a class="sgm-watch" href="/setup_stream?file_id='+fid+'&mode=watch" target="_blank" rel="noopener">&#9654; Watch</a>'+
        '<a class="sgm-dl" href="/setup_stream?file_id='+fid+'&mode=download">&#11015; Download</a>'+
        '</div></div>';
}
var activeGroupPreview=null;
function closeGroupPreview(restoreFocus){
    var view=activeGroupPreview;
    if(!view)return;
    activeGroupPreview=null;
    view.controller.abort();
    clearTimeout(view.timer);
    if(view.panel){
        view.panel.querySelectorAll('[data-gk]').forEach(function(el){
            var key=el.dataset.gk;
            if(typeof openGroups!=='undefined')delete openGroups[key];
            if(typeof GROUP_DATA!=='undefined')delete GROUP_DATA[key];
        });
        view.panel.remove();
    }
    view.card.style.display=view.display;
    view.btn.textContent=view.label;
    view.btn.removeAttribute('aria-busy');
    view.btn.setAttribute('aria-expanded','false');
    var target=view.btn.offsetWidth?view.btn:view.card.querySelector('.fc-name');
    if(restoreFocus&&view.card.isConnected&&target)target.focus({preventScroll:true});
}
async function toggleShowGroup(btn,fid){
    var card=btn.closest('.file-card');
    if(!card||!card.isConnected||card.closest('.grp-card,.sg-inline'))return;
    var same=activeGroupPreview&&activeGroupPreview.card===card;
    closeGroupPreview(false);
    if(same)return;
    var view=activeGroupPreview={card:card,btn:btn,label:btn.textContent,display:card.style.display,controller:new AbortController()};
    btn.setAttribute('aria-busy','true');
    btn.textContent='Loading…';
    view.timer=setTimeout(function(){view.controller.abort();},10000);
    try{
        var response=await fetch('/api/file/switches?file_id='+encodeURIComponent(fid),{cache:'no-store',signal:view.controller.signal});
        if(!response.ok)throw Error('Group lookup failed');
        var d=await response.json();
        if(activeGroupPreview!==view)return;
        if(!card.isConnected){closeGroupPreview(false);return;}
        var g=d&&d.group?sgBuildGroup(d):null;
        if(!g||!g.variants.length){
            closeGroupPreview(false);showToast('This group is no longer available. Refresh the list.','error');return;
        }
        var panel=view.panel=document.createElement('div');
        panel.className='sg-inline';
        panel._closePreview=function(){closeGroupPreview(true);};
        if(typeof groupHtml==='function'&&typeof openGroups!=='undefined'&&typeof renderMediaFile==='function'){
            openGroups[g.key]=1;
            panel.innerHTML=groupHtml(g);
        }else{
            var rows=[];
            if(d.episodes&&d.episodes.length){
                d.episodes.forEach(function(ep){
                    (ep.items||[]).forEach(function(it){rows.push(sgRow(it,ep.label||ep.custom||'',d.group));});
                });
            }else{
                (d.items||[]).forEach(function(it){rows.push(sgRow(it,'',d.group));});
            }
            panel.innerHTML=rows.join('');
            var cb=document.createElement('button');
            cb.type='button';cb.className='sgm-close';cb.textContent='Close group';
            cb.onclick=panel._closePreview;panel.prepend(cb);
        }
        var focus=btn===document.activeElement;
        card.after(panel);
        card.style.display='none';
        btn.setAttribute('aria-expanded','true');
        btn.removeAttribute('aria-busy');
        if(typeof staggerCards==='function')staggerCards(panel);
        var head=panel.querySelector('.grp-open-title,.sgm-close');
        if(focus&&head)head.focus({preventScroll:true});
    }catch(err){
        if(activeGroupPreview!==view)return;
        closeGroupPreview(false);
        showToast('Could not load the group. Please try again.','error');
    }finally{
        clearTimeout(view.timer);
    }
}
document.addEventListener('click',function(){
    document.querySelectorAll('.file-card.admin-active').forEach(function(c){setFileMenu(c,false);});
    document.querySelectorAll('.file-card.group-peek').forEach(function(c){c.classList.remove('group-peek');});
});

async function deleteFile(fid,col){
    var copies=[col];
    try{
        var r=await fetch('/api/file_copies?file_id='+encodeURIComponent(fid));
        if(r.ok){var d=await r.json();if(d&&d.copies&&d.copies.length)copies=d.copies;}
    }catch(e){}
    deleteScopeModal(fid,col,copies);
}
function deleteScopeModal(fid,col,copies){
    var old=document.getElementById('deleteScopeModal');if(old)old.remove();
    var labels={primary:'Primary',cloud:'Cloud',archive:'Archive',master:'All'};
    var sources=['primary','cloud','archive'].filter(function(c){return copies.indexOf(c)>=0;});
    var opts=[{k:'all',t:'Delete from everywhere',d:'Every collection copy goes to the Recycle Bin.'}];
    if(copies.indexOf('master')>=0)opts.push({k:'master',t:'Hide from All only',d:'Hide from Search and groups; other collection copies stay safe.'});
    sources.forEach(function(c){opts.push({k:c,t:'From '+labels[c]+' only',d:'Move only this copy to the Recycle Bin.'});});
    if(sources.length)opts.push({k:'permanent',t:'Direct permanent delete',d:'Delete one selected collection copy without sending it to the Recycle Bin.'});
    var def=opts.some(function(o){return o.k===col;})?col:'all';
    var rows=opts.map(function(o){return '<label class="delete-choice"><input type="radio" name="delScope" value="'+o.k+'"'+(o.k===def?' checked':'')+'><span><b>'+o.t+'</b><small>'+o.d+'</small></span></label>';}).join('');
    var options=sources.map(function(c){return '<option value="'+c+'"'+(c===col?' selected':'')+'>'+labels[c]+'</option>';}).join('');
    var wrap=document.createElement('div');wrap.id='deleteScopeModal';wrap.className='delete-dialog';
    wrap.setAttribute('role','dialog');wrap.setAttribute('aria-modal','true');wrap.setAttribute('aria-labelledby','dsTitle');
    wrap.innerHTML='<div class="delete-dialog-card"><div id="dsChoose"><h2 id="dsTitle">Delete — from where?</h2><p>Choose what to delete. Permanent delete cannot be undone.</p>'+rows+
        '<div id="dsSourceWrap" hidden><label for="dsSource">Collection to permanently delete</label><select class="delete-select" id="dsSource">'+options+'</select></div></div>'+
        '<div id="dsConfirm" hidden><h2 id="dsConfirmTitle">Delete permanently?</h2><p id="dsWarning"></p><p>This removes the library record, not the original Telegram media.</p></div>'+
        '<div class="delete-dialog-actions"><button type="button" id="dsCancel">Cancel</button><button type="button" class="danger" id="dsGo">Continue</button></div></div>';
    var previous=document.activeElement,stage='choose',pending=false;
    document.body.appendChild(wrap);
    var go=wrap.querySelector('#dsGo'),cancel=wrap.querySelector('#dsCancel'),select=wrap.querySelector('#dsSource');
    function close(){if(pending)return;wrap.remove();document.removeEventListener('keydown',keyHandler);if(previous&&previous.isConnected)previous.focus();}
    function selected(){var p=wrap.querySelector('input[name=delScope]:checked');return p?p.value:'all';}
    function keyHandler(e){
        if(pending)return;
        if(e.key==='Escape'){e.preventDefault();if(stage==='confirm'){stage='choose';wrap.setAttribute('aria-labelledby','dsTitle');wrap.querySelector('#dsConfirm').hidden=true;wrap.querySelector('#dsChoose').hidden=false;go.textContent='Continue';cancel.textContent='Cancel';go.focus();}else close();}
        if(e.key==='Tab'){
            var focus=Array.from(wrap.querySelectorAll('input:not([disabled]),select:not([disabled]),button:not([disabled])')).filter(function(x){return x.offsetParent!==null;});
            var i=focus.indexOf(document.activeElement);if(focus.length&&((e.shiftKey&&i<=0)||(!e.shiftKey&&(i===focus.length-1||i<0)))){e.preventDefault();focus[e.shiftKey?focus.length-1:0].focus();}
        }
    }
    document.addEventListener('keydown',keyHandler);
    wrap.addEventListener('change',function(){wrap.querySelector('#dsSourceWrap').hidden=selected()!=='permanent';});
    wrap.addEventListener('click',function(e){if(e.target===wrap)close();});
    cancel.onclick=function(){if(stage==='confirm'){stage='choose';wrap.setAttribute('aria-labelledby','dsTitle');wrap.querySelector('#dsConfirm').hidden=true;wrap.querySelector('#dsChoose').hidden=false;go.textContent='Continue';cancel.textContent='Cancel';go.focus();}else close();};
    go.onclick=async function(){
        if(pending)return;
        var scope=selected(),permanent=scope==='permanent';
        if(permanent&&stage==='choose'){
            stage='confirm';wrap.setAttribute('aria-labelledby','dsConfirmTitle');wrap.querySelector('#dsChoose').hidden=true;wrap.querySelector('#dsConfirm').hidden=false;
            wrap.querySelector('#dsWarning').textContent='The active '+labels[select.value]+' copy will be permanently deleted without entering the Recycle Bin. Other collections and existing Recycle Bin entries stay safe.';
            go.textContent='Delete permanently';cancel.textContent='Back';cancel.focus();return;
        }
        if(permanent)scope=select.value;
        pending=true;go.disabled=true;cancel.disabled=true;
        try{
            var r=await fetch('/api/delete',{method:'POST',body:JSON.stringify({file_id:fid,scope:scope,permanent:permanent}),headers:{'Content-Type':'application/json'}});
            var res=await r.json();pending=false;close();
            if(res.success){showToast(permanent?'🗑️ '+labels[scope]+' copy permanently deleted':scope==='master'?'📚 Removed from All (other copies safe)':'♻️ File moved to Recycle Bin');refreshGridAfterEdit();}
            else{showToast(res.error||'Delete failed!','error');refreshGridAfterEdit();}
        }catch(e){pending=false;close();showToast('Delete failed. Check the library before retrying.','error');refreshGridAfterEdit();}
    };
    cancel.focus();
}

function setFileEditPreview(fid,col){
    var box=document.getElementById('emPreviewBox');box.style.display='flex';box.textContent='';
    var img=document.createElement('img');img.className='t-prev-img';img.alt='Current thumbnail';
    img.onerror=function(){box.textContent='No thumbnail available';};img.src=freshThumbUrl(fid,col);box.appendChild(img);
}
function editFile(fid, col, encName, encCaption){
    if(fileSaveInProgress)return;
    var currentName=decodeURIComponent(encName);
    var currentCaption=(encCaption&&encCaption!=='undefined')?decodeURIComponent(encCaption):'';
    activeFid=fid;activeCol=col;
    if(cropperInstance){cropperInstance.destroy();cropperInstance=null;}
    document.getElementById('emName').value=currentName;
    document.getElementById('emFile').value='';fileImageReading=false;
    document.getElementById('emImageHelp').textContent='Optional · Choose a new image and adjust its crop.';
    document.getElementById('cropContainer').style.display='none';
    var moveSelect=document.getElementById('emMoveCol');
    if(moveSelect){
        var isMaster=col==='master';
        Array.from(moveSelect.options).forEach(function(option){
            if(option.value==='master'){option.hidden=!isMaster;option.disabled=!isMaster;}
            else option.disabled=isMaster;
        });
        moveSelect.value=col;
        document.getElementById('emMoveColHelp').textContent=isMaster?'All is a catalog mirror, not a storage collection. Select Primary, Cloud or Archive in search to edit a specific copy.':'Choose where this file belongs.';
    }
    if(document.getElementById('emAddCaption'))document.getElementById('emAddCaption').value=currentCaption;
    setFileEditPreview(fid,col);
    document.getElementById('editCombinedModal').classList.add('open');
    document.querySelector('#editCombinedModal .file-editor-body').scrollTop=0;
    document.getElementById('emQuality').value='';
    document.getElementById('emGroupId').value='';
    fileEditorGroup='';fileGroupChanged();loadFileEditorDetails();
}

function closeCombinedModal(){
    if(fileSaveInProgress){showToast('Please wait for the save to finish.');return;}
    document.getElementById('editCombinedModal').classList.remove('open');
    ++fileEditorSeq;++fileGroupSeq;if(fileGroupAbort){fileGroupAbort.abort();fileGroupAbort=null;}
    if(cropperInstance){cropperInstance.destroy();cropperInstance=null;}
}

function fileEditorStatus(message,error){var el=document.getElementById('emEditorStatus');el.textContent=message;el.classList.toggle('error',!!error);}
async function loadFileEditorDetails(){
    var seq=++fileEditorSeq,fid=activeFid,col=activeCol;
    fileEditorLoaded=false;fileGroupReady=false;document.getElementById('emSaveBtn').disabled=true;
    document.getElementById('emGroupCheck').disabled=true;document.getElementById('emEditorRetry').hidden=true;
    fileEditorStatus('Loading current quality and group…',false);
    try{
        var r=await fetch('/api/file/editor?file_id='+encodeURIComponent(fid)+'&collection='+encodeURIComponent(col),{cache:'no-store'});
        var d=await r.json().catch(function(){return {};});if(!r.ok)throw new Error(d.error||'Could not load file details.');
        if(seq!==fileEditorSeq)return;
        fileEditorGroup=String(d.group_id||'');document.getElementById('emCurrentGroup').textContent=fileEditorGroup?'Current group: #'+fileEditorGroup:'Current group: None';
        document.getElementById('emQuality').value=d.quality_override||'';
        document.getElementById('emQualityHelp').textContent='Leave blank to use detected quality'+(d.detected_quality?' ('+d.detected_quality+')':'')+'.';
        fileEditorLoaded=true;fileGroupReady=true;document.getElementById('emSaveBtn').disabled=false;document.getElementById('emGroupCheck').disabled=false;
        fileEditorStatus('',false);
    }catch(e){if(seq!==fileEditorSeq)return;fileEditorStatus(e.message||'Could not load file details.',true);document.getElementById('emEditorRetry').hidden=false;}
}
function fileGroupStatus(message,error){var el=document.getElementById('emGroupStatus');el.textContent=message;el.classList.toggle('error',!!error);}
function fileGroupId(){return document.getElementById('emGroupId').value.trim().replace(/^#/,'').trim();}
function fileGroupChanged(){
    ++fileGroupSeq;if(fileGroupAbort){fileGroupAbort.abort();fileGroupAbort=null;}fileEditorTarget=null;
    document.getElementById('emGroupPreview').hidden=true;document.getElementById('emGroupConfirmWrap').hidden=true;
    document.getElementById('emGroupConfirm').checked=false;document.getElementById('emGroupMove').disabled=true;
    fileGroupStatus('Enter a destination ID and check the group before moving.',false);
}
async function checkFileGroup(){
    if(!fileEditorLoaded||!fileGroupReady||fileSaveInProgress)return;
    fileGroupChanged();var id=fileGroupId(),seq=fileGroupSeq;
    if(!/^[0-9]{1,64}$/.test(id)){fileGroupStatus('Enter a valid numeric group ID.',true);return;}
    if(id===fileEditorGroup){fileGroupStatus('This file is already in group #'+id+'.',true);return;}
    fileGroupStatus('Looking up group #'+id+'…',false);
    var controller=new AbortController();fileGroupAbort=controller;
    try{
        var d=await fetchGroupPreview(id,controller.signal);
        if(seq!==fileGroupSeq||fileGroupId()!==id)return;
        fileEditorTarget=d;
        var preview=document.getElementById('emGroupPreview');preview.innerHTML=targetPreviewHtml(d);
        preview.hidden=false;document.getElementById('emGroupConfirmWrap').hidden=false;
        fileGroupStatus('Review the destination before moving. If the old group has fewer than two files left, it will be dissolved.',false);
    }catch(e){if(e.name!=='AbortError'&&seq===fileGroupSeq)fileGroupStatus(e.message||'Could not load group.',true);}
    finally{if(fileGroupAbort===controller)fileGroupAbort=null;}
}
function fileGroupConfirmChanged(){document.getElementById('emGroupMove').disabled=!(fileEditorTarget&&fileGroupId()===fileEditorTarget.id&&document.getElementById('emGroupConfirm').checked&&!fileSaveInProgress);}
async function moveFileFromEditor(){
    var target=fileEditorTarget;if(fileSaveInProgress||!fileEditorLoaded||!target||fileGroupId()!==target.id||!document.getElementById('emGroupConfirm').checked)return;
    fileSaveInProgress=true;document.getElementById('emSaveBtn').disabled=true;document.getElementById('emGroupCheck').disabled=true;document.getElementById('emGroupMove').disabled=true;document.getElementById('emGroupId').disabled=true;document.getElementById('emGroupConfirm').disabled=true;
    try{
        var r=await fetch('/api/group/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({group_id:target.id,items:[{id:activeFid}],expected_target:target.signature})});
        var d=await r.json().catch(function(){return {};});if(!r.ok||!d.success)throw new Error(d.code==='target_changed'?'Destination changed. Check the group again.':(d.error||'Move failed.'));
        fileEditorGroup=String(d.group_id||target.id);document.getElementById('emCurrentGroup').textContent='Current group: #'+fileEditorGroup;
        document.getElementById('emGroupId').value='';fileGroupChanged();fileGroupStatus('Moved to group #'+fileEditorGroup+'. Other edits still need to be saved.',false);refreshGridAfterEdit();
    }catch(e){
        fileGroupChanged();fileGroupReady=false;refreshGridAfterEdit();
        try{
            var state=await fetch('/api/file/editor?file_id='+encodeURIComponent(activeFid)+'&collection='+encodeURIComponent(activeCol),{cache:'no-store'});
            var current=await state.json();if(!state.ok)throw new Error('Lookup failed');
            fileEditorGroup=String(current.group_id||'');document.getElementById('emCurrentGroup').textContent=fileEditorGroup?'Current group: #'+fileEditorGroup:'Current group: None';fileGroupReady=true;
            fileGroupStatus((e.message||'Move failed.')+' Check the latest group before retrying.',true);
        }catch(syncError){fileGroupStatus((e.message||'Move failed.')+' Could not refresh the file’s group; close and reopen this editor before trying another move.',true);}
    }
    finally{fileSaveInProgress=false;document.getElementById('emSaveBtn').disabled=false;document.getElementById('emGroupCheck').disabled=!fileGroupReady;document.getElementById('emGroupId').disabled=false;document.getElementById('emGroupConfirm').disabled=false;}
}



function createThumbCropper(img){
    var lib=window.Cropper;
    if(!lib||typeof lib.Cropper!=='function'||!lib.DEFAULT_TEMPLATE)return null;
    var template=lib.DEFAULT_TEMPLATE.replace('initial-coverage="0.5" movable resizable',
        'aspect-ratio="1.7777777777777777" movable resizable keyboard');
    var cropper=new lib.Cropper(img,{template:template});
    var selection=cropper.getCropperSelection(),image=cropper.getCropperImage(),canvas=cropper.getCropperCanvas();
    if(!selection||!image||!canvas){cropper.destroy();throw new Error('Could not initialize crop tool.');}
    function contains(rect,sel){return sel.x>=rect.x-1&&sel.y>=rect.y-1&&sel.x+sel.width<=rect.x+rect.width+1&&sel.y+sel.height<=rect.y+rect.height+1;}
    
    
    cropper.thumbReady=image.$ready().then(function(){return new Promise(function(resolve){requestAnimationFrame(resolve);});}).then(function(){
        if(!canvas.isConnected)return;
        var ir=image.getBoundingClientRect(),cr=canvas.getBoundingClientRect();
        var width=Math.min(ir.width,ir.height*16/9,cr.width,cr.height*16/9)*0.8,height=width*9/16;
        if(width<1||height<1)throw new Error('The image is not ready to crop. Please try again.');
        selection.$change(ir.left-cr.left+(ir.width-width)/2,ir.top-cr.top+(ir.height-height)/2,width,height);
        selection.addEventListener('change',function(e){
            var r=image.getBoundingClientRect(),c=canvas.getBoundingClientRect();
            if(!contains({x:r.left-c.left,y:r.top-c.top,width:r.width,height:r.height},e.detail))e.preventDefault();
        });
        image.addEventListener('change',function(e){
            if(selection.width&&selection.height&&!contains(e.detail,selection))e.preventDefault();
        });
    });
    
    cropper.thumbReady.catch(function(){});
    return cropper;
}
async function exportThumbCrop(cropper){
    var selection=cropper.getCropperSelection(),image=cropper.getCropperImage();
    if(!selection||!image)throw new Error('The image is not ready to crop. Please try again.');
    await cropper.thumbReady;
    if(!selection.width||!selection.height)throw new Error('The image is not ready to crop. Please try again.');
    var canvas=await selection.$toCanvas({width:1280,height:720});
    if(!canvas)throw new Error('Could not prepare the thumbnail.');
    
    
    var output=document.createElement('canvas');output.width=1280;output.height=720;
    output.getContext('2d').drawImage(canvas,0,0,1280,720);
    var blob=await new Promise(function(resolve){output.toBlob(resolve,'image/jpeg',0.9);});
    if(!blob)throw new Error('Could not prepare the thumbnail.');
    return blob;
}
function handleLocalPreview(input){
    if(!input.files||!input.files[0])return;
    var selected=input.files[0],reader=new FileReader();fileImageReading=true;
    document.getElementById('emImageHelp').textContent='Selected: '+selected.name;
    reader.onload=function(e){
        if(!input.files||input.files[0]!==selected||!document.getElementById('editCombinedModal').classList.contains('open'))return;
        fileImageReading=false;
        if(cropperInstance){cropperInstance.destroy();cropperInstance=null;}
        var img=document.createElement('img');img.id='cropImage';img.alt='Selected thumbnail';img.style.maxWidth='100%';img.src=e.target.result;
        if(window.Cropper&&typeof window.Cropper.Cropper==='function'){
            document.getElementById('emPreviewBox').style.display='none';
            var cropWrap=document.getElementById('cropContainer');cropWrap.style.display='block';cropWrap.replaceChildren(img);
            cropperInstance=createThumbCropper(img);
        }else{
            var box=document.getElementById('emPreviewBox');box.style.display='flex';box.replaceChildren(img);
            showToast('Crop tool unavailable; the original image will be uploaded.');
        }
    };
    reader.onerror=function(){if(input.files&&input.files[0]===selected){fileImageReading=false;input.value='';showToast('Could not read the selected image.','error');}};
    reader.readAsDataURL(selected);
}

async function saveAllChanges(){
    if(fileSaveInProgress||!fileEditorLoaded)return;
    if(fileImageReading){showToast('Please wait for the image to load.','error');return;}
    var fid=activeFid,col=activeCol,newName=document.getElementById('emName').value.trim();
    var caption=document.getElementById('emAddCaption').value.trim(),moveCol=document.getElementById('emMoveCol').value;
    if(!newName){showToast('File name cannot be empty!','error');return;}
    var btn=document.getElementById('emSaveBtn'),fileInput=document.getElementById('emFile');
    var thumbUpdated=false,writeAttempted=false,finished=false,moved=false;
    async function saveMetadata(){
        var payload={file_id:fid,collection:col,new_name:newName,add_caption:caption,target_collection:moveCol,quality_override:document.getElementById('emQuality').value.trim()};
        writeAttempted=true;
        var r=await fetch('/api/edit_name',{method:'POST',body:JSON.stringify(payload),headers:{'Content-Type':'application/json'}});
        var res=await r.json().catch(function(){return {};});
        if(!r.ok||!res.success)throw new Error(res.error||'Metadata update failed.');
    }
    fileSaveInProgress=true;btn.disabled=true;btn.textContent='Saving…';
    try{
        // A move collision must be rejected before an optional thumbnail upload
        // can update other copies. After a successful move, retries use its new source.
        if(moveCol!==col){await saveMetadata();moved=true;col=moveCol;activeCol=moveCol;}
        if(fileInput.files&&fileInput.files[0]){
            var blob=fileInput.files[0];
            if(cropperInstance){
                blob=await exportThumbCrop(cropperInstance);
            }
            var fd=new FormData();fd.append('file_id',fid);fd.append('collection',col);fd.append('image',blob,'poster.jpg');
            writeAttempted=true;
            var upRes=await fetch('/api/upload_thumb',{method:'POST',body:fd});
            var upData=await upRes.json().catch(function(){return {};});
            if(upData.success||upData.partial){
                thumbUpdated=true;
                if(cropperInstance){cropperInstance.destroy();cropperInstance=null;}
                fileInput.value='';document.getElementById('emImageHelp').textContent='Optional · Choose a new image and adjust its crop.';document.getElementById('cropContainer').style.display='none';setFileEditPreview(fid,col);
            }
            if(!upRes.ok||!upData.success)throw new Error(upData.error||'Thumbnail upload failed.');
        }
        if(!moved)await saveMetadata();
        finished=true;fileSaveInProgress=false;closeCombinedModal();
        showToast('✨ File updated successfully!');
    }catch(e){
        showToast((moved?'File moved, but thumbnail update failed: ':thumbUpdated?'Thumbnail saved, but other changes failed: ':'')+(e.message||'Network error. Please retry.'),'error');
    }finally{
        fileSaveInProgress=false;btn.disabled=false;btn.textContent='Save Changes';
        
        
        if(writeAttempted||finished)refreshGridAfterEdit();
    }
}

var libraryChangeKey='yourx:library-change';
function readLibraryChange(){
    try{return localStorage.getItem(libraryChangeKey);}catch(_){return null;}
}
var seenLibraryChange=readLibraryChange();
function checkLibraryChange(){
    if(document.hidden||typeof doSearch!=='function'||!document.getElementById('results'))return;
    var current=readLibraryChange();
    if(!current||current===seenLibraryChange)return;
    seenLibraryChange=current;
    reloadEditedGrid();
}
window.addEventListener('storage',function(e){if(e.key===libraryChangeKey)checkLibraryChange();});
window.addEventListener('pageshow',checkLibraryChange);
document.addEventListener('visibilitychange',checkLibraryChange);
function refreshGridAfterEdit() {
    try{
        seenLibraryChange=Date.now()+'-'+Math.random();
        localStorage.setItem(libraryChangeKey,seenLibraryChange);
    }catch(_){}
    return reloadEditedGrid();
}
function reloadEditedGrid() {
    if(activeGroupPreview)closeGroupPreview(false);
    if(typeof window.recycleRefreshAfterEdit==='function')return window.recycleRefreshAfterEdit();
    if(typeof doSearch==='function')return doSearch(curOff,true,true);
    if(typeof triggerActorSearchAjax==='function')return triggerActorSearchAjax(true);
    window.location.reload();
}
function resetCatalogZoom(){
    document.querySelectorAll('.zoom-source').forEach(function(card){
        if(card.getAnimations)card.getAnimations().forEach(function(a){a.cancel();});
        card.classList.remove('zoom-source','zoom-wide','is-opening');
        card.style.removeProperty('--zoom-target');
    });
}
function beginCatalogZoom(card,url){
    var photo=card.querySelector('.act-poster');
    if(!photo||!photo.naturalWidth||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    var rect=photo.parentElement.getBoundingClientRect();
    if(!rect.width||!rect.height)return;
    resetCatalogZoom();
    var wide=url.startsWith('/post/');
    var width=wide?Math.min(innerWidth-24,1052):innerWidth<=767?innerWidth-58:240;
    var height=wide?width*9/16:width*4/3;
    var top=(document.querySelector('.topbar')?.getBoundingClientRect().bottom||64)+(wide?8:150);
    var x=innerWidth/2,y=top+height/2;
    if(innerWidth>767&&!wide)x=Math.max(0,(innerWidth-1200)/2)+165;
    var scale=width/rect.width;
    if(wide)card.classList.add('zoom-wide');
    var box=card.getBoundingClientRect();
    scale*=box.width/card.offsetWidth;
    var tx=x-box.left-box.width/2-(rect.left+rect.width/2-box.left-box.width/2)*scale;
    var ty=y-box.top-box.height/2-(rect.top+rect.height/2-box.top-box.height/2)*scale;
    card.style.setProperty('--zoom-target','translate('+tx+'px,'+ty+'px) scale('+scale+')');
    card.classList.add('zoom-source');
    clearTimeout(window.catalogZoomTimeout);
    window.catalogZoomTimeout=setTimeout(resetCatalogZoom,4000);
    try{sessionStorage.setItem('catalogZoom',JSON.stringify({path:url,time:Date.now()}));}catch(_){}
}
function finishCatalogZoom(transition){
    var start;
    try{
        start=JSON.parse(sessionStorage.getItem('catalogZoom'));
        sessionStorage.removeItem('catalogZoom');
    }catch(_){}
    var photo=document.querySelector('#actorMasterAvatarImage,.post-art img');
    if(!photo||!start||start.path!==location.pathname||Date.now()-start.time>5000||
       matchMedia('(prefers-reduced-motion: reduce)').matches){
        if(transition)transition.skipTransition();
        return;
    }
    var root=document.documentElement,overview=photo.closest('#tab-info');
    if(overview){
        overview.style.animation='none';
        var tabs=document.querySelector('.actor-tab-bar');
        if(tabs)tabs.addEventListener('click',function(){overview.style.removeProperty('animation');},{once:true});
    }
    // The list already animated. Never start another zoom on image load.
    if(!transition)return;
    root.classList.add('catalog-zoom');
    photo.style.viewTransitionName='catalog-photo';
    function reveal(){root.classList.remove('catalog-wait');}
    if(!photo.complete){
        root.classList.add('catalog-wait');
        photo.decode().then(reveal,reveal);
    }
    function cleanup(){
        reveal();
        root.classList.remove('catalog-zoom');
        photo.style.removeProperty('view-transition-name');
    }
    transition.finished.then(cleanup,cleanup);
}
window.addEventListener('pagereveal',function(e){finishCatalogZoom(e.viewTransition);});
if(!('onpagereveal' in window))document.addEventListener('DOMContentLoaded',function(){finishCatalogZoom(null);});
function openCatalogCard(el,url,ev){
    if(!url)return;
    if(ev&&(ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey||ev.button===1)){
        window.open(url,'_blank','noopener');return;
    }
    if(el){
        try{beginCatalogZoom(el,url);}catch(_){}
        el.classList.add('is-opening');
    }
    window.location.href=url;
}
function openBackNav(el,ev){
    if(!el)return true;
    var url=el.getAttribute('href');
    if(!url)return true;
    if(ev&&(ev.metaKey||ev.ctrlKey||ev.shiftKey||ev.altKey||ev.button===1))return true;
    el.classList.add('is-backing');
    return true;
}
window.addEventListener('pageshow',function(){
    resetCatalogZoom();
    document.querySelectorAll('.act-card.is-opening,.act-text-card.is-opening').forEach(function(c){
        c.classList.remove('is-opening');delete c.dataset.opening;
    });
    document.querySelectorAll('.back-pill-btn.is-backing').forEach(function(b){
        b.classList.remove('is-backing');delete b.dataset.backing;
    });
});
function initCategoryPickers(root){
    var scope=root||document;
    scope.querySelectorAll('[data-cat-picker]').forEach(function(wrap){
        if(wrap.dataset.catReady==='1')return;
        wrap.dataset.catReady='1';
        var sel=wrap.querySelector('select.cat-native-select'),btn=wrap.querySelector('.cat-cdd-btn'),
            valEl=wrap.querySelector('.cat-cdd-val'),menu=wrap.querySelector('.cat-cdd-menu');
        if(!sel||!btn||!valEl||!menu)return;
        function sync(){
            var cur=sel.value,curText='';
            Array.prototype.forEach.call(sel.options,function(o){if(o.value===cur)curText=o.textContent;});
            valEl.textContent=curText||cur;
            menu.querySelectorAll('.cat-cdd-opt').forEach(function(opt){
                var active=opt.dataset.val===cur;
                opt.classList.toggle('selected',active);
                opt.setAttribute('aria-selected',active?'true':'false');
            });
        }
        function closeMenu(){wrap.classList.remove('open');btn.setAttribute('aria-expanded','false');}
        btn.addEventListener('click',function(e){
            e.preventDefault();e.stopPropagation();
            var willOpen=!wrap.classList.contains('open');
            document.querySelectorAll('[data-cat-picker].open').forEach(function(other){
                other.classList.remove('open');
                var ob=other.querySelector('.cat-cdd-btn');if(ob)ob.setAttribute('aria-expanded','false');
            });
            if(willOpen){wrap.classList.add('open');btn.setAttribute('aria-expanded','true');}
        });
        menu.addEventListener('click',function(e){
            var opt=e.target.closest('.cat-cdd-opt');
            if(!opt)return;
            e.preventDefault();e.stopPropagation();
            sel.value=opt.dataset.val;
            sel.dispatchEvent(new Event('change',{bubbles:true}));
            sync();closeMenu();
            if(e.detail===0)btn.focus();
        });
        sel.addEventListener('change',sync);
        wrap.addEventListener('keydown',function(e){
            if(e.key==='Escape'&&wrap.classList.contains('open')){e.stopPropagation();closeMenu();btn.focus();}
        });
        sync();
    });
}
if(!window._catPickerDocBound){
    window._catPickerDocBound=true;
    document.addEventListener('click',function(e){
        if(!e.target.closest('[data-cat-picker]')){
            document.querySelectorAll('[data-cat-picker].open').forEach(function(w){
                w.classList.remove('open');
                var b=w.querySelector('.cat-cdd-btn');if(b)b.setAttribute('aria-expanded','false');
            });
        }
    });
    document.addEventListener('DOMContentLoaded',function(){initCategoryPickers(document);});
}
"""

def _h(html):
    res = web.Response(text=html.encode('utf-8','replace').decode('utf-8'), content_type='text/html', charset='utf-8')
    res.enable_compression()
    return res


def render_category_picker(options, selected_value="", field_class="profile-field", *, required=True):
    esc = lambda value: html.escape(str(value or ""), quote=True)
    items = list(options)
    selected = str(selected_value or "")
    if selected and all(val != selected for val, _ in items):
        items.insert(0, (selected, selected))
    if not selected and items:
        selected = items[0][0]
    selected_label = next((lbl for val, lbl in items if val == selected), selected)
    select_opts = ''.join(
        f'<option value="{esc(val)}"{" selected" if val == selected else ""}>{esc(lbl)}</option>'
        for val, lbl in items
    )
    menu_opts = ''.join(
        f'<button type="button" class="cat-cdd-opt{" selected" if val == selected else ""}" data-val="{esc(val)}" role="option" aria-selected="{"true" if val == selected else "false"}">'
        f'<span>{esc(lbl)}</span><span class="cat-cdd-dot" aria-hidden="true"></span></button>'
        for val, lbl in items
    )
    return (
        f'<div class="{esc(field_class)}"><span>Category</span>'
        '<div class="cat-cdd" data-cat-picker>'
        f'<select name="category" class="cat-native-select" aria-hidden="true" tabindex="-1"{" required" if required else ""}>{select_opts}</select>'
        '<button type="button" class="cat-cdd-btn" aria-haspopup="listbox" aria-expanded="false">'
        f'<span class="cat-cdd-val">{esc(selected_label)}</span>'
        '<span class="cat-cdd-arrow" aria-hidden="true">&#9660;</span>'
        '</button>'
        f'<div class="cat-cdd-menu" role="listbox">{menu_opts}</div>'
        '</div></div>'
    )

async def get_auth(req):
    return await _session_auth(req.cookies.get('user_session'))


async def get_media_auth(req):
    return await _session_auth(req.cookies.get('admin_media'), 'media:')


async def _session_auth(token, prefix=''):
    if not token or ':' in token:
        return None, None
    s_user = prefix + token
    session = temp.USER_SESSIONS.get(s_user)
    if not session:
        try:
            session = await web_db.get_session(s_user)
            if session:
                temp.USER_SESSIONS[s_user] = session
        except Exception:
            session = None
    if not session or session['expiry'] <= time.time():
        temp.USER_SESSIONS.pop(s_user, None)
        return None, None
    tg_id = int(session['tg_id'])
    if is_bot_admin(tg_id, ADMINS) and tg_id not in temp.BANNED_USERS:
        return 'admin', tg_id
    return None, None

def _nav_icon(path):
    return f'<svg class="sb-icon" aria-hidden="true" viewBox="0 0 24 24"><path d="{path}"/></svg>'


NAV_MENU = (
    ("dash", "/dashboard", "M3 10l9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1Z", "Home"),
    ("posts", "/posts", "M5 3h14v16a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7h2m0-4v16m4-11h6m-6 4h6m-6 4h4", "Posts"),
    ("playlists", "/playlists", "M3 5h18M3 10h11M3 15h7m5-2 7 4-7 4Z", "Playlists"),
    ("actors", "/actors", "M15 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM3 21v-1a6 5 0 0 1 6-5h4a6 5 0 0 1 6 5v1M18 5a4 4 0 0 1 0 7m2 4q2 1 2 4", "Actors"),
    ("stats", "/stats", "M4 20V10m8 10V4m8 16v-7", "Database Stats"),
    ("recycle", "/admin/recycle", "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15m-9 4v7m4-7v7", "Recycle Bin"),
    ("profile", "/profile", "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM6 18.5q6-7 12 0", "Profile Settings"),
)

CSS += r'''
/* Editor Studio — Editorial Surface System (Dark default + Light override) */
:is(main.profile-studio,main.post-studio,#grpModal,#editCombinedModal,#actorEditModal,#mergeModal){
 --st-surface:#14161c;
 --st-surface-elev:#1b1e27;
 --st-well:#0e1015;
 --st-ink:#f3f4f6;
 --st-ink-soft:#a2a9b8;
 --st-line:rgba(255,255,255,.09);
 --st-line-strong:rgba(255,255,255,.16);
 --st-sheen:inset 0 1px 0 rgba(255,255,255,.06);
 --st-shadow:0 22px 60px rgba(0,0,0,.55),0 2px 8px rgba(0,0,0,.3);
 --st-card-shadow:0 10px 28px rgba(0,0,0,.28);
 --st-accent:#e6223e;
 --st-accent-hi:#f23853;
 --st-accent-lo:#bd122d;
 --st-accent-soft:rgba(230,34,62,.14);
 --st-accent-ring:rgba(230,34,62,.24);
 --st-badge-bg:rgba(255,255,255,.07);
 --st-badge-ink:#e5e7eb;
 --st-pill-track:rgba(255,255,255,.06);
 --st-pill-active:#232733;
 --st-ghost-bg:rgba(255,255,255,.05);
 --st-ghost-hover:rgba(255,255,255,.1);
 --st-danger-bg:rgba(230,34,62,.12);
 --st-danger-ink:#ff8a99;
 --st-r-card:22px;
 --st-r-ctrl:13px;
}
:is(html.light,body.light) :is(main.profile-studio,main.post-studio,#grpModal,#editCombinedModal,#actorEditModal,#mergeModal){
 --st-surface:#ffffff;
 --st-surface-elev:#f9fafb;
 --st-well:#f3f4f6;
 --st-ink:#111318;
 --st-ink-soft:#5f6673;
 --st-line:rgba(15,18,24,.08);
 --st-line-strong:rgba(15,18,24,.15);
 --st-sheen:inset 0 1px 0 rgba(255,255,255,.85);
 --st-shadow:0 24px 64px rgba(15,18,24,.18),0 2px 10px rgba(15,18,24,.06);
 --st-card-shadow:0 2px 10px rgba(15,18,24,.04),0 1px 2px rgba(15,18,24,.03);
 --st-accent:#dc1736;
 --st-accent-hi:#ec2645;
 --st-accent-lo:#b8102a;
 --st-accent-soft:rgba(220,23,54,.08);
 --st-accent-ring:rgba(220,23,54,.17);
 --st-badge-bg:#f0f2f5;
 --st-badge-ink:#1e232c;
 --st-pill-track:#eef0f3;
 --st-pill-active:#ffffff;
 --st-ghost-bg:#f4f5f7;
 --st-ghost-hover:#e8eaee;
 --st-danger-bg:rgba(220,23,54,.08);
 --st-danger-ink:#b9132c;
}
:is(html.light,body.light):has(main.post-studio,main.profile-studio){background:#f1f2f5}
:is(html:not(.light) body:not(.light)):has(main.post-studio,main.profile-studio){background:#0b0c10}

.editor-symbol{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.85;stroke-linejoin:round;stroke-linecap:round;flex:none}

/* Page studio headers */
main:is(.post-studio,.profile-studio){max-width:960px;padding:24px 18px 68px}
main.profile-studio{max-width:760px}
main:is(.post-studio,.profile-studio) :is(.post-studio-header,.profile-studio-head){display:flex;align-items:center;gap:14px;margin:0 0 22px}
main:is(.post-studio,.profile-studio) header .back-pill-btn{
 display:inline-flex;align-items:center;justify-content:center;gap:5px;
 width:auto;min-width:0;height:38px;padding:0 15px;border-radius:999px;
 background:var(--st-surface);border:1px solid var(--st-line);color:var(--st-ink);
 font-size:13px;font-weight:700;letter-spacing:-.01em;flex:none;
 box-shadow:var(--st-card-shadow);text-decoration:none;
 transition:background .16s ease,border-color .16s ease,transform .16s ease;
}
main:is(.post-studio,.profile-studio) header .back-pill-btn:hover{background:var(--st-ghost-hover);border-color:var(--st-line-strong);transform:translateX(-2px)}
main:is(.post-studio,.profile-studio) header h1,#grpModal .gm-title,#editCombinedModal #fileEditorTitle,#actorEditModal .em-title{
 font-size:clamp(22px,3vw,28px);line-height:1.15;margin:0;color:var(--st-ink);
 letter-spacing:-.035em;font-weight:800;
}

/* Studio cards */
main:is(.post-studio,.profile-studio) :is(.post-section,.profile-section,.post-summary){
 border-radius:var(--st-r-card);border:1px solid var(--st-line);background:var(--st-surface);
 padding:clamp(18px,2.4vw,26px);box-shadow:var(--st-sheen),var(--st-card-shadow);
 margin-bottom:16px;
}
main.post-studio .post-section:first-child{background:var(--st-surface);border:1px solid var(--st-line)}
main.post-studio .post-section-heading,main.profile-studio .profile-section-head,#editCombinedModal .file-editor-section-head{
 display:flex;align-items:center;gap:12px;margin:0 0 18px;padding-bottom:13px;border-bottom:1px solid var(--st-line);
}
main.post-studio .post-section-heading h2,main.profile-studio .profile-section-head h2,#editCombinedModal .file-editor-section-head h3{
 margin:0;font-size:15.5px;font-weight:750;letter-spacing:-.02em;line-height:1.28;color:var(--st-ink);
}
main.post-studio .post-section-heading p,main.profile-studio .profile-section-head p,#editCombinedModal .file-editor-section-head p{
 margin:2px 0 0;font-size:12px;color:var(--st-ink-soft);line-height:1.4;
}

/* Monochrome-ink icon medallions */
main.post-studio .post-step,main.profile-studio .profile-section-head>span,#editCombinedModal .file-editor-number,#grpModal .gm-symbol,#editCombinedModal .file-symbol{
 display:grid;place-items:center;flex:none;width:34px;height:34px;border-radius:11px;
 background:var(--st-badge-bg);color:var(--st-badge-ink);border:1px solid var(--st-line);
 box-shadow:var(--st-sheen);
}
#grpModal .gm-symbol,#editCombinedModal .file-symbol{
 width:42px;height:42px;border-radius:14px;background:var(--st-accent-soft);color:var(--st-accent);
 border-color:color-mix(in srgb,var(--st-accent) 22%,transparent);
}

/* Labels & inputs */
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal,#actorEditModal) :is(.post-field,.profile-field,.file-editor-field,.gm-label){
 font-size:12px;font-weight:650;color:var(--st-ink-soft);letter-spacing:.012em;
}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal,#actorEditModal) :is(.post-field,.profile-field,.file-editor-field)>span:first-child{color:var(--st-ink-soft)}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal,#actorEditModal) :is(.post-input,.em-input,.gm-input,.gm-episode-input,.cat-cdd-btn){
 font-family:inherit;font-size:14px;font-weight:500;min-height:46px;padding:11px 14px;
 border:1px solid var(--st-line);border-radius:var(--st-r-ctrl);
 background:var(--st-well);color:var(--st-ink);max-width:100%;
 transition:border-color .16s ease,background-color .16s ease,box-shadow .16s ease;
}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal,#actorEditModal) :is(.post-input,.em-input,.gm-input,.gm-episode-input,.cat-cdd-btn):hover{
 border-color:var(--st-line-strong);
}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal,#actorEditModal) :is(.post-input,.em-input,.gm-input,.gm-episode-input):focus,
:is(main.post-studio,main.profile-studio,#actorEditModal) .cat-cdd.open .cat-cdd-btn,
:is(main.post-studio,main.profile-studio,#actorEditModal) .cat-cdd-btn:focus-visible{
 outline:0;border-color:var(--st-accent);background:var(--st-surface);box-shadow:0 0 0 3.5px var(--st-accent-ring);
}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal,#actorEditModal) :is(.post-input,.em-input,.gm-input,.gm-episode-input)::placeholder{
 color:var(--st-ink-soft);opacity:.68;font-weight:400;
}
:is(main.post-studio,main.profile-studio,#editCombinedModal,#grpModal,#actorEditModal) :is(.post-hint,.profile-help,.file-editor-help,.file-editor-field small,.gm-note){
 color:var(--st-ink-soft);font-size:11.5px;line-height:1.45;font-weight:400;
}
:is(main.post-studio,main.profile-studio,#actorEditModal) .cat-cdd-menu{
 border-radius:14px;border:1px solid var(--st-line-strong);background:var(--st-surface);box-shadow:var(--st-shadow);
}

/* Primary & secondary buttons */
main.post-studio #postGroupBrowse,
main.post-studio .post-submit,
#grpModal #gmSave,
#editCombinedModal #emSaveBtn,
main.profile-studio .em-save-btn,
#actorEditModal .em-save-btn{
 background:linear-gradient(180deg,var(--st-accent-hi) 0%,var(--st-accent) 45%,var(--st-accent-lo) 100%);
 color:#fff;border:0;border-radius:var(--st-r-ctrl);font-family:inherit;font-size:13.5px;font-weight:700;
 letter-spacing:-.01em;min-height:44px;padding:11px 20px;cursor:pointer;
 box-shadow:inset 0 1px 0 rgba(255,255,255,.22),0 6px 16px color-mix(in srgb,var(--st-accent) 30%,transparent);
 transition:filter .15s ease,transform .12s ease,box-shadow .15s ease;
}
main.post-studio #postGroupBrowse:hover,
main.post-studio .post-submit:hover,
#grpModal #gmSave:hover:not(:disabled),
#editCombinedModal #emSaveBtn:hover:not(:disabled),
main.profile-studio .em-save-btn:hover:not(:disabled),
#actorEditModal .em-save-btn:hover:not(:disabled){
 filter:brightness(1.06);
 box-shadow:inset 0 1px 0 rgba(255,255,255,.26),0 8px 20px color-mix(in srgb,var(--st-accent) 38%,transparent);
}
main.post-studio #postGroupBrowse:active,
main.post-studio .post-submit:active,
#grpModal #gmSave:active:not(:disabled),
#editCombinedModal #emSaveBtn:active:not(:disabled),
main.profile-studio .em-save-btn:active:not(:disabled),
#actorEditModal .em-save-btn:active:not(:disabled){transform:translateY(1px) scale(.99)}

main.post-studio .post-group-tools{gap:9px}
main.post-studio #postGroupBrowse{padding:0 18px;white-space:nowrap}
main.post-studio .post-summary .post-cancel,
main.profile-studio .profile-cancel,
#grpModal .gm-row .gm-btn.alt,
#editCombinedModal .file-editor-cancel,
#actorEditModal .profile-cancel{
 background:var(--st-ghost-bg);color:var(--st-ink);border:1px solid var(--st-line);
 border-radius:var(--st-r-ctrl);font-family:inherit;font-size:13px;font-weight:650;
 min-height:44px;padding:10px 18px;cursor:pointer;
 transition:background .15s ease,border-color .15s ease;
}
main.post-studio .post-summary .post-cancel:hover,
main.profile-studio .profile-cancel:hover,
#grpModal .gm-row .gm-btn.alt:hover,
#editCombinedModal .file-editor-cancel:hover,
#actorEditModal .profile-cancel:hover{background:var(--st-ghost-hover);border-color:var(--st-line-strong)}

/* Profile photo studio */
main.profile-studio .profile-media{display:flex;gap:20px;align-items:center}
main.profile-studio .profile-photo{
 position:relative;display:grid;place-items:center;border-radius:50%;
 width:88px;height:88px;min-width:88px;aspect-ratio:1/1;flex:none;
 background:var(--st-well);color:var(--st-ink-soft);border:2px solid var(--st-surface);
 box-shadow:0 0 0 1px var(--st-line-strong),var(--st-card-shadow);cursor:pointer;overflow:visible;
 transition:transform .18s ease,box-shadow .18s ease;
}
main.profile-studio .profile-photo:hover{transform:scale(1.03);box-shadow:0 0 0 2px var(--st-accent-ring),var(--st-card-shadow)}
main.profile-studio .profile-photo img{border-radius:50%;width:100%;height:100%;object-fit:cover}
.profile-photo>span:not(.photo-badge) .editor-symbol{width:34px;height:34px;display:block;stroke-width:1.45}
.profile-photo .photo-badge{
 position:absolute;right:-3px;bottom:-1px;
 background:linear-gradient(180deg,var(--st-accent-hi),var(--st-accent-lo));color:#fff;
 border-radius:50%;border:3px solid var(--st-surface);display:grid;place-items:center;width:30px;height:30px;
 box-shadow:0 4px 10px color-mix(in srgb,var(--st-accent) 32%,transparent);
}
.profile-photo .photo-badge .editor-symbol{width:14px;height:14px;stroke-width:2}
main.profile-studio .profile-media-copy h2{margin:0 0 3px;font-size:17px;font-weight:750;letter-spacing:-.02em;color:var(--st-ink)}
main.profile-studio .profile-media-copy .profile-help{margin:0;font-size:12.5px}
.photo-choice{
 display:inline-flex;position:relative;align-items:center;justify-content:center;gap:6px;
 border-radius:999px;background:var(--st-ghost-bg);color:var(--st-ink);
 border:1px solid var(--st-line-strong);padding:8px 16px;margin-top:11px;
 font-weight:650;font-size:12.5px;overflow:hidden;cursor:pointer;
 transition:background .15s ease,border-color .15s ease,transform .12s ease;
}
.photo-choice:hover{background:var(--st-ghost-hover);transform:translateY(-1px)}
main.profile-studio #newProfilePhoto{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer;margin:0}
.photo-choice:focus-within{outline:2px solid var(--st-accent);outline-offset:2px}

/* Clean custom arrow for native <select> controls */
:is(#editCombinedModal,#grpModal,main.post-studio,main.profile-studio) select.em-input{
 appearance:none;-webkit-appearance:none;padding-right:38px;cursor:pointer;
 background-image:linear-gradient(45deg,transparent 50%,var(--st-ink-soft) 50%),linear-gradient(135deg,var(--st-ink-soft) 50%,transparent 50%);
 background-position:calc(100% - 19px) 50%,calc(100% - 14px) 50%;
 background-size:5px 5px,5px 5px;background-repeat:no-repeat;
}

/* Modal sheets & backdrop */
html:has(.edit-modal.open,#playlistPicker:not([hidden]),#rbConflict:not([hidden])),
body:has(.edit-modal.open,#playlistPicker:not([hidden]),#rbConflict:not([hidden])){overflow:hidden}
:is(#grpModal,#editCombinedModal,#actorEditModal,#mergeModal){
 overflow:hidden;overscroll-behavior:none;padding:12px;
 background:rgba(8,10,14,.62);backdrop-filter:blur(10px) saturate(1.15);-webkit-backdrop-filter:blur(10px) saturate(1.15);
}
#mergeModal .merge-card{
 max-height:100%;overflow-y:auto;overscroll-behavior:contain;
 background:var(--st-surface);border:1px solid var(--st-line-strong);border-radius:26px;box-shadow:var(--st-sheen),var(--st-shadow);
}
#grpModal .gm-card,#editCombinedModal .file-editor,#actorEditModal .profile-modal-card{
 position:relative;display:flex;flex-direction:column;padding:0;overflow:hidden;max-height:100%;min-height:0;
 background:var(--st-surface);border:1px solid var(--st-line-strong);border-radius:26px;
 box-shadow:var(--st-sheen),var(--st-shadow);
}
#actorEditModal .profile-modal-card{padding:0!important}
#actorEditModal .em-title{margin:0;padding:20px 60px 16px 20px;border-bottom:1px solid var(--st-line);font-size:20px;flex:none}
#actorEditModal .profile-edit-body,#editCombinedModal .file-editor-body,#grpModal .gm-body{
 min-height:0;overflow-y:auto;overscroll-behavior:contain;scroll-padding-block:14px;
}
#actorEditModal .profile-edit-body{padding:18px}
#grpModal .gm-body{padding:4px 20px 20px;overscroll-behavior:none}
#grpModal .gm-heading,#editCombinedModal .file-editor-head{
 display:flex;gap:12px;align-items:center;justify-content:flex-start;flex:none;
 background:var(--st-surface);padding:18px 20px 16px;border-bottom:1px solid var(--st-line);margin:0;
}
#editCombinedModal .file-editor-head{padding-right:62px}
#grpModal .gm-heading>div{min-width:0}
#grpModal .gm-title,#editCombinedModal #fileEditorTitle{font-size:19.5px;overflow-wrap:anywhere}
#grpModal .gm-title{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden}
#grpModal .gm-sub{margin:3px 0 0;font-size:12px;color:var(--st-ink-soft)}
#grpModal .gm-close,#editCombinedModal .file-editor .em-close,#actorEditModal .em-close{
 margin-left:auto;background:var(--st-ghost-bg);border:1px solid var(--st-line);
 border-radius:50%;width:34px;height:34px;display:grid;place-items:center;flex:none;
 color:var(--st-ink-soft);font-size:16px;line-height:1;cursor:pointer;
 transition:background .15s ease,color .15s ease,transform .15s ease;
}
#editCombinedModal .file-editor .em-close,#actorEditModal .em-close{position:absolute;top:22px;right:18px}
#grpModal .gm-close:hover,#editCombinedModal .file-editor .em-close:hover,#actorEditModal .em-close:hover{
 background:var(--st-ghost-hover);color:var(--st-ink);transform:scale(1.06);
}

/* Group modal segmented control & cover choices */
#grpModal .gm-label{margin:16px 0 7px}
#grpModal .gm-type-grid{padding:4px;border-radius:14px;background:var(--st-pill-track);border:1px solid var(--st-line);gap:4px}
#grpModal .gm-type-option{background:transparent;padding:10px 6px;border:0;border-radius:10px;text-align:center;display:grid;place-items:center;transition:background .16s ease,box-shadow .16s ease}
#grpModal .gm-type-option strong{font-size:12.5px;margin:0;font-weight:650;color:var(--st-ink-soft);transition:color .16s ease}
#grpModal .gm-type-grid input:checked+.gm-type-option{
 background:var(--st-pill-active);
 box-shadow:0 2px 8px rgba(0,0,0,.1),inset 0 1px 0 rgba(255,255,255,.08);
}
#grpModal .gm-type-grid input:checked+.gm-type-option strong{color:var(--st-ink);font-weight:750}
#grpModal .gm-thumbs{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}
#grpModal .gm-th{border-radius:13px;border:1.5px solid var(--st-line);background:var(--st-well);transition:border-color .15s ease,background .15s ease,box-shadow .15s ease}
#grpModal .gm-auto{grid-row:1;aspect-ratio:auto;min-height:46px;font-size:13px;font-weight:650;text-transform:none;gap:7px;color:var(--st-ink);font-family:inherit}
#grpModal .gm-auto:hover{border-color:var(--st-line-strong);background:var(--st-ghost-hover)}
#grpModal .gm-th.on{border-color:var(--st-accent);box-shadow:0 0 0 2px var(--st-accent-ring)}
#grpModal .gm-auto.on{color:var(--st-accent);background:var(--st-accent-soft)}
#grpModal .gm-mem{border-bottom:1px solid var(--st-line);padding:11px 0;gap:10px}
#grpModal .gm-mem b{background:var(--st-badge-bg);color:var(--st-ink);border:1px solid var(--st-line);border-radius:8px;padding:4px 7px;min-width:44px}
#grpModal .gm-mem-actions button{
 border-radius:10px;background:var(--st-ghost-bg);color:var(--st-ink-soft);border:1px solid var(--st-line);
 transition:background .15s ease,color .15s ease,border-color .15s ease;
}
#grpModal .gm-mem-actions button.gm-remove{
 background:var(--st-danger-bg);color:var(--st-danger-ink);
 border-color:color-mix(in srgb,var(--st-accent) 24%,transparent);
}
#grpModal .gm-mem-actions button.gm-remove:hover{background:var(--st-accent);color:#fff;border-color:var(--st-accent)}

/* File editor internal layout */
#editCombinedModal .file-editor-content{padding:20px;gap:22px}
#editCombinedModal .file-editor-art{border:0;padding:0}
#editCombinedModal .thumb-preview-box{border-radius:14px;border:1px solid var(--st-line);background:var(--st-well)}
#editCombinedModal .file-editor-art .em-upload-btn{
 border-radius:var(--st-r-ctrl);color:var(--st-ink);background:var(--st-ghost-bg);
 border:1.5px dashed var(--st-line-strong);padding:11px 14px;margin-bottom:8px;
 transition:border-color .15s ease,background .15s ease,color .15s ease;
}
#editCombinedModal .file-editor-art .em-upload-btn:hover{border-color:var(--st-accent);background:var(--st-accent-soft);color:var(--st-accent)}
#editCombinedModal .file-editor-group{padding:20px;border-top:1px solid var(--st-line);background:var(--st-surface-elev)}
#editCombinedModal .file-editor-group #emGroupCheck{
 min-height:46px;padding:0 16px;border-radius:var(--st-r-ctrl);
 background:var(--st-surface);border:1px solid var(--st-line-strong);color:var(--st-ink);
}
#editCombinedModal .file-editor-field:last-child{margin-bottom:0}

/* Pinned modal action footers */
#grpModal .gm-row,#editCombinedModal .file-editor-footer{
 position:static;flex:none;margin:0;background:var(--st-surface);
 border-top:1px solid var(--st-line);padding:13px 18px;gap:9px;
 box-shadow:0 -8px 24px rgba(0,0,0,.05);
}
#grpModal .gm-row{display:flex;align-items:center}
#grpModal .gm-row button{font-family:inherit;font-size:13px;min-height:44px;padding:10px 8px;border-radius:var(--st-r-ctrl);font-weight:700}
#grpModal .gm-row #gmSave{flex:1.45}
#grpModal .gm-row button:nth-child(2):not(#gmSave){
 background:var(--st-danger-bg)!important;color:var(--st-danger-ink)!important;
 border:1px solid color-mix(in srgb,var(--st-accent) 26%,transparent);
}

.rb-conflict-card,.delete-dialog-card,.playlist-picker-card{overscroll-behavior:contain}

@media(max-height:480px){
 #editCombinedModal .file-editor .file-editor-head,#grpModal .gm-card .gm-heading{padding-block:7px}
 #editCombinedModal .file-editor .file-editor-footer,#grpModal .gm-card .gm-row{padding-block:7px}
 #editCombinedModal .file-editor .em-close{top:10px}
}
@media(max-width:600px){
 main:is(.profile-studio,.post-studio){padding:16px 12px 48px}
 main:is(.post-studio,.profile-studio) :is(.post-section,.profile-section,.post-summary){border-radius:18px;padding:16px}
 main.profile-studio .profile-photo{width:78px;height:78px;min-width:78px}
 :is(#grpModal,#editCombinedModal,#actorEditModal){padding:10px 8px;align-items:flex-end}
 #grpModal .gm-card,#editCombinedModal .file-editor,#actorEditModal .profile-modal-card{border-radius:26px 26px 20px 20px}
 #grpModal .gm-card::before,#editCombinedModal .file-editor::before,#actorEditModal .profile-modal-card::before{
  content:'';display:block;width:36px;height:4px;border-radius:999px;background:var(--st-line-strong);
  margin:8px auto 0;flex:none;
 }
 #editCombinedModal .file-editor-content{padding:16px}
 #editCombinedModal .file-editor-section+section{border-top:1px solid var(--st-line);padding-top:16px}
 #editCombinedModal .file-editor-group{padding:16px}
 #grpModal .gm-body{padding-inline:15px}
 #grpModal .gm-heading,#grpModal .gm-row{padding:12px 14px;gap:7px}
 #editCombinedModal .file-editor-head{padding:12px 58px 12px 15px}
 #editCombinedModal .file-editor .em-close,#actorEditModal .em-close{top:28px;right:15px}
 #editCombinedModal .file-editor-footer{padding:12px 14px}
 #grpModal .gm-row .gm-btn{min-width:0;padding-inline:6px}
 #grpModal .gm-row button{font-size:12.5px}
}
@media(prefers-reduced-motion:reduce){
 :is(main.profile-studio,main.post-studio,#grpModal,#editCombinedModal,#actorEditModal) *{transition:none!important}
}
'''

_HEAD_PRE = '<!DOCTYPE html><html><head>'
_HEAD_POST = (
    '</title><meta name="viewport" content="width=device-width,initial-scale=1">'
    + FAVICON_LINKS +
    '<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700;900&display=swap" rel="stylesheet">'
    f'<style>{CSS}{BRAND_CSS}</style>'
    '<script src="https://cdn.jsdelivr.net/npm/cropperjs@2.3.1/dist/cropper.min.js"></script>'
    f'<script>{MEDIA_CARD_JS}{JS}</script></head>'
)

_external_assets = ContextVar("external_assets", default=False)


def _bundle(data, extension):
    body = data.encode("utf-8", "replace")
    path = "/assets/library-" + hashlib.sha256(body).hexdigest()[:20] + "." + extension
    return path, body


_css_path, _css_body = _bundle(CSS + BRAND_CSS, "css")
_js_path, _js_body = _bundle(MEDIA_CARD_JS + JS, "js")
_cached_head = _HEAD_POST.replace(
    f'<style>{CSS}{BRAND_CSS}</style>', f'<link rel="stylesheet" href="{_css_path}">'
).replace(f'<script>{MEDIA_CARD_JS}{JS}</script>', f'<script src="{_js_path}"></script>')


def install_assets(app):
    """Serve immutable shared assets. Standalone HTML renderers stay self-contained."""
    @web.middleware
    async def asset_context(request, handler):
        token = _external_assets.set(True)
        try:
            return await handler(request)
        finally:
            _external_assets.reset(token)

    async def serve(request):
        body, mime = ((_css_body, "text/css") if request.path == _css_path
                      else (_js_body, "application/javascript"))
        response = web.Response(body=body, content_type=mime, charset="utf-8",
                                headers={"Cache-Control": "public, max-age=31536000, immutable"})
        response.enable_compression()
        return response

    app.middlewares.append(asset_context)
    app.router.add_get(_css_path, serve)
    app.router.add_get(_js_path, serve)


_ADMIN_MODALS = """
    <div class="edit-modal" id="editCombinedModal" role="dialog" aria-modal="true" aria-labelledby="fileEditorTitle" onclick="if(event.target===this)closeCombinedModal()">
        <div class="em-card file-editor">
            <button class="em-close" type="button" aria-label="Close file editor" onclick="closeCombinedModal()">&#10005;</button>
            <header class="file-editor-head"><span class="file-symbol"><svg class="editor-symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="M3 5h18v14H3zM10 9l5 3-5 3z"/></svg></span><h2 class="em-title" id="fileEditorTitle">Edit file</h2></header>
            <div class="file-editor-body">
            <div class="file-editor-content">
                <section class="file-editor-section" aria-labelledby="fileDetailsTitle">
                    <div class="file-editor-section-head"><span class="file-editor-number"><svg class="editor-symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="M4 20l1-5L17 3l4 4L9 19zM14 6l4 4"/></svg></span><div><h3 id="fileDetailsTitle">File details</h3></div></div>
                    <label class="file-editor-field" for="emName">File name<input type="text" id="emName" class="em-input" autocomplete="off"></label>
                    <label class="file-editor-field" for="emAddCaption">Search tags <span style="color:var(--muted);font-weight:400">(optional)</span><input type="text" id="emAddCaption" class="em-input" placeholder="e.g. actor, 1080p, comedy"><small>Saved as the file caption and used for search.</small></label>
                    <label class="file-editor-field" for="emQuality">Quality <span style="color:var(--muted);font-weight:400">(optional override)</span><input type="text" id="emQuality" class="em-input" maxlength="40" placeholder="e.g. 720p, 1080p, 4K"><small id="emQualityHelp">Leave blank to use detected quality.</small></label>
                    <label class="file-editor-field" for="emMoveCol">Collection<select id="emMoveCol" class="em-input"><option value="master" hidden disabled>📚 All catalog (not storage)</option><option value="primary">🟢 Primary</option><option value="cloud">🔵 Cloud</option><option value="archive">🟠 Archive</option></select><small id="emMoveColHelp">Choose where this file belongs.</small></label>
                </section>
                <section class="file-editor-section" aria-labelledby="fileArtworkTitle">
                    <div class="file-editor-section-head"><span class="file-editor-number"><svg class="editor-symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="M3 4h18v16H3zM3 16l5-5 6 6 3-3 4 4M17 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0"/></svg></span><div><h3 id="fileArtworkTitle">Thumbnail</h3></div></div>
                    <div class="file-editor-art"><div class="thumb-preview-box" id="emPreviewBox"></div><div class="cropper-container-box" id="cropContainer"></div>
                    <label class="em-upload-btn">Choose image<input type="file" id="emFile" accept="image/*" onchange="handleLocalPreview(this)"></label><p class="file-editor-help" id="emImageHelp">Optional · Choose a new image and adjust its crop.</p></div>
                </section>
            </div>
            <section class="file-editor-group" aria-labelledby="fileGroupTitle">
                <div class="file-editor-section-head"><span class="file-editor-number"><svg class="editor-symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/></svg></span><div><h3 id="fileGroupTitle">Group</h3><p id="emCurrentGroup">Current group: Loading…</p></div></div>
                <div class="file-editor-group-row"><label class="file-editor-field" for="emGroupId">Destination group ID<input class="em-input" id="emGroupId" type="text" inputmode="numeric" maxlength="65" placeholder="e.g. 17" oninput="fileGroupChanged()"></label><button type="button" id="emGroupCheck" onclick="checkFileGroup()" disabled>Check</button></div>
                <p class="file-editor-group-status" id="emGroupStatus" role="status" aria-live="polite"></p>
                <div class="file-editor-group-preview" id="emGroupPreview" aria-label="Destination group details" hidden></div>
                <label class="file-editor-group-confirm" id="emGroupConfirmWrap" hidden><input type="checkbox" id="emGroupConfirm" onchange="fileGroupConfirmChanged()"><span>I checked this destination and want to move the file.</span></label>
                <button type="button" id="emGroupMove" onclick="moveFileFromEditor()" disabled>Move to this group</button>
                <p class="file-editor-help">The move is saved separately. Save other file edits using Save Changes.</p>
                <p class="file-editor-load" id="emEditorStatus" role="status" aria-live="polite"></p><button class="file-editor-retry" id="emEditorRetry" type="button" onclick="loadFileEditorDetails()" hidden>Retry loading file details</button>
            </section>
            </div>
            <footer class="file-editor-footer"><button class="file-editor-cancel" type="button" onclick="closeCombinedModal()">Cancel</button><button class="em-save-btn" id="emSaveBtn" type="button" onclick="saveAllChanges()" disabled>Save Changes</button></footer>
        </div>
    </div>
    """

_NAV_SHELL = ('<div class="sidebar" id="sidebar" tabindex="-1" aria-hidden="true" inert>'
    '<div class="sb-brand" aria-hidden="true">' + BRAND_MARKUP + '</div>'
    '<nav class="sb-nav" aria-label="Main navigation">{links}</nav>'
    '<div class="sb-footer"><a href="/logout" class="sb-logout">' + _nav_icon('M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5') + ' Sign Out</a></div></div>'
    '<div class="nav-shade" aria-hidden="true" onclick="closeSidebar()"></div>'
    '<button class="nav-edge" id="navEdge" type="button" aria-label="Open navigation menu" aria-controls="sidebar" aria-expanded="false" onclick="toggleSidebar()"></button>'
    '<div class="topbar">'
    '<a class="logo" href="/dashboard" aria-label="YourX home">' + BRAND_MARKUP + '</a>'
    '<div class="topbar-right"><button class="theme-btn" onclick="toggleThemeFixed()"><span aria-hidden="true">🌗</span> Theme</button></div></div>')

_NAV_AUTH = ('<div class="topbar" style="position:absolute; width:100%; box-shadow:none; background:transparent;">'
    '<a class="logo guest-brand" href="/" aria-label="YourX home">' + BRAND_MARKUP + '</a>'
    '<div class="topbar-right"><button class="theme-btn" onclick="toggleThemeFixed()"><span aria-hidden="true">🌗</span> Theme</button></div></div>')


def build_page(title, body, cls="", active_tab="", role=None, *, preload_image=""):
    admin = role == "admin"
    if admin:
        links = "".join(
            f'<a href="{href}" class="sb-link {"active" if active_tab == tab else ""}">{_nav_icon(icon)}<span class="sb-label">{label}</span></a>'
            for tab, href, icon, label in NAV_MENU
        )
        nav = _NAV_SHELL.format(links=links)
    else:
        nav = _NAV_AUTH

    modals = _ADMIN_MODALS if admin else ""

    player = PLAYER_UI if admin else ""
    picker = PLAYLIST_PICKER if admin else ''
    head = _cached_head if _external_assets.get() else _HEAD_POST
    if preload_image:
        hint = f'<link rel="preload" as="image" fetchpriority="high" href="{html.escape(preload_image, quote=True)}">'
        head = head.replace("</title>", "</title>" + hint, 1)
    if active_tab in ("actors", "posts"):
        head = head.replace('</head>', '<style>@view-transition{navigation:auto}</style></head>')
        head = head.replace('<script src="https://cdn.jsdelivr.net/npm/cropperjs', '<script defer src="https://cdn.jsdelivr.net/npm/cropperjs').replace(
            'display=swap" rel="stylesheet">', 'display=swap" rel="stylesheet" media="print" onload="this.media=\'all\'">', 1)
    return _h(_HEAD_PRE + '<title>' + html.escape(str(title)) + head
              + f'<body class="{cls}">' + ('<script>window.PLAYLIST_ADMIN=true;</script>' if admin else '') + nav + body + modals + picker + player + '</body></html>')


def form_wrapper(title, content, err="", msg=""):
    e = f'<div class="err-box">{html.escape(str(err))}</div>' if err else ""
    m = f'<div class="success-box">{html.escape(str(msg))}</div>' if msg else ""
    return f'<div class="login-wrap"><div class="login-card"><h2>{html.escape(str(title))}</h2>{e}{m}{content}</div></div>'
