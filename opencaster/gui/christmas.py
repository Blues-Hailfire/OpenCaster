"""
The enchanted Christmas tree: opencaster.christmas drawn in the
jack-o'-lantern scene's style (see .pumpkin, which does the animation, the
cues and the grading).  It stands in the selected house's common room
(.common_rooms, in full colour, washed by each spell's hue for a moment), or
with no house chosen in a snowy village: grey art graded through one hue.
A fire burns or snow falls all the time, so this scene animates while it's
on screen.

The tree stands at the origin, tip up, in units of `u`.  The poinsettias
belong to the ground, not the tree.  Each present is a little body of its own
(Gift): Wingardium Leviosa steers them, other spells throw them about.
"""

import math
import random

from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF,
                           QRadialGradient)

from ..christmas import FLOATING, FLOWN, LOCKED, OPEN, TIDY, TUMBLED, ChristmasTree
from . import common_rooms
from . import theme as T
from .pumpkin import (BOUNCE, GRAVITY, LAND_SPEED, PumpkinScene, _grey, _mix_grade, _smooth, grade_for,
                      ink)
from .widgets import draw_star

# Branch tiers, bottom first: top y, bottom y, half-width (u), grey level
TIERS = ((-3.0, -0.75, 2.0, 0.30), (-3.95, -2.1, 1.5, 0.36), (-4.75, -3.15, 1.05, 0.42))
STAR = (0.0, -4.95)
PINE = (142.0, 0.62)                 # the tree's own hue
# Strings of lights: y, half-width, droop
SWAGS = ((-3.55, 0.62, 0.18), (-2.65, 0.95, 0.24), (-1.85, 1.02, 0.24), (-1.2, 1.5, 0.26))
LIGHT_COLOURS = ("#ff4d4d", "#ffd34d", "#4dc3ff", "#5dff8a", "#ff8af0")
ICY_LIGHTS = ("#bfeaff", "#ffffff", "#8fd3ff")
WASH_S = 3.5                         # how long a spell's hue lingers in a common room
BAUBLES = ((-0.32, -3.95, "#e23b3b"), (0.36, -3.42, "#ffcf4a"), (-0.62, -3.3, "#4a8dff"),
           (0.1, -2.95, "#d64fd0"), (-0.95, -2.35, "#ffcf4a"), (0.85, -2.5, "#e23b3b"),
           (-0.3, -2.15, "#e8eef8"), (0.5, -1.65, "#4a8dff"), (-1.45, -1.0, "#e23b3b"),
           (-0.75, -1.45, "#d64fd0"), (0.05, -1.1, "#ffcf4a"), (1.4, -1.05, "#e8eef8"))
# Presents: x, how far in front (u), width, height, paper, ribbon.  The first few are there at the start
PRESENTS = ((-1.75, 0.3, 1.0, 0.72, "#c62f3b", "#ffe08a"), (1.7, 0.32, 0.9, 0.9, "#2f7fd1", "#ffffff"),
            (-2.75, 0.42, 0.75, 0.95, "#2e9d58", "#ff6b6b"), (2.75, 0.45, 1.05, 0.62, "#8a4fd0", "#ffe08a"),
            (0.75, 0.55, 0.72, 0.55, "#e6a52e", "#c62f3b"), (-0.65, 0.58, 0.8, 0.5, "#e8eef8", "#2e9d58"))
POINSETTIAS = ((-3.4, 0.25), (-2.2, 0.2), (-1.05, 0.22), (1.05, 0.22), (2.3, 0.2), (3.45, 0.28))
FLAMES = ((0.0, -4.0, 1.0), (-0.45, -3.2, 0.95), (0.5, -3.15, 0.9), (0.0, -2.6, 1.15), (-0.95, -2.1, 0.9),
          (0.95, -2.15, 0.95), (-0.35, -1.7, 1.1), (0.5, -1.5, 1.05), (-1.45, -0.85, 0.85),
          (1.45, -0.85, 0.9), (-0.75, -0.8, 1.0), (0.85, -0.75, 0.95), (0.05, -0.75, 1.1))


# Knocked over: how far each present rolls from its place (u), and how it ends up lying
TUMBLES = ((-1.9, -90), (1.8, 90), (-1.1, 180), (1.2, -90), (2.2, 180), (-2.4, 90))
ROAR_S = 2.0                         # Incendio feeds the hearth


@dataclass
class Gift:
    """A present on the move: x (u from the middle), y (u above where it
    stands, up is negative), angle, falling speed."""
    x: float
    y: float = 0.0
    angle: float = 0.0
    vy: float = 0.0


def _half(y: float) -> float:
    """Half-width of the tree at height y (u)."""
    return max([w * ((y - top) / (bottom - top)) ** 1.2 for top, bottom, w, _l in TIERS if top <= y <= bottom]
               or [0.3])


def _swag(y: float, w: float, droop: float, t: float) -> tuple:
    """A point (u) on a string hung across the tree; t 0..1."""
    return -w + 2 * w * t, y + droop * (1 - (2 * t - 1) ** 2)


LIGHTS = tuple(_swag(y, w, d, i / (n - 1)) for y, w, d in SWAGS for n in (round(4 + 5 * w),) for i in range(n))


def _tier(u: float, top: float, bottom: float, w: float) -> QPainterPath:
    P = lambda x, y: QPointF(x * u, y * u)
    path = QPainterPath(P(0, top))
    path.quadTo(P(-0.35 * w, top + 0.7 * (bottom - top)), P(-w, bottom))
    n = 6
    for i in range(n):                          # the hem droops between branch ends
        x0, x1 = -w + 2 * w * i / n, -w + 2 * w * (i + 1) / n
        path.quadTo(P((x0 + x1) / 2, bottom + 0.3), P(x1, bottom))
    path.quadTo(P(0.35 * w, top + 0.7 * (bottom - top)), P(0, top))
    path.closeSubpath()
    return path


