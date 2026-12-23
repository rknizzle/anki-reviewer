"""The build documents agree with the code they describe."""
import itertools
import re

from cad.params import BOUGHT, unconfirmed_sizes
from scripts import wiring

ROOT = wiring.ROOT
DESIGN = ROOT / "docs" / "design.md"
GUIDE = ROOT / "docs" / "build-guide.md"
SHOPPING = ROOT / "docs" / "shopping-list.md"
BUTTONS = {"Again": "kAgain", "Hard": "kHard", "Good": "kGood", "Easy": "kEasy", "Page up": "kPageUp", "Page down": "kPageDown"}
# The rows of the design doc's Pins table: the constant behind each signal. A row with one pin names it "".
PIN_ROWS = {
    "Screen (SPI)": {"SCLK": "kScreenClock", "MOSI": "kScreenDataOut", "MISO": "kScreenDataIn", "CS": "kScreenSelect",
                     "DC": "kScreenCommand", "RST": "kScreenReset"},
    "Backlight": {"": "kBacklight"},
    "SD card, on its own SPI bus": {"MISO": "kCardDataIn", "MOSI": "kCardDataOut", "SCLK": "kCardClock", "CS": "kCardSelect"},
    "I2C, shared with the IP5306": {"SDA": "kI2cData", "SCL": "kI2cClock"},
    "Speaker amp enable": {"": "kSpeakerAmp"},
    "Battery voltage": {"": "kBatteryVoltage"},
}


def section(path, heading):
    """A heading's text, up to the next heading."""
    return re.split(rf"^#+ {re.escape(heading)}$", path.read_text(), flags=re.MULTILINE)[1].split("\n#")[0]


def test_wiring_drawing_is_up_to_date():
    assert wiring.DRAWING.read_text() == wiring.draw(wiring.read_pins()), "run python3 scripts/wiring.py"


def test_design_has_the_pins_of_pins_h():
    pins = wiring.read_pins()
    rows = re.findall(r"^\| (Again|Hard|Good|Easy|Page up|Page down) \| (\d+) \|", section(DESIGN, "Buttons"), re.MULTILINE)
    assert {name: int(gpio) for name, gpio in rows} == {label: pins[name] for label, name in BUTTONS.items()}

    table = dict(re.findall(r"^\| ([^|]+?) \| (\d[^|]*|SCLK[^|]*|MISO[^|]*|SDA[^|]*) \|$", section(DESIGN, "Pins"), re.MULTILINE))
    assert set(table) == set(PIN_ROWS)
    for row, names in PIN_ROWS.items():
        cell = table[row]
        found = dict(re.findall(r"([A-Z]+) (\d+)", cell)) if "" not in names else {"": re.match(r"\d+", cell)[0]}
        assert {signal: int(gpio) for signal, gpio in found.items()} == {signal: pins[name] for signal, name in names.items()}, row
    named = set(BUTTONS.values()) | {name for names in PIN_ROWS.values() for name in names.values()}
    assert named == set(pins), "a pin of pins.h is in neither table"


def test_drawing_has_the_header_of_the_design():
    cells = re.findall(r"\| (\d+) \| ([\w ()]+?) (?=\|)", section(DESIGN, "The 20-pin header"))
    signals = {int(pin): signal.split(" (")[0].removeprefix("GPIO ") for pin, signal in cells}
    assert signals == wiring.HEADER


