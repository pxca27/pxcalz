"""Shared wrapping and variable-height positioning for lyrics and their preview."""
from dataclasses import dataclass
from functools import lru_cache
import math

from PySide6.QtCore import QPointF
from PySide6.QtGui import QFont, QFontMetricsF, QTextLayout, QTextOption


@dataclass(frozen=True)
class LyricRow:
    text: str
    start: int
    width: float


@dataclass(frozen=True)
class LyricBlock:
    rows: tuple[LyricRow, ...]
    height: float
    row_height: float
    ascent: float


def wrap_lyric(text, font, width):
    return _wrap(text, font.toString(), max(1, round(width)))


@lru_cache(maxsize=2048)
def _wrap(text, font_key, width):
    font = QFont()
    font.fromString(font_key)
    metrics = QFontMetricsF(font)
    row_height = metrics.height() * 1.08
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    encoded = text.encode("utf-16-le")
    rows = []
    layout.beginLayout()
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        # Qt indexes UTF-16; convert offsets back to Python characters for KRC.
        start, end = line.textStart() * 2, (line.textStart() + line.textLength()) * 2
        value = encoded[start:end].decode("utf-16-le")
        rows.append(LyricRow(value, len(encoded[:start].decode("utf-16-le")), metrics.horizontalAdvance(value)))
    layout.endLayout()
    if not rows:
        rows.append(LyricRow(text, 0, metrics.horizontalAdvance(text)))
    return LyricBlock(tuple(rows), len(rows) * row_height, row_height, metrics.ascent())


def block_flow(blocks, gap, max_height):
    """Reserve the 8% emphasis size so adjacent wrapped sentences cannot overlap."""
    sizes = [min(block.height * 1.08, max_height) for block in blocks]
    centers = []
    bottom = 0.0
    for size in sizes:
        centers.append(bottom + size / 2)
        bottom += size + gap
    return tuple(centers), tuple(sizes)


def scroll_anchor(centers, scroll):
    if not centers:
        return 0.0
    value = max(0, min(len(centers) - 1, scroll))
    before = math.floor(value)
    after = min(len(centers) - 1, before + 1)
    return centers[before] + (centers[after] - centers[before]) * (value - before)


def paint_block(owner, painter, block, font, width, center, scale, color, alpha, highlight=None):
    """Carry the sung prefix into every wrapped row without eliding text."""
    for index, row in enumerate(block.rows):
        x = 18 if owner.settings.alignment == "left" else (width - row.width * scale) / 2
        baseline = center + (-block.height / 2 + index * block.row_height + block.ascent) * scale
        painter.save()
        painter.translate(QPointF(x, baseline))
        painter.scale(scale, scale)
        row_highlight = None if highlight is None else max(0, min(len(row.text), highlight - row.start))
        owner._draw_text(painter, row.text, 0, 0, font, color, alpha, row_highlight)
        painter.restore()
