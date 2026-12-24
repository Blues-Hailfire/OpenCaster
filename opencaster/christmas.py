"""
opencaster.christmas — The enchanted Christmas tree (pure logic)
=================================================================
The Environment page's second scene: a decorated tree with presents under it,
in the common room of the selected house (`indoors`), or out in the snow
while no house is chosen.  Poses, bindings, shields and moods are the
jack-o'-lantern's (opencaster.environment.Pumpkin); this module replaces the
handlers for what a tree does differently.

`contents` is FIRE while the tree burns, else EMPTY.  Its decorations are
separate: fairy lights, baubles, and presents that open, lock and multiply.
Lumos turns the lights on and Nox turns them off; cast again, they work on the
room.  Water and fire put the lights out too.

Some spells act on something else (_elsewhere), whatever state the tree is in:
the ones that push things about move the presents (`gifts_pose`), and indoors
Incendio, Aguamenti and Glacius go to the fire in the hearth.
"""

from dataclasses import dataclass
from typing import Optional

from .environment import COLOURS, EMPTY, FIRE, MOOD_S, UPRIGHT, VANISHED, WEATHER_S, Outcome, Pumpkin

WRAPPED, LOCKED, OPEN = "wrapped", "locked", "open"
GIFTS, GIFTS_MAX = 3, 6
TIDY, FLOATING, TUMBLED, FLOWN = "tidy", "floating", "tumbled", "flown"        # where the presents are
GREEN = "#5DFF8A"
HEARTH_SPELLS = {"incendio", "aguamenti", "glacius"}
PRESENT_SPELLS = {"wingardiumleviosa", "ascendio", "flipendo", "theforcespell", "expelliarmus",
                  "alohomora", "aberto", "colloportus"}


