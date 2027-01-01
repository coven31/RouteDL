"""Векторная графика интерфейса. Не зависит от набора эмодзи и шрифтов в Windows."""
from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


_PATHS = {
    "link": "M9 14.8 15 9M6.5 10 5 11.5a5 5 0 0 0 7 7l1.5-1.5M17.5 14l1.5-1.5a5 5 0 0 0-7-7L10.5 7",
    "copy": "M9 8h10a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2v-9a2 2 0 0 1 2-2M16 5V4a1 1 0 0 0-1-1H5a2 2 0 0 0-2 2v10a1 1 0 0 0 1 1",
    "paste": "M8 5H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2M9 3h6a1 1 0 0 1 1 1v2a1 1 0 0 1-1 1H9a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1M8 12h8m-8 4h5",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    "folder": "M3 7v11a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-7L9 4H5a2 2 0 0 0-2 2v1M3 10h18",
    "open": "M3 17V6a2 2 0 0 1 2-2h4l3 3h6a2 2 0 0 1 2 2M3 18l2-6a1.5 1.5 0 0 1 1.5-1H21a1 1 0 0 1 1 1.4l-2 6.1a2 2 0 0 1-2 1.5H5a2 2 0 0 1-2-2Z",
    "pen": "m4 16 12-12a2.8 2.8 0 0 1 4 4L8 20l-5 1ZM14 6l4 4",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
    "diagnostics": "M2 12h5l3-9 4 18 3-9h5",
    "settings": "M4 6h3m4 0h9M4 12h10m4 0h2M4 18h4m4 0h8M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0m7 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0m-6 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
    "history": "M3 10a9 9 0 1 1 2 8M3 5v5h5m4-3v5l3.5 2",
    "video": "M5 4h14a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M10 8.5v7l5.5-3.5Z",
    "audio": "M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4",
    "gallery": "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M3 17l5-5 4 4 4-5 5 5M11 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0",
    "remove": "M4 6h16M9 6V3h6v3m-9 0 1 13a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-13m-8 4v7m4-7v7",
    "clear": "M5 5l14 14m0-14L5 19",
    "pause": "M8 5v14m8-14v14",
    "play": "M6 4v16l13-8Z",
    "check": "m4 13 5 5L20 6",
    "down": "m6 9 6 6 6-6",
    "queue": "M4 6h16M4 12h16M4 18h10",
    "refresh": "M3 10a9 9 0 0 1 16-4l2 3m0-5v5h-5m5 5a9 9 0 0 1-16 4l-2-3m0 5v-5h5",
    "info": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-9v.5",
    "close": "M6 6l12 12M6 18 18 6",
    "route": "M5 12h4m6 0h4M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0",
}


def _render(svg, width, height):
    pm = QPixmap(width * 2, height * 2)
    pm.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(svg.encode("utf-8"))
    painter = QPainter(pm)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(2)
    return pm


@lru_cache(maxsize=160)
def icon(name, color):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
           f'<path d="{_PATHS[name]}" stroke="{color}" stroke-width="1.85" fill="none" '
           'stroke-linecap="round" stroke-linejoin="round"/></svg>')
    pm = _render(svg, 24, 24)
    result = QIcon(pm)
    result.addPixmap(pm, QIcon.Mode.Active)
    return result


@lru_cache(maxsize=16)
def dot(color):
    return QIcon(_render(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 12 12">'
                         f'<circle cx="6" cy="6" r="4.3" fill="{color}"/></svg>', 12, 12))


