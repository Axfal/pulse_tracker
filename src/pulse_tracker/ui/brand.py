"""Pulse Tracker SVG brand logo and crisp vector icon generator."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PULSE_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">
  <defs>
    <linearGradient id="ptGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#008069"/>
      <stop offset="55%" stop-color="#00A884"/>
      <stop offset="100%" stop-color="#25D366"/>
    </linearGradient>
    <linearGradient id="ringGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.32"/>
      <stop offset="100%" stop-color="#D9FDD3" stop-opacity="0.12"/>
    </linearGradient>
  </defs>
  <rect x="6" y="6" width="116" height="116" rx="30" fill="url(#ptGrad)"/>
  <rect x="12" y="12" width="104" height="104" rx="25" fill="none" stroke="url(#ringGrad)" stroke-width="2.5"/>
  <circle cx="64" cy="64" r="37" fill="none" stroke="#FFFFFF" stroke-opacity="0.22" stroke-width="3"/>
  <path d="M22 66 H40 L49 41 L61 88 L73 34 L84 74 L91 62 H106"
        fill="none" stroke="#FFFFFF" stroke-width="7.5"
        stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="96" cy="33" r="8" fill="#D9FDD3"/>
  <circle cx="96" cy="33" r="4.5" fill="#25D366"/>
</svg>
"""

_ICON_PATHS: dict[str, str] = {
    "dashboard": '<rect x="3" y="3" width="8" height="8" rx="2"/><rect x="13" y="3" width="8" height="8" rx="2"/><rect x="3" y="13" width="8" height="8" rx="2"/><rect x="13" y="13" width="8" height="8" rx="2"/>',
    "apps": '<path d="M4 6h16M4 12h16M4 18h10"/><circle cx="19" cy="18" r="2.5"/>',
    "browser": '<circle cx="12" cy="12" r="9"/><path d="M3.6 9h16.8M3.6 15h16.8M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    "camera": '<path d="M4 8a2 2 0 0 1 2-2h2.5l1.5-2h4l1.5 2H18a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8z"/><circle cx="12" cy="12.5" r="3.5"/>',
    "table": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M9 10v10M15 10v10"/>',
    "settings": '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1l2.1-2.1M17 7l2.1-2.1"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
    "shield": '<path d="M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z"/><path d="M9.5 12l2 2 3.5-4"/>',
    "download": '<path d="M12 3v12M7 11l5 5 5-5M4 19h16"/>',
    "logout": '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
    "play": '<polygon points="6 4 20 12 6 20 6 4"/>',
    "pause": '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
    "stop": '<rect x="5" y="5" width="14" height="14" rx="2"/>',
}


def render_svg_pixmap(svg_text: str, size: int = 64) -> QPixmap:
    """Render an SVG string into a high-DPI transparent QPixmap."""
    renderer = QSvgRenderer(QByteArray(svg_text.encode("utf-8")))
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter, QRectF(0, 0, size, size))
    painter.end()
    return QPixmap.fromImage(image)


def get_logo_pixmap(size: int = 64) -> QPixmap:
    """Return the Pulse Tracker logo pixmap at the requested pixel size."""
    return render_svg_pixmap(PULSE_LOGO_SVG, size=size)


def get_logo_icon() -> QIcon:
    """Return multi-resolution QIcon for window titlebars and system tray."""
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(get_logo_pixmap(sz))
    return icon


def get_vector_icon(name: str, color: str = "#54656F", size: int = 20) -> QIcon:
    """Render a crisp Lucide-style stroke icon in the given color."""
    body = _ICON_PATHS.get(name, _ICON_PATHS["dashboard"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
    )
    return QIcon(render_svg_pixmap(svg, size=size))


def export_brand_icons(icons_dir: Path) -> None:
    """Write SVG, PNG, and multi-size ICO brand assets for packaging & desktop shortcuts."""
    from PIL import Image

    icons_dir = Path(icons_dir)
    icons_dir.mkdir(parents=True, exist_ok=True)
    (icons_dir / "logo.svg").write_text(PULSE_LOGO_SVG, encoding="utf-8")

    pm256 = get_logo_pixmap(256)
    png_path = icons_dir / "logo.png"
    pm256.save(str(png_path), "PNG")

    with Image.open(png_path) as im:
        im.save(
            icons_dir / "logo.ico",
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