@dataclass
class ChristmasTree(Pumpkin):
    THING = "tree"
    NAME = "Christmas tree"
    FLOATS = "them"                     # the presents

    contents: str = EMPTY
    lights: bool = True                 # the fairy lights and the star
    light_color: str = ""               # "" = many colours | '#RRGGBB' (Verdimillious, Colovaria)
    dim: bool = False                   # Quietus: a soft glow
    baubles: bool = True
    gifts: int = GIFTS                  # presents under it
    presents: str = WRAPPED             # wrapped | locked | open
    gifts_pose: str = TIDY              # tidy | floating | tumbled | flown
    poinsettias: bool = False
    hearth: bool = True                 # the common room's fire (indoors)
    hearth_ice: bool = False            # Glacius: the fireplace is frozen over

    def __post_init__(self):
        super().__post_init__()
        self.indoors = False                # set by the scene, kept by reset()

    def reset(self):
        indoors = self.indoors
        super().reset()
        self.indoors = indoors

    @property
    def whole(self) -> bool:
        return self.present and not self.broken

    @property
    def lit(self) -> bool:
        return self.lights and self.whole

    @property
    def floating(self) -> bool:
        return self.gifts_pose == FLOATING

    @property
    def steerable(self) -> bool:
        return self.floating

    def let_go(self) -> Optional[Outcome]:
        if not self.floating:
            return None
        self.gifts_pose = TIDY
        return Outcome("Wingardium Leviosa", "the charm ends and the presents drop to the ground", ("drop",))

    def _elsewhere(self, key: str) -> str:
        if key in HEARTH_SPELLS:                # a burning tree comes first
            return "hearth" if self.indoors and self.contents != FIRE else ""
        if key == "accio":                      # brings a missing or fallen tree back first
            return "presents" if self.gifts_pose in (TUMBLED, FLOWN) or self.whole and self.pose == UPRIGHT else ""
        return "presents" if key in PRESENT_SPELLS else ""

    def _cast(self, spell: str, key: str) -> Outcome:
        target = self._elsewhere(key)
        if not target:
            return super()._cast(spell, key)
        if target == "presents" and self.gifts_pose == FLOWN and key != "accio":
            return Outcome(spell, f"{spell} finds no presents – they've flown off.  Accio brings them back",
                           ("fizzle",), blocked=True)
        handler = getattr(self, f"_{target}_{key}", None) or getattr(self, f"_{key}")
        text, fx = handler(spell)
        return Outcome(spell, text, tuple(fx))

    # the fire in the hearth ------------------------------------------------------------

    def _hearth_incendio(self, spell):
        lit, iced = self.hearth, self.hearth_ice
        self.hearth, self.hearth_ice = True, False
        if iced:
            return f"{spell} melts the ice and sets the hearth blazing again", ("hearth", "hearth-steam")
        return f"{spell} {'makes the fire in the hearth roar' if lit else 'lights the fire in the hearth'}", ("hearth",)

    def _hearth_aguamenti(self, spell):
        if self.hearth_ice:
            return f"{spell} washes over the frozen fireplace and turns to ice", ("hearth-splash", "hearth-frost")
        lit, self.hearth = self.hearth, False
        if lit:
            return f"{spell} puts out the fire in the hearth with a hiss", ("hearth-splash", "hearth-steam")
        return f"{spell} soaks the logs in the hearth", ("hearth-splash",)

    def _hearth_glacius(self, spell):
        lit, iced = self.hearth, self.hearth_ice
        self.hearth, self.hearth_ice = False, True
        if iced:
            return f"{spell} – the fireplace is frozen solid already", ("hearth-frost",)
        if lit:
            return f"{spell} snuffs out the fire and freezes the fireplace over", ("hearth-frost", "hearth-steam")
        return f"{spell} freezes the fireplace over", ("hearth-frost",)

    # the presents ----------------------------------------------------------------------

    def _presents_wingardiumleviosa(self, spell):
        if self.floating:
            return f"{spell} lifts the presents a little higher", ("presents-lift",)
        was, self.gifts_pose = self.gifts_pose, FLOATING
        return f"{spell} {'gathers up the presents and floats them' if was == TUMBLED else 'floats the presents'}" \
            " into the air", ("presents-lift",)

    def _presents_ascendio(self, spell):
        self.gifts_pose = TIDY
        return f"{spell} launches the presents high into the air", ("presents-launch",)

    def _tumble(self, spell, verb, cue):
        was, self.gifts_pose = self.gifts_pose, TUMBLED
        if was == TUMBLED:
            return f"{spell} sends the presents tumbling again", (cue,)
        return f"{spell} {verb}{' out of the air' if was == FLOATING else ''}", (cue,)

    def _presents_flipendo(self, spell):
        return self._tumble(spell, "knocks the presents flying", "presents-knock")

    def _presents_theforcespell(self, spell):
        return self._tumble(spell, "slams into the presents and scatters them", "presents-shock")

    def _presents_expelliarmus(self, spell):
        self.gifts_pose = FLOWN
        return f"{spell} sends the presents spinning away", ("presents-fling",)

    def _presents_accio(self, spell):
        was = self.gifts_pose
        if was in (TUMBLED, FLOWN):
            self.gifts_pose = TIDY
            return f"{spell} {'gathers the presents back under the tree' if was == TUMBLED else 'brings the presents flying back'}", \
                ("presents-lift",)
        if self.gifts < GIFTS_MAX:
            self.gifts += 1
            return f"{spell} – another present flies in", ("gift",)
        return f"{spell} – there's no room for more presents", ("sparkle",)

    def _spill(self) -> str:
        had, self.baubles = self.baubles, False
        return " and the baubles go rolling" if had else ""

    def _knock_over(self, spell, verb, fx):
        had = self.baubles
        text, cues = super()._knock_over(spell, verb, fx)
        return text, cues + (("baubles",) if had and not self.baubles else ())

    # fire ----------------------------------------------------------------------------

    def _incendio(self, spell):
        if self.bound in ("ropes", "cords"):
            what = "ropes" if self.bound == "ropes" else "cords"
            self.bound, self.soot = "", min(1.0, self.soot + 0.3)
            return f"{spell} burns away the {what}", ("flare", "smoke")
        if self.frost:
            self.frost = False
            return f"{spell} melts the snow off the branches", ("flare", "steam")
        blazing = self.contents == FIRE
        self.contents, self.fire_color, self.vines = FIRE, "orange", False
        self.lights = False
        self.soot = min(1.0, self.soot + 0.25)
        return (f"{spell} makes the flames roar higher" if blazing
                else f"{spell} sets the tree ablaze – quick, Aguamenti!"), ("flare", "smoke")

    def _flagrate(self, spell):
        self.rune = True
        return f"{spell} traces the star in fire", ("rune",)

    def _verdimillious(self, spell):
        if self.contents == FIRE:
            self.fire_color = "green"
            return f"{spell} turns the flames green", ("sparks",)
        if self.lights:
            self.light_color = GREEN
            return f"{spell} turns every fairy light green", ("sparks", "lights")
        return f"{spell} sends green sparks fountaining from the tree", ("sparks",)

    # explosive -----------------------------------------------------------------------

    def _blast(self, spell, verb="blows the tree to splinters", fiery=False):
        had = self.baubles and not self.broken
        self.lights = self.baubles = False
        text, fx = super()._blast(spell, verb, fiery)
        return text, fx + (("baubles",) if had else ())

    def _confringo(self, spell):
        return self._blast(spell, "bursts the tree in a ball of flame", fiery=True)

    def _expulso(self, spell):
        return self._blast(spell, "blows the tree apart")

    def _reducto(self, spell):
        return self._blast(spell, "blasts the tree to pine needles")

    def _finestra(self, spell):
        return self._blast(spell, "shatters the baubles and cracks the tree apart")

    # water ---------------------------------------------------------------------------

    def _aguamenti(self, spell):
        self.soot = max(0.0, self.soot - 0.25)
        if self.contents == FIRE:
            self.contents = EMPTY
            return f"{spell} puts the fire out", ("splash", "steam")
        if self.lights:
            self.lights = False
            return f"{spell} soaks the tree and the fairy lights fizzle out – Lumos relights them", \
                ("splash", "steam")
        return f"{spell} waters the tree", ("splash",)

    def _glacius(self, spell):
        burning, self.frost = self.contents == FIRE, True
        if burning:
            self.contents = EMPTY
            return f"{spell} smothers the flames in frost", ("frost", "steam")
        return f"{spell} covers the tree in snow and icicles", ("frost",)

    def _meteolojinx(self, spell):
        self._timed("weather", "snow", WEATHER_S)
        if not self.present or self.broken:
            return f"{spell} brews a little snow cloud", ("cloud",)
        burning, self.frost = self.contents == FIRE, True
        if burning:
            self.contents = EMPTY
            return f"{spell} brews a snow cloud that puts the fire out", ("cloud", "steam")
        return f"{spell} brews a snow cloud that settles on the branches", ("cloud",)

    # locomotive ----------------------------------------------------------------------

    def _ventus(self, spell):
        if self.contents == FIRE:
            self.soot = min(1.0, self.soot + 0.25)
            return f"{spell} fans the flames", ("gust", "flare")
        if self.frost:
            self.frost = False
            return f"{spell} shakes the snow off the branches", ("gust", "snowslide")
        if self.indoors and self.hearth:
            self.hearth = False
            return f"{spell} sets the baubles jingling and blows out the fire in the hearth", ("gust",)
        return f"{spell} sets the baubles jingling", ("gust",)

    # utility -------------------------------------------------------------------------

    def _lumos(self, spell):
        dark = self.light == "dark"
        if self.whole and (self.dim or not self.lights):
            verb = "brightens the fairy lights" if self.lights else "turns the fairy lights on"
            self.lights, self.dim = True, False
            if dark:
                self.light = "normal"
                verb += " and the lamps too" if self.indoors else " and lifts the darkness"
            return f"{spell} {verb}", ("light", "lights")
        if dark:
            self.light = "normal"
            return f"{spell} {'lights the lamps again' if self.indoors else 'lifts the darkness'}", ("light",)
        self.light = "lit"
        place = "room" if self.indoors else "snow"
        if self.whole:
            return f"{spell} makes the fairy lights blaze and lights up the whole {place}", ("light", "lights")
        return f"{spell} lights up the {place}", ("light",)

    def _nox(self, spell):
        bright, self.light = self.light == "lit", "normal" if self.light == "lit" else self.light
        if self.lit:
            self.lights = False
            return f"{spell} turns the fairy lights off", ("dark",)
        if bright:
            return f"{spell} puts out the light", ("dark",)
        self.light = "dark"
        if not self.indoors:
            return f"{spell} plunges the night into darkness", ("dark",)
        glow = " – only the fire in the hearth glows" if self.hearth and self.contents != FIRE else ""
        return f"{spell} puts the lamps out{glow}", ("dark",)

    def _quietus(self, spell):
        if not self.music and self.lit and not self.dim:
            self.dim = True
            return f"{spell} dims the fairy lights to a soft glow", ("hush",)
        return super()._quietus(spell)

    def _colovaria(self, spell):
        if not self.lit:                        # nothing glowing: it colours the branches
            return super()._colovaria(spell)
        house = self.house_color.upper() if self.house_color else None
        options = ([house] if house else []) + [c for c in COLOURS if c != house]
        current = options.index(self.light_color) if self.light_color in options else -1
        self.light_color = options[(current + 1) % len(options)]
        return f"{spell} changes the colour of the fairy lights", ("recolour", "lights")

    def _finite(self, spell):
        changed = bool(self.light_color or self.dim)
        self.light_color, self.dim = "", False
        dropped, self.gifts_pose = self.floating, TIDY if self.floating else self.gifts_pose
        text, fx = super()._finite(spell)
        if (changed or dropped) and text.endswith("nothing to undo"):
            text = f"{spell} drops the presents" if dropped else f"{spell} returns the fairy lights to normal"
        elif dropped:
            text += ", and the presents drop"
        return text, fx

    def _open_presents(self, spell):
        if self.presents == OPEN:
            return f"{spell} – the presents are open already", ("sparkle",)
        locked, self.presents = self.presents == LOCKED, OPEN
        return f"{spell} {'unlocks the presents and they' if locked else 'makes the presents'} spring open", \
            ("gift", "unseal")

    _alohomora = _aberto = _open_presents

    def _colloportus(self, spell):
        if self.presents == LOCKED:
            return f"{spell} – the presents are locked already", ("seal",)
        was, self.presents = self.presents, LOCKED
        return f"{spell} {'shuts the presents and locks them' if was == OPEN else 'locks the presents'}" \
            " – no peeking", ("seal",)

    def _riddikulus(self, spell):
        self._timed("mood", "silly", MOOD_S)
        return f"{spell} turns the tree wobbly as jelly, in a Santa hat", ("silly",)

    def _evanesco(self, spell):
        if self.contents == FIRE:
            self.contents = EMPTY
            return f"{spell} vanishes the flames", ("poof",)
        if self.baubles:
            self.baubles = False
            return f"{spell} vanishes the baubles", ("poof",)
        self.pose, self.broken = VANISHED, False
        self.mood, self.held, self.shield = "", "", ""
        return f"{spell} vanishes the Christmas tree itself", ("poof",)

    def _herbivicus(self, spell):
        self.vines = True
        return f"{spell} – holly winds round the tree, heavy with berries", ("grow",)

    def _orchideous(self, spell):
        self.poinsettias = True
        return f"{spell} – poinsettias bloom around the tree", ("petals",)

    def _reparo(self, spell):
        if self.broken:
            text = "mends the tree and hangs everything back up"
        elif not (self.baubles and self.lights):
            text = "hangs the decorations back up"
        else:
            return f"{spell} straightens every branch", ("sparkle",)
        self.broken, self.baubles, self.lights, self.dim = False, True, True, False
        return f"{spell} {text}", ("mend", "lights")
