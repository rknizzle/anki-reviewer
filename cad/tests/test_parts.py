"""The printed parts and the bought ones, for the board as we think it is and for boards that measure differently."""

import itertools

import numpy as np
import pytest

from cad.assembly import FLEXIBLE, STEPS, first_word
from cad.bought import bought_parts
from cad.meshes import BED, gap, shared_volume, solid, thicknesses, to_mesh
from cad.params import Params
from cad.parts import FRONT_CAPS, SIDE_CAPS, on_the_bed, printed_parts, shell_half
from cad.shapes import around, block

VARIANTS = {
    "as designed": {},
    "board 1 mm bigger": {"board_length": 66.9, "board_width": 41.8},
    "board 1 mm smaller": {"board_length": 64.9, "board_width": 39.8},
    "2.2 inch panel": {"panel": "2.2"},
}


@pytest.fixture(scope="module", params=VARIANTS.values(), ids=VARIANTS.keys())
def case(request):
    return Case(Params(**request.param))


class Case:
    def __init__(self, p):
        self.p = p
        self.shapes = {name: make(p, *rest) for name, (make, *rest) in printed_parts(p).items()}
        self.meshes = {name: to_mesh(shape) for name, shape in self.shapes.items()}
        bought = [(name, to_mesh(shape)) for name, shape, _ in bought_parts(p)]
        self.pieces = [(name, solid(mesh)) for name, mesh in [*self.meshes.items(), *bought]]

    def of(self, *words):
        """The pieces of these parts, bought or printed."""
        found = [(name, piece) for name, piece in self.pieces if first_word(name) in words]
        assert {first_word(name) for name, _ in found} == set(words)
        return found

    def blocking(self, shape, *leave_out):
        """The pieces that are in this shape's way."""
        shape = solid(to_mesh(shape))
        return [name for name, piece in self.pieces if first_word(name) not in leave_out and shared_volume(shape, piece) > 1e-3]


def test_parts_are_watertight_and_in_one_piece(case):
    for name, mesh in case.meshes.items():
        assert mesh.is_volume and mesh.body_count == 1, name


def test_parts_fit_the_bed(case):
    for name, shape in case.shapes.items():
        size = on_the_bed(name, shape).bounding_box().size
        assert all(side <= bed for side, bed in zip(size, BED)), name


def test_walls_are_thick_enough(case):
    for name, mesh in case.meshes.items():
        points, thick = thicknesses(mesh)
        assert thick.min() > 1.1, f"{name}: {thick.min():.2f} mm at {points[thick.argmin()].round(1)}"


def test_nothing_sticks_out_of_the_body(case):
    p = case.p
    halves = shell_half(p, 0, p.seam, 0).fuse(shell_half(p, p.seam, p.depth, p.depth))
    # 0.1 mm bigger, because curves are drawn with straight lines
    middle = np.array((0, -p.height / 2, -p.depth / 2))
    body = solid(to_mesh(halves)).translate(-middle).scale([1 + 0.2 / size for size in (p.width, p.height, p.depth)]).translate(middle)
    for name, shell in case.of("front-shell", "back-shell"):
        assert (shell - body).volume() < 1e-3, name


def test_nothing_overlaps(case):
    for (a, one), (b, other) in itertools.combinations(case.pieces, 2):
        if first_word(a) != first_word(b):  # pieces of one bought thing may touch
            assert shared_volume(one, other) < 1e-3, f"{a} and {b}"


def test_caps_have_an_even_gap_and_cannot_fall_out(case):
    p = case.p
    [(_, shell)] = case.of("front-shell")
    caps = [name for name, _ in FRONT_CAPS]
    for name, cap in case.of(*caps, *SIDE_CAPS):
        assert gap(shell, cap) == pytest.approx(p.cap_play, abs=0.02), name  # the rim, behind the wall
        out = (0, 0, 1) if name in caps else (1, 0, 0)
        assert shared_volume(shell, cap.translate(np.multiply(out, p.cap_play + 0.1))) > 1, f"{name} falls out"
        # Pushed off its rim, only the stem is left in the hole, with the gap all round
        pressed = cap.translate(np.multiply(out, -0.7))
        assert gap(shell, pressed) == pytest.approx(p.cap_gap, abs=0.03), name


