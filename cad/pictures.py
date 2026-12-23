"""Draws the pictures in cad/out/, without a window.

A piece is (name, shape, color), as in bought.py. The model has x to the right, y up and z toward the viewer.
"""

import numpy as np
import pyvista as pv
import trimesh

from .bought import bought_parts
from .meshes import solid, to_mesh
from .parts import COLORS

COARSE = 0.05
BACKGROUND = "#dfe3e8"


def pieces_of(p, shapes):
    """Name -> (mesh, color), of the printed parts and the bought ones."""
    pieces = {name: (to_mesh(shape, COARSE), COLORS[name]) for name, shape in shapes.items()}
    for i, (name, shape, color) in enumerate(bought_parts(p)):
        pieces[f"{name} #{i}"] = (to_mesh(shape, COARSE), color)
    return pieces


def pick(pieces, *starts):
    """The pieces whose names start with one of these."""
    return {name: piece for name, piece in pieces.items() if name.startswith(starts)}


def moved(pieces, move):
    made = {}
    for name, (mesh, color) in pieces.items():
        mesh = mesh.copy()
        mesh.apply_translation(move)
        made[name] = (mesh, color)
    return made


def sliced(pieces, origin, normal):
    """What's left on the side the normal points to, with the cut faces closed."""
    made = {}
    for name, (mesh, color) in pieces.items():
        half = solid(mesh).trim_by_plane(normal, float(np.dot(origin, normal))).to_mesh64()
        if len(half.tri_verts):
            made[name] = (trimesh.Trimesh(half.vert_properties[:, :3], half.tri_verts, process=False), color)
    return made


def draw(path, pieces, toward, up=(0, 1, 0), size=(1400, 1400), labels=()):
    """`toward` points from the middle of the picture to the viewer. `labels` are (text, point) pairs."""
    toward = np.array(toward, float) / np.linalg.norm(toward)
    right = np.cross(up, toward) / np.linalg.norm(np.cross(up, toward))
    up = np.cross(toward, right)

    plotter = pv.Plotter(off_screen=True, window_size=list(size), lighting="none")
    plotter.set_background(BACKGROUND)
    for direction, strength in ((toward * 3 + up - right, 0.62), (toward * 2 + right * 2 - up * 0.5, 0.22)):
        plotter.add_light(pv.Light(position=tuple(direction * 1000), intensity=strength, light_type="scene light"))
    for mesh, color in pieces.values():
        plotter.add_mesh(pv.wrap(mesh), color=color, ambient=0.34, diffuse=0.85)
        edges = pv.wrap(mesh).extract_feature_edges(30, boundary_edges=False, manifold_edges=False, non_manifold_edges=False)
        if edges.n_cells:
            plotter.add_mesh(edges, color="#5a5f66", line_width=1.2, lighting=False)
    if labels:
        plotter.add_point_labels(
            np.array([point for _, point in labels]), [text for text, _ in labels], font_size=24, text_color="black", point_size=10,
            point_color="#111111", shape_color="white", shape_opacity=0.85, always_visible=True, render_points_as_spheres=True,
        )  # fmt: skip

    # Fit everything, with a margin
    points = np.vstack([mesh.vertices for mesh, _ in pieces.values()] + [np.array([point for _, point in labels]).reshape(-1, 3)])
    across, along = points @ right, points @ up
    middle = right * (across.min() + across.max()) / 2 + up * (along.min() + along.max()) / 2 + toward * (points @ toward).mean()
    plotter.enable_parallel_projection()
    plotter.camera_position = [tuple(middle + toward * 600), tuple(middle), tuple(up)]
    plotter.camera.parallel_scale = max(np.ptp(along), np.ptp(across) * size[1] / size[0]) / 2 * 1.06
    plotter.renderer.ResetCameraClippingRange()
    plotter.enable_anti_aliasing("ssaa")
    plotter.screenshot(str(path))
    plotter.close()
