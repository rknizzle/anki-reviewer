"""The printed parts, each where it sits in the closed case."""

from build123d import Axis, Cone, Plane, Pos, Rot, Sphere, chamfer, fillet

from .shapes import around, block, cut, funnel, join, plate, rod, rod_across, slot, stadium_across

WHITE = "#f7f7f5"


def shell_half(p, deep0, deep1, outside):
    """The body's outline between two depths, with the edge at depth `outside` beveled."""
    body = plate(p.width, p.height, p.corner, p.height / 2, deep0, deep1)
    face = min(body.faces(), key=lambda f: abs(f.center().Z + outside))
    return chamfer(face.edges(), p.edge)


def front_shell(p):
    mid = p.height / 2
    inner_x = p.width / 2 - p.wall
    hollow = plate(p.width - 2 * p.wall, p.height - 2 * p.wall, p.corner - p.wall, mid, p.wall, p.seam + 1)
    shell = shell_half(p, 0, p.seam, 0) - hollow

    adds = [rod(x, down, 6, p.wall, p.seam) for x, down in p.case_screws]
    holes = [rod(x, down, p.screw_pilot, p.seam - 6.5, p.seam + 1) for x, down in p.case_screws]

    # The board's left end: posts with a slot instead of a hole, so it can slide
    slide = 2 * p.board_slide
    for x, down in p.board_screws:
        adds.append(slot(x, down, 4 + slide, 4, p.wall, p.board_deep))
        holes.append(slot(x, down, p.screw_pilot + slide, p.screw_pilot, p.wall, p.board_deep + 1))

    # The buttons' perfboard and the carrier
    adds += [rod(x, down, 4.6, p.wall, p.perfboard_deep) for x, down in p.button_screws]
    holes += [rod(x, down, p.screw_pilot, p.wall, p.perfboard_deep + 1) for x, down in p.button_screws]
    for x, down in p.carrier_screws:
        wall = inner_x + 0.1 if x > 0 else -inner_x - 0.1
        adds += [rod(x, down, 4.8, p.wall, p.carrier_deep), block(*sorted((x, wall)), down - 0.8, down + 0.8, p.wall, p.carrier_deep)]
        holes.append(rod(x, down, p.screw_pilot, p.carrier_deep - 5, p.carrier_deep + 1))

    # Rails for the side buttons' perfboard, open at the back. The side caps have to get past their outer lips
    length, breadth = p.side_perfboard
    x, top = p.side_perfboard_x, p.side_down - length / 2
    rails = []
    for end, inward in ((top, 1), (top + length, -1)):
        outside, inside = end - inward * 1.7, end + inward * 1.2
        rails.append(block(x - p.perfboard_thickness - 1.7, x + 1.5, *sorted((outside, inside)), p.wall, p.side_deep + breadth / 2))
    channel = block(x - p.perfboard_thickness - 0.3, x + 0.3, top - 0.3, top + length + 0.3, p.side_deep - breadth / 2, p.seam)
    adds += [rail - channel for rail in rails]

    # A guide for the power button's plunger
    power_x, tip, deep = p.power
    adds.append(block(power_x - 4.6, power_x + 4.6, 1, plunger_shoulder(p), p.wall - 0.1, deep + 4.4))
    holes.append(rod_across(power_x, 20, deep, p.plunger_diameter + 0.6, "up", 30))

    # Thinner beside the board, so it can sit further left
    board_top, board_bottom = p.down(p.board_width / 2), p.down(-p.board_width / 2)
    left = -p.width / 2 + p.left_wall
    if p.left_wall < p.wall:
        holes.append(block(left, -inner_x + 0.01, board_top - 1.5, board_bottom + 1.5, p.board_deep - 0.5, p.seam + 1))

    # The window: straight at the glass, then sloping out to the front
    lit = [size + 2 * p.window_margin for size in p.screen.lit]
    slope = p.wall - p.window_lip
    holes.append(around(p.window_x, p.screen_middle_down, *lit, -1, p.wall + 1))
    holes.append(funnel(Plane((p.window_x, -p.screen_middle_down, -slope)), lit, [size + 2 * (slope + 0.2) for size in lit], slope + 0.2))

    holes += [rod(x, p.caps_down, p.cap_diameter + 2 * p.cap_gap, -1, p.wall + 1) for x in p.cap_xs]
    width, length = p.side_cap
    for down in side_cap_downs(p):
        holes.append(stadium_across(inner_x - 1, down, p.side_deep, width + 2 * p.cap_gap, length + 2 * p.cap_gap, p.wall + 2))

    usb_x, usb_deep = p.usb
    usb = around(usb_x, p.wall / 2, p.usb_opening[0], p.wall + 2, usb_deep - p.usb_opening[1] / 2, usb_deep + p.usb_opening[1] / 2)
    holes.append(fillet(usb.edges().filter_by(Axis.Y), 1.5))

    # The SD card's slot flares out, for a fingernail
    along, across = p.sd_opening
    at = Plane((left + 0.05, -p.down(p.sd_y), -(p.board_back + p.sd_height / 2)), x_dir=(0, 1, 0), z_dir=(-1, 0, 0))
    flare = 2 * p.left_wall
    holes.append(funnel(at, (along, across), (along + flare, across + flare), p.left_wall + 0.1))

    return cut(join([shell, *adds]), holes)


