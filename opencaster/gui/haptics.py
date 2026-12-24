"""Haptics dialog: switch each of a wand's lights on or off, and buzz it, to
check the hardware."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QSlider, QVBoxLayout)

from . import theme as T
from .widgets import LIGHTS, StatusDot, section

OFF = "#2c2742"
VIBRATE_MS = (100, 2000, 400)                               # shortest, longest, to start with
TAKES_LIGHTS = {"window_open", "tap", "cast", "spell"}      # wand events whose own effect replaces ours


class HapticsDialog(QDialog):
    def __init__(self, state, address: str, parent=None):
        super().__init__(parent)
        self.state, self.address = state, address
        self.bridge = state.bridge
        label = state.wand_label(address)
        self.setWindowTitle(f"Haptics: {label}")
        self.setMinimumWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(12)
        head = QLabel(f"✦  Haptics: {label}")
        head.setFont(T.font(17, serif=True))
        head.setStyleSheet(f"color: {T.GOLD};")
        hint = QLabel("Test the wand's lights and vibration.  Casting a spell takes the lights "
                      "over and switches these off.")
        hint.setObjectName("Dim")
        hint.setWordWrap(True)
        lay.addWidget(head)
        lay.addWidget(hint)

        lay.addWidget(section("Lights"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self.boxes, self.dots = [], []
        for i, name in enumerate(LIGHTS):
            dot, box = StatusDot(), QCheckBox(name)
            dot.set_color(OFF)
            box.toggled.connect(self._send_lights)
            grid.addWidget(dot, i, 0)
            grid.addWidget(box, i, 1)
            self.dots.append(dot)
            self.boxes.append(box)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        row = QHBoxLayout()
        for text, on in (("All on", True), ("All off", False)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, on=on: self._set_all(on))
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)

        lay.addWidget(section("Vibration"))
        row = QHBoxLayout()
        shortest, longest, start = VIBRATE_MS
        self.length = QSlider(Qt.Horizontal)
        self.length.setRange(shortest // 100, longest // 100)
        self.length.setValue(start // 100)
        self.length_text = QLabel()
        self.length_text.setObjectName("Dim")
        self.length_text.setMinimumWidth(40)
        self.length.valueChanged.connect(self._show_length)
        self.buzz = QPushButton("Vibrate")
        self.buzz.setAutoDefault(False)
        self.buzz.clicked.connect(
            lambda: self.bridge.call("test_vibrate", self.address, self.length.value() * 100))
        row.addWidget(self.length, 1)
        row.addWidget(self.length_text)
        row.addWidget(self.buzz)
        lay.addLayout(row)
        self._show_length()

        done = QPushButton("Done")
        done.setObjectName("Primary")
        done.clicked.connect(self.accept)
        lay.addSpacing(4)
        lay.addWidget(done, 0, Qt.AlignRight)

        self.bridge.event.connect(self._on_event)
        self._send_lights()                 # start from what the switches show: all off

    def _show_length(self, _v=None):
        self.length_text.setText(f"{self.length.value() / 10:.1f} s")

    def _set_all(self, on: bool):
        self._show_switches(on)
        self._send_lights()

    def _show_switches(self, on: bool):
        """Set every switch without sending anything to the wand."""
        for box in self.boxes:
            box.blockSignals(True)
            box.setChecked(on)
            box.blockSignals(False)
        self._show_dots()

    def _show_dots(self):
        for dot, box, colour in zip(self.dots, self.boxes, self.state.led_colors(self.address)):
            dot.set_color(colour if box.isChecked() else OFF)

    def _send_lights(self, _on=None):
        self._show_dots()
        self.bridge.call("test_lights", self.address,
                         [i for i, box in enumerate(self.boxes) if box.isChecked()])

    def _on_event(self, name: str, args: tuple):
        if name == "disconnected" and args[0].address == self.address:
            self.reject()
        elif name in TAKES_LIGHTS and (args[0]["wand"] if name == "spell" else args[0]) == self.address:
            self._show_switches(False)

    def done(self, r):
        self.bridge.event.disconnect(self._on_event)
        self.bridge.call("end_test", self.address)
        super().done(r)
