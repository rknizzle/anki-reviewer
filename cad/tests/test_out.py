"""The files in cad/out/, the fit test, and slicing them."""

import subprocess
import sys
from collections import Counter

import pytest
import trimesh

from cad import slicing
from cad.assembly import first_word
from cad.bought import bought_parts
from cad.build import OUT, PRINTS, write_stls
from cad.fit_test import fit_test_pieces, lay_out
from cad.meshes import BED, solid, to_mesh
from cad.params import BOUGHT, PARAMS, Params, unconfirmed_sizes
from cad.parts import COLORS, printed_parts

SIZES = {
    "as designed": {},
    "board 1 mm bigger": {"board_length": 66.9, "board_width": 41.8},
    "board 1 mm smaller": {"board_length": 64.9, "board_width": 39.8},
}
sizes = pytest.mark.parametrize("changes", SIZES.values(), ids=SIZES.keys())


def stls(p, folder):
    write_stls(p, {name: make(p, *rest) for name, (make, *rest) in printed_parts(p).items()}, folder)
    return [folder / f"{file}.stl" for file, *_ in PRINTS]


def test_the_committed_files_are_up_to_date(tmp_path):
    """If this fails, run `python -m cad.build` and commit what it changes."""
    for new in stls(PARAMS, tmp_path):
        made, committed = trimesh.load(new), trimesh.load(OUT / new.name)
        assert committed.volume == pytest.approx(made.volume, rel=1e-4), new.name
        assert committed.bounds == pytest.approx(made.bounds, abs=1e-3), new.name
    times = (OUT / "print-times.md").read_text()
    for file, *_ in PRINTS:
        assert f"`{file}.stl`" in times
    for picture in ("front", "handheld", "back", "inside", "exploded", "cut-buttons", "cut-battery", "fit-test"):
        assert (OUT / f"{picture}.png").stat().st_size > 10_000, picture


def test_every_printed_part_has_a_file():
    assert sum(count for _, part, count, _ in PRINTS if part) == len(COLORS)


@sizes
def test_the_fit_test_is_whole_and_fits_the_bed(changes):
    pieces = lay_out(fit_test_pieces(Params(**changes)))
    meshes = {name: to_mesh(shape) for name, shape in pieces.items()}
    for name, mesh in meshes.items():
        assert mesh.is_volume and mesh.body_count == 1, name
        assert abs(mesh.bounds[0][2]) < 1e-6, name
    whole = trimesh.util.concatenate(list(meshes.values()))
    assert (whole.extents < BED).all()
    solids = [solid(mesh) for mesh in meshes.values()]
    assert all(a.min_gap(b, 10) > 4 for i, a in enumerate(solids) for b in solids[:i])


def test_the_shopping_list_has_everything_in_the_model():
    names = [name for name, *_ in bought_parts(PARAMS)]
    screws = Counter(first_word(name) for name in names if name.startswith("screw"))
    drawn = {
        "screw_m2x8": screws.pop("screw-case"),
        "screw_m2x5": sum(screws.values()),
        "switch": sum(name.endswith("switch") for name in names),
        "resistor": names.count("buttons resistor"),
        "perfboard": names.count("buttons") + names.count("side"),
        "battery": names.count("battery"),
        "board": names.count("board"),
        "ribbon": names.count("ribbon-plug"),
    }
    listed = {part.key: part.quantity for part in BOUGHT}
    assert len(listed) == len(BOUGHT)
    assert {key: listed[key] for key in drawn} == drawn


def test_params_needs_no_cad_library():
    """The project's own tests read it with Python 3.9 and none of this installed."""
    code = "import sys; sys.path.insert(0, sys.argv[1]); import cad.params; print([m for m in ('build123d', 'numpy') if m in sys.modules])"
    done = subprocess.run([sys.executable, "-S", "-c", code, str(OUT.parent.parent)], stdout=subprocess.PIPE, text=True, check=True)
    assert done.stdout.strip() == "[]"


def test_the_readme_names_every_size_to_measure():
    text = (OUT.parent / "README.md").read_text()
    assert [name for name, *_ in unconfirmed_sizes() if f"`{name}`" not in text] == []


@pytest.mark.slicing
@pytest.mark.skipif(not slicing.installed(), reason="PrusaSlicer isn't installed")
@sizes
def test_everything_slices_without_supports_or_warnings(changes, tmp_path):
    results = slicing.slice_all(stls(Params(**changes), tmp_path))
    for name, (minutes, grams, warnings) in results.items():
        assert minutes > 1 and grams > 0.1 and not warnings, (name, warnings)
    assert results["fit-test"][0] <= 60
