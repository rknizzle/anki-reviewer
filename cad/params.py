"""Every size of the case, in mm. Change a number here and run `python -m cad.build`.

Numbers made with `unconfirmed(value, why)` are guesses about the board and the bought parts. Measure them, and change
the ones that are wrong. `cad/README.md` says which come first.

Positions on the board are measured from the middle of its four holes, looking at the screen with USB on top: x to the
right (toward the antenna), y up (toward USB). Positions in the case are `x` from its middle, `down` from its top edge
and `deep` from its front face.

Only the standard library, and Python 3.9: the project's own tests read this file too.
"""

import math
from dataclasses import dataclass, field, fields

STEP = "LilyGO's case, 3D_file/00_asm-180625.stp"
DWG = "LilyGO's panel drawing, Dimension/T4V1.3-2.4inch.dwg"
PHOTO = "measured in LilyGO's product photo of the T4 V1.3, about 0.5 mm either way"


def unconfirmed(value, why):
    return field(default=value, metadata={"unconfirmed": why})


@dataclass(frozen=True)
class Panel:
    """A screen. "Antenna end" is the board's end with the antenna, on the right."""

    lit: tuple  # the picture, width and height
    outline: tuple  # the whole panel: width, height, thickness
    antenna_margin: float  # from the picture to the panel's edge at the antenna end
    board_margin: float  # from that edge to the board's own edge


# What to measure of the chosen one. unconfirmed_sizes() has these too.
PANEL_UNCONFIRMED = {
    "outline": "the whole panel: width, height and thickness, from the drawing or photos",
    "antenna_margin": "from the picture to the panel's edge at the antenna end",
    "board_margin": "from that edge of the panel to the board's edge",
}

# UNCONFIRMED, both. 2.4": from DWG, and flush with the board's end in the photo. 2.2": the picture's size goes with that
# diagonal; the outline and place are from LilyGO's photo and the window in STEP, about 0.5 mm either way.
PANELS = {
    "2.4": Panel(lit=(48.96, 36.72), outline=(60.26, 42.72, 2.55), antenna_margin=3.0, board_margin=0.0),
    "2.2": Panel(lit=(45.12, 33.84), outline=(55.3, 40.1, 2.5), antenna_margin=3.7, board_margin=5.0),
}


