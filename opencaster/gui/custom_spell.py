"""The Add Custom Spell window: draw the gesture (or choose an SVG), describe the
spell and pick its files, or borrow another spell's sounds, video or wand
effect.  Its name, gesture and icon must be its own.  custom_spells.py saves
the files where they belong."""

from pathlib import Path

import numpy as np
from PySide6.QtCore import QFile, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QWidget)

from ..casting import SpellMatcher
from ..custom_spells import (EFFECT, FILE_TYPES, GESTURE, ICON, SAME, SIMILAR, SOUND, SPELL_TYPES, VIDEO,
                             CustomSpell, CustomSpells, SpellError, closest, kind_of, read_effect,
                             read_gesture, smooth)
from ..spellbook import DIFFICULTY
from . import theme as T
from .glyph import draw_glyph, fit
from .media import VideoPanel
from .widgets import ColorSwatch, section

ROWS = ((GESTURE, "Gesture", "or draw it on the left"),
        (ICON, "Card icon", "optional - else the gesture is shown"),
        (SOUND, "Sounds", "optional - one plays at random per cast"),
        (VIDEO, "Video", "optional - plays after a cast"),
        (EFFECT, "Wand effect", "optional - else made from the colour"))
SHARED = {SOUND: ("sounds", lambda i: i.sounds), VIDEO: ("video", lambda i: i.video),
          EFFECT: ("wand effect", lambda i: i.wand_macros)}      # what a spell may borrow from another
SAME_ICON = 0.85        # copies of an icon, resized or re-saved, match 0.92 and up; different ones 0.68 at most


def _filter(kinds) -> str:
    return " ".join(f"*{ext}" for k in kinds for ext in FILE_TYPES[k])


def icon_print(img: QImage):
    """The drawing in an icon, whatever its size, margins or background, as a
    unit vector: two icons' dot product is how alike they are (None = blank)."""
    n = 48
    flat = QImage(img.size(), QImage.Format_RGB32)
    flat.fill(Qt.black)
    p = QPainter(flat)
    p.drawImage(0, 0, img)
    p.end()
    grey = flat.convertToFormat(QImage.Format_Grayscale8)

    def pixels(g):
        return np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()]
    ys, xs = np.nonzero(pixels(grey) > 60)
    if not len(xs):
        return None
    box = QRect(int(xs.min()), int(ys.min()), int(np.ptp(xs)) + 1, int(np.ptp(ys)) + 1)
    a = pixels(grey.copy(box).scaled(n, n, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)).astype(float)
    a = (a - a.mean()).ravel()
    return a / (float(np.linalg.norm(a)) or 1.0)