def back_shell(p):
    mid = p.height / 2
    inside = 2 * (p.wall + p.lip_gap)
    rim = plate(p.width - inside, p.height - inside, p.corner - inside / 2, mid, p.seam - p.lip_height, p.seam + 1)
    inside += 2 * p.lip
    hollow = plate(p.width - inside, p.height - inside, p.corner - inside / 2, mid, 0, p.inner_back)
    outline = shell_half(p, p.seam, p.depth, p.depth)
    body = join([outline, rim]) - hollow

    notches = [rod(x, down, 6.8, 0, p.seam) for x, down in p.case_screws]
    adds = [rod(x, down, 7.4, p.seam, p.depth - p.wall + 0.1) & outline for x, down in p.case_screws]
    head = p.screw_head[0] + 0.7
    holes = [rod(x, down, 2.3, 0, p.depth + 1) for x, down in p.case_screws]
    seat = p.depth - p.head_sink
    for x, down in p.case_screws:
        holes.append(rod(x, down, head, seat, p.depth + 1))
        # The ring round the hole would print in the air. These two layers give it something to cross to: first a slot
        # across the wide hole, then a square across the slot
        holes.append(around(x, down, 2.3, head - 0.02, seat - 0.2, seat + 0.1))
        holes.append(around(x, down, 2.3, 2.3, seat - 0.4, seat))

    # Posts that hold the board's right end down
    for x, down in p.board_pads:
        length = p.inner_back - p.board_back - 0.3
        adds.append(Pos(x, -down, -p.inner_back + length / 2) * Cone(3.0, 1.8, length))  # wide at the back
    # and ribs that hold the side buttons' perfboard in its rails
    x = p.side_perfboard_x - p.perfboard_thickness / 2
    for side in (-1, 1):
        middle = p.side_down + side * (p.side_perfboard[0] / 2 - 2)
        adds.append(around(x, middle, 3, 3, p.side_deep + p.side_perfboard[1] / 2 + 0.2, p.inner_back + 0.1))

    return cut(join([cut(body, notches), *adds]), holes)


def carrier(p):
    """Holds the battery, with a floor between it and the buttons' solder joints and a wall all round."""
    left, right, top, bottom = p.bay
    wall, floor = p.bay_wall, p.carrier_deep + p.bay_wall
    walls_end = p.inner_back - 0.3
    tray = around((left + right) / 2, (top + bottom) / 2, right - left + 2 * wall, bottom - top + 2 * wall, p.carrier_deep, walls_end)
    tray = fillet(tray.edges().filter_by(Axis.Z), 2) - block(left, right, top, bottom, floor, walls_end + 1)

    tabs = []
    for x, down in p.carrier_screws:
        tabs += [rod(x, down, 5.8, p.carrier_deep, floor), block(*sorted((x, 0)), down - 2.9, down + 2.9, p.carrier_deep, floor)]
    neck = block(left - wall, right + wall, p.carrier_screws[0][1] - 2.9, top, p.carrier_deep, floor)

    # The battery's wires leave through this gap, whose edges are rounded so they can't cut
    x0, x1 = left + 2, left + 10
    tray -= block(x0, x1, top - wall - 1, top + 1, floor, walls_end + 1)
    edges = [e for e in tray.edges().filter_by(Axis.Z) if min(abs(e.center().X - x0), abs(e.center().X - x1)) < 0.01]
    tray = fillet(edges, 0.6)

    body = join([tray, neck, *tabs])
    return cut(body, [rod(x, down, 2.3, 0, p.depth) for x, down in p.carrier_screws])


