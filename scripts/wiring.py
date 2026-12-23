"""Draws docs/wiring.svg from firmware/src/pins.h: python3 scripts/wiring.py

Seen from the back of the board with USB on top, which is how it's wired. Every GPIO number comes from pins.h, so run this
again after changing a pin. tests/test_docs.py fails if the drawing is out of date.
"""

import re
import sys
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
PINS_H = ROOT / "firmware" / "src" / "pins.h"
DRAWING = ROOT / "docs" / "wiring.svg"

# The 20 pins of the board's header: pins 1 to 10 are one row, and 20 down to 11 the other (the schematic's JP1, and the
# table in docs/design.md). A number is a GPIO.
HEADER = {
    1: "5V", 2: "GND", 3: "3V3", 4: "19", 5: "RXD", 6: "TXD", 7: "26", 8: "32", 9: "34", 10: "39",
    11: "36", 12: "RST", 13: "35", 14: "33", 15: "GND", 16: "0", 17: "GND", 18: "4", 19: "VCC_IO", 20: "VBAT",
}
POWER_PIN, GROUND_PIN = 3, 2  # the one 3V3 pin, and the one of three GND pins that's used

# Buttons: the name in pins.h, the name on the drawing, its cap's color. The front four are in their order from the back,
# which is the mirror image of the front: Again is on the right.
FRONT = [("kEasy", "Easy", "#03a9f4"), ("kGood", "Good", "#4caf50"), ("kHard", "Hard", "#455a64"), ("kAgain", "Again", "#d32f2f")]
SIDE = [("kPageUp", "Page up"), ("kPageDown", "Page down")]

# Colors to tell the wires apart on the drawing only. A ribbon cable is one color with one red edge.
WIRE = {"kAgain": "#c62828", "kHard": "#546e7a", "kGood": "#2e7d32", "kEasy": "#0277bd",
        "kPageUp": "#8e24aa", "kPageDown": "#ef6c00", "3V3": "#d81b60", "GND": "#212121"}


def read_pins(path=PINS_H):
    """{name: GPIO} for every `constexpr int` in pins.h."""
    pins = {}
    for declaration in re.findall(r"constexpr int (k\w+ = \d+(?:, k\w+ = \d+)*);", path.read_text()):
        pins.update((name, int(number)) for name, number in re.findall(r"(k\w+) = (\d+)", declaration))
    return pins


# Neither which row of the header is pins 1 to 10 nor which end pin 1 is at is known, and the plug can go on either way
# round. That's four ways for the ribbon's wires to meet the pins: (pin 1 is at wire 1's end, pins 1 to 10 get the odd wires).
PLUG_CASES = [(True, True), (False, False), (True, False), (False, True)]


def ribbon_wire(pin, case):
    """Which wire of the ribbon, counted from its marked edge, reaches a header pin in one of PLUG_CASES. The wires go to
    the two rows in turn: 1 and 2 to the first pair of pins that are across from each other, 3 and 4 to the next."""
    same_end, low_pins_odd = case
    column = min(pin, 21 - pin)  # from pin 1's end, 1 to 10
    if not same_end:
        column = 11 - column
    return 2 * column - 1 if (pin <= 10) == low_pins_odd else 2 * column


def plug_cases(pins):
    """For each of PLUG_CASES: the wires that are ground, and {name: wire} for the 8 to keep, in the header's order."""
    used = sorted((pin, name) for name, _gpio, pin in wires(pins))
    ground = [pin for pin, signal in HEADER.items() if signal == "GND"]
    return [(sorted(ribbon_wire(pin, case) for pin in ground), {name: ribbon_wire(pin, case) for pin, name in used})
            for case in PLUG_CASES]


def header_pin(gpio):
    for pin, signal in HEADER.items():
        if signal == str(gpio):
            return pin
    raise ValueError(f"GPIO {gpio} isn't on the header")


