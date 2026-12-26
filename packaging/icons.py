"""Draws the program's icon: python packaging/icons.py (needs PySide6 and Pillow)."""
import io
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PIL import Image
from PySide6 import QtCore, QtGui, QtSvg

HERE = Path(__file__).resolve().parent
INK = "#4a1236"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

DEFS = """<defs>
<radialGradient id="gum" cx=".36" cy=".3" r=".78"><stop offset="0" stop-color="#ffd9ed"/><stop offset=".5" stop-color="#ffa6d5"/>
<stop offset="1" stop-color="#f573b7"/></radialGradient>
</defs>"""

SHINE = """<path d="M118 178 C130 128 160 98 206 84" fill="none" stroke="#fff" stroke-width="{0}" stroke-linecap="round"/>
<circle cx="113" cy="226" r="{1}" fill="#fff"/>"""
SHADE = '<path d="M392 236 C388 300 344 350 280 364" fill="none" stroke="#dc569f" stroke-width="17" stroke-linecap="round" opacity=".55"/>'


def picture(size):
    small = size <= 32                   # tiny icons are bolder
    line = 34 if size <= 24 else 28 if small else 23
    bubble = (f'<circle cx="256" cy="212" r="188" fill="url(#gum)" stroke="{INK}" stroke-width="{line}"/>'
              + ("" if small else SHADE) + SHINE.format(*((40, 0) if small else (27, 14))))
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="46 2 420 420">{DEFS}{bubble}</svg>'
    image = QtGui.QImage(size * 4, size * 4, QtGui.QImage.Format_ARGB32)
    image.fill(0)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.Antialiasing)
    QtSvg.QSvgRenderer(QtCore.QByteArray(svg.encode())).render(painter)
    painter.end()
    data = QtCore.QBuffer()
    data.open(QtCore.QIODevice.WriteOnly)
    image.save(data, "PNG")
    return Image.open(io.BytesIO(bytes(data.data()))).convert("RGBA").resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    app = QtGui.QGuiApplication([])
    pictures = [picture(n) for n in SIZES]
    pictures[-1].save(HERE / "overlay.png")
    pictures[-1].save(HERE / "overlay.ico", sizes=[(n, n) for n in SIZES], append_images=pictures[:-1])