@dataclass(frozen=True)
class Params:
    # --- The T4 board ---
    panel: str = unconfirmed("2.4", "LilyGO sells both. The schematic names a 2.2\" part, the drawing a 2.4\" one")
    board_length: float = unconfirmed(65.9, "esp32learning.com gives 65.9 x 40.8, which fits " + STEP)
    board_width: float = unconfirmed(40.8, "the same. The often quoted 43 mm is the panel, which sticks out")
    board_thickness: float = unconfirmed(1.6, "the usual thickness")
    holes_long: float = unconfirmed(61.1, f"60.96 and 61.16 in {STEP}; 61.2 {PHOTO}")
    holes_short: float = unconfirmed(36.1, f"36.00 and 36.12 in {STEP}; 36.1 {PHOTO}")
    hole_diameter: float = unconfirmed(2.0, "H2.0MM on the schematic")
    screen_height: float = unconfirmed(3.5, f"from the board to the glass: the most that fits in {STEP}")
    usb_x: float = unconfirmed(6.9, f"6.4 in {STEP}; 7.3 {PHOTO}")
    usb_out: float = unconfirmed(1.3, f"how far it sticks out over the board's edge, {PHOTO}")
    usb_height: float = unconfirmed(2.8, "the usual height of a micro USB socket")
    power_x: float = unconfirmed(25.0, f"the button marked RST: 24.8 in {STEP}; 25.2 {PHOTO}")
    power_out: float = unconfirmed(0.6, f"how far its tip sticks out over the board's edge, {PHOTO}")
    power_deep: float = unconfirmed(1.75, "from the board's back to the middle of its tip: half a usual side switch")
    boot_x: float = unconfirmed(-1.2, f"covered by the case. -1.7 in {STEP}; -0.8 {PHOTO}")
    sd_y: float = unconfirmed(4.4, f"middle of the slot: 4.7 in {STEP}; 4.2 {PHOTO}")
    sd_out: float = unconfirmed(0.4, f"how far it sticks out over the board's edge, {PHOTO}")
    sd_height: float = unconfirmed(1.9, f"the opening in {STEP}")
    header_x: float = unconfirmed(9.0, f"middle of the 2 x 10 pins, {PHOTO}")
    header_y: float = unconfirmed(-15.6, f"middle of the 2 x 10 pins, {PHOTO}")
    socket_height: float = unconfirmed(6.0, "battery socket with its plug: a 2.0 mm PH one, taller than a 1.25 mm one")

    # --- Bought parts ---
    header_base: float = unconfirmed(2.54, "the plastic under the header's pins")
    plug_size: tuple = unconfirmed((30.2, 6.1, 10.0), "20-pin ribbon plug (IDC, FC-20P) without its strain relief clip")
    switch_height: float = unconfirmed(5.0, "6 x 6 x 5 mm switch, from the perfboard to the top of its stem")
    battery: tuple = unconfirmed((50.0, 34.0, 5.0), "503450: the name is its size. Many are 1 or 2 mm longer")
    battery_swell: float = 1.0
    perfboard_thickness: float = unconfirmed(1.6, "the usual thickness")
    solder_height: float = 2.3  # the longest wire end or joint behind a perfboard
    tape: float = 0.5  # double-sided foam tape under the battery
    screw_diameter: float = 2.0
    screw_head: tuple = unconfirmed((3.8, 1.6), "M2 pan head: diameter and height")
    head_sink: float = 2.4  # how deep the back's screw heads are sunk: a whole number of 0.2 mm layers
    screw_pilot: float = 1.6  # the hole a self-tapping M2 screw cuts its thread into. The fit test tries it

    # --- The case ---
    least_width: float = 82.0  # the mockup had 78, but the board sits 5.5 mm off the screen's middle
    height: float = 108.0
    least_depth: float = 23.0  # the mockup had 20, but there's a battery behind the buttons
    corner: float = 8.0
    edge: float = 1.2  # the bevel round the front and the back
    wall: float = 2.0
    thin_wall: float = 1.2  # beside the board's left end and its SD slot
    seam_from_back: float = 4.5
    lip: float = 1.2  # thickness of the back's rim that goes inside the front
    lip_height: float = 2.0
    lip_gap: float = 0.2

    screen_down: float = 12.0  # from the top edge to the picture
    window_margin: float = 1.0  # shown around the picture. It's also how far off the board may sit
    window_lip: float = 0.6  # the straight part of the window's edge. The rest slopes at 45 degrees
    screen_gap: float = 0.5  # between the glass and the case: foam tape, or room for a taller panel
    board_slide: float = 0.5  # how far the board can move each way along its length on its screws
    board_gap: float = 0.9  # least room at the board's left end

    button_pitch: float = 15.24  # 6 holes of perfboard
    buttons_down: float = 20.0  # from the picture's bottom edge to the caps' middle
    cap_diameter: float = 11.6
    cap_rim: float = 14.0
    cap_rim_height: float = 1.2
    cap_out: float = 1.6
    cap_dome: float = 0.6
    cap_gap: float = 0.3  # all round
    cap_play: float = 0.15  # how loose a cap is, front to back
    side_cap: tuple = (5.0, 12.0)
    side_cap_out: float = 1.2
    side_cap_spacing: float = 16.0
    side_switch_spacing: float = 15.24
    front_perfboard: tuple = (65.0, 20.0)
    side_perfboard: tuple = (25.4, 10.0)
    perfboard_screws: tuple = (30.48, 6.35)  # grid holes to widen to 2.2 mm: from the middle, along and across

    usb_opening: tuple = (12.0, 8.0)  # for the cable's plastic end
    sd_opening: tuple = (16.0, 4.0)
    plunger_diameter: float = 4.6
    plunger_out: float = 2.0
    plunger_pad: tuple = (8.0, 5.0)  # wide, so that it still meets a button that's 2.5 mm to the side
    plunger_gap: float = 0.4  # from the plunger to the board's button, or more if the panel sticks out past the button

    bay_margin: float = 0.75  # each side of the battery's 34 mm
    bay_wire_room: float = 6.0  # past the battery's end, for its wires
    bay_wall: float = 1.4

    # --- What follows from the above ---
    @property
    def screen(self):
        return PANELS[self.panel]

    @property
    def screen_x(self):
        """The picture's middle, on the board."""
        s = self.screen
        return self.board_length / 2 - s.board_margin - s.antenna_margin - s.lit[0] / 2

    @property
    def screen_middle_down(self):
        return self.screen_down + self.screen.lit[1] / 2

    @property
    def _needs(self):
        """What the board needs to the left and right of the picture's middle: up to the case's outside."""
        end = self.board_length / 2
        left = end + self.screen_x + self.sd_out + self.board_gap + self.thin_wall
        panel_end = max(end, end - self.screen.board_margin) - self.screen_x
        joints = self.solder_height - 0.5  # cut a little shorter than in front
        return left, panel_end + self.board_slide + joints + self.perfboard_thickness + self.side_stack + self.wall

    @property
    def width(self):
        """82, or more if the board and the side buttons need it."""
        left, right = self._needs
        return max(self.least_width, math.ceil(max(2 * left, left + right) - 1e-9))

    @property
    def window_x(self):
        """The picture's middle in the case: 0, or a bit to the left (negative) if the side buttons need the room."""
        return min(0.0, self.width / 2 - self._needs[1])

    def x(self, on_board):
        return on_board - self.screen_x + self.window_x

    def down(self, on_board):
        return self.screen_middle_down - on_board

    @property
    def left_wall(self):
        """The wall beside the board's left end."""
        spare = self.width / 2 + self.x(-self.board_length / 2) - self.sd_out - self.board_gap
        return min(self.wall, max(self.thin_wall, spare))

    @property
    def side_stack(self):
        return self.switch_height + self.cap_rim_height + self.cap_play

    # Depths, from the front face
    @property
    def panel_deep(self):
        return self.wall + self.screen_gap

    @property
    def board_deep(self):
        return self.panel_deep + self.screen_height

    @property
    def board_back(self):
        return self.board_deep + self.board_thickness

    @property
    def perfboard_deep(self):
        return self.wall + self.cap_play + self.cap_rim_height + self.switch_height

    @property
    def carrier_deep(self):
        return self.perfboard_deep + self.perfboard_thickness + self.solder_height + 0.5

    @property
    def battery_deep(self):
        return self.carrier_deep + self.bay_wall + self.tape

    @property
    def inner_back(self):
        return self.depth - self.wall

    @property
    def depth(self):
        """23, or more if the battery or the header with its plug needs it."""
        behind_buttons = self.battery_deep + self.battery[2] + self.battery_swell + 0.35
        behind_board = self.board_back + self.header_base + self.plug_size[2] + 0.5
        return max(self.least_depth, math.ceil(2 * (max(behind_buttons, behind_board) + self.wall) - 1e-6) / 2)

    @property
    def seam(self):
        return self.depth - self.seam_from_back

    # Places
    @property
    def caps_down(self):
        return self.screen_down + self.screen.lit[1] + self.buttons_down

    @property
    def cap_xs(self):
        return [(i - 1.5) * self.button_pitch for i in range(4)]

    @property
    def side_down(self):
        return self.screen_middle_down

    @property
    def side_deep(self):
        return self.depth / 2

    @property
    def side_perfboard_x(self):
        """The face with the switches."""
        return self.width / 2 - self.wall - self.side_stack

    @property
    def case_screws(self):
        x, inset = self.width / 2 - 4.8, 4.8
        return [(-x, inset), (x, inset), (-x, self.height - inset), (x, self.height - inset)]

    @property
    def board_screws(self):
        """At the board's left end. The panel covers the holes at the right end."""
        return [(self.x(-self.holes_long / 2), self.down(side * self.holes_short / 2)) for side in (1, -1)]

    @property
    def board_pads(self):
        """At the right end, where the back holds the board down instead."""
        return [(self.x(self.holes_long / 2), self.down(side * self.holes_short / 2)) for side in (1, -1)]

    @property
    def button_screws(self):
        along, across = self.perfboard_screws
        return [(x, self.caps_down + y) for x in (-along, along) for y in (-across, across)]

    @property
    def carrier_screws(self):
        x = self.front_perfboard[0] / 2 + 2.9
        return [(side * x, down) for side in (-1, 1) for down in (self.caps_down - 4.7, self.height - 16.0)]

    @property
    def bay(self):
        """Inside of the battery's bay: left, right, top, bottom."""
        length, breadth = self.battery[0] + self.bay_wire_room, self.battery[1] + 2 * self.bay_margin
        bottom = self.height - self.wall - self.lip_gap - self.lip - 0.3 - self.bay_wall
        return (-length / 2 - 2, length / 2 - 2, bottom - breadth, bottom)

    @property
    def usb(self):
        return self.x(self.usb_x), self.board_back + self.usb_height / 2

    @property
    def power(self):
        """The middle of the power button's tip: x, down, deep."""
        return self.x(self.power_x), self.down(self.board_width / 2 + self.power_out), self.board_back + self.power_deep

    @property
    def plunger_end(self):
        """How far down the plunger reaches. The panel has to get past it when the board goes in."""
        panel_top = self.down(self.screen.outline[1] / 2)
        return min(self.power[1] - self.plunger_gap, panel_top - 0.3)


