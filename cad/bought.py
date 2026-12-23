"""Models of the bought parts, where they sit in the closed case: for the overlap check and the pictures.

They're as big as the part can be, not exact. Each piece is (name, shape, color), and pieces with the same first word
belong to one thing, so they may touch each other. `assembly.py` uses the first words too.
"""

from build123d import Plane, Pos, RectangleRounded, extrude

from .shapes import around, block, cut, join, path, rod

GREEN, BLACK, METAL, WHITE, GOLD = "#1f3d2b", "#1b1b1d", "#b9bcc2", "#ecebe4", "#c9a24b"


def on_board(p, x0, x1, y0, y1, deep0, deep1):
    return block(p.x(x0), p.x(x1), p.down(y1), p.down(y0), deep0, deep1)


def board(p):
    """The T4, with the battery's plug on it, and the ribbon plug on its header."""
    back, half_long, half_short = p.board_back, p.board_length / 2, p.board_width / 2
    holes = [rod(x, down, p.hole_diameter, 0, 20) for x, down in p.board_screws + p.board_pads]
    pcb = cut(on_board(p, -half_long, half_long, -half_short, half_short, p.board_deep, back), holes)

    s = p.screen
    right = half_long - s.board_margin
    panel = on_board(p, right - s.outline[0], right, -s.outline[1] / 2, s.outline[1] / 2, p.panel_deep, p.panel_deep + s.outline[2])
    lit = around(p.window_x, p.screen_middle_down, *s.lit, p.panel_deep - 0.05, p.panel_deep)
    glass = around(p.window_x, p.screen_middle_down, s.lit[0] + 2.6, s.lit[1] + 2.6, p.panel_deep - 0.04, p.panel_deep)

    def pushbutton(x):
        body = on_board(p, x - 2.4, x + 2.4, half_short - 3.4, half_short, back, back + 3.5)
        tip = on_board(p, x - 1.3, x + 1.3, half_short, half_short + p.power_out, back + p.power_deep - 0.7, back + p.power_deep + 0.7)
        return join([body, tip])

    header_end = back + p.header_base
    pins = [
        on_board(p, x - 0.32, x + 0.32, y - 0.32, y + 0.32, header_end, header_end + 6)
        for x in [p.header_x + (i - 4.5) * 2.54 for i in range(10)]
        for y in (p.header_y - 1.27, p.header_y + 1.27)
    ]
    length, breadth, tall = p.plug_size
    plug = on_board(p, p.header_x - length / 2, p.header_x + length / 2, p.header_y - breadth / 2, p.header_y + breadth / 2, header_end, header_end + tall)
    pieces = [
        ("board", pcb, GREEN),
        ("board panel", panel, "#d9d9d6"),
        ("board glass", glass - lit, BLACK),
        ("board lit", lit, "#111111"),
        ("board usb", on_board(p, p.usb_x - 3.9, p.usb_x + 3.9, half_short - 4.5, half_short + p.usb_out, back, back + p.usb_height), METAL),
        ("board power", pushbutton(p.power_x), METAL),
        ("board boot", pushbutton(p.boot_x), METAL),
        ("board i2c", on_board(p, -26, -13.8, half_short - 6, half_short + 0.4, back, back + 6), WHITE),
        ("board sd", on_board(p, -half_long - p.sd_out, -half_long + 15, p.sd_y - 7.5, p.sd_y + 7.5, back, back + p.sd_height), METAL),
        ("board antenna", on_board(p, 27, 32.5, -7.5, 7.5, back, back + 1.6), METAL),
        ("board header", on_board(p, p.header_x - 12.7, p.header_x + 12.7, p.header_y - 4.3, p.header_y + 4.3, back, header_end), BLACK),
        ("ribbon-plug", cut(plug, pins), "#3a3a3e"),
        ("board pins", join(pins), GOLD),
        ("board battery-plug", on_board(p, -30.2, -15, -15.2, -6.2, back, back + p.socket_height), WHITE),
    ]
    pieces += [
        ("board buttons", on_board(p, -32.8, -28.6, y - 3, y + 3, p.board_deep - 2, p.board_deep), METAL) for y in (-10.5, 0, 10.5)
    ]
    return pieces


def screws(p):
    head_width, head_height = p.screw_head
    # The thread bites into the plastic, so only its core is drawn
    core = p.screw_pilot - 0.02

    def screw(name, at, seat, length):
        x, down = at
        return (name, rod(x, down, head_width, seat, seat + head_height) + rod(x, down, core, seat - length, seat), METAL)

    made = [screw(f"screw-case {i}", at, p.depth - p.head_sink, 8) for i, at in enumerate(p.case_screws)]
    made += [screw(f"screw-board {i}", at, p.board_back, 5) for i, at in enumerate(p.board_screws)]
    made += [screw(f"screw-buttons {i}", at, p.perfboard_deep + p.perfboard_thickness, 5) for i, at in enumerate(p.button_screws)]
    made += [screw(f"screw-carrier {i}", at, p.carrier_deep + p.bay_wall, 5) for i, at in enumerate(p.carrier_screws)]
    return made