def front_cap(p, x):
    top, rim = -p.cap_out, p.wall + p.cap_play
    radius = p.cap_diameter / 2
    curve = (radius**2 + p.cap_dome**2) / (2 * p.cap_dome)
    stem = rod(x, p.caps_down, p.cap_diameter, top, rim + 0.5)
    dome = Pos(x, -p.caps_down, -(top + curve)) * Sphere(curve)
    return (stem & dome) + rod(x, p.caps_down, p.cap_rim, rim, rim + p.cap_rim_height)


def side_cap_downs(p):
    return [p.side_down + side * p.side_cap_spacing / 2 for side in (-1, 1)]


def side_cap(p, down):
    width, length = p.side_cap
    rim = p.width / 2 - p.wall - p.cap_play - p.cap_rim_height
    stem = stadium_across(rim, down, p.side_deep, width, length, p.cap_rim_height + p.cap_play + p.wall + p.side_cap_out)
    end = max(stem.faces(), key=lambda f: f.center().X)
    return chamfer(end.edges(), 0.6) + stadium_across(rim, down, p.side_deep, width + 2, length + 2, p.cap_rim_height)


def plunger_shoulder(p):
    """Where the guide ends and the plunger's pad begins."""
    return min(5.0, p.plunger_end - 2)


def plunger(p):
    x, _, deep = p.power
    shoulder, end = plunger_shoulder(p) + 0.15, p.plunger_end
    stem = rod_across(x, end - 0.5, deep, p.plunger_diameter, "up", end - 0.5 + p.plunger_out)
    top = max(stem.faces(), key=lambda f: f.center().Y)
    pad = block(x - p.plunger_pad[0] / 2, x + p.plunger_pad[0] / 2, shoulder, end, deep - p.plunger_pad[1] / 2, deep + p.plunger_pad[1] / 2)
    return chamfer(top.edges(), 0.6) + pad


FRONT_CAPS = [("cap-again", "#d32f2f"), ("cap-hard", "#455a64"), ("cap-good", "#4caf50"), ("cap-easy", "#03a9f4")]
SIDE_CAPS = ["side-cap-up", "side-cap-down"]
COLORS = {"front-shell": WHITE, "back-shell": WHITE, "carrier": "#e4e4e0", "plunger": WHITE, **dict(FRONT_CAPS), **{name: WHITE for name in SIDE_CAPS}}


def printed_parts(p):
    """Name -> a function that makes it, so that they can be made at the same time."""
    makers = {"front-shell": (front_shell,), "back-shell": (back_shell,), "carrier": (carrier,), "plunger": (plunger,)}
    makers.update({name: (front_cap, x) for (name, _), x in zip(FRONT_CAPS, p.cap_xs)})
    makers.update({name: (side_cap, down) for name, down in zip(SIDE_CAPS, side_cap_downs(p))})
    return makers


# How to turn each part so that it lies flat on the printer
LAY_FLAT = {
    "front-shell": Rot(180, 0, 0),  # the face down
    "back-shell": Rot(0, 0, 0),  # the back down
    "carrier": Rot(180, 0, 0),
    "plunger": Rot(90, 0, 0),
    **{name: Rot(0, 0, 0) for name, _ in FRONT_CAPS},
    **{name: Rot(0, -90, 0) for name in SIDE_CAPS},
}


def on_the_bed(name, shape):
    turned = LAY_FLAT[name] * shape
    box = turned.bounding_box()
    middle = box.center()
    return Pos(-middle.X, -middle.Y, -box.min.Z) * turned