PARAMS = Params()


@dataclass(frozen=True)
class Bought:
    """Something to buy. `key` is what other files call it."""

    key: str
    name: str
    quantity: int
    size: str
    why: str


# The one list of what to buy for the case and the buttons. ANKI-9's shopping list has to have all of it.
BOUGHT = [
    Bought("board", "LilyGO T4 V1.3", 1, "about 66 x 43 x 12 mm", "The computer and its screen"),
    Bought("battery", "Protected lithium polymer cell 503450, 1000 mAh, 3.7 V, with a 2-pin plug", 1,
           "5 x 34 x 50 mm; at most 5 x 35 x 52", "Check the plug's pitch and polarity on the board first"),
    Bought("switch", "Tactile switch 6 x 6 x 5 mm, through-hole, 4 legs", 6, "5 mm from the board to the top of the stem",
           "Four in front, two on the side"),
    Bought("perfboard", "Perfboard 2 x 8 cm, 2.54 mm grid, 1.6 mm thick", 2, "cut to 65 x 20 mm and 25.4 x 10 mm",
           "Holds the switches"),
    Bought("resistor", "Resistor 10k, 1/4 W", 4, "about 2.4 x 6.3 mm", "One for each front button"),
    Bought("ribbon", "Ribbon cable with a 20-pin (2 x 10) 2.54 mm IDC socket", 1, "socket 30.2 x 6.1 x 10 mm or less",
           "Plugs onto the board's header. Cut the other end off, and take off the clip that folds the ribbon over"),
    Bought("screw_m2x8", "Self-tapping screw M2 x 8 mm, pan head", 4, "head up to 3.8 x 1.6 mm", "Close the case"),
    Bought("screw_m2x5", "Self-tapping screw M2 x 5 mm, pan head", 10, "head up to 3.8 x 1.6 mm",
           "2 for the board, 4 for the buttons' perfboard, 4 for the carrier"),
    Bought("foam_tape", "Double-sided foam tape, 0.5 mm thick, 5 to 10 mm wide", 1, "about 20 cm",
           "Round the screen, and under the battery"),
    Bought("pla", "PLA, 1.75 mm: white, red, blue-gray, green and light blue", 1, "about 80 g of white, 1 g of each other",
           "A sample pack has the colors"),
    Bought("sd_card", "microSD card, 32 GB or less", 1, "15 x 11 x 1 mm", "Holds the cards and the settings"),
]


def unconfirmed_sizes():
    """Name, value and reason of everything to measure."""
    sizes = [(f.name, f.default, f.metadata["unconfirmed"]) for f in fields(Params) if "unconfirmed" in f.metadata]
    return sizes + [(name, getattr(PARAMS.screen, name), why) for name, why in PANEL_UNCONFIRMED.items()]