def wires(pins):
    """The 8 wires: (what, GPIO or None, header pin)."""
    rows = [(name, pins[name], header_pin(pins[name])) for name, _label, _color in FRONT]
    rows += [(name, pins[name], header_pin(pins[name])) for name, _label in SIDE]
    rows += [("3V3", None, POWER_PIN), ("GND", None, GROUND_PIN)]
    if len({pin for _name, _gpio, pin in rows}) != len(rows):
        raise ValueError("two buttons share a pin")
    return rows


class Drawing:
    def __init__(self):
        self.parts = []

    def add(self, markup):
        self.parts.append(markup)

    def text(self, x, y, words, size=15, color="#212121", anchor="middle", bold=False):
        weight = ' font-weight="bold"' if bold else ""
        self.add(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}"{weight}>{escape(words)}</text>')

    def line(self, points, color, width=3, dash=""):
        path = " ".join(f"{x},{y}" for x, y in points)
        dashed = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<polyline points="{path}" fill="none" stroke="{color}" stroke-width="{width}"{dashed}/>')

    def box(self, x, y, width, height, fill="none", stroke="#212121", radius=4, stroke_width=1.5):
        self.add(f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{stroke_width}"/>')

    def circle(self, x, y, radius, fill, stroke="#212121", stroke_width=1.5):
        self.add(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{fill}" stroke="{stroke}" stroke-width="{stroke_width}"/>')

    def switch(self, x, top, color):
        """A push button that's open, from (x, top) down to (x, top + 44)."""
        self.line([(x, top), (x, top + 10)], color)
        self.line([(x, top + 34), (x, top + 44)], color)
        self.circle(x, top + 13, 4, "#fff")
        self.circle(x, top + 31, 4, "#fff")
        self.line([(x + 11, top + 7), (x + 11, top + 37)], "#212121")
        self.line([(x + 11, top + 22), (x + 22, top + 22)], "#212121")

    def tag(self, x, y, name, gpio, pin):
        """The label of a wire that goes back to the header."""
        self.box(x - 68, y, 136, 40, fill="#fff", stroke=WIRE[name], stroke_width=3)
        self.text(x, y + 17, f"GPIO {gpio}", 15, WIRE[name], bold=True)
        self.text(x, y + 34, f"header pin {pin}", 13)

    def svg(self, width, height):
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
                'font-family="Helvetica, Arial, sans-serif">')
        return "\n".join([head, f'<rect width="{width}" height="{height}" fill="#fff"/>', *self.parts, "</svg>"]) + "\n"


def draw_board(d, x, y):
    """A small map of the board's back: where the header is."""
    d.box(x, y, 264, 164, fill="#e8f0e8")
    d.box(x + 88, y - 12, 44, 30, fill="#cfd8dc")
    d.text(x + 110, y + 32, "USB", 13)
    d.text(x + 8, y + 82, "antenna", 12, anchor="start")
    d.text(x + 256, y + 72, "SD card,", 12, anchor="end")
    d.text(x + 256, y + 88, "battery", 12, anchor="end")
    d.text(x + 256, y + 104, "socket", 12, anchor="end")
    d.box(x + 56, y + 126, 92, 20, fill="#424242")
    d.text(x + 102, y + 140, "header", 12, "#fff")
    d.text(x + 132, y + 184, "The board from the back, USB up", 13)
    d.text(x + 132, y + 201, "(positions unconfirmed)", 12)


def draw_header(d, x0, y0, used):
    """The header, large. Pin 1 is drawn at the left of the upper row, and both are guesses: see the note below it."""
    step, rows = 76, (y0, y0 + 88)
    d.box(x0 - 40, y0 - 34, 9 * step + 80, 172, fill="#f5f5f5", radius=8)
    for column in range(10):
        for row, pin in enumerate((column + 1, 20 - column)):
            x, y = x0 + column * step, rows[row]
            signal = HEADER[pin]
            label = f"GPIO {signal}" if signal.isdigit() else signal
            name = used.get(pin)
            if name:
                d.circle(x, y, 17, WIRE[name], stroke="#000", stroke_width=2)
                d.text(x, y + 5, str(pin), 14, "#fff", bold=True)
            else:
                d.circle(x, y, 17, "#fff", stroke="#9e9e9e")
                d.text(x, y + 5, str(pin), 14, "#757575")
            danger = signal in ("VBAT", "5V")
            color = WIRE[name] if name else "#c62828" if danger else "#757575"
            d.text(x, y - 22 if row == 0 else y + 35, label, 14, color, bold=bool(name) or danger)
            if not name:
                d.line([(x - 7, y - 24 + 46), (x + 7, y - 24 + 56)] if row == 0 else [(x - 7, y - 32), (x + 7, y - 22)], "#c62828", 2)
                d.line([(x + 7, y - 24 + 46), (x - 7, y - 24 + 56)] if row == 0 else [(x + 7, y - 32), (x - 7, y - 22)], "#c62828", 2)
    d.text(x0 - 58, y0 + 5, "1→", 14, bold=True)


def draw_plug_cases(d, pins, x, y):
    """What to check before cutting, and which wires to keep for each way the plug can turn out to be on."""
    notes = [
        ("Which row is pins 1 to 10, and which end pin 1 is at, are both UNCONFIRMED. So is this drawing's header.", True),
        ("Don't go by it. Number the ribbon's wires from the marked edge, push the plug on, and with everything", False),
        ("unplugged find the wires that beep to the USB socket's metal shell (GND). Exactly the three of one row below must.", False),
        ("If the set is none of the four, move the plug. If it still doesn't match, stop and don't cut anything.", True),
        ("Then mark the plug and the board, keep that row's 8 wires, and cut the other 12 off: VBAT and 5V are in them.", False),
        ("The build guide, step 4, has one more check before you solder.", False),
    ]
    for number, (words, bold) in enumerate(notes):
        d.text(x, y + 20 * number, words, 14, "#b71c1c" if bold else "#212121", anchor="start", bold=bold)

    labels = {name: label for name, label, _color in FRONT} | dict(SIDE) | {"3V3": "3V3", "GND": "GND"}
    cases = plug_cases(pins)
    top, row, first, step = y + 122, 24, x + 186, 75
    d.box(x, top, first - x + 8 * step, 2 * row + 4 * row + 4, fill="#fafafa", stroke="#9e9e9e")
    d.text(x + 10, top + 34, "Ground wires that beep", 14, anchor="start", bold=True)
    d.text(first + 4 * step, top + 17, "Then keep these wires, for", 14, bold=True)
    for column, name in enumerate(cases[0][1]):
        d.text(first + step * column + step / 2, top + 40, labels[name], 14, WIRE[name], bold=True)
    for number, (ground, kept) in enumerate(cases):
        line = top + 2 * row + row * number
        d.line([(x, line - 4), (first + 8 * step, line - 4)], "#9e9e9e", 1)
        d.text(x + 10, line + 14, f"{ground[0]}, {ground[1]} and {ground[2]}", 15, anchor="start", bold=True)
        for column, wire in enumerate(kept.values()):
            d.text(first + step * column + step / 2, line + 14, str(wire), 15)


def draw(pins):
    d = Drawing()
    d.text(30, 36, "Wiring, seen from the back of the board with USB on top", 24, anchor="start", bold=True)
    d.text(30, 62, "Unplug USB and the battery before you solder or probe. Seen from behind, left and right are swapped: "
           "Again is on the right.", 15, anchor="start")

    used = {pin: name for name, _gpio, pin in wires(pins)}
    draw_board(d, 30, 108)
    draw_header(d, 400, 150, used)
    draw_plug_cases(d, pins, 360, 318)

    by_name = {name: (gpio, pin) for name, gpio, pin in wires(pins)}

    d.add('<g transform="translate(0 135)">')  # everything below makes room for the table

    # The side buttons, which switch to GND.
    d.box(30, 470, 290, 420, radius=8, fill="#fafafa", stroke="#9e9e9e")
    d.text(175, 496, "Side buttons (25.4 x 10 mm perfboard)", 14, bold=True)
    d.text(175, 516, "switch to GND, no resistor", 13)
    ground_y = 850
    for number, (name, label) in enumerate(SIDE):
        x, y = 102 + 145 * number, 610
        gpio, pin = by_name[name]
        d.tag(x, 540, name, gpio, pin)
        d.line([(x, 580), (x, y)], WIRE[name])
        d.switch(x, y, WIRE[name])
        d.line([(x, y + 44), (x, ground_y)], WIRE["GND"])
        d.text(x + (-10 if number == 0 else 10), 720, label, 15, anchor="end" if number == 0 else "start", bold=True)
        d.circle(x, ground_y, 4, WIRE["GND"])
    d.line([(60, ground_y), (300, ground_y)], WIRE["GND"], 4)
    d.text(175, 876, f"GND: header pin {GROUND_PIN}", 14, bold=True)

    # The front buttons, which switch to 3V3, each with a resistor to GND.
    d.box(346, 470, 780, 420, radius=8, fill="#fafafa", stroke="#9e9e9e")
    d.text(736, 496, "Front buttons (65 x 20 mm perfboard), seen from behind", 14, bold=True)
    power_y = 542
    d.line([(382, power_y), (1090, power_y)], WIRE["3V3"], 4)
    d.text(736, 532, f"3V3: header pin {POWER_PIN}", 14, WIRE["3V3"], bold=True)
    d.line([(382, ground_y), (1090, ground_y)], WIRE["GND"], 4)
    d.text(736, 876, f"GND: the same wire as the side buttons' (header pin {GROUND_PIN})", 14, bold=True)
    for number, (name, label, color) in enumerate(FRONT):
        x = 440 + 182 * number
        gpio, pin = by_name[name]
        d.circle(x, power_y, 4, WIRE["3V3"])
        d.line([(x, power_y), (x, 570)], WIRE["3V3"])
        d.switch(x, 570, WIRE[name])
        d.line([(x, 614), (x, 660)], WIRE[name])
        d.circle(x, 640, 5, WIRE[name])
        d.line([(x, 640), (x + 72, 640), (x + 72, 658)], WIRE[name])
        d.tag(x + 72, 658, name, gpio, pin)
        d.line([(x, 660), (x, 722)], WIRE[name])
        d.box(x - 13, 722, 26, 66, fill="#d7b98e")
        for stripe, shade in enumerate(("#795548", "#000", "#ef6c00", "#c9a227")):  # brown, black, orange, gold: 10k
            d.box(x - 13, 730 + 14 * stripe, 26, 6, fill=shade, stroke=shade, radius=0, stroke_width=0)
        d.text(x + 24, 762, "10k", 15, anchor="start", bold=True)
        d.line([(x, 788), (x, ground_y)], WIRE["GND"])
        d.circle(x, ground_y, 4, WIRE["GND"])
        d.circle(x + 26, 820, 13, color)
        d.text(x + 46, 825, label, 15, anchor="start", bold=True)

    for number, words in enumerate((
        "A 6 x 6 mm switch has 4 legs, joined in two pairs. Use two legs that are diagonally opposite, and check with the meter "
        "that they beep only while pressed.",
        f"GPIO {pins['kGood']} and {pins['kEasy']} have no resistors inside the chip, so their 10k resistors can't be left out. "
        f"Page down (GPIO {pins['kPageDown']}) is also the boot pin.",
        "The wire colors are only for reading this drawing. The front four wake the device, and go high when pressed.",
    )):
        d.text(30, 922 + 22 * number, words, 14, anchor="start")
    d.add("</g>")
    return d.svg(1156, 1115)


def main():
    DRAWING.write_text(draw(read_pins()))
    print(f"Drew {DRAWING.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.exit(main())