# Три типа медиа сходятся к одной стрелке, как в знаке RouteDL.
_ART = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 192">
<defs>
 <linearGradient id="violet" x1="0" x2="1" y1="0" y2="1">
  <stop stop-color="#bc98ff"/><stop offset="0.5" stop-color="#865cea"/><stop offset="1" stop-color="#48329e"/>
 </linearGradient>
 <linearGradient id="photo" x1="0" x2="0.8" y1="0" y2="1">
  <stop stop-color="#8af5df"/><stop offset="1" stop-color="#16a7b3"/>
 </linearGradient>
 <linearGradient id="blue" x1="0" x2="0.65" y1="0" y2="1">
  <stop stop-color="#79cbff"/><stop offset=".48" stop-color="#4086ff"/><stop offset="1" stop-color="#2854ce"/>
 </linearGradient>
 <linearGradient id="base" x1="0" x2="0" y1="0" y2="1">
  <stop stop-color="#edf6ff"/><stop offset="1" stop-color="#b9dafe"/>
 </linearGradient>
 <radialGradient id="halo">
  <stop stop-color="#548aff" stop-opacity=".25"/><stop offset="1" stop-color="#4184fc" stop-opacity="0"/>
 </radialGradient>
</defs>
<ellipse cx="210" cy="94" rx="205" ry="95" fill="url(#halo)"/>
<g fill="none" stroke="#699aff" stroke-width="1.5" stroke-dasharray="3,7" opacity=".58">
 <path d="M92 124C26 141 21 67 96 65C175 63 130 158 215 160C302 162 356 155 381 107"/>
 <path d="M187 34C117-6 89 19 74 40M248 35C306-5 357 19 368 59"/>
</g>
<g stroke="#86aaff" stroke-width="2.6" stroke-linecap="round">
 <path d="M70 31v12m-6-6h12M346 138v10m-5-5h10M291 13v8m-4-4h8"/>
</g>
<g fill="#89adff"><circle cx="42" cy="101" r="3.5"/><circle cx="384" cy="101" r="4"/>
 <circle cx="117" cy="156" r="3"/><circle cx="355" cy="56" r="3"/></g>
<g transform="rotate(-13 136 96)">
 <rect x="85" y="58" width="103" height="82" rx="17" fill="#141736" opacity=".23"/>
 <rect x="85" y="53" width="103" height="82" rx="17" fill="url(#violet)" stroke="#d3b9ff" stroke-opacity=".7" stroke-width="1.5"/>
 <path d="M105 88v13m9-23v33m9-41v48m9-37v25m9-19v13m9-26v38" fill="none" stroke="#fbf8ff" stroke-width="4.5" stroke-linecap="round"/>
</g>
<g transform="rotate(13 284 96)">
 <rect x="232" y="58" width="103" height="82" rx="17" fill="#12363c" opacity=".24"/>
 <rect x="232" y="53" width="103" height="82" rx="17" fill="url(#photo)" stroke="#bafbf5" stroke-opacity=".7" stroke-width="1.5"/>
 <circle cx="310" cy="75" r="9" fill="#fff5c3"/>
 <path d="M247 116l26-38q4-6 8 0l28 39Z" fill="#f3ffff"/>
 <path d="M268 117l30-24q4-3 8 0l19 15v4q0 5-6 5Z" fill="#b9f4f3"/>
</g>
<rect x="142" y="36" width="136" height="102" rx="24" fill="#0c245a" opacity=".19"/>
<rect x="146" y="30" width="128" height="99" rx="21" fill="#244ab5"/>
<rect x="146" y="26" width="128" height="99" rx="21" fill="url(#blue)" stroke="#9cd8ff" stroke-width="1.6"/>
<path d="M148 80V48q0-20 21-20h81Q188 40 148 80Z" fill="#fff" opacity=".12"/>
<path d="M199 55q-5-3-5 3v33q0 6 5 3l29-16q6-3 0-7Z" fill="white"/>
<circle cx="210" cy="139" r="29" fill="#12275f" opacity=".24"/>
<circle cx="210" cy="135" r="27" fill="url(#base)" stroke="white" stroke-width="2"/>
<path d="M210 122v19m-8-8 8 8 8-8m-19 10v3q0 2 2 2h18q2 0 2-2v-3" fill="none" stroke="#245acb" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"/>
</svg>"""


@lru_cache(maxsize=1)
def artwork():
    return _render(_ART, 350, 160)