class DrawPad(QWidget):
    """Draw a spell in one stroke; a new stroke replaces the last."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(380, 380)
        self.setCursor(Qt.CrossCursor)
        self.points: list = []          # the gesture, y down
        self._stroke: list = []         # being drawn

    def set_points(self, points):
        """Show a gesture at any scale, fitted to the pad."""
        pts = np.asarray(points, float).reshape(-1, 2)
        self.points = [tuple(map(float, q)) for q in
                       fit(pts * (1, -1), QRectF(self.rect()), 48)] if len(pts) > 1 else []
        self.update()
        self.changed.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._stroke = [(e.position().x(), e.position().y())]

    def mouseMoveEvent(self, e):
        if self._stroke:
            x = min(max(e.position().x(), 0), self.width())
            y = min(max(e.position().y(), 0), self.height())
            if abs(x - self._stroke[-1][0]) + abs(y - self._stroke[-1][1]) >= 3:
                self._stroke.append((x, y))
                self.update()

    def mouseReleaseEvent(self, e):
        stroke, self._stroke = self._stroke, []
        if len(stroke) > 2 and np.ptp(np.asarray(stroke), axis=0).max() >= 40:      # not a stray click
            self.points = smooth(stroke)
            self.changed.emit()
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(T.qcolor("#ffffff", 0.12), 1))
        p.setBrush(QColor(6, 6, 22, 140))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 16, 16)
        pts = self._stroke or self.points
        if len(pts) > 1:
            draw_glyph(p, np.asarray(pts, float), QColor("#ffffff"), 4, glow=QColor(T.VIOLET),
                       arrow=not self._stroke)
        elif not pts:
            p.setPen(QColor(T.TEXT_DIM))
            p.setFont(T.font(12, serif=True, italic=True))
            p.drawText(self.rect(), Qt.AlignCenter, "Draw the spell here in one stroke,\n"
                                                    "the way the wand should move")


class SpellPicker(QDialog):
    """Choose the spell whose sounds, video or wand effect to use.  After
    accept(), `chosen` is its SpellInfo."""

    def __init__(self, state, kind: str, skip: str = "", parent=None):
        super().__init__(parent)
        self.state, self.kind, self.chosen = state, kind, None
        what, has = SHARED[kind]
        self.setWindowTitle(f"Use another spell's {what}")
        self.setMinimumWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search spells…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.setMinimumHeight(300)
        self.list.setStyleSheet(f"QListWidget::item:selected {{ background: rgba(230, 196, 111, 0.22); color: {T.TEXT}; }}")
        self.infos = {}
        for t in state.templates:
            info = state.info(t.name)
            if t.key != skip and info and has(info):
                self.infos[t.name] = info
                self.list.addItem(t.name)
        self.list.currentItemChanged.connect(lambda *_: self._refresh())
        self.list.itemDoubleClicked.connect(lambda _i: self.accept())
        lay.addWidget(self.list, 1)
        self.video = VideoPanel()
        self.video.setMinimumHeight(220)
        self.video.hide()
        self.video.finished.connect(self.video.hide)
        lay.addWidget(self.video)
        self.empty = QLabel(f"No spell has a {what} yet.  Download the media pack in Settings to use the originals'."
                            if kind != SOUND else
                            "No spell has sounds yet.  Download the media pack in Settings to use the originals'.")
        self.empty.setObjectName("Dim")
        self.empty.setWordWrap(True)
        self.empty.setVisible(not self.infos)
        lay.addWidget(self.empty)
        buttons = QHBoxLayout()
        self.preview = QPushButton("Play on wand" if kind == EFFECT else "Preview")
        self.preview.clicked.connect(self._preview)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.use = QPushButton("Use")
        self.use.setObjectName("Primary")
        self.use.clicked.connect(self.accept)
        buttons.addWidget(self.preview)
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.use)
        lay.addLayout(buttons)
        self.preview.setAutoDefault(False)
        cancel.setAutoDefault(False)
        self._refresh()

    def _current(self):
        item = self.list.currentItem()
        return self.infos[item.text()] if item and not item.isHidden() else None

    def _filter(self, text: str):
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(text.strip().lower() not in item.text().lower())
        self._refresh()

    def _refresh(self):
        self.video.stop()
        on = self._current() is not None
        self.use.setEnabled(on)
        self.preview.setEnabled(on and (self.kind != EFFECT or bool(self.state.connected_wands())))

    def _preview(self):
        info = self._current()
        if self.kind == SOUND:
            self.state.sound().play(info.sound())
        elif self.kind == VIDEO:
            self.video.show()
            self.video.play(info.video)
        else:
            self.state.bridge.call("preview", info.name)

    def accept(self):
        self.chosen = self._current()
        if self.chosen:
            super().accept()

    def done(self, r):
        self.video.stop()
        super().done(r)


class CustomSpellDialog(QDialog):
    """Add a custom spell, or edit one (`name`).  After accept(), `saved` is
    the spell's name, or None if it was deleted."""

    def __init__(self, state, name: str = "", parent=None):
        super().__init__(parent)
        self.state = state
        self.store: CustomSpells = state.bridge.core.custom
        self.editing = bool(name)
        self.saved = None
        self.setWindowTitle("Edit Custom Spell" if name else "Add Custom Spell")
        self.setAcceptDrops(True)
        self._files = {ICON: None, SOUND: [], VIDEO: None, EFFECT: None}
        self._effect = None             # (wand macros, box macros), unless made from the colour
        self._matcher = SpellMatcher()
        self._twin = ""                 # the spell that already has this gesture
        self._prints = None             # the other spells' icons, for spotting a copy

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 20, 26, 20)
        root.setSpacing(14)
        head = QLabel("✦  " + self.windowTitle())
        head.setFont(T.font(17, serif=True))
        head.setStyleSheet(f"color: {T.GOLD};")
        root.addWidget(head)
        body = QHBoxLayout()
        body.setSpacing(24)
        body.addLayout(self._build_shape())
        body.addLayout(self._build_form(), 1)
        root.addLayout(body)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.setStyleSheet(f"color: {T.RED};")
        root.addWidget(self.message)
        buttons = QHBoxLayout()
        if name:
            delete = QPushButton("Delete spell…")
            delete.setStyleSheet(f"color: {T.RED};")
            delete.clicked.connect(self._delete)
            buttons.addWidget(delete)
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.save_btn = QPushButton("Save changes" if name else "Add spell")
        self.save_btn.setObjectName("Primary")
        self.save_btn.clicked.connect(self._save)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_btn)
        root.addLayout(buttons)
        for b in self.findChildren(QPushButton):        # Enter in a field must not press one
            b.setAutoDefault(False)
        if name:
            self._load(name)
        self._refresh()

    # ── layout ────────────────────────────────────────────────────────────────

    def _build_shape(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(8)
        col.addWidget(section("Gesture"))
        self.pad = DrawPad()
        self.pad.changed.connect(self._shape_changed)
        col.addWidget(self.pad)
        self.shape_note = QLabel("The dot is where the cast starts.  Draw again to replace it.")
        self.shape_note.setWordWrap(True)
        self.shape_note.setFixedWidth(380)
        self.shape_note.setMinimumHeight(52)
        self.shape_note.setAlignment(Qt.AlignTop)
        col.addWidget(self.shape_note)
        col.addStretch()
        return col

    def _build_form(self) -> QVBoxLayout:
        col = QVBoxLayout()
        col.setSpacing(10)
        col.addWidget(section("Spell"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.name = QLineEdit()
        self.name.setPlaceholderText("e.g. Rennervate")
        self.name.setMaxLength(40)
        self.pronunciation = QLineEdit()
        self.pronunciation.setPlaceholderText("e.g. REN-er-vayt")
        self.type = QComboBox()
        self.type.addItems(SPELL_TYPES)
        self.difficulty = QComboBox()
        self.difficulty.addItems(DIFFICULTY)
        kind = QHBoxLayout()
        kind.setSpacing(8)
        kind.addWidget(self.type, 1)
        kind.addWidget(self.difficulty, 1)
        self.overview = QPlainTextEdit()
        self.overview.setPlaceholderText("What does it do?")
        self.overview.setFixedHeight(64)
        self.overview.setTabChangesFocus(True)
        self.overview.setStyleSheet(
            f"QPlainTextEdit {{ background: rgba(255, 255, 255, 0.06); border: 1px solid {T.BORDER};"
            f" border-radius: 10px; padding: 4px 6px; font-family: 'Segoe UI'; font-size: 10pt; color: {T.TEXT}; }}")
        light = QHBoxLayout()
        self.color = ColorSwatch("#B49CFF", title="Spell colour")
        self.vibrate = QCheckBox("Vibrate the wand")
        self.vibrate.setChecked(True)
        light.addWidget(self.color)
        light.addSpacing(8)
        light.addWidget(self.vibrate)
        self.light_note = QLabel("set by the wand effect below")
        self.light_note.setObjectName("Dim")
        self.light_note.setMinimumHeight(self.color.height())
        light.addWidget(self.light_note)
        light.addStretch()
        for r, (text, w) in enumerate((("Name", self.name), ("Pronunciation", self.pronunciation),
                                       ("Type", kind), ("Overview", self.overview), ("Wand light", light))):
            grid.addWidget(QLabel(text), r, 0, Qt.AlignTop if w is self.overview else Qt.AlignVCenter)
            (grid.addLayout if isinstance(w, QHBoxLayout) else grid.addWidget)(w, r, 1)
        col.addLayout(grid)

        col.addSpacing(4)
        head = QHBoxLayout()
        head.addWidget(section("Files"))
        head.addStretch()
        self.choose_all = QPushButton("Choose files…")
        self.choose_all.setToolTip("Pick all of the spell's files at once; each is sorted by its type")
        self.choose_all.clicked.connect(lambda: self._choose(tuple(FILE_TYPES)))
        head.addWidget(self.choose_all)
        col.addLayout(head)
        hint = QLabel("Choose them all at once, one by one, or drop them on this window.  They are copied "
                      "into OpenCaster's folders.")
        hint.setObjectName("Dim")
        hint.setWordWrap(True)
        col.addWidget(hint)
        files = QGridLayout()
        files.setHorizontalSpacing(10)
        files.setVerticalSpacing(6)
        files.setColumnStretch(1, 1)
        self._labels, self._clears = {}, {}
        for r, (kind_, text, _hint) in enumerate(ROWS):
            files.addWidget(QLabel(text), r, 0)
            label = QLabel()
            label.setMinimumWidth(270)
            files.addWidget(label, r, 1)
            if kind_ in SHARED:
                borrow = QPushButton("From a spell…")
                borrow.setToolTip(f"Use another spell's {SHARED[kind_][0]}")
                borrow.clicked.connect(lambda _=False, k=kind_: self._borrow(k))
                files.addWidget(borrow, r, 2)
            pick = QPushButton("Choose…")
            pick.setToolTip(_filter((kind_,)))
            pick.clicked.connect(lambda _=False, k=kind_: self._choose((k,)))
            files.addWidget(pick, r, 3)
            clear = QPushButton("✕")
            clear.setObjectName("Ghost")
            clear.setToolTip("Remove")
            clear.clicked.connect(lambda _=False, k=kind_: self._clear(k))
            files.addWidget(clear, r, 4)
            self._labels[kind_], self._clears[kind_] = label, clear
        col.addLayout(files)
        col.addStretch()
        return col

    # ── contents ──────────────────────────────────────────────────────────────

    def _load(self, name: str):
        spell = self.store.load(name)
        self.name.setText(spell.name)
        self.name.setEnabled(False)
        self.pronunciation.setText(spell.pronunciation)
        self.type.setCurrentIndex(max(0, self.type.findText(spell.spell_type)))
        self.difficulty.setCurrentIndex(spell.difficulty)
        self.overview.setPlainText(spell.description)
        self.color.set_color(spell.color)
        self.vibrate.setChecked(spell.vibrate)
        self._files.update({ICON: spell.icon, SOUND: list(spell.sounds), VIDEO: spell.video})
        self._effect = spell.effect
        if spell.effect:
            self._files[EFFECT] = Path("saved effect")
        self.pad.set_points(spell.points)

    def _refresh(self):
        for kind, _text, hint in ROWS:
            got = self._files.get(kind)
            names = [Path(f).name for f in (got if isinstance(got, list) else [got] if got else [])]
            text = f"{len(names)} sounds: {', '.join(names)}" if len(names) > 1 else "".join(names)
            if kind == GESTURE and self.pad.points:
                text = "ready"
            label = self._labels[kind]
            label.setToolTip("\n".join(names))
            label.setText(label.fontMetrics().elidedText(text, Qt.ElideMiddle, 270) if text else hint)
            label.setStyleSheet(f"color: {T.TEXT if text else T.TEXT_FAINT};")
            self._clears[kind].setVisible(bool(text))
        for w in (self.color, self.vibrate):
            w.setEnabled(self._effect is None)
            w.setVisible(self._effect is None)
        self.light_note.setVisible(self._effect is not None)

    def _shape_changed(self):
        note, colour = "The dot is where the cast starts.  Draw again to replace it.", T.TEXT_DIM
        near = closest(self.pad.points, self.state.templates, self._key(), self._matcher)
        self._twin = near[0] if near and near[1] < SAME else ""
        if self._twin:
            note, colour = f"This is {self._twin}'s gesture.  Every spell needs its own: draw a different one.", T.RED
        elif near and near[1] < SIMILAR:
            note, colour = (f"Very like {near[0]}: the wand may mix the two up.  You can still add it, but a "
                            "more different shape will work better."), T.AMBER
        self.shape_note.setText(note)
        self.shape_note.setStyleSheet(f"color: {colour};")
        self._refresh()

    def _key(self) -> str:
        t = self.state.template(self.name.text()) if self.editing else None
        return t.key if t else ""

    # ── files ─────────────────────────────────────────────────────────────────

    def _choose(self, kinds: tuple):
        many = len(kinds) > 1 or kinds == (SOUND,)
        pick = QFileDialog.getOpenFileNames if many else QFileDialog.getOpenFileName
        got = pick(self, "Choose the spell's files" if many else "Choose a file",
                   self.state.prefs.value("custom_spell_folder", ""), f"Spell files ({_filter(kinds)})")[0]
        if got:
            self.add_files(got if many else [got], kinds)

    def _icon_owner(self, img: QImage) -> str:
        """The spell that already has this icon, or ''."""
        if self._prints is None:
            icons = ((t.name, self.state.icon(t.name)) for t in self.state.templates if t.key != self._key())
            self._prints = [(name, icon_print(icon)) for name, icon in icons if icon is not None]
        mine = icon_print(img)
        if mine is None:
            raise SpellError("That icon is blank.  Use a white or light drawing on a transparent background.")
        return next((name for name, other in self._prints
                     if other is not None and float(mine @ other) >= SAME_ICON), "")

    def _borrow(self, kind: str):
        picker = SpellPicker(self.state, kind, self._key(), self)
        if picker.exec():
            self.borrow(kind, picker.chosen)

    def borrow(self, kind: str, info):
        """Use another spell's sounds (added to any others), video or wand effect.
        Saving copies them, so later changes to that spell don't matter."""
        if kind == SOUND:
            self._files[SOUND] += [s for s in info.sounds if s not in self._files[SOUND]]
        elif kind == VIDEO:
            self._files[VIDEO] = info.video
        else:
            self._effect = (info.wand_macros, info.box_macros)
            self._files[EFFECT] = Path(f"{info.name}'s effect")
        self.message.setText("")
        self._refresh()

    def add_files(self, paths, kinds=tuple(FILE_TYPES)):
        """Put each file in its place by type.  New sounds join the others;
        any other file replaces the one before."""
        problems = []
        for path in map(Path, paths):
            kind = kind_of(path)
            try:
                if kind not in kinds or not path.is_file():
                    raise SpellError(f"{path.name} isn't a file a spell can use.")
                if kind == GESTURE:
                    self.pad.set_points(read_gesture(path))
                elif kind == EFFECT:
                    self._effect = read_effect(path)
                elif kind == ICON:
                    img = QImage(str(path))
                    if img.isNull():
                        raise SpellError(f"{path.name} isn't a picture OpenCaster can read.")
                    owner = self._icon_owner(img)
                    if owner:
                        raise SpellError(f"{path.name} is {owner}'s icon.  Every spell needs its own: "
                                         "choose a different one.")
                if kind == SOUND:
                    if path not in self._files[SOUND]:
                        self._files[SOUND].append(path)
                elif kind != GESTURE:
                    self._files[kind] = path
            except SpellError as e:
                problems.append(str(e))
        if paths:
            self.state.prefs.setValue("custom_spell_folder", str(Path(paths[0]).parent))
        self.message.setText("\n".join(problems))
        self._refresh()

    def _clear(self, kind: str):
        if kind == GESTURE:
            self.pad.set_points([])
        elif kind == EFFECT:
            self._effect = None
        if kind != GESTURE:
            self._files[kind] = [] if kind == SOUND else None
        self._refresh()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.add_files([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    # ── saving ────────────────────────────────────────────────────────────────

    def _save(self):
        try:
            taken = set() if self.editing else {t.key for t in self.state.templates} | \
                {s.key for s in self.state.spellbook.spells}
            name = self.store.check_name(self.name.text(), taken)
            if self._twin:
                raise SpellError(f"{self._twin} already has this gesture.  Draw a different one.")
            self.state.release_sounds()
            self.setCursor(Qt.WaitCursor)
            self.store.save(CustomSpell(
                name=name, points=self.pad.points, pronunciation=self.pronunciation.text(),
                spell_type=self.type.currentText(), difficulty=self.difficulty.currentIndex(),
                description=self.overview.toPlainText(), color=self.color.color,
                vibrate=self.vibrate.isChecked(), icon=self._files[ICON], sounds=tuple(self._files[SOUND]),
                video=self._files[VIDEO], effect=self._effect), self.editing)
        except SpellError as e:
            self.message.setText(str(e))
            return
        finally:
            self.unsetCursor()
        self.saved = name
        self.state.bridge.call("reload")
        self.accept()

    def _delete(self):
        name = self.name.text()
        if QMessageBox.question(self, "Delete spell", f"Delete {name}?\n\nIts gesture, icon, sounds and video "
                                "go to the recycle bin.  Its text and wand effect are deleted for good.") \
                != QMessageBox.Yes:
            return
        self.state.release_sounds()
        try:
            self.store.delete(name, _bin)
        except SpellError as e:
            self.message.setText(str(e))
            return
        finally:
            self.state.bridge.call("reload")
        self.accept()


def _bin(path):
    done = QFile.moveToTrash(str(path))
    if not (done[0] if isinstance(done, tuple) else done):
        raise OSError(f"{path} couldn't be moved to the recycle bin")