def plug_positions(turned):
    """{(row, column): wire} of a plug seen from the side of the pins it goes onto. With wire 1 at the left, the odd wires
    are the lower row (row 1) and the even ones the upper. Turning it round is half a turn."""
    wires_at = {((wire % 2), (wire - 1) // 2): wire for wire in range(1, 21)}
    return {(1 - row, 9 - column) if turned else (row, column): wire for (row, column), wire in wires_at.items()}


def header_positions(low_pins_row, pin_1_right):
    """{pin: (row, column)} of the header, whichever row has pins 1 to 10 and whichever end pin 1 is at."""
    positions = {}
    for pin in wiring.HEADER:
        column = min(pin, 21 - pin) - 1
        positions[pin] = (low_pins_row if pin <= 10 else 1 - low_pins_row, 9 - column if pin_1_right else column)
    return positions


def every_way_on():
    for low_pins_row, pin_1_right, turned in itertools.product((0, 1), (False, True), (False, True)):
        plug = plug_positions(turned)
        yield {pin: plug[position] for pin, position in header_positions(low_pins_row, pin_1_right).items()}


def test_the_four_plug_cases_are_every_way_the_plug_can_be_on():
    cases = [{pin: wiring.ribbon_wire(pin, case) for pin in wiring.HEADER} for case in wiring.PLUG_CASES]
    for case in cases:
        assert sorted(case.values()) == list(range(1, 21))
        assert sum(way == case for way in every_way_on()) == 2  # turning the header and the plug together changes nothing
    assert all(way in cases for way in every_way_on())


def test_a_plug_that_is_off_by_some_pins_matches_no_case():
    """The ground wires that beep are then none of the sets in the table."""
    listed = [ground for ground, _kept in wiring.plug_cases(wiring.read_pins())]
    assert len({tuple(ground) for ground in listed}) == 4
    for low_pins_row, pin_1_right, turned in itertools.product((0, 1), (False, True), (False, True)):
        header = header_positions(low_pins_row, pin_1_right)
        plug = plug_positions(turned)
        for down, along in itertools.product((-1, 0, 1), range(-9, 10)):
            if (down, along) != (0, 0):
                beeping = sorted(plug[(row - down, column - along)] for pin, (row, column) in header.items()
                                 if wiring.HEADER[pin] == "GND" and (row - down, column - along) in plug)
                assert beeping not in listed


def test_guide_has_the_wire_numbers_of_pins_h():
    labels = BUTTONS | {"3V3": "3V3", "GND": "GND"}
    text = section(GUIDE, "4. Solder the buttons")
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in text.splitlines()
            if line.strip().startswith("|")]
    names = [labels[label] for label in rows[0][1:]]
    table = [([int(wire) for wire in row[0].split(",")], dict(zip(names, map(int, row[1:])))) for row in rows[2:]]
    assert table == wiring.plug_cases(wiring.read_pins())


def linked_pages(path):
    """A page and the pages it links to, as one text."""
    links = re.findall(r"\]\(([^)#:]+\.md)(?:#[^)]*)?\)", path.read_text())
    return "".join(page.read_text() for page in {path, *((path.parent / link).resolve() for link in links)})


def test_shopping_list_has_every_part_the_case_uses():
    listed = set(re.findall(r"^\| `(\w+)` \|", SHOPPING.read_text(), re.MULTILINE))
    already = section(SHOPPING, "Shopping list").split("**Already have:**")[1].split("\n")[0]
    assert "`board`" in already
    assert listed == {part.key for part in BOUGHT} - {"board"}


def test_every_shopping_row_has_a_link_and_a_price():
    assert re.search(r"seen on \*\*\d{4}-\d{2}-\d{2}\*\*", SHOPPING.read_text())
    for heading in ("Buy now", "Buy after measuring", "Tools"):
        rows = [line for line in section(SHOPPING, heading).splitlines() if line.startswith("| ")][1:]
        rows = [row for row in rows if not row.startswith("| ---")]
        assert rows
        for row in rows:
            assert "](https://" in row and "$" in row, row


def test_guide_covers_every_unconfirmed_size():
    text = linked_pages(GUIDE)
    assert [name for name, _value, _why in unconfirmed_sizes() if f"`{name}`" not in text] == []


def test_links_between_the_documents_work():
    """Every relative link leads to a file, and every #heading to a heading in it."""
    pages = [ROOT / "README.md", GUIDE, SHOPPING, ROOT / "cad" / "README.md", ROOT / "firmware" / "README.md"]
    for page in pages:
        for link in re.findall(r"\]\(([^)\s]+)\)", page.read_text()):
            if link.startswith("https://"):
                continue
            name, _, anchor = link.partition("#")
            target = (page.parent / name).resolve() if name else page
            assert target.is_file() or target.is_dir(), f"{page.name}: {link}"
            if anchor:
                headings = re.findall(r"^#+ (.+)$", target.read_text(), re.MULTILINE)
                assert anchor in {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in headings}, f"{page.name}: {link}"