class ChristmasScene(PumpkinScene):
    MODEL = ChristmasTree
    TOP_Y, PIVOT_Y, BODY_BOX = -4.6, -2.4, (-2.4, -5.0, 4.8, 5.1)
    HOME_GRADE = (218.0, 0.62)                  # a blue winter night
    FALLEN_POSE = (1.35, 114.0)                 # lying on its tip and lowest branches
    HEADROOM = 2.7                              # for the presents, which are what's steered
    RUNE_AT = STAR
    HIP_X = 0.35
    LEAF_COLOURS = ("#ffffff", "#dfeeff", "#bfe0ff")
    PULP_COLOURS = ("#2f7d3d", "#4fae5e", "#1f5a2c", "#e23b3b", "#ffcf4a")
    SHARDS = (((-2.4, -2.2), (-0.1, -2.0), (0.05, 0.1), (-2.4, 0.1)),
              ((-0.1, -2.0), (2.4, -2.2), (2.4, 0.1), (0.05, 0.1)),
              ((-2.4, -3.9), (-1.1, -3.5), (0.1, -3.1), (-0.1, -2.0), (-2.4, -2.2)),
              ((0.1, -3.1), (0.9, -3.4), (2.4, -3.9), (2.4, -2.2), (-0.1, -2.0)),
              ((-2.4, -5.0), (2.4, -5.0), (2.4, -3.9), (0.9, -3.4), (0.1, -3.1), (-1.1, -3.5), (-2.4, -3.9)))
    SCATTER = ((-0.8, 0.45, -14, 0.85), (0.8, 0.45, 16, 0.85), (-2.1, 2.5, -50, 0.75), (2.0, 2.5, 45, 0.75),
               (3.2, 3.9, 110, 0.7))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.v.update(fire=0.0, lights=1.0, baubles=1.0, gifts=float(self.model.gifts), open=0.0, locked=0.0,
                      poinsettias=0.0, face=0.0, hearth=1.0, hearth_ice=0.0)
        self.gifts = [Gift(x) for x, *_rest in PRESENTS]
        self._roar_t = -99.0
        self.room = None                        # the house's common room; None: out in the snow
        self._wash = (self.HOME_GRADE, -99.0)   # the last spell's hue, and when

    def set_house(self, house: str):
        room = common_rooms.ROOMS.get(house)
        if room is self.room:
            return
        self.room, self.model.indoors = room, room is not None
        self._world_levels = None
        self._backdrops.clear()
        self.animator.kick()
        self.update()

    def apply(self, out, before: dict):
        super().apply(out, before)
        self._wash = (grade_for(out, self.HOME_GRADE), self.t)

    def _ground(self, x: float) -> float:
        return 0.0 if self.room else super()._ground(x)

    def _targets(self) -> dict:
        m = self.model
        return super()._targets() | {
            "x": 0.0,                           # the wand steers the presents, never the tree
            "hearth_ice": 1.0 if m.hearth_ice else 0.0,
            "lights": (0.4 if m.dim else 1.0) if m.lights else 0.0,
            "hearth": 1.0 if m.hearth else 0.0,
            "baubles": 1.0 if m.baubles else 0.0,
            "gifts": float(m.gifts),
            "open": 1.0 if m.presents == OPEN else 0.0,
            "locked": 1.0 if m.presents == LOCKED else 0.0,
            "poinsettias": 1.0 if m.poinsettias else 0.0,
            "face": 1.0 if m.mood or m.music else 0.0,
        }

    def _ambient(self) -> bool:
        return True                             # the fire flickers, the snow falls

    # ── the presents ──────────────────────────────────────────────────────────

    def _step(self, dt: float) -> bool:
        moving = super()._step(dt)
        self._move_gifts(dt * (0.25 if self.model.held == "slowed" else 1.0))
        return moving

    def _move_gifts(self, dt: float):
        """Afloat they circle where the wand points; let go, they fall and
        bounce; otherwise they sit or lie where they were sent."""
        pose, u, t = self.model.gifts_pose, self._u, self.t
        edge = self.width() / (2 * u) - 0.7
        sx, sy = self.steer or (self.rest_x, 0.0)
        n = max(1, self.model.gifts)
        for i, (gift, (home, *_rest)) in enumerate(zip(self.gifts, PRESENTS)):
            angle = 0.0
            if pose == FLOATING:
                a = t * 0.7 + i * 2 * math.pi / n
                x, y = sx + 1.55 * math.cos(a), sy - 1.3 + 0.5 * math.sin(a) + 0.12 * math.sin(t * 2.2 + i * 1.9)
                rate = 7.0 if self.steer else 3.5
                gift.x, gift.y, gift.vy = _smooth(gift.x, x, rate, dt), _smooth(gift.y, y, rate, dt), 0.0
                angle = 9 * math.sin(t * 1.6 + i * 2.3)
            elif pose == FLOWN:
                gift.x, gift.y = gift.x + (13.0 + i) * dt, _smooth(gift.y, -3.0 - 0.4 * i, 2.0, dt)
                gift.x = min(gift.x, edge + 3.0)
                angle = 900.0
            else:
                x = max(-edge, min(edge, self.rest_x + home))
                if pose == TUMBLED:
                    roll, angle = TUMBLES[i]
                    x = max(-edge, min(edge, x + roll))
                gift.x = _smooth(gift.x, x, 3.0, dt)
                if gift.vy or gift.y < 0:
                    gift.vy += GRAVITY * dt
                    gift.y += gift.vy * dt
                    if gift.y >= 0:
                        hit, gift.y = gift.vy, 0.0
                        gift.vy = -hit * BOUNCE if hit > LAND_SPEED else 0.0
                        if hit > LAND_SPEED and i < self.model.gifts:
                            self._dust(i)
            gift.angle = _smooth(gift.angle, angle, 3.5, dt)
        if pose == FLOATING and self.steer:         # charm dust trailing from them
            for i in range(self.model.gifts):
                if random.random() < dt * 6:
                    at, ttl = self._gift_at(i), random.uniform(0.6, 1.0)
                    self.fx.items.append([at.x() + random.uniform(-0.4, 0.4) * u, at.y() + 0.3 * u,
                                          random.uniform(-0.2, 0.2) * u, u * 0.3, ttl, ttl,
                                          QColor(random.choice((self.steer_color, "#ffffff"))),
                                          random.uniform(1.2, 2.2), u * 0.4])

    def _gift_at(self, i: int) -> QPointF:
        """The middle of present i, in widget pixels."""
        _x, dy, _w, h, _paper, _ribbon = PRESENTS[i]
        gift = self.gifts[i]
        return self._room_point(gift.x, dy + self._ground(gift.x) + gift.y - h / 2)

    def _dust(self, i: int):
        at, u = self._gift_at(i), self._u
        for _ in range(9):
            side, ttl = random.choice((-1, 1)), random.uniform(0.4, 0.7)
            self.fx.items.append([at.x() + side * 0.4 * u, at.y() + PRESENTS[i][3] / 2 * u,
                                  side * u * random.uniform(0.5, 1.8), -u * random.uniform(0.1, 0.6), ttl, ttl,
                                  self._ink(random.choice((0.45, 0.62))), random.uniform(1.5, 3.5), u * 2.0])

    def _present_cue(self, what: str):
        gifts = self.gifts[:self.model.gifts]
        if what == "launch":
            for i, gift in enumerate(gifts):
                gift.vy = -math.sqrt(2 * GRAVITY * (3.6 + 0.35 * (i % 3)))
                gift.angle -= 360.0
        elif what in ("knock", "shock"):
            for i, gift in enumerate(gifts):
                gift.vy = -random.uniform(5.5, 8.0)
                gift.angle -= math.copysign(360.0, TUMBLES[i][0])
        elif self.model.gifts_pose == TIDY:         # Accio: they come in through the air
            self.rest_x = 0.0
            for gift in gifts:
                gift.vy = -4.0
                gift.angle %= 360.0
        colours = {"shock": ["#c9b8ff", "#ffffff"], "knock": ["#ffffff", "#ffe08a"]}.get(
            what, ["#ffffff", T.GOLD, "#ffb35c"])
        for i in range(len(gifts)):
            at = self._gift_at(i)
            self.fx.burst(at.x(), at.y(), colours, n=18, speed=self._u * 2.4, life=0.8, size=2.4,
                          gravity=self._u * 0.4)

    # ── cues ──────────────────────────────────────────────────────────────────

    def _cue(self, cue: str, before: dict):
        u = self._u
        if cue == "baubles":
            at = self._world(0, -2.2)
            self.fx.burst(at.x(), at.y(), [c for _x, _y, c in BAUBLES], n=46, speed=u * 4.5, life=1.6,
                          size=5.0, gravity=u * 6)
        elif cue == "lights":
            for i, (x, y) in enumerate(LIGHTS):
                at = self._world(x, y)
                self.fx.sparkle(at.x(), at.y(), self._light_colour(i), n=3)
        elif cue == "gift":
            for i, (_x, _dy, _w, h, paper, ribbon) in enumerate(PRESENTS[:self.model.gifts]):
                at = self._gift_at(i)
                self.fx.burst(at.x(), at.y() - h / 2 * u, [paper, ribbon, "#ffffff", T.GOLD], n=22,
                              speed=u * 2.6, life=1.1, size=2.8, gravity=u * 1.5)
        elif cue == "snowslide":
            for _ in range(90):
                y = random.uniform(-4.4, -0.8)
                at = self._world(random.uniform(-1, 1) * _half(y), y)
                ttl = random.uniform(0.7, 1.3)
                self.fx.items.append([at.x(), at.y(), u * random.uniform(0, 3), u * random.uniform(-0.5, 0.5),
                                      ttl, ttl, QColor("#ffffff"), random.uniform(2.0, 4.5), u * 5])
        elif cue.startswith("presents-"):
            self._present_cue(cue.split("-")[1])
        elif cue.startswith("hearth"):
            if not self.room:
                return
            at = self._room_point(self.room.hearth, self.room.foot(self.room.hearth) - 0.6)
            if cue == "hearth-splash":
                self._fountain(at, ["#59b7ff", "#9fd8ff", "#ffffff", "#2e86de"], 60, 2.6, 4.5)
            elif cue == "hearth-steam":
                self._rise(at, ["#e6eef8", "#c9d6e6", "#ffffff"], 34, 1.3, 2.6)
            elif cue == "hearth-frost":
                self.fx.burst(at.x(), at.y(), ["#e8f6ff", "#9fd8ff", "#ffffff"], n=70, speed=u * 2.4, life=1.2,
                              size=2.4, gravity=u * 0.3)
            else:
                self._roar_t = self.t
                self.fx.burst(at.x(), at.y(), ["#ffd36e", "#ff7a2f", "#fff1c9"], n=60, speed=u * 2.2, life=1.0,
                              size=2.6, gravity=-u)
        else:
            super()._cue(cue, before)

    # ── the tree ──────────────────────────────────────────────────────────────

    def _light_colour(self, i: int) -> str:
        m = self.model
        if m.frost:
            cols = ICY_LIGHTS
        elif m.light_color:
            c = QColor(m.light_color)
            hue, sat = max(0.0, c.hsvHueF()), c.hsvSaturationF()
            cols = tuple(QColor.fromHsvF(hue, sat * k, 1.0).name() for k in (1.0, 0.6))
        else:
            cols = LIGHT_COLOURS
        return cols[i % len(cols)]

    def _twinkle(self, i: int) -> float:
        """How bright light i is now (0..1): they twinkle, and join in with
        whatever the tree is doing."""
        m, ct = self.model, self.ct
        if m.stone:
            return 0.8
        if m.mood == "asleep":                  # slow breathing
            return 0.22 + 0.18 * math.sin(ct * 1.1)
        if m.mood in ("dizzy", "stunned", "giggling"):      # flickering at random
            return 1.0 if math.sin(math.floor(ct * 9) * 12.9 + i * 78.2) > 0.1 else 0.12
        if m.mood in ("silly", "alive") or m.music == "singing":    # chasing round, in time
            return 1.0 if (i - int(ct * 6)) % 3 == 0 else 0.25
        if m.mood == "cheerful":                # all together
            return 0.65 + 0.35 * math.sin(ct * 3.6)
        return 0.62 + 0.38 * math.sin(ct * 2.4 + i * 2.4)

    def _body_grade(self, grade: tuple) -> tuple:
        m = self.model
        if m.stone or m.tint:
            return super()._body_grade(grade)
        burning = round(self.v["fire"] * 4) / 4
        return _mix_grade(PINE, (24.0, 0.8), 0.6 * burning)

    @staticmethod
    def _silhouette(u: float) -> QPainterPath:
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        for top, bottom, w, _level in TIERS:
            path.addPath(_tier(u, top, bottom, w))
        return path.simplified()

    def _paint_body(self, p: QPainter, u: float):
        """The tree in grey levels: flat tiers with needle strokes, a cel
        shadow on the right, a moonlit edge, and snow when it's frosted."""
        m, frost = self.model, self.v["frost"]
        rng = random.Random(12)
        p.setPen(Qt.NoPen)
        p.setBrush(_grey(0.16))
        p.drawRect(QRectF(-0.2 * u, -0.95 * u, 0.4 * u, 0.6 * u))      # trunk
        for top, bottom, w, level in TIERS:
            path = _tier(u, top, bottom, w)
            p.setPen(QPen(_grey(0.08), 0.06 * u))
            p.setBrush(_grey(level))
            p.drawPath(path)
            p.save()
            p.setClipPath(path)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 75))
            p.drawPath(path.translated(0.5 * w * u, 0.12 * u))
            for _ in range(int(90 * w)):                              # needles, fanning out from the trunk
                y = rng.uniform(top + 0.2, bottom + 0.15)
                x = rng.uniform(-1, 1) * w * (y - top) / (bottom - top)
                ln = rng.uniform(0.1, 0.22)
                p.setPen(QPen(_grey(level + rng.choice((-0.14, 0.12, 0.2)), 0.75), 0.03 * u, Qt.SolidLine,
                              Qt.RoundCap))
                p.drawLine(QPointF(x * u, y * u), QPointF((x + 0.5 * ln * x / w) * u, (y + ln) * u))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 90))                           # the tier above shades it
            p.drawEllipse(QPointF(0, top * u + 0.45 * (bottom - top) * u), 0.62 * w * u, 0.16 * u)
            if m.soot > 0:
                for _ in range(6):
                    c = QPointF(rng.uniform(-0.8, 0.8) * w * u, rng.uniform(top + 0.4, bottom) * u)
                    r = rng.uniform(0.3, 0.7) * u
                    g = QRadialGradient(c, r)
                    g.setColorAt(0, QColor(0, 0, 0, int(190 * m.soot)))
                    g.setColorAt(1, QColor(0, 0, 0, 0))
                    p.setBrush(g)
                    p.drawEllipse(c, r, r)
            if m.stone:
                for _ in range(120):
                    p.setBrush(_grey(rng.choice((0.0, 1.0)), rng.uniform(0.05, 0.2)))
                    p.drawEllipse(QPointF(rng.uniform(-w, w) * u, rng.uniform(top, bottom) * u), 0.03 * u, 0.03 * u)
            p.restore()
            p.setPen(Qt.NoPen)
            p.setBrush(_grey(0.72, 0.8))                              # moonlit edge, upper left
            p.drawPath(path.subtracted(path.translated(0.07 * u, 0.05 * u)))
            if frost > 0.05:                                          # snow lying along the branches
                p.setBrush(_grey(0.97, frost))
                deep = 0.3 * frost
                p.drawPath(path.subtracted(path.translated(0, -deep * u)))
                for _ in range(int(16 * w)):
                    y = rng.uniform(top + 0.3, bottom)
                    x = rng.uniform(-0.85, 0.85) * w * (y - top) / (bottom - top)
                    p.drawEllipse(QPointF(x * u, y * u), rng.uniform(0.08, 0.2) * u, 0.05 * u)

    def _paint_pot(self, p: QPainter, u: float):
        P = lambda x, y: QPointF(x * u, y * u)
        stone = self.model.stone
        p.setPen(QPen(QColor("#2a0c10") if not stone else self._ink(0.1), 0.04 * u))
        p.setBrush(QColor("#9c2430") if not stone else QColor("#75727f"))
        p.drawPolygon(QPolygonF([P(-0.6, -0.5), P(0.6, -0.5), P(0.45, 0.06), P(-0.45, 0.06)]))
        p.setBrush(QColor("#d9b25a") if not stone else QColor("#8d8a97"))
        p.drawRoundedRect(QRectF(P(-0.68, -0.6), P(0.68, -0.4)), 0.05 * u, 0.05 * u)

    def _paint_details(self, p: QPainter, u: float):
        m, v = self.model, self.v
        self._paint_pot(p, u)
        if v["vines"] > 0.01:
            self._paint_vines(p, u, v["vines"])
        if v["baubles"] > 0.01:
            self._paint_baubles(p, u, v["baubles"])
        self._paint_lights(p, u, v["lights"])
        if v["frost"] > 0.01:
            self._paint_icicles(p, u, v["frost"])
        if v["fire"] > 0.01:
            self._paint_glow(p, u, v["fire"])
        if v["face"] > 0.01:
            self._paint_face(p, u)
        if v["rune"] > 0.01:
            self._paint_rune(p, u, v["rune"])
        if v["bound"] > 0.01:
            self._paint_bindings(p, u, self._kind["bound"], v["bound"])
        if v["hat"] > 0.01:
            self._paint_hat(p, u, v["hat"])
        if m.mood in ("dizzy", "stunned"):
            for i in range(3):
                a = self.t * 3 + i * 2.094
                draw_star(p, QPointF(math.cos(a) * 0.9 * u, -5.0 * u + math.sin(a) * 0.22 * u), 0.15 * u)
        if v["shield"] > 0.01:
            self._paint_shield(p, u, self._kind["shield"], v["shield"])

    def _paint_baubles(self, p: QPainter, u: float, k: float):
        house = self.room.baubles if self.room else ()
        for i, (x, y, col) in enumerate(BAUBLES):
            col = house[i % len(house)] if house else col
            sway = math.sin(self.ct * 1.6 + i * 1.7) * 0.03
            r = 0.15 * u * k
            hook, c = QPointF(x * u, (y - 0.2) * u), QPointF((x + sway) * u, y * u)
            p.setPen(QPen(T.qcolor("#e6c46f", 0.8 * k), 0.02 * u))
            p.drawLine(hook, c)
            g = QRadialGradient(c - QPointF(r * 0.35, r * 0.4), r * 1.5)
            g.setColorAt(0, QColor(col).lighter(165))
            g.setColorAt(0.45, QColor(col))
            g.setColorAt(1, QColor(col).darker(210))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(c, r, r)

    def _paint_lights(self, p: QPainter, u: float, k: float, wires: bool = True):
        """The strings of fairy lights and the star; k 0 = off."""
        if wires:
            p.setPen(QPen(QColor(8, 26, 16, 210), 0.025 * u))
            p.setBrush(Qt.NoBrush)
            for y, w, droop in SWAGS:
                p.drawPolyline(QPolygonF([QPointF(*(c * u for c in _swag(y, w, droop, i / 14)))
                                          for i in range(15)]))
        p.setPen(Qt.NoPen)
        for i, (x, y) in enumerate(LIGHTS):
            c, col = QPointF(x * u, (y + 0.05) * u), self._light_colour(i)
            if wires:
                p.setBrush(QColor(col).darker(330))
                p.drawEllipse(c, 0.055 * u, 0.075 * u)
            if k > 0.01:
                on = min(1.0, k * self._twinkle(i) * (1 + 0.5 * self.v["lit"]))
                for r, a in ((0.3, 0.14), (0.17, 0.3)):
                    p.setBrush(T.qcolor(col, a * on))
                    p.drawEllipse(c, r * u, r * u)
                p.setBrush(T.qcolor(QColor(col).lighter(135).name(), on))
                p.drawEllipse(c, 0.06 * u, 0.08 * u)
        star = 1 - self.v["hat"]                # the Santa hat goes over it
        if star < 0.02:
            return
        c = QPointF(STAR[0] * u, STAR[1] * u)
        if k > 0.01:
            pulse = 0.85 + 0.15 * math.sin(self.ct * 1.9)
            g = QRadialGradient(c, 1.3 * u)
            g.setColorAt(0, T.qcolor("#fff1b8", 0.75 * k * pulse * star))
            g.setColorAt(0.35, T.qcolor("#ffd34d", 0.25 * k * pulse * star))
            g.setColorAt(1, T.qcolor("#ffd34d", 0.0))
            p.setBrush(g)
            p.drawEllipse(c, 1.3 * u, 1.3 * u)
        draw_star(p, c, 0.36 * u * star)

    def _paint_face(self, p: QPainter, u: float):
        """A face among the branches, while it has a mood or sings."""
        k = self.v["face"]
        p.save()
        p.translate(0, -0.95 * u)
        p.scale(0.55, 0.55)
        for hole, _inner in self._face(u):
            p.setPen(QPen(T.qcolor("#1b1206", 0.9 * k), 0.07 * u, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(T.qcolor("#ffe9a8", k))
            p.drawPath(hole)
        p.restore()

    def _paint_glow(self, p: QPainter, u: float, k: float, halo: bool = True):
        """The burning tree: flickering tongues of flame and their light."""
        cols, _flesh, skin = self._fire_colours()
        p.save()
        p.setPen(Qt.NoPen)
        c = QPointF(0, -2.3 * u)
        g = QRadialGradient(c, 4.4 * u)
        g.setColorAt(0, T.qcolor(skin, 0.45 * k * self._flicker()))
        g.setColorAt(1, T.qcolor(skin, 0.0))
        p.setBrush(g)
        p.drawEllipse(c, 4.4 * u, 4.4 * u)
        for size, col, alpha in ((1.0, cols[3], 0.85), (0.72, cols[2], 0.9), (0.46, cols[1], 0.95),
                                 (0.22, cols[0], 1.0)):
            p.setBrush(T.qcolor(col, alpha * k))
            for i, (x, y, s) in enumerate(FLAMES):
                h = s * size * k * (1.0 + 0.22 * math.sin(self.ct * 9 + i * 2.1) + 0.1 * math.sin(self.ct * 21 + i))
                w, sway = 0.34 * s * size, 0.1 * math.sin(self.ct * 6 + i * 1.3)
                P = lambda dx, dy: QPointF((x + dx) * u, (y + dy) * u)
                f = QPainterPath(P(0, 0.12))
                f.cubicTo(P(-w * 1.3, 0.1), P(-w * 0.7, -0.55 * h), P(sway, -1.15 * h))
                f.cubicTo(P(w * 0.7, -0.55 * h), P(w * 1.3, 0.1), P(0, 0.12))
                p.drawPath(f)
        p.restore()

    def _paint_icicles(self, p: QPainter, u: float, k: float):
        rng = random.Random(4)
        p.setPen(Qt.NoPen)
        p.setBrush(T.qcolor("#e8f8ff", 0.9 * k))
        for _top, bottom, w, _level in TIERS:
            for i in range(7):
                x, y = (-w + 2 * w * i / 6) * u * 0.97, (bottom + 0.02) * u
                ln = rng.uniform(0.18, 0.42) * u * k
                p.drawPolygon(QPolygonF([QPointF(x - 0.05 * u, y), QPointF(x + 0.05 * u, y), QPointF(x, y + ln)]))

    def _paint_vines(self, p: QPainter, u: float, k: float):
        """Holly wound round the tree, growing from the bottom up."""
        for j, (y, w, droop) in enumerate(reversed(SWAGS)):
            grown = max(0.0, min(1.0, k * len(SWAGS) - j))
            n = int(round(4 + 5 * w))
            for i in range(int(n * grown)):
                x, hy = _swag(y + 0.32, min(w * 1.08, _half(y + 0.32)), droop, (i + 0.5) / n)
                p.save()
                p.translate(x * u, hy * u)
                p.setPen(QPen(QColor("#14401f"), 0.02 * u))
                p.setBrush(QColor("#6fd06a"))
                for turn in (-28, 208):
                    p.save()
                    p.rotate(turn)
                    leaf = QPainterPath(QPointF(0, 0))
                    leaf.quadTo(QPointF(0.1 * u, -0.12 * u), QPointF(0.26 * u, 0))
                    leaf.quadTo(QPointF(0.1 * u, 0.12 * u), QPointF(0, 0))
                    p.drawPath(leaf)
                    p.restore()
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#ff3b3b"))
                for dx, dy in ((-0.05, 0.03), (0.05, 0.03), (0.0, -0.05)):
                    p.drawEllipse(QPointF(dx * u, dy * u), 0.05 * u, 0.05 * u)
                p.restore()

    @staticmethod
    def _bands(u: float) -> list:
        bands = []
        for y in (-3.6, -2.75, -1.95, -1.15):
            w = _half(y)
            path = QPainterPath(QPointF(-w * u, (y - 0.12) * u))
            path.quadTo(QPointF(0, (y + 0.55) * u), QPointF(w * u, (y + 0.05) * u))
            bands.append(path)
        return bands

    @staticmethod
    def _cuff_rects(u: float) -> tuple:
        return tuple(QRectF(-_half(y) * u, (y - 0.3) * u, 2 * _half(y) * u, 0.6 * u) for y in (-3.3, -1.3))

    def _paint_hat(self, p: QPainter, u: float, k: float):
        """Riddikulus: a Santa hat."""
        P = lambda x, y: QPointF(x * u, (-4.3 + y * k) * u)
        hat = QPainterPath(P(-0.55, 0))
        hat.cubicTo(P(-0.4, -0.8), P(-0.05, -1.25), P(0.45, -1.15))
        hat.cubicTo(P(0.75, -1.05), P(0.9, -0.7), P(0.88, -0.45))
        hat.cubicTo(P(0.7, -0.75), P(0.5, -0.7), P(0.55, 0))
        hat.closeSubpath()
        p.setPen(QPen(QColor("#5e0f18"), 0.03 * u))
        p.setBrush(QColor("#d92b3a"))
        p.drawPath(hat)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#ffffff"))
        p.drawRoundedRect(QRectF(-0.68 * u, -4.42 * u, 1.36 * u, 0.28 * u * k), 0.13 * u, 0.13 * u)
        p.drawEllipse(P(0.88, -0.38), 0.17 * u * k, 0.17 * u * k)

    def _paint_shield(self, p: QPainter, u: float, kind: str, k: float):
        p.save()
        p.scale(1.0, 1.2)                       # the pumpkin's shield, stretched over a taller tree
        super()._paint_shield(p, u, kind, k)
        p.restore()

    def _shard_holes(self, u: float) -> list:
        return []

    def _paint_shards(self, p, u, img, origin, k):
        self._paint_pot(p, u)
        super()._paint_shards(p, u, img, origin, k)

    def _paint_emissive(self, p: QPainter, u: float):
        super()._paint_emissive(p, u)
        v = self.v
        if self.room:                           # the fire still lights a dark room
            self._in_room(p, lambda: self.room.paint_fire(p, self.t, v["hearth"] * v["dark"]))
        if v["alpha"] < 0.01 or v["x"] > 7.4 or v["broken"] > 0.001 or v["lights"] < 0.01:
            return
        p.save()
        p.setTransform(self._xf)
        p.setOpacity(v["alpha"] * v["dark"])
        self._paint_lights(p, u, v["lights"], wires=False)
        p.restore()

    # ── the common room ───────────────────────────────────────────────────────

    def _extent(self) -> QRectF:
        """The whole scene in units of u, with the tree's foot at the origin."""
        u, cx, floor = self._geometry()
        return QRectF(-cx / u, -floor / u, self.width() / u, self.height() / u)

    def _room_point(self, x: float, y: float) -> QPointF:
        u, cx, floor = self._geometry()
        return QPointF(cx + x * u, floor + y * u)

    def _in_room(self, p: QPainter, paint):
        """Run paint() with the painter in units of u, inside the frame."""
        u, cx, floor = self._geometry()
        p.save()
        p.setClipPath(self._frame())
        p.translate(cx, floor)
        p.scale(u, u)
        paint()
        p.restore()

    def _paint_backdrop(self, p: QPainter, u: float, cx: float, floor: float):
        if self.room is None:
            super()._paint_backdrop(p, u, cx, floor)
            return
        if "room" not in self._backdrops:
            self._backdrops = {"room": common_rooms.render(self.room, self.size(), self.devicePixelRatioF(),
                                                           self._extent(), self._frame())}
        p.drawPixmap(0, 0, self._backdrops["room"])
        v = self.v
        grade, at = self._wash
        wash = max(0.0, 1 - (self.t - at) / WASH_S)

        def live():
            self.room.paint_live(p, self.t, self._extent(), v["hearth"], 1 - v["dark"], v["hearth_ice"],
                                 max(0.0, 1 - (self.t - self._roar_t) / ROAR_S))
            if wash:
                p.fillRect(self._extent(), ink(grade, 0.8, 0.3 * wash))
            shine = v["lights"] * v["alpha"] * (1 - v["broken"])        # of the fairy lights on the room
            col = self._light_colour(0) if self.model.light_color or self.model.frost else "#ffd9a0"
            common_rooms.glow(p, v["x"], v["y"] - 2.4, 5.2, col, 0.5 * shine * (1 + 0.4 * v["lit"]))
        self._in_room(p, live)

    # ── the snow round it ─────────────────────────────────────────────────────

    def _paint_world_fx(self, p: QPainter, u: float, cx: float, floor: float):
        for i, present in enumerate(PRESENTS):
            k = max(0.0, min(1.0, self.v["gifts"] - i))
            if k > 0.02 and self.gifts[i].x < self.width() / (2 * u) + 2:
                self._paint_present(p, u, cx, floor, present, k, i)
        if self.v["poinsettias"] > 0.01:
            self._paint_poinsettias(p, u, cx, floor, self.v["poinsettias"])
        if self.room is None:
            self._paint_snowfall(p, u)
        super()._paint_world_fx(p, u, cx, floor)

    def _paint_snowfall(self, p: QPainter, u: float):
        p.save()
        p.setClipPath(self._frame())
        p.setPen(Qt.NoPen)
        rng = random.Random(31)
        w, h = self.width(), self.height()
        for _ in range(80):
            depth = rng.uniform(0.35, 1.0)
            y = (rng.random() + self.t * 0.055 * depth) % 1.0 * h
            x = (rng.random() * w + math.sin(self.t * 0.7 + rng.random() * 9) * 0.35 * u) % w
            p.setBrush(T.qcolor("#ffffff", 0.7 * depth))
            p.drawEllipse(QPointF(x, y), 0.045 * depth * u, 0.045 * depth * u)
        p.restore()

    def _paint_present(self, p: QPainter, u: float, cx: float, floor: float, present: tuple, k: float, i: int):
        _home, dy, w, h, paper, ribbon = present
        gift = self.gifts[i]
        x, turn = gift.x, math.radians(gift.angle)
        lid_h, up = 0.2, self.v["open"]
        P = lambda a, b: QPointF(a * u, b * u)
        p.save()
        p.translate(cx + x * u, floor + (dy + self._ground(x)) * u)
        p.scale(k, k)
        p.setPen(Qt.NoPen)
        near = 1 / (1 - 0.5 * min(0.0, gift.y))  # its shadow shrinks and fades as it rises
        p.setBrush(QColor(0, 0, 0, int(70 * near)))
        p.drawEllipse(P(0, 0), w * 0.62 * u * near, 0.1 * u * near)
        # turned about its middle, and resting on whichever side is down
        p.translate(0, (gift.y - (abs(h * math.cos(turn)) + abs(w * math.sin(turn))) / 2) * u)
        p.rotate(gift.angle)
        p.translate(0, h / 2 * u)
        if up > 0.01:                           # what was inside, rising out of it
            glow = QRadialGradient(P(0, -h), 0.9 * u)
            glow.setColorAt(0, T.qcolor("#fff1b8", 0.6 * up))
            glow.setColorAt(1, T.qcolor("#fff1b8", 0.0))
            p.setBrush(glow)
            p.drawEllipse(P(0, -h), 0.9 * u, 0.9 * u)
            p.save()
            p.setClipRect(QRectF(-w * u, -(h + 1.5) * u, 2 * w * u, (h + 1.5 - 0.1) * u))
            p.translate(0, (-h + 0.35 - 0.5 * up) * u)
            self._paint_toy(p, u, i % 3)
            p.restore()
        p.setPen(QPen(QColor(paper).darker(230), 0.035 * u))
        p.setBrush(QColor(paper))
        p.drawRect(QRectF(-w / 2 * u, -h * u, w * u, h * u))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 45))
        p.drawRect(QRectF(0.2 * w * u, -h * u, 0.3 * w * u, h * u))
        p.setBrush(QColor(ribbon))
        p.drawRect(QRectF(-0.07 * u, -h * u, 0.14 * u, h * u))
        p.save()                                # the lid, tipped off to one side when open
        p.translate(0.62 * w * up * u, (-h - 0.1 * up) * u)
        p.rotate(58 * up)
        p.setPen(QPen(QColor(paper).darker(230), 0.035 * u))
        p.setBrush(QColor(paper).lighter(118))
        p.drawRect(QRectF((-w / 2 - 0.06) * u, -lid_h / 2 * u, (w + 0.12) * u, lid_h * u))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ribbon))
        p.drawRect(QRectF(-0.07 * u, -lid_h / 2 * u, 0.14 * u, lid_h * u))
        for side in (-1, 1):                    # the bow
            bow = QPainterPath(P(0, -lid_h / 2))
            bow.cubicTo(P(side * 0.12, -0.45), P(side * 0.42, -0.4), P(side * 0.3, -0.2))
            bow.cubicTo(P(side * 0.24, -0.1), P(side * 0.1, -0.1), P(0, -lid_h / 2))
            p.drawPath(bow)
        p.restore()
        lock = self.v["locked"]
        if lock > 0.01:
            c = P(0, -h * 0.45)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(T.qcolor("#e6c46f", lock), 0.06 * u))
            p.drawArc(QRectF(c.x() - 0.12 * u, c.y() - 0.28 * u, 0.24 * u, 0.3 * u), 0, 180 * 16)
            p.setPen(QPen(T.qcolor("#6b4c12", lock), 0.025 * u))
            p.setBrush(T.qcolor("#d9b25a", lock))
            p.drawRoundedRect(QRectF(c.x() - 0.18 * u, c.y() - 0.13 * u, 0.36 * u, 0.28 * u), 0.04 * u, 0.04 * u)
        p.restore()

    @staticmethod
    def _paint_toy(p: QPainter, u: float, kind: int):
        P = lambda a, b: QPointF(a * u, b * u)
        p.setPen(Qt.NoPen)
        if kind == 0:                           # a teddy bear
            p.setBrush(QColor("#a9713d"))
            for x in (-0.17, 0.17):
                p.drawEllipse(P(x, -0.2), 0.09 * u, 0.09 * u)
            p.drawEllipse(P(0, 0), 0.25 * u, 0.24 * u)
            p.setBrush(QColor("#e2b98a"))
            p.drawEllipse(P(0, 0.07), 0.11 * u, 0.09 * u)
            p.setBrush(QColor("#22140a"))
            for x, y, r in ((-0.09, -0.05, 0.03), (0.09, -0.05, 0.03), (0, 0.04, 0.035)):
                p.drawEllipse(P(x, y), r * u, r * u)
        elif kind == 1:                         # a candy cane
            cane = QPainterPath(P(-0.1, 0.4))
            cane.lineTo(P(-0.1, -0.15))
            cane.cubicTo(P(-0.1, -0.42), P(0.22, -0.42), P(0.2, -0.12))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor("#ffffff"), 0.12 * u, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(cane)
            stripes = QPen(QColor("#d92b3a"), 0.12 * u, Qt.CustomDashLine, Qt.FlatCap)
            stripes.setDashPattern([0.6, 0.7])
            p.setPen(stripes)
            p.drawPath(cane)
        else:                                   # a golden ball with silver wings
            p.setBrush(T.qcolor("#eef4ff", 0.9))
            for side in (-1, 1):
                wing = QPainterPath(P(side * 0.1, -0.05))
                wing.cubicTo(P(side * 0.25, -0.4), P(side * 0.5, -0.35), P(side * 0.55, -0.25))
                wing.cubicTo(P(side * 0.4, -0.2), P(side * 0.3, 0.0), P(side * 0.1, -0.05))
                p.drawPath(wing)
            p.setBrush(QColor("#ffcf4a"))
            p.drawEllipse(P(0, 0), 0.16 * u, 0.16 * u)
            p.setBrush(QColor("#fff4cf"))
            p.drawEllipse(P(-0.05, -0.06), 0.045 * u, 0.045 * u)

    def _paint_poinsettias(self, p: QPainter, u: float, cx: float, floor: float, k: float):
        p.setPen(Qt.NoPen)
        for x, dy in POINSETTIAS:
            p.save()
            p.translate(cx + x * u, floor + (dy + self._ground(x) - 0.22 * k) * u)
            for petals, r, col in ((5, 0.36, "#2e8b46"), (6, 0.32, "#e02436"), (5, 0.2, "#ff5a62")):
                p.setBrush(QColor(col))
                for i in range(petals):
                    p.save()
                    p.rotate(i * 360 / petals + r * 100)
                    p.drawEllipse(QPointF(r * 0.55 * u * k, 0), r * 0.55 * u * k, r * 0.24 * u * k)
                    p.restore()
            p.setBrush(QColor("#ffd34d"))
            p.drawEllipse(QPointF(0, 0), 0.05 * u * k, 0.05 * u * k)
            p.restore()

    def _paint_world(self, p: QPainter, w: float, h: float, u: float, cx: float, floor: float):
        """A clear winter night in grey levels: stars, snowy hills, a row of
        cottages with lit windows, firs, and the snow the tree stands in."""
        sky = QLinearGradient(0, 0, 0, floor)
        for at, level in ((0, 0.12), (0.6, 0.26), (1, 0.42)):
            sky.setColorAt(at, _grey(level))
        p.fillRect(QRectF(0, 0, w, h), sky)
        moon = QPointF(cx + 3.4 * u, max(0.9 * u, floor - 6.3 * u))
        for r, a in ((6.0, 0.16), (2.6, 0.4)):
            g = QRadialGradient(moon, r * u)
            g.setColorAt(0, _grey(0.9, a))
            g.setColorAt(1, _grey(0.9, 0.0))
            p.fillRect(QRectF(0, 0, w, h), g)
        p.setPen(Qt.NoPen)
        p.setBrush(_grey(0.95))
        crescent = QPainterPath()
        crescent.addEllipse(moon, 0.55 * u, 0.55 * u)
        bite = QPainterPath()
        bite.addEllipse(moon + QPointF(0.27 * u, -0.14 * u), 0.48 * u, 0.48 * u)
        p.drawPath(crescent.subtracted(bite))
        rng = random.Random(24)
        for _ in range(int(w * h / 3200)):
            p.setBrush(_grey(rng.uniform(0.6, 1.0), rng.uniform(0.2, 0.9)))
            s = rng.uniform(0.5, 1.5)
            p.drawEllipse(QPointF(rng.random() * w, rng.random() ** 1.3 * (floor - 1.6 * u)), s, s)

        def ridge(y_of, top, bottom):
            path = QPainterPath(QPointF(0, h))
            x = 0.0
            while x <= w + 4:
                path.lineTo(x, y_of(x))
                x += 4
            path.lineTo(w, h)
            path.closeSubpath()
            g = QLinearGradient(0, min(y_of(i * w / 20) for i in range(21)), 0, h)
            g.setColorAt(0, _grey(top))
            g.setColorAt(1, _grey(bottom))
            p.setBrush(g)
            p.drawPath(path)

        ridge(lambda x: floor - 2.0 * u + 0.4 * u * math.sin(x / (2.9 * u) + 1.0), 0.44, 0.3)
        self._paint_firs(p, u, floor - 1.35 * u, w, 0.25, 0.75, rng)
        near = lambda x: floor - 0.95 * u + 0.22 * u * math.sin(x / (2.1 * u) + 2.4)
        ridge(near, 0.56, 0.3)
        for dx, bw, bh in ((-4.4, 1.25, 0.8), (-3.05, 0.95, 1.05), (3.15, 1.15, 0.9), (4.4, 1.0, 0.75)):
            self._paint_cottage(p, u, cx + dx * u, near(cx + dx * u) + 0.25 * u, bw * u, bh * u)
        self._paint_firs(p, u, floor - 0.25 * u, w, 0.13, 1.25, rng, gap=(cx - 2.6 * u, cx + 2.6 * u))
        ridge(lambda x: floor - 0.12 * u + 0.35 * u * ((x - cx) / (w / 2)) ** 2 + 0.05 * u * math.sin(x / u * 1.3),
              0.66, 0.12)                       # dark at the bottom, behind the caption
        for _ in range(int(w / 9)):             # glints and hollows in the snow
            x, y = rng.random() * w, floor + rng.uniform(0.15, 1.4) * u
            p.setBrush(_grey(rng.choice((0.9, 0.35)), 0.35))
            p.drawEllipse(QPointF(x, y), rng.uniform(0.5, 5.0), 0.9)

    @staticmethod
    def _paint_firs(p: QPainter, u: float, base: float, w: float, level: float, size: float, rng, gap=(0, 0)):
        x = rng.uniform(-0.3, 0.2) * u
        while x < w:
            s = size * rng.uniform(0.7, 1.25) * u
            if not gap[0] < x < gap[1] and rng.random() < 0.75:
                for dy, hw in ((0.0, 0.32), (0.35, 0.26), (0.7, 0.18)):
                    tri = [QPointF(x - hw * s, base - dy * s), QPointF(x + hw * s, base - dy * s),
                           QPointF(x, base - (dy + 0.62) * s)]
                    p.setBrush(_grey(level))
                    p.drawPolygon(QPolygonF(tri))
                    p.setBrush(_grey(0.7, 0.8))         # snow on the left of each tier
                    p.drawPolygon(QPolygonF([tri[0], QPointF(x - 0.45 * hw * s, base - dy * s), tri[2]]))
            x += rng.uniform(0.35, 0.8) * s

    @staticmethod
    def _paint_cottage(p: QPainter, u: float, x: float, base: float, w: float, h: float):
        p.setBrush(_grey(0.17))
        p.drawRect(QRectF(x - w / 2, base - h, w, h))
        p.drawRect(QRectF(x + 0.18 * w, base - h - 0.75 * u, 0.17 * u, 0.6 * u))        # chimney
        p.setBrush(_grey(0.8))
        p.drawRect(QRectF(x + 0.18 * w - 0.03 * u, base - h - 0.8 * u, 0.23 * u, 0.08 * u))
        p.drawPolygon(QPolygonF([QPointF(x - w * 0.62, base - h + 0.06 * u), QPointF(x + w * 0.62, base - h + 0.06 * u),
                                 QPointF(x + w * 0.1, base - h - 0.62 * u), QPointF(x - w * 0.1, base - h - 0.62 * u)]))
        for dx in (-0.27, 0.2):
            c = QPointF(x + dx * w, base - 0.55 * h)
            g = QRadialGradient(c, 0.5 * u)
            g.setColorAt(0, _grey(1.0, 0.45))
            g.setColorAt(1, _grey(1.0, 0.0))
            p.setBrush(g)
            p.drawEllipse(c, 0.5 * u, 0.5 * u)
            p.setBrush(_grey(0.98))
            p.drawRect(QRectF(c.x() - 0.11 * u, c.y() - 0.13 * u, 0.22 * u, 0.26 * u))
            p.setBrush(_grey(0.2))
            p.drawRect(QRectF(c.x() - 0.012 * u, c.y() - 0.13 * u, 0.024 * u, 0.26 * u))
