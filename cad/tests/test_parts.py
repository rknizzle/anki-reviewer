"""The printed parts and the bought ones, for the board as we think it is and for boards that measure differently."""

import itertools

import pytest

from cad.bought import bought_parts
from cad.meshes import BED, shared_volume, solid, thicknesses, to_mesh
from cad.params import Params
from cad.parts import on_the_bed, printed_parts

VARIANTS = {
    "as designed": {},
    "board 1 mm bigger": {"board_length": 66.9, "board_width": 41.8},
    "board 1 mm smaller": {"board_length": 64.9, "board_width": 39.8},
    "2.2 inch panel": {"panel": "2.2"},
}


@pytest.fixture(scope="module", params=VARIANTS.values(), ids=VARIANTS.keys())
def case(request):
    p = Params(**request.param)
    shapes = {name: make(p, *rest) for name, (make, *rest) in printed_parts(p).items()}
    return p, shapes, {name: to_mesh(shape) for name, shape in shapes.items()}


def test_parts_are_watertight_and_in_one_piece(case):
    for name, mesh in case[2].items():
        assert mesh.is_volume and mesh.body_count == 1, name


def test_parts_fit_the_bed(case):
    for name, shape in case[1].items():
        size = on_the_bed(name, shape).bounding_box().size
        assert all(side <= bed for side, bed in zip(size, BED)), name


def test_walls_are_thick_enough(case):
    for name, mesh in case[2].items():
        points, thick = thicknesses(mesh)
        assert thick.min() > 1.1, f"{name}: {thick.min():.2f} mm at {points[thick.argmin()].round(1)}"


def test_nothing_overlaps(case):
    p, _, meshes = case
    pieces = [(name, solid(mesh)) for name, mesh in meshes.items()]
    pieces += [(name, solid(to_mesh(shape))) for name, shape, _ in bought_parts(p)]
    for (a, one), (b, other) in itertools.combinations(pieces, 2):
        if a.split(" ")[0] != b.split(" ")[0]:  # pieces of one bought thing may touch
            assert shared_volume(one, other) < 1e-3, f"{a} and {b}"