def front_buttons(p):
    """The front buttons' perfboard, with its switches, solder joints and resistors."""
    face, back = p.perfboard_deep, p.perfboard_deep + p.perfboard_thickness
    holes = [rod(x, down, 2.2, 0, 20) for x, down in p.button_screws]
    pieces = [("buttons", cut(around(0, p.caps_down, *p.front_perfboard, face, back), holes), "#b8803a")]
    for x in p.cap_xs:
        body = around(x, p.caps_down, 6, 6, face - 3.5, face)
        pieces.append(("buttons switch", body + rod(x, p.caps_down, 3.5, face - p.switch_height, face - 3.5), BLACK))
        for dx in (-2.54, 2.54):
            for dy in (-3.81, 3.81):
                pieces.append(("buttons joint", rod(x + dx, p.caps_down + dy, 1.8, back, back + p.solder_height), METAL))
        pieces.append(("buttons resistor", around(x, p.caps_down + 7.8, 6.3, 2.4, face - 2.4, face), "#d8c39a"))
    return pieces


def side_buttons(p):
    x, back = p.side_perfboard_x, p.side_perfboard_x - p.perfboard_thickness
    (length, breadth), deep = p.side_perfboard, p.side_deep
    pieces = [("side", block(back, x, p.side_down - length / 2, p.side_down + length / 2, deep - breadth / 2, deep + breadth / 2), "#b8803a")]
    for side in (-1, 1):
        down = p.side_down + side * p.side_switch_spacing / 2
        stem = Plane((x + 3.5, -down, -deep), z_dir=(1, 0, 0)) * RectangleRounded(3.4, 3.4, 1.6)
        pieces.append(("side switch", block(x, x + 3.5, down - 3, down + 3, deep - 3, deep + 3) + extrude(stem, p.switch_height - 3.5), BLACK))
        for dy in (-2.54, 2.54):  # turned a quarter, so that the legs stay clear of the rails
            pieces.append(("side joint", block(back - p.solder_height + 0.5, back, down + dy - 0.9, down + dy + 0.9, deep - 4.7, deep + 4.7), METAL))
    return pieces


def battery(p):
    left, right, top, bottom = p.bay
    length, breadth, thick = p.battery
    deep, middle = p.battery_deep, (top + bottom) / 2
    # Drawn as thick as it may ever get
    return [("battery", block(right - 0.25 - length, right - 0.25, middle - breadth / 2, middle + breadth / 2, deep, deep + thick + p.battery_swell), "#8f9aa8")]


def wires(p):
    """The room each bundle of wires needs. Real ones are looser."""
    header_down = p.down(p.header_y) + p.plug_size[1] / 2
    leaves = p.board_back + p.header_base + p.plug_size[2] - 2.5
    turn = p.caps_down - p.front_perfboard[1] / 2 - 2.5
    joints = p.perfboard_deep + p.perfboard_thickness + 0.55
    ribbon = path([(header_down + 0.5, leaves), (turn, leaves), (turn, joints), (turn + 4.2, joints)], 25.4, 1.0)

    bay_left, _, bay_top, _ = p.bay
    plug_end = p.x(-15)
    red = join([
        block(plug_end, plug_end + 2.5, p.down(-9), p.down(-13), p.board_back + 2, p.carrier_deep + 3.6),
        block(plug_end, plug_end + 2.5, p.down(-13), turn, p.carrier_deep + 1.6, p.carrier_deep + 3.6),
        block(bay_left + 2.5, plug_end + 2.5, turn - 2, turn, p.carrier_deep + 1.6, p.carrier_deep + 3.6),
        block(bay_left + 2.5, bay_left + 5.2, turn, bay_top + 5, p.carrier_deep + 1.6, p.carrier_deep + 3.6),
    ])  # fmt: skip

    side_x = p.side_perfboard_x - p.perfboard_thickness - 2.8
    end = p.front_perfboard[0] / 2 - 9
    side = join([
        block(side_x + 0.3, side_x + 1.0, p.side_down + 2, turn, p.side_deep - 1, p.side_deep + 1),
        block(end, side_x + 1.0, turn - 1.5, turn, p.side_deep - 1, p.side_deep + 1),
        block(end, end + 2, turn - 1.5, turn + 4.2, joints - 0.35, max(p.side_deep, joints + 1.4)),
    ])  # fmt: skip
    return [
        ("ribbon", Pos(p.x(p.header_x), 0, 0) * ribbon, "#8d8f96"),
        ("battery-wires", red, "#c62828"),
        ("side-wires", side, "#3f6fb5"),
    ]


def bought_parts(p):
    return [*board(p), *screws(p), *front_buttons(p), *side_buttons(p), *battery(p), *wires(p)]
