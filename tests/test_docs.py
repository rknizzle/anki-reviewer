"""The build documents agree with the code they describe."""
import re

from cad.params import BOUGHT, unconfirmed_sizes
from scripts import wiring

ROOT = wiring.ROOT
DESIGN = ROOT / "docs" / "design.md"
GUIDE = ROOT / "docs" / "build-guide.md"
SHOPPING = ROOT / "docs" / "shopping-list.md"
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
