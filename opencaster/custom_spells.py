"""
opencaster.custom_spells — Spells the user adds
================================================
Saves a new spell's files where the rest of OpenCaster already looks:

    spells/<Name>.svg                      the gesture, drawn or from a file
    spells/icons/<name>.png                card icon (else the gesture is shown)
    media/sounds/sfx_<name>_cast_NN.mp3    casting sounds
    media/<name>_video_payoff.mp4          video
    media/custom_spells.json               text, colour, wand and box effects, in
                                           spellbook.json's format

custom_spells.json is separate from the tracked spellbook.json, so updating
OpenCaster never touches it.  No Qt here; the window is gui/custom_spell.py.
"""

import html
import json
import os
import re
import shutil
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .casting.matcher import SpellMatcher
from .casting.shapes import resample, svg_points
from .spellbook import CUSTOM_BOOK, SOUND_TYPES, VIDEO_SUFFIX, VIDEO_TYPES, spell_key
from .wand.effects import macro_to_frames

GESTURE, ICON, SOUND, VIDEO, EFFECT = "gesture", "icon", "sound", "video", "effect"
FILE_TYPES = {GESTURE: (".svg",), ICON: (".png",), SOUND: SOUND_TYPES, VIDEO: VIDEO_TYPES,
              EFFECT: (".json",)}
SPELL_TYPES = ("Charm", "Jinx", "Hex", "Curse", "Spell")
SIMILAR = 0.17              # closer than about nine in ten of the original spells are to any other
SAME = 0.12                 # a copy: redrawn by hand they score up to 0.095; no two originals are under 0.139
_COMMANDS = {"buzz", "changeled", "delay", "clearleds", "setloops", "loop"}
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)", re.I)     # not file names on Windows


class SpellError(ValueError):
    """Something the user can put right; the text is shown as it is."""


@dataclass
class CustomSpell:
    name: str
    points: list                            # the gesture, (x, y) in casting order, y down
    pronunciation: str = ""
    spell_type: str = "Charm"
    difficulty: int = 0
    description: str = ""
    color: str = "#B49CFF"                  # of the made-up wand effect
    vibrate: bool = True
    icon: Optional[Path] = None
    sounds: tuple = ()
    video: Optional[Path] = None
    effect: Optional[tuple] = None          # (wand macros, box macros) from a file, instead of the colour


# ── reading the user's files ───────────────────────────────────────────────────

def kind_of(path) -> Optional[str]:
    """Which of a spell's files this is, by its extension."""
    ext = Path(path).suffix.lower()
    return next((k for k, types in FILE_TYPES.items() if ext in types), None)


def read_gesture(path) -> list:
    """The points of an SVG gesture."""
    path = Path(path)
    try:
        elements = list(ET.parse(path).getroot().iter())
        if any(e.get("transform") for e in elements) or \
                any(re.search("[Aa]", e.get("d", "")) for e in elements):
            raise SpellError(f"{path.name} uses arcs or transforms, which OpenCaster can't read. "
                             "Draw the shape here instead.")
        points = svg_points(path)
    except (OSError, ET.ParseError, ValueError, IndexError) as e:
        if isinstance(e, SpellError):
            raise
        raise SpellError(f"{path.name} isn't an SVG OpenCaster can read.") from e
    if len(points) < 2 or max(np.ptp(np.asarray(points, float), axis=0)) <= 0:
        raise SpellError(f"{path.name} has no line to follow.")
    return points


