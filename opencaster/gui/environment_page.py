"""
Environment page: every spell cast from any wand acts on an enchanted
centrepiece, a jack-o'-lantern (opencaster.environment for the rules,
.pumpkin for the drawing) or a Christmas tree (opencaster.christmas,
.christmas).  Each keeps its state while the other is shown.
While this page is open the core casts freely: no practice spell and no
cast labelling.
"""

from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from ..casting import spell_key
from ..environment import LEVITATING, Outcome
from ..settings import HOUSES
from . import theme as T
from .christmas import ChristmasScene
from .pumpkin import PumpkinScene
from .widgets import card


DEFAULT_ENVIRONMENT = "christmas"        # until one is picked


@dataclass(frozen=True)
class Environment:
    key: str                         # saved as the "environment" preference
    title: str
    thing: str                       # "a fresh …", "Reset the …"
    scene: type
    intro: str
    tips: tuple


ENVIRONMENTS = (
    Environment(
        "pumpkin", "The Jack-o'-Lantern", "jack-o'-lantern", PumpkinScene,
        "Every spell you cast acts on the jack-o'-lantern: douse its candle, fill "
        "it, freeze it, set it ablaze, knock it over, smash it, mend it.  Spells "
        "play off each other – water douses fire, fire burns through bindings, a "
        "shield blocks the next battle spell.",
        ("Nox – only the candle glows",
         "Aguamenti, then Glacius, then Incendio",
         "Incarcerous, then Incendio",
         "Bombarda, then Reparo",
         "Protego, then Bombarda",
         "Wingardium Leviosa – then steer it with your wand",
         "Ventus, Orchideous, Herbivicus",
         "Cantis, then Silencio")),
    Environment(
        "christmas", "The Christmas Tree", "Christmas tree", ChristmasScene,
        "Every spell you cast acts on the Christmas tree: switch its fairy lights "
        "on and off, dress it up, blow it apart, mend it.  Spells that push things "
        "about move the presents, and in a common room fire, water and ice go to "
        "the fireplace.",
        ("Nox, Nox again, then Lumos",
         "Colovaria – recolour the lights",
         "Alohomora – open the presents",
         "Accio – summon another one",
         "Aguamenti, Glacius, then Incendio",
         "Wingardium Leviosa – then steer the presents",
         "Flipendo, then Accio",
         "Bombarda, then Reparo",
         "Cantis – the lights dance along")),
)


