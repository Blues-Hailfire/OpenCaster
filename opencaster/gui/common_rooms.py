"""
The four house common rooms the Christmas tree can stand in, drawn from how
the books and their official companions describe them:

  Gryffindor   a round tower room in scarlet and gold: a roaring fire, squashy
               armchairs, hangings
  Hufflepuff   round, low and sunny below ground: honey-coloured wood,
               burnished copper, round windows and door, plants everywhere
  Ravenclaw    airy, with tall arched windows, blue and bronze silks, a domed
               ceiling and carpet of stars, books, and a white marble statue
  Slytherin    a long dungeon under the lake: rough stone, greenish lamps on
               chains, a carved mantelpiece, skulls, dark leather

Everything is painted in units of u with the tree's foot at the origin.
render() makes the still part once; paint_live() adds what moves or can go
out: the fire, the lamps and what's outside the windows.
"""

import math
import random
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF, QRadialGradient)

from . import theme as T
from .mascots import mascot

HEARTH_W, HEARTH_H = 1.5, 1.45          # the fireplace's opening
Pt = QPointF


# ── helpers ────────────────────────────────────────────────────────────────────

def _c(colour: str, k: float = 1.0) -> QColor:
    """A colour made lighter (k > 1) or darker."""
    q = QColor(colour)
    return QColor.fromRgbF(*(max(0.0, min(1.0, v * k)) for v in (q.redF(), q.greenF(), q.blueF())))


def _fill(p: QPainter, brush, edge=None, width: float = 0.035):
    p.setPen(QPen(edge, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin) if edge else Qt.NoPen)
    p.setBrush(brush)


