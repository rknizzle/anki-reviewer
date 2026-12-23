"""The order to put the case together in. The tests check that every step has room, and the exploded picture shows it.

`cad/README.md` tells it to people: change both.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Step:
    """`parts` are the first words of the pieces that go in. `way_out` is how they'd come out again: (direction, mm) moves."""

    name: str
    parts: tuple
    way_out: tuple


# Directions as in the model: x to the right, y toward the case's top edge, z toward the front
DOWN, LEFT, BACK = (0, -1, 0), (-1, 0, 0), (0, 0, -1)
OUT = (BACK, 40)

STEPS = [
    Step("plunger", ("plunger",), ((DOWN, 12), OUT)),
    Step("side caps", ("side-cap-up", "side-cap-down"), ((LEFT, 3.4), OUT)),
    Step("side buttons", ("side",), (OUT,)),
    Step("front caps", ("cap-again", "cap-hard", "cap-good", "cap-easy"), (OUT,)),
    Step("front buttons", ("buttons", "screw-buttons"), (OUT,)),
    Step("board", ("board", "screw-board"), (OUT,)),
    Step("ribbon plug", ("ribbon-plug",), (OUT,)),
    Step("carrier", ("carrier", "screw-carrier"), (OUT,)),
    Step("battery", ("battery",), (OUT,)),
    Step("back shell", ("back-shell", "screw-case"), (OUT,)),
]
FLEXIBLE = ("ribbon", "battery-wires", "side-wires")  # they bend out of the way


def first_word(name):
    """What a piece belongs to: "board usb" is a piece of "board", and "screw-board 1" of "screw-board"."""
    return name.split(" ")[0]