class EnvironmentPage(QWidget):
    HISTORY_MAX = 40

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self._steer = None               # the wand steering the floating centrepiece
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(16)
        self.scenes = QStackedWidget()
        for env in ENVIRONMENTS:
            self.scenes.addWidget(env.scene())
        lay.addWidget(self.scenes, 1)

        side = QVBoxLayout()
        side.setSpacing(14)
        intro, il = card("Environment")
        self.picker = QComboBox()
        self.picker.setToolTip("Choose an environment")
        for env in ENVIRONMENTS:
            self.picker.addItem(env.title, env.key)
        self.intro = QLabel()
        self.intro.setObjectName("Dim")
        self.intro.setWordWrap(True)
        note = QLabel("Any wand can cast here.  The practice spell and cast labelling are paused "
                      "while this page is open.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {T.TEXT_FAINT};")
        note.setFont(T.font(9))
        for w in (self.picker, self.intro, note):
            il.addWidget(w)
        side.addWidget(intro)

        log, ll = card("What happened")
        self.history = QListWidget()
        self.history.setWordWrap(True)
        self.history.setFocusPolicy(Qt.NoFocus)
        ll.addWidget(self.history, 1)
        side.addWidget(log, 1)

        ideas, tl = card("Try")
        self.tips = QLabel()
        self.tips.setObjectName("Dim")
        self.tips.setWordWrap(True)
        tl.addWidget(self.tips)
        self.reset_btn = QPushButton()
        self.reset_btn.clicked.connect(self.reset)
        tl.addWidget(self.reset_btn)
        side.addWidget(ideas)

        holder = QWidget()
        holder.setLayout(side)
        holder.setFixedWidth(310)
        lay.addWidget(holder)

        self.picker.setCurrentIndex(max(0, self.picker.findData(
            state.prefs.value("environment", DEFAULT_ENVIRONMENT))))
        self._show_environment(self.picker.currentIndex())
        self.picker.currentIndexChanged.connect(self._picked)
        self._house_changed()
        state.config_changed.connect(self._house_changed)

    @property
    def scene(self) -> PumpkinScene:
        return self.scenes.currentWidget()

    @property
    def environment(self) -> Environment:
        return ENVIRONMENTS[self.scenes.currentIndex()]

    # ── actions ───────────────────────────────────────────────────────────────

    def _picked(self, i: int):
        self._stop_steer()               # the wand lets go of the one being left
        self.state.prefs.setValue("environment", ENVIRONMENTS[i].key)
        self._show_environment(i)

    def _show_environment(self, i: int):
        env = ENVIRONMENTS[i]
        self.scenes.setCurrentIndex(i)
        self._show_intro()
        self.tips.setText("\n".join(f"·  {t}" for t in env.tips))
        self.reset_btn.setText(f"Reset the {env.thing}")

    def _show_intro(self):
        text = self.environment.intro
        if self.environment.scene is ChristmasScene:
            house = self.state.config.get("house", "")
            text += (f"  It stands in the {house} common room." if house in HOUSES else
                     "  Choose your Hogwarts house in Settings (⚙) to bring it into the common room.")
        self.intro.setText(text)

    def _house_changed(self):
        """The Christmas tree stands in the selected house's common room."""
        for i in range(self.scenes.count()):
            if isinstance(self.scenes.widget(i), ChristmasScene):
                self.scenes.widget(i).set_house(self.state.config.get("house", ""))
        self._show_intro()

    def reset(self):
        self._stop_steer(drop=False)
        self.scene.reset()
        self.scene.say(f"A fresh {self.environment.thing}", "cast any spell at it")
        self._log("Reset", f"a fresh {self.environment.thing}", T.TEXT_DIM)

    def _log(self, spell: str, text: str, colour: str):
        item = QListWidgetItem(f"{datetime.now().strftime('%H:%M')}   ✦ {spell}\n{text}")
        item.setForeground(QColor(colour))
        self.history.insertItem(0, item)
        while self.history.count() > self.HISTORY_MAX:
            self.history.takeItem(self.history.count() - 1)

    # ── core events (only while the page is shown) ────────────────────────────

    def on_spell(self, s: dict):
        model = self.scene.model
        model.house_color = HOUSES.get(self.state.config.get("house", ""))
        before = {"contents": model.contents, "pose": model.pose}
        out = model.cast(s["name"])
        if spell_key(out.spell) == "wingardiumleviosa" and model.floating and not out.blocked \
                and s["wand"] in self.state.connected_wands():
            self._start_steer(s["wand"])
            out = Outcome(out.spell, out.text + f" – move your wand to steer {model.FLOATS}", out.fx, out.blocked)
        elif self._steer and not model.steerable:
            self._stop_steer()             # knocked down, bound or glued; frozen, it hangs there for now
        self.scene.apply(out, before)
        who = f"   ({s['wand_label']})" if len(self.state.connected_wands()) > 1 else ""
        self._log(out.spell + who, out.text, T.TEXT_FAINT if out.blocked else T.VIOLET)

    def on_aim(self, address: str, right: float, up: float):
        if address == self._steer:
            self.scene.steer_to(right, up)

    def _start_steer(self, address: str):
        """Wingardium Leviosa: the casting wand steers the floating centrepiece."""
        if self._steer and self._steer != address:
            self.state.bridge.call("set_aim", self._steer, False)
        self._steer = address
        self.state.bridge.call("set_aim", address, True, "Wingardium Leviosa")    # the wand glows meanwhile
        info = self.state.info("Wingardium Leviosa")              # and so does what it holds, to match
        self.scene.start_steer(info.colors[0] if info and info.colors else self.state.wand_color(address))

    def _stop_steer(self, drop: bool = True):
        """The wand lets go of the charm: the centrepiece drops (Immobulus
        keeps it hanging in the air until that wears off)."""
        steering, self._steer = self._steer, None
        if steering:
            self.state.bridge.call("set_aim", steering, False)
        self.scene.stop_steer()
        out = self.scene.model.let_go() if steering and drop else None
        if out:
            self.scene.apply(out, {"contents": self.scene.model.contents, "pose": LEVITATING})
            self._log(out.spell, out.text, T.TEXT_DIM)

    def hideEvent(self, e):
        self._stop_steer()
        super().hideEvent(e)

    def on_window_open(self, address: str):
        if address == self._steer:            # a new cast lets go of the charm: it drops
            self._stop_steer()
        self.scene.say(f"{self.state.wand_label(address)} is casting…")

    def on_cast(self, address: str, r):
        if not r.accepted:
            self.scene.say(f"✗  {r.message()}", f"{self.state.wand_label(address)}'s spell fizzles")
            self.scene.fizzle()