def test_caps_touch_their_switches_and_nothing_else_stops_them(case):
    """A switch clicks after about 0.25 mm. The caps have twice that before they touch anything else."""
    p = case.p
    for name, cap in case.of(*[name for name, _ in FRONT_CAPS], *SIDE_CAPS):
        switches, press = ("buttons", (0, 0, -1)) if name.startswith("cap") else ("side", (-1, 0, 0))
        near = min(gap(cap, piece) for piece_name, piece in case.of(switches) if "switch" in piece_name)
        assert near < 0.05, f"{name} rattles: {near:.2f} mm to its switch"
        pressed = cap.translate(np.multiply(press, 0.5))
        blocked = [other for other, piece in case.pieces if other != name and "switch" not in other and shared_volume(pressed, piece) > 1e-3]
        assert not blocked, f"{name} is stopped by {blocked}"
    assert p.cap_out > 0.6 + p.cap_dome  # still proud when pressed


def test_the_plunger_reaches_the_power_button_and_no_other(case):
    p = case.p
    [(_, plunger)] = case.of("plunger")
    press = p.power[1] - p.plunger_end + 0.4  # such a button clicks after about 0.25 mm
    assert p.plunger_out - press > 0.3  # still sticks out
    pressed = plunger.translate((0, -press, 0))
    assert shared_volume(pressed, dict(case.pieces)["board power"]) > 0
    for name, piece in case.pieces:
        if name not in ("plunger", "board power"):
            assert shared_volume(pressed, piece) < 1e-3, name


def test_nothing_presses_on_the_battery(case):
    """It's drawn as swollen as it may get, on its tape."""
    [(_, battery)] = case.of("battery")
    p = case.p
    for name, piece in case.pieces:
        if first_word(name) not in ("battery", "battery-wires"):
            assert gap(battery, piece) > (0.2 if name in ("carrier", "back-shell") else 1.0), name
    # Whatever could poke it has the carrier's floor or wall in between
    left, right, top, bottom = p.bay
    bay = solid(to_mesh(block(left, right, top, bottom, p.carrier_deep + p.bay_wall, p.inner_back)))
    for name, piece in case.pieces:
        if first_word(name) not in ("battery", "battery-wires"):
            assert shared_volume(bay, piece) < 1e-3, name


def test_the_back_cannot_pinch_a_wire(case):
    [(_, back)] = case.of("back-shell")
    for name, wire in case.of("ribbon", "battery-wires"):
        assert gap(back, wire) > 1, name
    # The side buttons' wires pass close beside one of its posts, but nothing comes down on them
    [(_, wire)] = case.of("side-wires")
    for closer in np.arange(-10, 0.1, 0.5):
        assert shared_volume(back.translate((0, 0, closer)), wire) < 1e-3


def test_it_goes_together_in_the_order_in_the_readme(case):
    """Takes it apart, last step first, moving each step's pieces out a little at a time."""
    there = {name: piece for name, piece in case.pieces}
    for step in reversed(STEPS):
        moving = dict(case.of(*step.parts))
        there = {name: piece for name, piece in there.items() if name not in moving}
        at = np.zeros(3)
        for direction, length in step.way_out:
            steps = int(np.ceil(length / 0.5))
            for _ in range(steps):
                at = at + np.array(direction) * length / steps
                for name, piece in moving.items():
                    piece = piece.translate(at)
                    for other, still in there.items():
                        if first_word(other) not in FLEXIBLE:
                            assert shared_volume(piece, still) < 1e-3, f"{step.name}: {name} hits {other} at {at}"
    assert {first_word(name) for name in there} == {"front-shell", *FLEXIBLE}


def test_a_usb_cable_and_an_sd_card_fit_with_the_case_closed(case):
    p = case.p
    x, deep = p.usb
    face = p.down(p.board_width / 2 + p.usb_out)
    width, height = p.usb_opening
    for w, h in ((width - 0.2, height - 3.2), (width - 3.2, height - 0.2)):  # the cable's end has round corners
        assert not case.blocking(around(x, (face - 11) / 2, w, face + 10.8, deep - h / 2, deep + h / 2))
    # The card is 11 x 1 mm, and comes straight out
    slot, card = p.x(-p.board_length / 2 - p.sd_out), p.board_back + p.sd_height / 2
    assert not case.blocking(block(slot - 25, slot - 0.1, p.down(p.sd_y + 5.5), p.down(p.sd_y - 5.5), card - 0.5, card + 0.5))
    # and a fingertip gets close enough to push it: the wall and the gap behind it are thin
    assert slot + p.width / 2 < 3.6


def test_the_screen_shows_whole_even_if_the_board_sits_off(case):
    p = case.p
    [(_, shell)] = case.of("front-shell")
    lit = around(p.window_x, p.screen_middle_down, *p.screen.lit, -1, p.wall)
    for dx, dy in itertools.product((-0.95, 0.95), repeat=2):
        assert shared_volume(shell, solid(to_mesh(lit)).translate((dx, dy, 0))) < 1e-3
    if p.panel == "2.4":
        assert p.window_x == 0
