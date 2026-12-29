"""RdxTv artwork for the web, watch pages and Telegram."""
FAVICON_LINKS = (
    '<link rel="icon" href="/favicon.ico?v=3" sizes="any">'
    '<link rel="icon" href="/brand-icon-32.png?v=3" type="image/png" sizes="32x32">'
    '<link rel="icon" href="/brand-icon-192.png?v=3" type="image/png" sizes="192x192">'
    '<link rel="apple-touch-icon" href="/brand-icon-192.png?v=3" sizes="192x192">'
)

# Shared vector artwork. The television also serves as the square browser icon.
MARK = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 106" focusable="false">
<g class="brand-symbol" fill="#ef101b">
 <path d="M81 33 53 7l32 23L102 5 87 33Z"/>
 <circle cx="53" cy="7" r="5"/><circle cx="102" cy="5" r="5"/>
 <path d="M30 91 26 55Q24 35 46 31L108 24Q137 20 133 51L131 67 119 72 121 48Q122 31 105 34L58 41Q43 44 43 59L42 91Z"/>
 <path d="M76 99 130 77Q130 98 110 99Z"/>
 <path d="M23 69C-45 114 55 119 134 72Q187 38 134 36C193 50 -24 131 23 69Z"/>
</g>
<path fill="currentColor" d="M30 90 26 55Q24 35 46 31L84 27Q31 34 33 57Z"/>
<path fill="#090a10" d="M42 90 43 59Q43 44 58 41L105 34Q122 31 121 48L119 65Q87 84 42 90Z"/>
<path fill="white" d="M69 49Q69 45 73 47L95 60Q99 62 95 65L73 78Q69 80 69 76Z"/>
<g fill="white"><circle cx="51" cy="5" r="1.7"/><circle cx="100" cy="3.5" r="1.7"/></g>
</svg>"""

_WORD = """<svg aria-hidden="true" viewBox="0 0 392 102" fill="currentColor">
<g transform="translate(19 27) skewX(-15)">
 <path d="M0 72V2H53Q79 2 79 24Q79 44 55 46L81 72H56L26 41V33H48Q60 33 60 24Q60 16 48 16H19V72Z"/>
 <path fill-rule="evenodd" d="M132 0H150V48Q150 73 125 73H106Q81 73 81 47Q81 18 111 18Q125 18 132 23ZM132 36Q127 32 113 32Q100 32 100 47Q100 59 112 59H121Q132 59 132 47Z"/>
 <path d="M152 18H174L188 35 202 18H224L198 45 224 72H201L187 56 173 72H150L176 45Z"/>
 <path fill="#ed0b15" d="M210 2H282V16H256V72H236V16H210ZM273 19H294L311 55 325 19H346L320 72H299Z"/>
</g>
<path d="M350 4Q381 2 388 32M351 15Q371 14 376 34M352 26Q362 25 364 36" stroke="#f20d17" fill="none" stroke-width="7" stroke-linecap="round"/>
</svg>"""

BRAND_MARKUP = (
    f'<span class="brand-mark" aria-hidden="true">{MARK}</span>'
    f'<span class="brand-copy"><span class="brand-word"><span>RdxTv</span>{_WORD}</span>'
    '<span class="brand-sub">LIVE TV <b>•</b> MOVIES <b>•</b> WEB SERIES</span></span>'
)

BRAND_CSS = """
:is(.logo,.sb-brand):has(.brand-copy){gap:1px;display:inline-flex;align-items:center}
.brand-mark{display:block;flex:none;width:51px;height:34px;color:#fff}
.brand-mark svg,.brand-copy svg{display:block;width:100%;height:100%}
.brand-copy{display:flex;flex:none;flex-direction:column;align-items:flex-start;gap:2px;line-height:1}
.brand-word{color:#fff;display:block;width:115px;height:30px;position:relative;letter-spacing:0;text-transform:none;text-shadow:none}
.brand-word span{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.brand-sub{color:#eeeef2;font:italic 700 7px/1 Arial,sans-serif;letter-spacing:.55px;white-space:nowrap;text-transform:uppercase}
.brand-sub b{color:#f01824}
.light .brand-word,.light .brand-mark{color:#101018}
.light .brand-sub{color:#34343c}
@media(max-width:400px){
 .topbar{gap:6px;padding:0 10px}
 .topbar .theme-btn{padding:6px 7px;white-space:nowrap}
}
@media(max-width:359px){
 .brand-mark{width:42px;height:28px}
 .brand-word{width:103px;height:27px}
 .brand-sub{font-size:6.5px;letter-spacing:.35px}
}
"""