def read_effect(path) -> tuple:
    """(wand macros, box macros) from a JSON file: a list of commands, a list
    of such lists, or an entry like those in spellbook.json."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        raise SpellError(f"{path.name} isn't valid JSON.") from e
    if isinstance(data, dict) and isinstance(data.get("spells"), list) and len(data["spells"]) == 1:
        data = data["spells"][0]
    box = []
    if isinstance(data, dict):
        box = (data.get("config_wandbox") or {}).get("macros_payoff") or []
        data = (data.get("config_wand") or data).get("macros_payoff")
    if isinstance(data, list) and data and isinstance(data[0], dict):
        data = [data]
    try:
        for macro in list(data) + list(box):
            if not macro or any(c["command"] not in _COMMANDS for c in macro):
                raise ValueError("unknown command")
            if any(c["command"] == "changeled" and c["group"] not in range(4) for c in macro):
                raise ValueError("unknown light")
            macro_to_frames(macro, 200)
        if not data:
            raise ValueError("empty")
    except (TypeError, KeyError, ValueError, AttributeError) as e:
        raise SpellError(f"{path.name} has no wand effect OpenCaster understands.") from e
    return tuple(data), tuple(box)


def colour_macro(color: str, vibrate: bool = True) -> list:
    """A simple effect: the colour climbs from the handle to the tip, holds and fades."""
    def cmd(command, duration, group=-1, col=""):
        return {"command": command, "color": col, "group": group, "duration": duration, "loops": 0}
    col = color.lstrip("#").upper()
    out = [cmd("buzz", 0.15)] if vibrate else []
    for group in (3, 2, 1, 0):
        out += [cmd("changeled", 0.35, group, col), cmd("delay", 0.18)]
    out.append(cmd("delay", 1.0))
    return out + [cmd("changeled", 0.7, group, "000000") for group in range(4)]


# ── the gesture ────────────────────────────────────────────────────────────────

def smooth(points) -> list:
    """A hand-drawn stroke without its jitter: simplified, then its corners rounded."""
    pts = np.asarray(points, float)
    pts = pts[np.r_[True, np.any(np.diff(pts, axis=0) != 0, axis=1)]]
    if len(pts) < 3:
        return [tuple(p) for p in pts]
    eps = 0.012 * float(np.ptp(pts, axis=0).max())
    keep, todo = {0, len(pts) - 1}, [(0, len(pts) - 1)]
    while todo:                                     # Ramer-Douglas-Peucker
        a, b = todo.pop()
        if b - a < 2:
            continue
        d, rel = pts[b] - pts[a], pts[a + 1:b] - pts[a]
        n = float(np.hypot(*d))
        dist = np.abs(d[0] * rel[:, 1] - d[1] * rel[:, 0]) / n if n > 1e-9 else np.hypot(*rel.T)
        i = int(dist.argmax())
        if dist[i] > eps:
            keep.add(a + 1 + i)
            todo += [(a, a + 1 + i), (a + 1 + i, b)]
    pts = pts[sorted(keep)]
    for _ in range(2):                              # Chaikin, ends kept
        if len(pts) > 2:
            a, b = pts[:-1], pts[1:]
            cut = np.stack([0.75 * a + 0.25 * b, 0.25 * a + 0.75 * b], axis=1).reshape(-1, 2)
            pts = np.vstack([pts[:1], cut, pts[-1:]])
    return [tuple(map(float, p)) for p in pts]


def closest(points, templates, skip: str = "", matcher: Optional[SpellMatcher] = None) -> Optional[tuple]:
    """(name, score) of the spell most like this gesture: under SAME it is the
    same one, under SIMILAR the two may be mixed up.  Pass a matcher to
    reuse its prepared templates."""
    templates = [t for t in templates if t.key != skip]
    if len(points) < 2 or not templates:
        return None
    scores = (matcher or SpellMatcher()).scores(resample(np.asarray(points, float) * (1, -1), 256), templates)
    i = int(scores.argmin())
    return templates[i].name, float(scores[i])


def svg_text(points) -> str:
    """The gesture as a template: one path, centred in a 200 x 200 box."""
    pts = np.asarray(points, float)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    pts = (pts - (lo + hi) / 2) * (152 / float((hi - lo).max())) + 100
    d = "M " + " L ".join(f"{x:.2f} {y:.2f}" for x, y in pts)
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200">'
            f'<path d="{d}" fill="none" stroke="black" stroke-width="3" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>')


# ── saving ─────────────────────────────────────────────────────────────────────

class CustomSpells:
    def __init__(self, spells_dir, media_dir):
        self.spells_dir, self.media_dir = Path(spells_dir), Path(media_dir)
        self.book = self.media_dir / CUSTOM_BOOK

    def _entries(self) -> list:
        if not self.book.is_file():
            return []
        try:
            return list(json.loads(self.book.read_text(encoding="utf-8"))["spells"])
        except (OSError, ValueError, KeyError, TypeError) as e:     # never overwrite what can't be read
            raise SpellError(f"{self.book} can't be read, so nothing was changed.") from e

    def files(self, name: str) -> list:
        """Every file on disk that belongs to a spell of this name."""
        key = spell_key(name)
        sound = re.compile(rf"sfx{key}cast\d+")
        tests = ((self.spells_dir, lambda f: kind_of(f) == GESTURE and spell_key(f.stem) == key),
                 (self.spells_dir / "icons", lambda f: kind_of(f) == ICON and spell_key(f.stem) == key),
                 (self.media_dir / "sounds",
                  lambda f: kind_of(f) == SOUND and sound.fullmatch(spell_key(f.stem))),
                 (self.media_dir, lambda f: kind_of(f) == VIDEO and f.stem.lower().endswith(VIDEO_SUFFIX)
                  and spell_key(f.stem[:-len(VIDEO_SUFFIX)]) == key))
        return [f for folder, mine in tests if folder.is_dir()
                for f in sorted(folder.iterdir()) if f.is_file() and mine(f)]

    @staticmethod
    def check_name(name: str, taken=()) -> str:
        """The tidied name, or a SpellError saying what's wrong with it."""
        name = " ".join(name.split())
        if not name:
            raise SpellError("Give the spell a name.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 '\-]*", name) or len(name) > 40:
            raise SpellError("Use up to 40 plain letters, digits, spaces, hyphens and apostrophes in the name.")
        if len(spell_key(name)) < 2 or _RESERVED.fullmatch(name):
            raise SpellError("Choose a different name.")
        if spell_key(name) in taken:
            raise SpellError(f"There is already a spell called {name}.")
        return name

    def load(self, name: str) -> CustomSpell:
        """A saved spell, for editing."""
        key = spell_key(name)
        entry = next((e for e in self._entries() if spell_key(e["spell_name"]) == key), None)
        files = {}
        for f in self.files(name):
            files.setdefault(kind_of(f), []).append(f)
        if entry is None or GESTURE not in files:
            raise SpellError(f"{name}'s files are missing.")
        made = entry.get("made_from")               # None: the effect came from a file
        macros = tuple(tuple((entry.get(c) or {}).get("macros_payoff") or ())
                       for c in ("config_wand", "config_wandbox"))
        return CustomSpell(
            name=entry["spell_name"], points=read_gesture(files[GESTURE][0]),
            pronunciation=entry.get("pronunciation", ""), spell_type=entry.get("spell_type", ""),
            difficulty=int(entry.get("difficulty") or 0),
            description=html.unescape(entry.get("description", "")).partition(" | ")[2],
            color="#" + entry.get("spell_background_color", "B49CFF"),
            vibrate=bool(made["vibrate"]) if made else True,
            icon=files.get(ICON, [None])[0], sounds=tuple(files.get(SOUND, ())),
            video=files.get(VIDEO, [None])[0], effect=None if made else macros)

    def save(self, spell: CustomSpell, editing: bool = False):
        """Write every file, or – if anything fails – none."""
        name = self.check_name(spell.name)
        if len(spell.points) < 2:
            raise SpellError("Draw the spell's shape, or choose an SVG of it.")
        entries, old = self._entries(), self.files(name)
        if old and not editing:
            raise SpellError(f"There is already a file for that name: {old[0]}")
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        copies = []                                 # (source, destination)
        if spell.icon:
            copies.append((spell.icon, self.spells_dir / "icons" / f"{slug}.png"))
        for i, s in enumerate(spell.sounds, 1):
            copies.append((s, self.media_dir / "sounds" / f"sfx_{slug}_cast_{i:02d}{Path(s).suffix.lower()}"))
        if spell.video:
            copies.append((spell.video,
                           self.media_dir / f"{slug}{VIDEO_SUFFIX}{Path(spell.video).suffix.lower()}"))
        wand, box = spell.effect or ((colour_macro(spell.color, spell.vibrate),), ())
        entry = {"spell_name": name, "description": " | " + html.escape(spell.description.strip(), quote=False),
                 "pronunciation": spell.pronunciation.strip(), "spell_type": spell.spell_type,
                 "difficulty": spell.difficulty, "spell_background_color": spell.color.lstrip("#").upper(),
                 "made_from": None if spell.effect else {"vibrate": spell.vibrate},
                 "config_wand": {"macros_payoff": list(wand)}, "config_wandbox": {"macros_payoff": list(box)}}
        entries = [e for e in entries if spell_key(e["spell_name"]) != spell_key(name)] + [entry]

        # Copy everything beside its destination first, so a missing file or a
        # full disk changes nothing; then swap the old files for the new.
        parts, aside, placed = [], [], []
        try:
            for source, dest in copies:
                parts.append((self._part(dest), dest))
                shutil.copyfile(source, parts[-1][0])
            for text, dest in ((svg_text(spell.points), self.spells_dir / f"{name}.svg"),
                               (json.dumps({"spells": entries}, indent=1), self.book)):
                parts.append((self._part(dest), dest))
                parts[-1][0].write_text(text, encoding="utf-8")
            for f in old + ([self.book] if self.book.is_file() else []):
                os.replace(f, f"{f}.old")
                aside.append(f)
            for part, dest in parts:
                os.replace(part, dest)
                placed.append(dest)
        except OSError as e:
            for dest in placed:
                dest.unlink(missing_ok=True)
            for f in aside:
                os.replace(f"{f}.old", f)
            for part, _dest in parts:
                part.unlink(missing_ok=True)
            raise SpellError(f"The spell wasn't saved: {e}") from e
        for f in aside:
            try:
                os.unlink(f"{f}.old")
            except OSError:
                pass                                # still open somewhere; nothing reads it

    @staticmethod
    def _part(dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        return dest.with_name(dest.name + ".part")

    def delete(self, name: str, remove: Callable = os.unlink):
        """Remove a custom spell; `remove` gets each file (the GUI bins them)."""
        entries = self._entries()
        rest = [e for e in entries if spell_key(e["spell_name"]) != spell_key(name)]
        if len(rest) == len(entries):
            raise SpellError(f"{name} isn't a custom spell.")
        try:
            for f in self.files(name):
                remove(f)
            part = self._part(self.book)
            part.write_text(json.dumps({"spells": rest}, indent=1), encoding="utf-8")
            os.replace(part, self.book)
        except OSError as e:
            raise SpellError(f"Not everything could be deleted: {e}") from e
