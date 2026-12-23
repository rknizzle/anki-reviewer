"""The fit test: small pieces cut out of the real shells, so that what fits here fits in the case.

The plunger is tried with it, but it's a print of its own, because it needs a brim.
"""

from build123d import Pos, Rot

from .parts import back_shell, front_cap, front_shell, on_the_bed, plunger_shoulder
from .shapes import block, cut, join, plate, rod

PILOTS = (1.5, 1.6, 1.7, 1.8)


def board_frame(p, shell):
    """The window, the board's two posts, the USB opening, the SD card's slot and the plunger's guide."""
    left, usb_x, power_x = -p.width / 2 - 1, p.usb[0], p.power[0]
    right = p.side_perfboard_x - p.perfboard_thickness - 1.75  # up to the side buttons' rails
    bottom = max(p.screen_down + p.screen.lit[1] + 4, p.board_screws[1][1] + 3)
    top_wall = p.power[2] + 4.4
    sd = p.down(p.sd_y)
    keep = join([
        block(left, right, -1, bottom, -1, p.board_deep),
        block(usb_x - p.usb_opening[0] / 2 - 3, power_x + 4.7, -1, plunger_shoulder(p) + 0.01, -1, top_wall),
        block(left, left + 1 + p.wall, sd - p.sd_opening[0] / 2 - 4, sd + p.sd_opening[0] / 2 + 4, -1, top_wall),
    ])  # fmt: skip
    return shell & keep


def cap_hole(p, shell):
    """The leftmost cap's hole and the two posts beside it, for a piece of perfboard with one switch."""
    screw_x, down = p.button_screws[0][0], p.caps_down
    return shell & block(screw_x - 2.4, p.cap_xs[0] + p.cap_diameter / 2 + 3, down - 9.5, down + 9.5, -1, p.perfboard_deep)


def corner(p, shell, deep0, deep1):
    return shell & block(p.width / 2 - 12, p.width / 2 + 1, p.height - 12, p.height + 1, deep0, deep1)


def front_corner(p, shell):
    """The last 8 mm of the front shell's corner, on a floor of its own, because it's too thin to stand."""
    floor = plate(p.width, p.height, p.corner, p.height / 2, p.seam - 8, p.seam - 6.6)
    return join([corner(p, shell, p.seam - 8, p.seam + 1), corner(p, floor, 0, p.seam)])


def pilots(p):
    """Four posts with holes of different sizes. The cut corner is at the smallest."""
    base = block(0, 8 * len(PILOTS), 0, 8, 0, 1.4)
    posts = [rod(8 * i + 4, 4, 4.6, -7, 0.1) for i in range(len(PILOTS))]
    holes = [rod(8 * i + 4, 4, size, -8, -0.5) for i, size in enumerate(PILOTS)]
    chip = Pos(0, 0, -0.7) * Rot(0, 0, 45) * block(-2, 2, -2, 2, -2, 2)
    return cut(join([base, *posts]), [*holes, chip])


def fit_test_pieces(p):
    """Name -> shape, each lying flat at the middle of the bed."""
    front, back = front_shell(p), back_shell(p)
    return {
        "board frame": on_the_bed("front-shell", board_frame(p, front)),
        "cap hole": on_the_bed("front-shell", cap_hole(p, front)),
        "front corner": on_the_bed("front-shell", front_corner(p, front)),
        "back corner": on_the_bed("back-shell", corner(p, back, 0, p.depth + 1)),
        "pilot holes": on_the_bed("back-shell", pilots(p)),
        "cap": on_the_bed("cap-again", front_cap(p, 0)),
    }


def lay_out(pieces, width=150, space=8):
    """Puts the pieces next to each other in rows, biggest first."""
    placed, x, y, row = {}, 0, 0, 0
    for name, shape in sorted(pieces.items(), key=lambda item: -item[1].bounding_box().size.Y):
        size = shape.bounding_box().size
        if x and x + size.X > width:
            x, y, row = 0, y - row - space, 0
        placed[name] = Pos(x + size.X / 2, y - size.Y / 2, 0) * shape
        x, row = x + size.X + space, max(row, size.Y)
    return placed
