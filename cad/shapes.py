"""Simple solids placed by x, down (from the case's top edge) and deep (from its front face).

In the model itself x is right, y is up and z is toward the viewer, so y = -down and z = -deep.
"""

from build123d import Align, Box, Cylinder, Plane, Pos, RectangleRounded, Rot, SlotOverall, extrude, loft


def block(x0, x1, down0, down1, deep0, deep1):
    return Pos((x0 + x1) / 2, -(down0 + down1) / 2, -(deep0 + deep1) / 2) * Box(x1 - x0, down1 - down0, deep1 - deep0)


def around(x, down, width, height, deep0, deep1):
    """A block from its middle."""
    return block(x - width / 2, x + width / 2, down - height / 2, down + height / 2, deep0, deep1)


def rod(x, down, diameter, deep0, deep1):
    return Pos(x, -down, -(deep0 + deep1) / 2) * Cylinder(diameter / 2, deep1 - deep0)


def slot(x, down, length, width, deep0, deep1):
    """A rod stretched along x."""
    return Pos(x, -down, -deep1) * extrude(SlotOverall(length, width), deep1 - deep0)


def plate(width, height, corner, middle_down, deep0, deep1):
    """A block with round corners, in the middle of the case."""
    return Pos(0, -middle_down, -deep1) * extrude(RectangleRounded(width, height, corner), deep1 - deep0)


def funnel(at, small, large, length, corner=0.5):
    """From a small rounded rectangle on the plane `at` to a large one `length` along its normal."""
    return loft([at * RectangleRounded(*small, corner), at.offset(length) * RectangleRounded(*large, corner)])


def rod_across(x, down, deep, diameter, axis, length):
    """A rod from this point, toward +x ("x") or toward the case's top edge ("up")."""
    turn = Rot(0, 90, 0) if axis == "x" else Rot(-90, 0, 0)
    return Pos(x, -down, -deep) * turn * Cylinder(diameter / 2, length, align=(Align.CENTER, Align.CENTER, Align.MIN))


def stadium_across(x, down, deep, width, length, thickness):
    """A pill shape standing in the right side, from x toward +x, longest along the case's height."""
    face = Plane((x, -down, -deep), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    return extrude(face * SlotOverall(length, width), thickness)


def path(points, width_x, thickness):
    """A band `width_x` wide that follows (down, deep) points in the middle plane of x = 0, for ribbons and wires."""
    solids = []
    for (down0, deep0), (down1, deep1) in zip(points, points[1:]):
        a, b = sorted((down0, down1)), sorted((deep0, deep1))
        solids.append(block(-width_x / 2, width_x / 2, a[0] - thickness / 2, a[1] + thickness / 2, b[0] - thickness / 2, b[1] + thickness / 2))
    return join(solids)


def join(solids):
    first, *rest = solids
    return first.fuse(*rest) if rest else first


def cut(solid, holes):
    return solid.cut(*holes)
