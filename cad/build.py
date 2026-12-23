"""Makes everything in cad/out/ again: python -m cad.build, from the project's root.

STL files to print, a STEP file of the whole assembly, pictures, and how long each part takes to print. The same sizes
always give the same files.
"""

import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import trimesh
from build123d import Compound, export_step

from . import slicing
from .assembly import first_word
from .bought import bought_parts
from .fit_test import fit_test_pieces, lay_out
from .meshes import to_mesh
from .params import PARAMS
from .parts import WHITE, on_the_bed, printed_parts
from .pictures import draw, pieces_of, pulled_apart, sliced

OUT = Path(__file__).parent / "out"

# File, the part it's made from, how many to print, and in what color. In the order to print them
PRINTS = [
    ("fit-test", None, 1, "white"),
    ("plunger", "plunger", 1, "white"),
    ("front-cap", "cap-again", 4, "one each of red, blue-gray, green and light blue"),
    ("side-cap", "side-cap-up", 2, "white"),
    ("carrier", "carrier", 1, "any"),
    ("front-shell", "front-shell", 1, "white"),
    ("back-shell", "back-shell", 1, "white"),
]


def write_stls(p, shapes, out):
    fit = {name: to_mesh(shape) for name, shape in lay_out(fit_test_pieces(p)).items()}
    for file, part, _, _ in PRINTS:
        mesh = to_mesh(on_the_bed(part, shapes[part])) if part else trimesh.util.concatenate(list(fit.values()))
        mesh.export(out / f"{file}.stl")
    return fit


def write_step(p, shapes, out):
    """With names and without colors: those come out in a different order each time."""
    solids = [*shapes.items(), *((name, shape) for name, shape, _ in bought_parts(p))]
    for name, shape in solids:
        shape.label, shape.color = name, None
    whole = Compound(label="anki-handheld", children=[shape for _, shape in solids])
    export_step(whole, out / "assembly.step", timestamp=datetime(2026, 1, 1))  # a fixed time, so that the file is too


def write_pictures(p, shapes, fit, out):
    pieces = pieces_of(p, shapes)
    closed = {name: piece for name, piece in pieces.items() if first_word(name) not in ("back-shell", "screw-case")}
    draw(out / "front.png", pieces, (0, 0, 1), size=(1000, 1250))
    draw(out / "handheld.png", pieces, (0.5, 0.4, 1), size=(1100, 1300))
    draw(out / "back.png", pieces, (-0.5, 0.4, -1), size=(1100, 1300))
    draw(out / "inside.png", closed, (0, 0, -1), size=(1200, 1500), labels=[
        ("USB", at(p, p.usb[0], p.power[1] + 2.5)), ("power button", at(p, p.power[0], p.power[1] + 2.5)), ("SD card", at(p, -p.width / 2 + 9.5, p.down(p.sd_y))),
        *[("board screw", at(p, x, down + 3.5)) for x, down in p.board_screws], ("plunger", at(p, p.power[0], 6)),
        ("battery plug", at(p, p.x(-22), p.down(-10.7))), ("ribbon plug", at(p, p.x(p.header_x), p.down(p.header_y))),
        ("side buttons", at(p, p.width / 2 - 7, p.side_down)), ("carrier", at(p, 8, p.carrier_screws[0][1])),
        ("battery", at(p, 4, sum(p.bay[2:]) / 2)),
    ])  # fmt: skip
    apart = pulled_apart(pieces)
    draw(out / "exploded.png", apart, (0.85, 0.45, 0.62), size=(1700, 1300))
    draw(out / "cut-buttons.png", sliced(pieces, (0, -p.caps_down, 0), (0, 1, 0)), (0, -1, 0), up=(0, 0, 1), size=(1600, 640))
    draw(out / "cut-battery.png", sliced(pieces, (p.cap_xs[1], 0, 0), (1, 0, 0)), (-1, 0, 0), up=(0, 0, 1), size=(1800, 560))
    draw(out / "fit-test.png", {name: (mesh, WHITE) for name, mesh in fit.items()}, (-0.3, -0.8, 1.1), up=(0, 0, 1), size=(1300, 1000), labels=[
        (name, labels_at(name, mesh)) for name, mesh in fit.items()
    ])  # fmt: skip


def labels_at(name, mesh):
    """Just in front of a piece of the fit test, or inside the frame."""
    low, high = mesh.bounds
    return np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2 if name == "board frame" else low[1] - 5, 0])


def at(p, x, down, *_):
    """For a label in a picture from the back, so nothing is in front of it."""
    return (x, -down, -p.depth)


def clock(minutes):
    return f"{int(minutes) // 60} h {int(minutes) % 60:02d} min" if minutes >= 60 else f"{round(minutes)} min"


def write_times(out):
    results = slicing.slice_all([out / f"{file}.stl" for file, *_ in PRINTS])
    lines = [
        "# Print times", "",
        f"Made by `python -m cad.build`, with PrusaSlicer's own profiles: {slicing.PRINTER}, {slicing.QUALITY}, {slicing.MATERIAL}, no supports.", "",
        "| File | Print | Color | Time for each | PLA for each | Brim |", "| --- | --- | --- | --- | --- | --- |",
    ]  # fmt: skip
    total_time = total_grams = 0
    for file, _, count, color in PRINTS:
        minutes, grams, warnings = results[file]
        assert not warnings, f"{file}: {warnings}"
        brim = f"{slicing.BRIMS[file]} mm" if file in slicing.BRIMS else "none"
        lines.append(f"| `{file}.stl` | {count} | {color} | {clock(minutes)} | {grams:.1f} g | {brim} |")
        total_time, total_grams = total_time + count * minutes, total_grams + count * grams
    lines += ["", f"All of it: about {clock(total_time)} and {total_grams:.0f} g."]
    (out / "print-times.md").write_text("\n".join(lines) + "\n")


def build(p=PARAMS, out=OUT):
    out.mkdir(exist_ok=True)
    shapes = {name: make(p, *rest) for name, (make, *rest) in printed_parts(p).items()}
    fit = write_stls(p, shapes, out)
    write_pictures(p, shapes, fit, out)
    write_step(p, shapes, out)
    if slicing.installed():
        write_times(out)
    else:
        print("PrusaSlicer isn't in /Applications, so print-times.md is still the old one.", file=sys.stderr)


if __name__ == "__main__":
    started = time.monotonic()
    build()
    print(f"Body {PARAMS.width:g} x {PARAMS.height:g} x {PARAMS.depth:g} mm. Wrote {OUT} in {time.monotonic() - started:.0f} s.")
