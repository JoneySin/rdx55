"""DeleteFlix artwork for the web, watch pages and Telegram."""
FAVICON_LINKS = (
    '<link rel="icon" href="/favicon.ico?v=2" sizes="any">'
    '<link rel="icon" href="/brand-icon-32.png?v=2" type="image/png" sizes="32x32">'
    '<link rel="icon" href="/brand-icon-192.png?v=2" type="image/png" sizes="192x192">'
    '<link rel="apple-touch-icon" href="/brand-icon-192.png?v=2" sizes="192x192">'
)

# Keep the tag and film perforations identical at header and favicon sizes.
MARK = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 150 100" focusable="false">
<path fill="#ff7000" d="M55 0H134Q150 0 150 16V84Q150 100 134 100H53Q44 100 37 93L4 59Q-4 51 4 42L39 7Q46 0 55 0"/>
<g class="brand-symbol" fill="#101010">
<path d="M57 28Q57 21 63 25L98 46Q103 49 98 53L63 74Q57 77 57 71Z"/>
<rect x="115" y="16" width="21" height="24" rx="5"/>
<rect x="115" y="55" width="21" height="24" rx="5"/>
</g></svg>"""

# Rounded lettering without a font download. Reuse the repeated letter outlines.
_E = '<path fill-rule="evenodd" d="M63 68Q63 77 54 77H24Q27 86 44 82C60 76 65 92 51 98C25 109 0 95 0 68C0 25 63 15 63 68ZM23 62H41C41 48 24 48 23 62Z"/>'
_L = '<rect y="3" width="25" height="98" rx="12.5"/>'
_WORD = f"""<svg aria-hidden="true" viewBox="0 0 600 104" fill="currentColor">
<path fill-rule="evenodd" d="M0 20Q0 8 13 8H36C99 8 99 100 36 100H13Q0 100 0 88ZM27 31V77H35C62 77 62 31 35 31Z"/>
<g transform="translate(85)">{_E}</g><g transform="translate(155)">{_L}</g>
<g transform="translate(187)">{_E}</g>
<path d="M261 27C261 8 286 8 286 27V30H294C308 30 308 50 294 50H286V72Q286 81 295 79C310 76 312 96 297 100Q261 107 261 73V50C247 50 247 30 261 30Z"/>
<g transform="translate(310)">{_E}</g>
<path d="M379 21Q379 8 393 8H430C447 8 447 31 430 31H406V46H425C441 46 441 68 425 68H406V88C406 106 379 106 379 88Z"/>
<g transform="translate(451)">{_L}</g>
<rect x="486" y="29" width="26" height="72" rx="13"/><circle cx="499" cy="10.5" r="10.5" fill="#ff7000"/>
<path d="M533 42L586 89M585 42L533 89" fill="none" stroke="currentColor" stroke-width="24" stroke-linecap="round"/>
</svg>"""

BRAND_MARKUP = (
    f'<span class="brand-mark" aria-hidden="true">{MARK}</span>'
    f'<span class="brand-copy"><span class="brand-word"><span>DeleteFlix</span>{_WORD}</span>'
    '<span class="brand-sub">ALL FILES HERE</span></span>'
)

BRAND_CSS = """
:is(.logo,.sb-brand):has(.brand-copy){gap:5px;display:inline-flex;align-items:center}
.brand-mark{display:block;flex:none;width:45px;height:30px}
.brand-mark svg,.brand-copy svg{display:block;width:100%;height:100%}
.brand-copy{display:flex;flex:none;flex-direction:column;align-items:flex-start;gap:3px;line-height:1}
.brand-word{color:#fff;display:block;width:108px;height:19px;position:relative;letter-spacing:0;text-transform:none;text-shadow:none}
.brand-word span{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.brand-sub{color:#c4c4c4;font:italic 900 9px/1 Arial,sans-serif;letter-spacing:2.2px;white-space:nowrap;text-transform:uppercase}
.light .brand-word{color:#080808}
.light .brand-sub{color:#444}
@media(max-width:400px){
 .topbar{gap:6px;padding:0 10px}
 .topbar .theme-btn{padding:6px 7px;white-space:nowrap}
}
@media(max-width:359px){
 .brand-mark{width:39px;height:26px}
 .brand-word{width:92px;height:16px}
 .brand-sub{font-size:8px;letter-spacing:1.75px}
}
"""
