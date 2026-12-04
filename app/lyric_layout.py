"""Shared wrapping and variable-height positioning for lyrics and their preview."""
from dataclasses import dataclass
from functools import lru_cache
import math
from bisect import bisect_right

from PySide6.QtCore import QPointF
from PySide6.QtGui import QFont, QFontMetricsF, QTextLayout, QTextOption
from .chinese import simplified


@dataclass(frozen=True)
class LyricRow:
    text: str
    start: int
    width: float
    translation: bool = False


@dataclass(frozen=True)
class LyricBlock:
    rows: tuple[LyricRow, ...]
    height: float
    row_height: float
    ascent: float


def wrap_lyric(text, font, width, translation=""):
    block = _wrap(text, font.toString(), max(1, round(width)))
    if not translation:
        return block
    smaller = QFont(font)
    smaller.setPixelSize(max(4, round(font.pixelSize() * .7)))
    translated = _wrap(translation, smaller.toString(), max(1, round(width)))
    rows = block.rows + tuple(LyricRow(row.text, row.start, row.width, True) for row in translated.rows)
    return LyricBlock(rows, block.height + translated.height, block.row_height, block.ascent)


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


@lru_cache(maxsize=24)
def prepare_blocks(content, font_key, width, convert):
    """Only rebuild static text, widths and wrapping when lyrics/style change."""
    font = QFont()
    font.fromString(font_key)
    metrics = QFontMetricsF(font)
    texts = tuple(simplified(text) if convert else text for text, _ in content)
    blocks = tuple(wrap_lyric(text, font, width,
                             simplified(translation) if convert else translation)
                   for text, (_, translation) in zip(texts, content))
    return texts, blocks, max((metrics.horizontalAdvance(text) for text in texts), default=300)


@lru_cache(maxsize=24)
def cached_flow(blocks, gap, max_height):
    return block_flow(blocks, gap, max_height)


def scroll_anchor(centers, scroll, intro_target=None):
    if not centers:
        return 0.0
    if intro_target is not None and intro_target > 0:
        target = min(len(centers)-1,intro_target)
        progress = max(0,min(1,scroll / intro_target))
        return centers[0] + (centers[target]-centers[0]) * progress
    value = max(0, min(len(centers) - 1, scroll))
    before = math.floor(value)
    after = min(len(centers) - 1, before + 1)
    return centers[before] + (centers[after] - centers[before]) * (value - before)


def index_at_anchor(centers, anchor):
    if not centers:
        return 0.0
    before = max(0,min(len(centers)-1,bisect_right(centers,anchor)-1))
    after = min(len(centers)-1,before+1)
    if before == after:
        return float(before)
    return before + max(0,min(1,(anchor-centers[before]) / max(1,centers[after]-centers[before])))


def paint_block(owner, painter, block, font, width, center, scale, color, alpha, highlight=None):
    """Carry the sung prefix into every wrapped row without eliding text."""
    offset = -block.height / 2
    original_length = sum(len(row.text) for row in block.rows if not row.translation)
    translation_length = sum(len(row.text) for row in block.rows if row.translation)
    translated_highlight = None if highlight is None else max(0, min(1, highlight / max(1, original_length))) * translation_length
    for row in block.rows:
        row_font = QFont(font)
        if row.translation:
            row_font.setPixelSize(max(4, round(font.pixelSize() * .7)))
        metrics = QFontMetricsF(row_font)
        if owner.settings.alignment == "right":
            x = width - 18 - row.width * scale
        elif owner.settings.alignment == "center":
            x = (width - row.width * scale) / 2
        else:
            x = 18
        baseline = center + (offset + metrics.ascent()) * scale
        offset += metrics.height() * 1.08
        painter.save()
        painter.translate(QPointF(x, baseline))
        painter.scale(scale, scale)
        row_progress = translated_highlight if row.translation else highlight
        row_highlight = None if row_progress is None else max(0, min(len(row.text), row_progress - row.start))
        owner._draw_text(painter, row.text, 0, 0, row_font, color, alpha, row_highlight)
        painter.restore()