def _line(p: QPainter, colour, width: float, *points):
    p.setPen(QPen(QColor(colour), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    p.drawPolyline(QPolygonF([Pt(*q) for q in points]))


def _poly(p: QPainter, *points):
    p.drawPolygon(QPolygonF([Pt(*q) for q in points]))


def _box(p: QPainter, x: float, y: float, w: float, h: float, r: float = 0.0):
    """A box centred on x, standing on y."""
    p.drawRoundedRect(QRectF(x - w / 2, y - h, w, h), r, r)


@lru_cache(maxsize=48)
def _glow_pixmap(colour: str, r: int, dpr: float) -> QPixmap:
    pm = QPixmap(max(1, int(2 * r * dpr)), max(1, int(2 * r * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    g = QRadialGradient(Pt(r, r), r)
    g.setColorAt(0, T.qcolor(colour, 1.0))
    g.setColorAt(0.4, T.qcolor(colour, 0.35))
    g.setColorAt(1, T.qcolor(colour, 0.0))
    p = QPainter(pm)
    p.fillRect(QRectF(0, 0, 2 * r, 2 * r), g)
    p.end()
    return pm


def glow(p: QPainter, x: float, y: float, r: float, colour: str, alpha: float):
    """A soft light.  Drawn once per size and colour: big gradients are slow."""
    if alpha <= 0.004:
        return
    tr = p.worldTransform()
    px = max(1, round(r * tr.m11()))
    at = tr.map(Pt(x, y))
    p.save()
    p.resetTransform()
    p.setOpacity(p.opacity() * min(1.0, alpha))
    p.drawPixmap(Pt(round(at.x()) - px, round(at.y()) - px), _glow_pixmap(colour, px, p.device().devicePixelRatioF()))
    p.restore()


def _arch(x: float, sill: float, w: float, h: float, point: float = 0.0) -> QPainterPath:
    """A window or doorway: straight sides, then a round (or pointed) top."""
    path = QPainterPath(Pt(x - w / 2, sill))
    spring = sill - h + w / 2 + point
    path.lineTo(x - w / 2, spring)
    if point:
        path.quadTo(Pt(x - w / 2, sill - h + 0.25 * w), Pt(x, sill - h))
        path.quadTo(Pt(x + w / 2, sill - h + 0.25 * w), Pt(x + w / 2, spring))
    else:
        path.arcTo(QRectF(x - w / 2, sill - h, w, w), 180, -180)
    path.lineTo(x + w / 2, sill)
    path.closeSubpath()
    return path


def _circle(x: float, y: float, r: float) -> QPainterPath:
    path = QPainterPath()
    path.addEllipse(Pt(x, y), r, r)
    return path


def _foot(x: float) -> float:
    """Where a round room's wall meets the floor: nearer (lower) at the sides."""
    return -1.0 + 0.45 * (x / 6.5) ** 2


def _straight(_x: float) -> float:
    return -0.95


# ── shell: walls, floor, rug ───────────────────────────────────────────────────

def _wall_path(area: QRectF, foot) -> QPainterPath:
    path = QPainterPath(area.topLeft())
    path.lineTo(area.topRight())
    n = 40
    for i in range(n + 1):
        x = area.right() - i * area.width() / n
        path.lineTo(x, foot(x))
    path.closeSubpath()
    return path


def _stones(p: QPainter, area: QRectF, foot, colour: str, seed: int, size: float = 1.0, rough: float = 0.12):
    """A wall of stone blocks."""
    rng = random.Random(seed)
    p.save()
    p.setClipPath(_wall_path(area, foot))
    p.fillRect(area, _c(colour, 0.55))
    y = area.top()
    while y < 0:
        h = 0.52 * size * rng.uniform(0.9, 1.1)
        x = area.left() - rng.uniform(0, 1)
        while x < area.right():
            w = size * rng.uniform(0.7, 1.35)
            _fill(p, _c(colour, 1 + rng.uniform(-rough, rough)))
            p.drawRoundedRect(QRectF(x + 0.02, y + 0.02, w - 0.04, h - 0.04), 0.06, 0.06)
            _line(p, _c(colour, 1.22), 0.02, (x + 0.08, y + 0.05), (x + w - 0.1, y + 0.05))
            x += w
        y += h
    p.restore()


def _planks(p: QPainter, area: QRectF, foot, colour: str, seed: int, width: float = 0.5):
    """A wall of upright boards."""
    rng = random.Random(seed)
    p.save()
    p.setClipPath(_wall_path(area, foot))
    x = area.left()
    while x < area.right():
        w = width * rng.uniform(0.85, 1.15)
        _fill(p, _c(colour, rng.uniform(0.9, 1.08)))
        p.drawRect(QRectF(x, area.top(), w, area.height()))
        _line(p, _c(colour, 0.6), 0.03, (x, area.top()), (x, 0))
        for _ in range(3):
            gx, gy = x + rng.uniform(0.1, w - 0.1), rng.uniform(area.top(), -1)
            _line(p, _c(colour, 0.8), 0.015, (gx, gy), (gx + 0.03, gy + rng.uniform(0.3, 0.9)))
        x += w
    p.restore()


def _floor(p: QPainter, area: QRectF, foot, colour: str, boards: bool):
    path = QPainterPath(area.bottomLeft())
    path.lineTo(area.bottomRight())
    for i in range(41):
        x = area.right() - i * area.width() / 40
        path.lineTo(x, foot(x))
    path.closeSubpath()
    g = QLinearGradient(0, -1, 0, area.bottom())
    g.setColorAt(0, _c(colour, 0.85))
    g.setColorAt(0.35, _c(colour, 1.05))
    g.setColorAt(1, _c(colour, 0.4))
    _fill(p, g)
    p.drawPath(path)
    p.save()
    p.setClipPath(path)
    if boards:
        for i in range(-16, 17):                # running away from us
            _line(p, _c(colour, 0.6), 0.025, (i * 0.62, -1.1), (i * 1.25, area.bottom()))
    else:
        for i in range(-9, 10):
            _line(p, _c(colour, 0.6), 0.03, (i * 1.15, -1.1), (i * 2.1, area.bottom()))
        for y in (-0.62, -0.12, 0.6, 1.55):
            _line(p, _c(colour, 0.6), 0.03, (area.left(), y), (area.right(), y))
    p.restore()
    _line(p, _c(colour, 0.35), 0.09, *((area.left() + i * area.width() / 40, foot(area.left() + i * area.width() / 40))
                                       for i in range(41)))


def _rug(p: QPainter, colour: str, trim: str, y: float = 0.25, rx: float = 3.9, ry: float = 0.85):
    _fill(p, QColor(0, 0, 0, 70))
    p.drawEllipse(Pt(0, y + 0.05), rx + 0.05, ry + 0.04)
    for k, col in ((1.0, trim), (0.955, colour), (0.84, trim), (0.815, _c(colour, 0.82).name())):
        _fill(p, QColor(col))
        p.drawEllipse(Pt(0, y), rx * k, ry * k)


# ── furniture ──────────────────────────────────────────────────────────────────

def _garland(p: QPainter, x0: float, x1: float, y: float, droop: float, seed: int = 1, berries: str = "#d92b3a"):
    """An evergreen garland with berries."""
    rng = random.Random(seed)
    n = max(6, int(abs(x1 - x0) * 14))
    for i in range(n):
        t = i / (n - 1)
        x, gy = x0 + (x1 - x0) * t, y + droop * (1 - (2 * t - 1) ** 2)
        for _ in range(4):
            a, ln = rng.uniform(0, 2 * math.pi), rng.uniform(0.1, 0.19)
            _line(p, rng.choice(("#1f5a2c", "#2f7d3d", "#3c9450")), 0.045, (x, gy),
                  (x + math.cos(a) * ln, gy + math.sin(a) * ln * 0.8))
        if i % 5 == 2:
            _fill(p, QColor(berries))
            for dx in (-0.045, 0.045):
                p.drawEllipse(Pt(x + dx, gy), 0.05, 0.05)


def _stocking(p: QPainter, x: float, y: float, colour: str, cuff: str):
    path = QPainterPath(Pt(x - 0.11, y))
    path.lineTo(x + 0.11, y)
    path.lineTo(x + 0.11, y + 0.36)
    path.cubicTo(Pt(x + 0.32, y + 0.4), Pt(x + 0.34, y + 0.58), Pt(x + 0.16, y + 0.58))
    path.cubicTo(Pt(x - 0.08, y + 0.6), Pt(x - 0.11, y + 0.5), Pt(x - 0.11, y))
    _fill(p, QColor(colour), _c(colour, 0.5), 0.02)
    p.drawPath(path)
    _fill(p, QColor(cuff))
    p.drawRoundedRect(QRectF(x - 0.15, y - 0.03, 0.3, 0.14), 0.05, 0.05)


def _fireplace(p: QPainter, x: float, foot: float, stone: str, shelf: str, house: str, trim: str,
               carved: bool = False):
    """Chimney breast, mantelpiece with garland and stockings, and the
    opening with its logs.  The flames are paint_fire()'s."""
    w, h = HEARTH_W, HEARTH_H
    _fill(p, QColor(0, 0, 0, 60))
    p.drawRect(QRectF(x - w / 2 - 0.42, foot - 2.35, w + 1.05, 2.35))
    _fill(p, _c(stone), _c(stone, 0.45))
    _box(p, x, foot, w + 0.95, 2.3)
    rng = random.Random(3)
    for side in (-1, 1):                        # blocks up both jambs
        for i in range(4):
            _fill(p, _c(stone, rng.uniform(0.9, 1.2)), _c(stone, 0.6), 0.02)
            _box(p, x + side * (w / 2 + 0.24), foot - i * 0.5, 0.42, 0.46, 0.04)
    if carved:                                  # serpents curling up the jambs
        for side in (-1, 1):
            snake = QPainterPath(Pt(x + side * (w / 2 + 0.24), foot - 0.15))
            for i in range(5):
                snake.quadTo(Pt(x + side * (w / 2 + 0.24 + (0.24 if i % 2 else -0.24)), foot - 0.32 - i * 0.34),
                             Pt(x + side * (w / 2 + 0.24), foot - 0.49 - i * 0.34))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_c(trim, 0.75), 0.09, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(snake)
    opening = _arch(x, foot, w, h)
    _fill(p, QColor("#0d0807"), _c(stone, 0.4), 0.06)
    p.drawPath(opening)
    for dx, dy, turn in ((-0.05, 0.12, 8), (0.05, 0.13, -10), (0.0, 0.27, 3)):
        p.save()
        p.translate(x + dx, foot - dy)
        p.rotate(turn)
        _fill(p, QColor("#4a2b18"), QColor("#1d0f07"), 0.02)
        p.drawRoundedRect(QRectF(-0.48, -0.08, 0.96, 0.16), 0.08, 0.08)
        p.restore()
    _fill(p, _c(stone, 0.75), _c(stone, 0.4))
    _box(p, x, foot + 0.14, w + 1.2, 0.16, 0.03)                       # hearthstone
    top = foot - 2.3
    _fill(p, _c(shelf), _c(shelf, 0.45))
    _box(p, x, top + 0.04, w + 1.35, 0.2, 0.04)
    _garland(p, x - w / 2 - 0.6, x + w / 2 + 0.6, top + 0.02, 0.22, seed=8)
    for dx, col, cuff in ((-0.62, house, trim), (0.0, trim, house), (0.62, house, trim)):
        _stocking(p, x + dx, top + 0.2, col, cuff)


def _candle(p: QPainter, x: float, y: float, h: float = 0.3):
    _fill(p, QColor("#efe6cf"))
    _box(p, x, y, 0.09, h, 0.02)


def _armchair(p: QPainter, x: float, y: float, colour: str, trim: str, s: float = 1.0):
    """A squashy armchair, facing us."""
    p.save()
    p.translate(x, y)
    p.scale(s, s)
    _fill(p, QColor(0, 0, 0, 90))
    p.drawEllipse(Pt(0, 0.02), 1.0, 0.16)
    edge = _c(colour, 0.4)
    _fill(p, _c("#3a2114"))
    for side in (-1, 1):
        _box(p, side * 0.62, 0.04, 0.14, 0.2)
    _fill(p, _c(colour, 0.85), edge)
    back = QPainterPath(Pt(-0.68, -0.5))
    back.cubicTo(Pt(-0.86, -1.75), Pt(-0.5, -1.95), Pt(0, -1.95))
    back.cubicTo(Pt(0.5, -1.95), Pt(0.86, -1.75), Pt(0.68, -0.5))
    back.closeSubpath()
    p.drawPath(back)
    _fill(p, _c(colour, 0.55))                  # buttons
    for bx, by in ((-0.3, -1.5), (0.0, -1.55), (0.3, -1.5), (-0.15, -1.2), (0.15, -1.2)):
        p.drawEllipse(Pt(bx, by), 0.035, 0.035)
    _fill(p, _c(colour, 0.95), edge)
    _box(p, 0, -0.12, 1.3, 0.42, 0.08)
    _fill(p, _c(colour, 1.18), edge)
    _box(p, 0, -0.46, 1.12, 0.3, 0.13)          # the cushion
    _fill(p, _c(colour, 1.05), edge)
    for side in (-1, 1):
        _box(p, side * 0.72, -0.1, 0.36, 0.78, 0.17)
    _line(p, trim, 0.03, (-0.62, -0.16), (0.62, -0.16))
    p.restore()


def _sofa(p: QPainter, x: float, y: float, colour: str, trim: str):
    """A long buttoned leather sofa."""
    p.save()
    p.translate(x, y)
    _fill(p, QColor(0, 0, 0, 90))
    p.drawEllipse(Pt(0, 0.03), 1.75, 0.17)
    edge = _c(colour, 0.35)
    _fill(p, _c(trim, 0.7))
    for dx in (-1.35, 1.35):
        _box(p, dx, 0.05, 0.12, 0.2)
    _fill(p, _c(colour, 0.9), edge)
    _box(p, 0, -0.4, 2.9, 1.0, 0.2)
    _fill(p, _c(colour, 0.5))
    for row in range(2):
        for i in range(8 - row):
            p.drawEllipse(Pt(-1.12 + 0.16 * row + i * 0.32, -1.15 + 0.26 * row), 0.032, 0.032)
    _fill(p, _c(colour, 1.0), edge)
    _box(p, 0, -0.1, 2.8, 0.4, 0.06)
    _fill(p, _c(colour, 1.25), edge)
    for dx in (-0.62, 0.62):
        _box(p, dx, -0.42, 1.22, 0.22, 0.09)
    _fill(p, _c(colour, 1.1), edge)
    for side in (-1, 1):
        _box(p, side * 1.45, -0.08, 0.36, 0.85, 0.17)
    p.restore()


def _banner(p: QPainter, x: float, top: float, w: float, h: float, colour: str, trim: str, animal: str):
    """A house hanging: swallow-tailed and trimmed, with the house's animal
    over a chevron."""
    _line(p, trim, 0.07, (x - w / 2 - 0.12, top), (x + w / 2 + 0.12, top))
    cloth = ((x - w / 2, top), (x + w / 2, top), (x + w / 2, top + h), (x, top + h - 0.32), (x - w / 2, top + h))
    g = QLinearGradient(x - w / 2, 0, x + w / 2, 0)
    for at, k in ((0, 0.8), (0.3, 1.1), (0.55, 0.85), (0.8, 1.1), (1, 0.75)):
        g.setColorAt(at, _c(colour, k))
    _fill(p, g, QColor(trim), 0.05)
    _poly(p, *cloth)
    size = w * 0.88
    p.save()
    p.translate(x, top + 0.13 + size / 2)
    p.scale(size, size)
    _fill(p, QColor(trim))
    p.drawPath(mascot(animal))
    p.restore()
    y = max(top + 0.36 + size, top + h * 0.72)
    if y + 0.2 < top + h - 0.32:                # a chevron, if there's room under it
        _line(p, trim, 0.05, (x - w * 0.32, y - 0.12), (x, y + 0.06), (x + w * 0.32, y - 0.12))


def _bookcase(p: QPainter, x: float, foot: float, w: float, h: float, wood: str, spines: tuple, seed: int):
    rng = random.Random(seed)
    _fill(p, _c(wood), _c(wood, 0.4), 0.05)
    _box(p, x, foot, w, h, 0.03)
    rows = int(h / 0.62)
    step = (h - 0.12) / rows
    for r in range(rows):
        base = foot - 0.08 - r * step
        _fill(p, _c(wood, 0.35))
        _box(p, x, base, w - 0.16, step - 0.09)
        bx = x - w / 2 + 0.1
        while bx < x + w / 2 - 0.2:
            bw, bh = rng.uniform(0.06, 0.13), (step - 0.12) * rng.uniform(0.65, 0.95)
            if rng.random() < 0.9:
                col = rng.choice(spines)
                _fill(p, _c(col, rng.uniform(0.75, 1.1)))
                p.drawRect(QRectF(bx, base - bh, bw - 0.012, bh))
                _fill(p, _c(col, 1.6))
                p.drawRect(QRectF(bx, base - bh * 0.8, bw - 0.012, 0.025))
            bx += bw
    _fill(p, _c(wood, 1.15), _c(wood, 0.4))
    _box(p, x, foot - h + 0.05, w + 0.14, 0.12, 0.02)


def _window(p: QPainter, path: QPainterPath, frame: str, sky: tuple):
    """The frame and the night outside."""
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(_c(frame, 0.5), 0.3, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
    p.drawPath(path)
    p.setPen(QPen(_c(frame), 0.2, Qt.SolidLine, Qt.FlatCap, Qt.RoundJoin))
    p.drawPath(path)
    r = path.boundingRect()
    g = QLinearGradient(0, r.top(), 0, r.bottom())
    g.setColorAt(0, QColor(sky[0]))
    g.setColorAt(1, QColor(sky[1]))
    _fill(p, g)
    p.drawPath(path)


def _bars(p: QPainter, path: QPainterPath, colour: str, bars: list):
    p.save()
    p.setClipPath(path, Qt.IntersectClip)
    for a, b in bars:
        _line(p, colour, 0.05, a, b)
    p.restore()


def _lattice(path: QPainterPath, nx: int, ny: int) -> list:
    r = path.boundingRect()
    return ([((r.left() + r.width() * i / nx, r.top()), (r.left() + r.width() * i / nx, r.bottom())) for i in range(1, nx)]
            + [((r.left(), r.top() + r.height() * i / ny), (r.right(), r.top() + r.height() * i / ny))
               for i in range(1, ny)])


def _plant(p: QPainter, x: float, y: float, kind: str, s: float = 1.0, seed: int = 0):
    """A potted plant standing on y: cactus, fern or ivy."""
    rng = random.Random(seed)
    p.save()
    p.translate(x, y)
    p.scale(s, s)
    if kind == "cactus":
        _fill(p, QColor("#4f8f4a"), QColor("#234a22"), 0.02)
        _box(p, 0, -0.2, 0.2, 0.45, 0.1)
        _box(p, 0.15, -0.36, 0.1, 0.18, 0.05)
        _fill(p, QColor("#ff8fb3"))
        p.drawEllipse(Pt(0, -0.66), 0.05, 0.04)
    else:
        for _ in range(16):
            a = rng.uniform(-1.4, 1.4)
            ln = rng.uniform(0.3, 0.6)
            tip = (math.sin(a) * ln, -0.22 - math.cos(a) * ln * 0.8 + (0.55 * abs(math.sin(a)) if kind == "ivy" else 0))
            leaf = QPainterPath(Pt(0, -0.2))
            leaf.quadTo(Pt(tip[0] * 0.5, -0.5), Pt(*tip))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(rng.choice(("#3f8f45", "#5cab4f", "#2f7038"))), 0.055, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(leaf)
    _fill(p, QColor("#c47a3d"), QColor("#5e3215"), 0.02)
    _poly(p, (-0.18, -0.24), (0.18, -0.24), (0.13, 0), (-0.13, 0))
    _line(p, "#eeb079", 0.03, (-0.13, -0.18), (-0.1, -0.05))
    p.restore()


def _skull(p: QPainter, x: float, y: float):
    _fill(p, QColor("#cfd3c0"), QColor("#4a4f42"), 0.015)
    p.drawEllipse(Pt(x, y - 0.19), 0.14, 0.13)
    _box(p, x, y, 0.15, 0.12, 0.03)
    _fill(p, QColor("#1a211a"))
    for side in (-1, 1):
        p.drawEllipse(Pt(x + side * 0.055, y - 0.18), 0.035, 0.04)


# ── the rooms ──────────────────────────────────────────────────────────────────

def _gryffindor(p: QPainter, area: QRectF, room: "Room"):
    _stones(p, area, _foot, "#6b4438", 2)
    p.save()                                    # scarlet hangings between pilasters
    p.setClipPath(_wall_path(area, _foot))
    for x in (-6.35, -1.75, 1.75, 5.75):
        _fill(p, _c("#7d5444"), _c("#2e1a14"))
        p.drawRect(QRectF(x - 0.17, area.top(), 0.34, 8))
    g = QLinearGradient(0, area.top(), 0, area.top() + 1.0)
    g.setColorAt(0, QColor("#2a130d"))
    g.setColorAt(1, QColor("#46241a"))
    _fill(p, g, QColor("#1d0c08"), 0.05)
    p.drawRect(QRectF(area.left(), area.top(), area.width(), 0.5))     # beams
    for i in range(-7, 8):
        p.drawRect(QRectF(i * 1.05 - 0.12, area.top() + 0.35, 0.24, 0.36))
    p.restore()
    for i in range(-2, 2):
        _garland(p, i * 3.6, i * 3.6 + 3.6, area.top() + 0.75, 0.5, seed=20 + i)
    _floor(p, area, _foot, "#5c3420", boards=True)
    _banner(p, room.hearth, -5.95, 1.2, 2.05, "#a3161f", "#e6b84a", "lion")
    _fireplace(p, room.hearth, _foot(room.hearth), "#84604f", "#5a321d", "#a3161f", "#e6b84a")
    for dx in (-0.95, 0.95):
        _candle(p, room.hearth + dx, _foot(room.hearth) - 2.45)
    _banner(p, -2.35, -5.4, 0.82, 2.4, "#a3161f", "#e6b84a", "lion")
    for path in room.windows:
        _window(p, path, "#a07a5c", ("#0d1638", "#33457d"))
    for side in (-1, 1):                        # curtains at the window
        _fill(p, _c("#8e1420"), _c("#4a0a10"))
        c = QPainterPath(Pt(3.1 + side * 0.5, -5.75))
        c.lineTo(3.1 + side * 1.05, -5.75)
        c.lineTo(3.1 + side * 1.0, -2.0)
        c.lineTo(3.1 + side * 0.72, -2.0)
        c.quadTo(Pt(3.1 + side * 0.9, -4.0), Pt(3.1 + side * 0.5, -5.75))
        p.drawPath(c)
        _line(p, "#e6b84a", 0.07, (3.1 + side * 0.76, -3.6), (3.1 + side * 1.03, -3.6))
    _line(p, "#e6b84a", 0.08, (1.95, -5.75), (4.25, -5.75))
    _bookcase(p, 4.98, _foot(4.98), 1.15, 3.3, "#5a321d", ("#8e1420", "#b5832e", "#3f5a3c", "#6b4a2c"), 5)
    _rug(p, "#8e1420", "#d9a53f")
    _armchair(p, 4.35, 0.55, "#b01c28", "#e6b84a", 1.12)
    _armchair(p, -6.0, 0.85, "#b01c28", "#e6b84a", 1.12)


def _hufflepuff(p: QPainter, area: QRectF, room: "Room"):
    _planks(p, area, _foot, "#b9782f", 4)
    ceiling = QPainterPath(area.topLeft())      # low and rounded, like a sett
    ceiling.lineTo(area.topRight())
    ceiling.lineTo(area.right(), -4.4)
    ceiling.quadTo(Pt(0, -7.6), Pt(area.left(), -4.4))
    ceiling.closeSubpath()
    _fill(p, QColor("#7d4a1c"), QColor("#3f230b"), 0.12)
    p.drawPath(ceiling)
    p.save()
    p.setClipPath(ceiling, Qt.IntersectClip)
    for i in range(-6, 7):
        _line(p, "#4f2d10", 0.16, (i * 1.15, -4.2), (i * 0.5, area.top() - 1))
    p.restore()
    _floor(p, area, _foot, "#8a5524", boards=True)
    # the round door to the dormitories
    _fill(p, _c("#6b3f17"), _c("#2e1906"), 0.05)
    p.drawEllipse(Pt(5.35, -1.75), 1.18, 1.18)
    _fill(p, _c("#c98a3c"), _c("#5e3812"), 0.05)
    p.drawEllipse(Pt(5.35, -1.75), 0.98, 0.98)
    p.save()
    p.setClipPath(_circle(5.35, -1.75, 0.96), Qt.IntersectClip)
    for i in range(-3, 4):
        _line(p, "#8a5a22", 0.03, (5.35 + i * 0.28, -3), (5.35 + i * 0.28, -0.5))
    for y in (-2.25, -1.25):
        _line(p, "#c47a3d", 0.13, (4.2, y), (6.5, y))
    p.restore()
    _fill(p, QColor("#f0b27a"), QColor("#5e3215"), 0.02)
    p.drawEllipse(Pt(4.72, -1.75), 0.09, 0.09)
    for path in room.windows:
        _window(p, path, "#d08a4a", ("#16224a", "#46598f"))
    for y, x0, x1, pots in ((-2.35, 2.35, 3.95, (("cactus", 2.6), ("fern", 3.1), ("cactus", 3.62))),
                            (-1.45, 2.55, 4.0, (("fern", 2.95), ("cactus", 3.5)))):
        for i, (kind, x) in enumerate(pots):
            _plant(p, x, y - 0.05, kind, 0.85, seed=int(x * 10))
        shelf = QPainterPath(Pt(x0, y - 0.06))
        shelf.quadTo(Pt((x0 + x1) / 2, y + 0.12), Pt(x1, y - 0.06))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#5e3812"), 0.12, Qt.SolidLine, Qt.RoundCap))
        p.drawPath(shelf)
    for x, y, seed in ((-2.5, -4.35, 1), (2.15, -4.55, 2), (5.6, -3.7, 3), (-5.85, -3.75, 4)):     # hanging from the ceiling
        _line(p, "#d08a4a", 0.025, (x, -7.2), (x - 0.16, y - 0.2))
        _line(p, "#d08a4a", 0.025, (x, -7.2), (x + 0.16, y - 0.2))
        _plant(p, x, y, "ivy", 1.15, seed)
    _fireplace(p, room.hearth, _foot(room.hearth), "#c08038", "#9a5d22", "#e9b62f", "#2a2320")
    for dx, r in ((-0.98, 0.27), (0.98, 0.27)):             # copper plates over the fire
        _fill(p, QColor("#c47a3d"), QColor("#5e3215"), 0.03)
        p.drawEllipse(Pt(room.hearth + dx, -3.75), r, r)
        _line(p, "#f3c08c", 0.03, (room.hearth + dx - r * 0.5, -3.75 - r * 0.45), (room.hearth + dx, -3.75 - r * 0.68))
    _garland(p, area.left() + 0.4, -2.9, -5.0, 0.35, seed=31, berries="#f2c230")
    _banner(p, room.hearth, -5.0, 1.15, 1.8, "#e2aa1e", "#2a2320", "badger")
    _garland(p, 2.9, area.right() - 0.4, -5.0, 0.35, seed=32, berries="#f2c230")
    _rug(p, "#d39a22", "#2a2320")
    _armchair(p, 4.25, 0.6, "#dda726", "#2a2320", 1.12)
    _armchair(p, -6.0, 0.85, "#3a322d", "#e9b62f", 1.12)


def _ravenclaw(p: QPainter, area: QRectF, room: "Room"):
    wall = _wall_path(area, _foot)
    g = QLinearGradient(0, area.top(), 0, -1)
    g.setColorAt(0, QColor("#4b608c"))
    g.setColorAt(1, QColor("#7487a8"))
    _fill(p, g)
    p.drawPath(wall)
    dome = QPainterPath(area.topLeft())
    dome.lineTo(area.topRight())
    dome.lineTo(area.right(), -5.15)
    dome.quadTo(Pt(0, -7.3), Pt(area.left(), -5.15))
    dome.closeSubpath()
    _fill(p, QColor("#101b45"), QColor("#a8743c"), 0.12)
    p.drawPath(dome)
    p.save()
    p.setClipPath(dome, Qt.IntersectClip)
    _stars(p, QRectF(area.left(), area.top(), area.width(), 2.6), 90, 6)
    p.restore()
    for x in (-6.2, -3.15, -1.8, 1.8, 3.6, 5.35):           # slim columns
        _fill(p, _c("#93a5c4"), _c("#3b4a6b"), 0.03)
        p.drawRect(QRectF(x - 0.09, -5.9 + 0.022 * x * x, 0.18, _foot(x) + 5.9 - 0.022 * x * x))
        _fill(p, _c("#a8743c"))
        _box(p, x, -5.75 + 0.022 * x * x, 0.34, 0.14)
    _floor(p, area, _foot, "#1b2a5e", boards=False)
    _fill(p, QColor("#1b2a5e"))                             # a midnight carpet of stars covers the flags
    carpet = QPainterPath(Pt(area.left(), area.bottom()))
    for i in range(41):
        x = area.left() + i * area.width() / 40
        carpet.lineTo(x, _foot(x) + 0.12)
    carpet.lineTo(area.bottomRight())
    p.drawPath(carpet)
    p.save()
    p.setClipPath(carpet, Qt.IntersectClip)
    _stars(p, QRectF(area.left(), -0.8, area.width(), area.bottom() + 0.8), 70, 9, 0.75)
    p.restore()
    for path in room.windows:
        _window(p, path, "#b9c5da", ("#0b1540", "#4a68ad"))
        r = path.boundingRect()                             # mountains outside
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        _fill(p, QColor("#22305f"))
        x, b = r.center().x(), r.bottom()
        _poly(p, (x - 1.2, b), (x - 0.35, b - 1.0), (x + 0.1, b - 0.45), (x + 0.4, b - 0.8), (x + 1.2, b))
        _fill(p, QColor("#dfe8f6"))
        _poly(p, (x - 0.52, b - 0.8), (x - 0.35, b - 1.0), (x - 0.2, b - 0.8), (x - 0.35, b - 0.72))
        p.restore()
        for side in (-1, 1):                                # silks
            edge = x + side * (r.width() / 2 + 0.2)
            _fill(p, _c("#2b4fa8" if side < 0 else "#a8743c"), _c("#14224a"), 0.02)
            s = QPainterPath(Pt(x + side * 0.1, r.top() - 0.3))
            s.lineTo(edge, r.top() - 0.3)
            s.lineTo(edge, r.bottom() + 0.3)
            s.quadTo(Pt(x + side * r.width() * 0.52, r.center().y()), Pt(x + side * 0.1, r.top() - 0.3))
            p.drawPath(s)
    _bookcase(p, -2.48, _foot(-2.48), 1.05, 3.6, "#5b4330", ("#2b4fa8", "#a8743c", "#6f86b8", "#39456b", "#7a3b36"), 7)
    _fireplace(p, room.hearth, _foot(room.hearth), "#a9b6cc", "#8a5d30", "#2b4fa8", "#c08a4c")
    _garland(p, -1.6, -6.1, -5.55, 0.35, seed=41, berries="#dfe8f6")
    _banner(p, room.hearth, -5.35, 1.2, 1.85, "#24458f", "#c08a4c", "eagle")
    for dx in (-0.95, 0.95):
        _candle(p, room.hearth + dx, _foot(room.hearth) - 2.45)
    _statue(p, 5.75, _foot(5.75) + 0.25)
    _garland(p, 1.6, 6.1, -5.55, 0.35, seed=42, berries="#dfe8f6")
    _rug(p, "#24458f", "#c08a4c")
    _armchair(p, 4.1, 0.62, "#2b4fa8", "#c08a4c", 1.1)
    _armchair(p, -6.2, 0.85, "#2b4fa8", "#c08a4c", 1.1)


def _stars(p: QPainter, area: QRectF, n: int, seed: int, k: float = 1.0):
    rng = random.Random(seed)
    for _ in range(n):
        x, y = rng.uniform(area.left(), area.right()), rng.uniform(area.top(), area.bottom())
        r = rng.choice((0.02, 0.025, 0.03, 0.09)) * k
        _fill(p, T.qcolor("#f0d9a0", rng.uniform(0.55, 0.95)))
        if r < 0.05:
            p.drawEllipse(Pt(x, y), r, r)
        else:
            _poly(p, *((x + math.sin(i * math.pi / 4) * r * (1 if i % 2 == 0 else 0.35),
                        y - math.cos(i * math.pi / 4) * r * (1 if i % 2 == 0 else 0.35)) for i in range(8)))


def _statue(p: QPainter, x: float, y: float):
    """A witch in white marble wearing a diadem, on a plinth."""
    white, shade = QColor("#eef1f6"), QColor("#8d99ae")
    _fill(p, _c("#c3ccdb"), shade, 0.03)
    _box(p, x, y, 1.0, 0.7, 0.03)
    _box(p, x, y - 0.68, 0.84, 0.12, 0.03)
    _fill(p, white, shade, 0.03)
    robe = QPainterPath(Pt(x - 0.38, y - 0.8))
    robe.cubicTo(Pt(x - 0.28, y - 1.6), Pt(x - 0.34, y - 2.2), Pt(x - 0.12, y - 2.4))
    robe.lineTo(x + 0.12, y - 2.4)
    robe.cubicTo(Pt(x + 0.34, y - 2.2), Pt(x + 0.28, y - 1.6), Pt(x + 0.38, y - 0.8))
    robe.closeSubpath()
    p.drawPath(robe)
    for dx in (-0.16, 0.0, 0.16):
        _line(p, "#b9c3d3", 0.025, (x + dx * 0.6, y - 1.7), (x + dx, y - 0.86))
    _fill(p, _c("#d5dbe6"), shade, 0.03)
    p.drawEllipse(Pt(x, y - 2.58), 0.21, 0.25)              # hair, then face
    _fill(p, white)
    p.drawEllipse(Pt(x, y - 2.57), 0.13, 0.17)
    _line(p, "#c08a4c", 0.04, (x - 0.17, y - 2.72), (x, y - 2.78), (x + 0.17, y - 2.72))
    _fill(p, QColor("#4a8dff"))
    p.drawEllipse(Pt(x, y - 2.8), 0.04, 0.05)
    _fill(p, _c("#24458f"), _c("#14224a"), 0.02)            # a book in her hands
    _box(p, x, y - 1.75, 0.34, 0.24, 0.02)


def _slytherin(p: QPainter, area: QRectF, room: "Room"):
    _stones(p, area, _straight, "#3d4d44", 6, 1.15, 0.2)
    p.save()                                                # a low vault: ribs springing from the walls
    p.setClipPath(_wall_path(area, _straight))
    vault = QPainterPath(area.topLeft())
    vault.lineTo(area.topRight())
    vault.lineTo(area.right(), -5.6)
    for a, b in ((5.6, 1.9), (1.9, -1.9), (-1.9, -5.6)):
        vault.lineTo(a, -5.6)
        vault.quadTo(Pt((a + b) / 2, -7.4), Pt(b, -5.6))
    vault.lineTo(area.left(), -5.6)
    vault.closeSubpath()
    _fill(p, QColor("#1a241f"), QColor("#56695d"), 0.16)
    p.drawPath(vault)
    for x in (-5.6, -1.9, 1.9, 5.6):
        _fill(p, _c("#4b5e53"), _c("#17201b"))
        p.drawRect(QRectF(x - 0.2, -5.6, 0.4, 5))
        _box(p, x, -5.4, 0.62, 0.22)
    p.restore()
    _floor(p, area, _straight, "#2f3a35", boards=False)
    for path in room.windows:
        _window(p, path, "#5d7166", ("#0f5a48", "#08322c"))
    _fireplace(p, room.hearth, _straight(0), "#55665c", "#26302b", "#14663c", "#b9c4c0", carved=True)
    for dx in (-0.85, 0.0, 0.85):
        _skull(p, room.hearth + dx, _straight(0) - 2.44)
    _garland(p, -5.5, -2.0, -5.35, 0.3, seed=51, berries="#cfd8d4")
    _banner(p, room.hearth, -5.45, 1.2, 1.85, "#125a35", "#b9c4c0", "serpent")
    _banner(p, -2.45, -5.1, 0.82, 2.4, "#125a35", "#b9c4c0", "serpent")
    for x, y, _r, _col in room.lamps:
        links = int((y + 7.3) / 0.16)
        for i in range(links):
            _line(p, "#6d7a72", 0.03, (x + (0.025 if i % 2 else -0.025), -7.2 + i * 0.16),
                  (x + (-0.025 if i % 2 else 0.025), -7.06 + i * 0.16))
        _fill(p, QColor("#24493a"), QColor("#77857c"), 0.04)
        p.drawEllipse(Pt(x, y), 0.24, 0.24)
        _line(p, "#77857c", 0.05, (x - 0.12, y - 0.24), (x + 0.12, y - 0.24))
    _garland(p, 2.0, 5.5, -5.35, 0.3, seed=52, berries="#cfd8d4")
    _rug(p, "#125a35", "#9fada6")
    _sofa(p, 4.5, 0.5, "#1d3a2c", "#9fada6")
    _armchair(p, -5.8, 0.8, "#1d3a2c", "#9fada6", 1.1)


@dataclass(frozen=True)
class Room:
    paint: Callable
    hearth: float                       # x of the fireplace
    foot: Callable                      # x → where the wall meets the floor
    windows: tuple                      # glass, as paths
    panes: tuple                        # each window's (across, up) panes
    bars: str                           # their colour
    outside: str                        # "snow" | "grass" | "lake"
    lamps: tuple                        # (x, y, glow radius, colour): go out with Nox
    baubles: tuple

    def paint_live(self, p: QPainter, t: float, area: QRectF, hearth: float, lamps: float, ice: float = 0.0,
                   roar: float = 0.0):
        for i, (path, panes) in enumerate(zip(self.windows, self.panes)):
            p.save()
            p.setClipPath(path, Qt.IntersectClip)
            (self._lake if self.outside == "lake" else self._snow)(p, path.boundingRect(), t, i)
            p.restore()
            _bars(p, path, self.bars, _lattice(path, *panes))
        self.paint_fire(p, t, hearth, roar)
        self._ice(p, ice)
        for i, (x, y, r, colour) in enumerate(self.lamps):
            f = lamps * (0.9 + 0.1 * math.sin(t * 7 + i * 2.3) * math.sin(t * 3.1 + i))
            glow(p, x, y, r, colour, 0.6 * f)
            _fill(p, T.qcolor(QColor(colour).lighter(135).name(), max(0.0, min(1.0, f))))
            p.drawEllipse(Pt(x, y), 0.055 if self.outside != "lake" else 0.19, 0.1 if self.outside != "lake" else 0.19)

    def _snow(self, p: QPainter, r: QRectF, t: float, seed: int):
        rng = random.Random(60 + seed)
        if self.outside == "grass":             # the window is at ground level
            _fill(p, QColor("#dfe8f6"))
            p.drawEllipse(Pt(r.center().x(), r.bottom() + 0.55), r.width(), 0.85)
            for _ in range(12):
                x, h = rng.uniform(r.left(), r.right()), rng.uniform(0.25, 0.6)
                sway = 0.05 * math.sin(t * 1.3 + x * 3)
                _line(p, "#4d8a45", 0.035, (x, r.bottom()), (x + sway, r.bottom() - h))
                if rng.random() < 0.35:         # a dandelion clock
                    _fill(p, T.qcolor("#ffffff", 0.85))
                    p.drawEllipse(Pt(x + sway, r.bottom() - h), 0.07, 0.07)
        for _ in range(int(16 * r.width() * r.height())):
            depth, y0, x0, ph = rng.uniform(0.5, 1), rng.random(), rng.random(), rng.uniform(0, 9)
            y = r.top() + (y0 + t * 0.11 * depth) % 1.0 * r.height()
            x = r.left() + x0 * r.width() + 0.08 * math.sin(t * 0.9 + ph)
            _fill(p, T.qcolor("#ffffff", 0.8 * depth))
            p.drawEllipse(Pt(x, y), 0.032 * depth, 0.032 * depth)

    @staticmethod
    def _lake(p: QPainter, r: QRectF, t: float, seed: int):
        """Down in the lake: shafts of light, weed, bubbles and passing fish."""
        for i in range(3):
            x = r.left() + (i + 0.5) / 3 * r.width() + 0.15 * math.sin(t * 0.5 + i * 2 + seed)
            _fill(p, T.qcolor("#7fe0b8", 0.10 + 0.05 * math.sin(t * 0.8 + i)))
            _poly(p, (x - 0.08, r.top()), (x + 0.08, r.top()), (x + 0.35, r.bottom()), (x - 0.15, r.bottom()))
        rng = random.Random(80 + seed)
        for _ in range(5):
            x, h, ph = rng.uniform(r.left(), r.right()), rng.uniform(0.4, 1.1), rng.uniform(0, 6)
            weed = QPainterPath(Pt(x, r.bottom()))
            weed.quadTo(Pt(x + 0.18 * math.sin(t * 0.8 + ph), r.bottom() - h / 2), Pt(x + 0.12 * math.sin(t * 0.8 + ph + 1), r.bottom() - h))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#0b4a35"), 0.07, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(weed)
        for i in range(2):                      # one shoal swims past all the windows in turn
            x = -1 + (t * 0.35 + i * 4.3) % 10.0
            y = -3.6 + i * 0.8 + 0.1 * math.sin(t * 1.7 + i)
            _fill(p, QColor("#062821"))
            p.drawEllipse(Pt(x, y), 0.22, 0.09)
            wag = 0.05 * math.sin(t * 9 + i)
            _poly(p, (x - 0.18, y), (x - 0.36, y - 0.1 + wag), (x - 0.36, y + 0.1 + wag))
        for _ in range(7):
            x0, y0 = rng.random(), rng.random()
            y = r.bottom() - (y0 + t * 0.12) % 1.0 * r.height()
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(T.qcolor("#b8f5dd", 0.5), 0.015))
            p.drawEllipse(Pt(r.left() + x0 * r.width() + 0.04 * math.sin(t * 3 + x0 * 9), y), 0.035, 0.035)

    def _ice(self, p: QPainter, k: float):
        """Glacius: a sheet of ice over the opening, rime round it, icicles."""
        if k < 0.01:
            return
        x, y = self.hearth, self.foot(self.hearth)
        rng = random.Random(14)
        arch = _arch(x, y, HEARTH_W, HEARTH_H)
        glow(p, x, y - 0.7, 1.9, "#8fd8ff", 0.45 * k)
        sheet = QLinearGradient(x - 0.7, y - HEARTH_H, x + 0.7, y)
        for at, colour, a in ((0, "#f2fbff", 0.85), (0.45, "#8fcdf0", 0.6), (0.6, "#dff4ff", 0.75), (1, "#6fb4e0", 0.7)):
            sheet.setColorAt(at, T.qcolor(colour, a * k))
        _fill(p, sheet, T.qcolor("#f2fbff", k), 0.09)
        p.drawPath(arch)
        p.save()
        p.setClipPath(arch, Qt.IntersectClip)
        for _ in range(7):                      # cracks and glints in the ice
            cx, cy = x + rng.uniform(-0.6, 0.6), y - rng.uniform(0.1, 1.2)
            a = rng.uniform(0, math.pi)
            for turn in (0, 0.7, -0.8):
                ln = rng.uniform(0.15, 0.4)
                _line(p, T.qcolor("#ffffff", 0.7 * k), 0.02, (cx, cy),
                      (cx + math.cos(a + turn) * ln, cy - math.sin(a + turn) * ln))
        p.restore()
        _fill(p, T.qcolor("#eefaff", 0.92 * k))
        half = (HEARTH_W + 1.35) / 2
        for i in range(17):                     # hanging from the mantelpiece
            ix, ln = x - half + 2 * half * i / 16, rng.uniform(0.15, 0.55) * k
            _poly(p, (ix - 0.055, y - 2.28), (ix + 0.055, y - 2.28), (ix, y - 2.28 + ln))
        for i in range(12):                     # rime along the hearthstone
            p.drawEllipse(Pt(x - 1.2 + i * 2.4 / 11, y + 0.02), rng.uniform(0.12, 0.24), 0.06 * k)

    def paint_fire(self, p: QPainter, t: float, k: float, roar: float = 0.0):
        """The fire in the hearth and its light on the room; k 0 = out, roar
        1 = just fed by Incendio."""
        if k < 0.01:
            return
        x, y = self.hearth, self.foot(self.hearth)
        f = k * (0.88 + 0.07 * math.sin(t * 8.3) + 0.05 * math.sin(t * 19.1 + 1))
        glow(p, x, y - 0.6, 5.0, "#ff9a3c", 0.42 * f * (1 + 0.8 * roar))
        p.save()
        p.setClipPath(_arch(x, y, HEARTH_W - 0.06, HEARTH_H - 0.04), Qt.IntersectClip)
        glow(p, x, y - 0.3, 1.2, "#ff7a2f", 0.8 * f)
        for size, colour in ((1.0, "#d9481a"), (0.74, "#ff8a24"), (0.48, "#ffc65a"), (0.25, "#fff6cf")):
            _fill(p, T.qcolor(colour, 0.92 * k))
            for i, (dx, s) in enumerate(((-0.45, 0.7), (-0.2, 1.0), (0.06, 1.2), (0.3, 0.95), (0.5, 0.65))):
                h = s * size * k * (1 + 0.5 * roar) * (0.95 + 0.2 * math.sin(t * 8 + i * 2.1) + 0.1 * math.sin(t * 17 + i * 5))
                w, sway = 0.2 * size, 0.07 * math.sin(t * 5 + i * 1.4)
                flame = QPainterPath(Pt(x + dx, y - 0.16))
                flame.cubicTo(Pt(x + dx - w * 1.3, y - 0.2), Pt(x + dx - w * 0.6, y - 0.2 - h * 0.5),
                              Pt(x + dx + sway, y - 0.2 - h))
                flame.cubicTo(Pt(x + dx + w * 0.6, y - 0.2 - h * 0.5), Pt(x + dx + w * 1.3, y - 0.2), Pt(x + dx, y - 0.16))
                p.drawPath(flame)
        p.restore()


def _mantel_candles(hearth: float) -> tuple:
    y = _foot(hearth) - 2.83
    return tuple((hearth + dx, y, 0.75, "#ffc46a") for dx in (-0.95, 0.95))


ROOMS = {
    "Gryffindor": Room(_gryffindor, -4.2, _foot, (_arch(3.1, -2.3, 1.35, 3.0, 0.45),), ((3, 5),), "#4d3527", "snow",
                       _mantel_candles(-4.2) + ((1.75, -3.9, 1.0, "#ffc46a"), (-1.75, -3.9, 1.0, "#ffc46a"),
                                                (5.75, -3.9, 1.0, "#ffc46a")),
                       ("#d92b3a", "#ffcf4a", "#a3161f", "#f0d9a0")),
    "Hufflepuff": Room(_hufflepuff, -4.2, _foot, (_circle(2.75, -3.75, 0.55), _circle(4.15, -3.75, 0.55)),
                       ((2, 2), (2, 2)), "#8a5524", "grass",
                       ((-1.9, -3.4, 1.1, "#ffd27a"), (1.75, -3.2, 1.1, "#ffd27a"), (3.45, -3.2, 0.9, "#ffd27a"),
                        (-5.75, -2.9, 1.0, "#ffd27a")),
                       ("#ffcf4a", "#2a2320", "#e9b62f", "#c47a3d")),
    "Ravenclaw": Room(_ravenclaw, -4.4, _foot, (_arch(2.7, -1.9, 1.05, 3.4), _arch(4.48, -1.9, 1.05, 3.4)),
                      ((2, 5), (2, 5)), "#8fa0bd", "snow",
                      _mantel_candles(-4.4) + ((-1.8, -3.6, 1.0, "#ffe2a8"), (1.8, -3.6, 1.0, "#ffe2a8"),
                                               (3.6, -3.6, 0.9, "#ffe2a8")),
                      ("#4a8dff", "#c08a4c", "#24458f", "#e8eef8")),
    "Slytherin": Room(_slytherin, -4.0, _straight, (_arch(2.75, -2.0, 1.0, 2.8, 0.35), _arch(3.95, -2.0, 1.0, 2.8, 0.35),
                                                   _arch(6.35, -2.0, 1.0, 2.8, 0.35)),
                      ((2, 4), (2, 4), (2, 4)), "#33433b", "lake",
                      ((-2.6, -5.75, 1.7, "#7dffb0"), (-5.3, -5.55, 1.7, "#7dffb0"), (2.1, -5.65, 1.7, "#7dffb0"),
                       (5.05, -4.4, 1.7, "#7dffb0")),
                      ("#2fbf71", "#cfd8d4", "#14663c", "#e8eef8")),
}


def render(room: Room, size: QSize, dpr: float, area: QRectF, frame: QPainterPath) -> QPixmap:
    """The room's still part, with the film grain and vignette of the other scenes."""
    img = QImage(max(1, int(size.width() * dpr)), max(1, int(size.height() * dpr)),
                 QImage.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(Qt.transparent)
    u = size.width() / area.width()
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setClipPath(frame)
    p.translate(-area.left() * u, -area.top() * u)
    p.scale(u, u)
    room.paint(p, area, room)
    shade = QLinearGradient(0, 0.6, 0, area.bottom())       # dark at the bottom, behind the caption
    shade.setColorAt(0, QColor(0, 0, 0, 0))
    shade.setColorAt(1, QColor(0, 0, 0, 190))
    p.fillRect(area, shade)
    p.end()
    w, h = img.width(), img.height()
    px = np.frombuffer(img.bits(), np.uint8).reshape(h, img.bytesPerLine() // 4, 4)[:, :w]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.hypot((xx - w / 2) / (w * 0.62), (yy - h * 0.5) / (h * 0.7))
    k = 0.6 * (1 - 0.6 * np.clip(r - 0.45, 0, 1) ** 1.2)    # evening: the lights do the lighting
    grain = np.random.default_rng(7).normal(0.0, 4.0, (h, w)).astype(np.float32)
    rgb = px[..., :3].astype(np.float32) * k[..., None] + grain[..., None]
    px[..., :3] = np.clip(rgb, 0, px[..., 3:4])             # premultiplied: never above alpha
    return QPixmap.fromImage(img)
