"""The build documents agree with the code they describe."""
import re

from scripts import wiring

ROOT = wiring.ROOT
DESIGN = ROOT / "docs" / "design.md"
BUTTONS = {"Again": "kAgain", "Hard": "kHard", "Good": "kGood", "Easy": "kEasy", "Page up": "kPageUp", "Page down": "kPageDown"}


def section(path, heading):
    """A heading's text, up to the next heading."""
    return re.split(rf"^#+ {re.escape(heading)}$", path.read_text(), flags=re.MULTILINE)[1].split("\n#")[0]


def test_wiring_drawing_is_up_to_date():
    assert wiring.DRAWING.read_text() == wiring.draw(wiring.read_pins()), "run python3 scripts/wiring.py"


def test_design_has_the_pins_of_pins_h():
    pins = wiring.read_pins()
    rows = re.findall(r"^\| (Again|Hard|Good|Easy|Page up|Page down) \| (\d+) \|", section(DESIGN, "Buttons"), re.MULTILINE)
    assert {name: int(gpio) for name, gpio in rows} == {label: pins[name] for label, name in BUTTONS.items()}


def test_drawing_has_the_header_of_the_design():
    cells = re.findall(r"\| (\d+) \| ([\w ()]+?) (?=\|)", section(DESIGN, "The 20-pin header"))
    signals = {int(pin): signal.split(" (")[0].removeprefix("GPIO ") for pin, signal in cells}
    assert signals == wiring.HEADER


def test_ribbon_wires_go_to_the_two_rows_in_turn():
    assert sorted(wiring.ribbon_wire(pin) for pin in wiring.HEADER) == list(range(1, 21))
    for pin in range(1, 11):  # pin and 21 - pin are across from each other
        assert wiring.ribbon_wire(21 - pin) == wiring.ribbon_wire(pin) + 1
