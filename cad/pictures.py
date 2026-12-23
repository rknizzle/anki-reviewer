"""Draws the pictures in cad/out/, without a window.

A piece is (name, shape, color), as in bought.py. The model has x to the right, y up and z toward the viewer.
"""

from pathlib import Path

import numpy as np
import pyvista as pv
import trimesh
from PIL import Image, ImageDraw, ImageFont

from .assembly import FLEXIBLE, STEPS, first_word
from .bought import bought_parts
from .meshes import solid, to_mesh
from .parts import COLORS

BACKGROUND = "#dfe3e8"


def pieces_of(p, shapes):
    """Name -> (mesh, color), of the printed parts and the bought ones."""
    pieces = {name: (to_mesh(shape), COLORS[name]) for name, shape in shapes.items()}
    for i, (name, shape, color) in enumerate(bought_parts(p)):
        pieces[f"{name} #{i}"] = (to_mesh(shape), color)
    return pieces


# How far each step's pieces move in the exploded picture, along x, y and z. In the order they go in, front to back
APART = {
    "front caps": (0, 0, 24),
    "plunger": (0, 20, 0),
    "side caps": (20, 0, 0),
    "side buttons": (0, 0, -34),
    "front buttons": (0, 0, -34),
    "board": (0, 0, -34),
    "ribbon plug": (0, 0, -50),
    "carrier": (0, 0, -62),
    "battery": (0, 0, -84),
    "back shell": (0, 0, -100),
}


def pulled_apart(pieces):
    """The assembly as an exploded view, without the wires. Screws move further, to show where they go in."""
    move = {word: APART[step.name] for step in STEPS for word in step.parts}
    made = {}
    for name, (mesh, color) in pieces.items():
        word = first_word(name)
        if word in FLEXIBLE:
            continue
        mesh = mesh.copy()
        mesh.apply_translation(np.add(move.get(word, (0, 0, 0)), (0, 0, -14 if word.startswith("screw") else 0)))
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
    for direction, strength in ((toward * 3 + up - right, 0.68), (toward * 2 + right * 2 - up * 0.5, 0.22)):
        plotter.add_light(pv.Light(position=tuple(direction * 1000), intensity=strength, light_type="scene light"))
    for mesh, color in pieces.values():
        plotter.add_mesh(pv.wrap(mesh), color=color, ambient=0.4, diffuse=0.85)
        edges = pv.wrap(mesh).extract_feature_edges(30, boundary_edges=False, manifold_edges=False, non_manifold_edges=False)
        if edges.n_cells:
            plotter.add_mesh(edges, color="#5a5f66", line_width=1.2, lighting=False)

    # Fit everything, with a margin
    points = np.vstack([mesh.vertices for mesh, _ in pieces.values()])
    across, along = points @ right, points @ up
    middle = right * (across.min() + across.max()) / 2 + up * (along.min() + along.max()) / 2 + toward * (points @ toward).mean()
    scale = max(np.ptp(along) / size[1], np.ptp(across) / size[0]) * 1.06  # mm for each pixel
    plotter.enable_parallel_projection()
    plotter.camera_position = [tuple(middle + toward * 600), tuple(middle), tuple(up)]
    plotter.camera.parallel_scale = scale * size[1] / 2
    plotter.renderer.ResetCameraClippingRange()
    plotter.enable_anti_aliasing("ssaa")
    image = Image.fromarray(plotter.screenshot(return_img=True))
    plotter.close()

    pen, font = ImageDraw.Draw(image), ImageFont.load_default(24)
    for text, point in labels:
        x, y = size[0] / 2 + (point - middle) @ right / scale, size[1] / 2 - (point - middle) @ up / scale
        half = pen.textlength(text, font) / 2 + 12
        x = min(max(x, half), size[0] - half)
        left, top, end, bottom = pen.textbbox((x, y), text, font, anchor="mm")
        pen.rounded_rectangle((left - 7, top - 5, end + 7, bottom + 5), 5, fill="white", outline="#5a5f66")
        pen.text((x, y), text, "black", font, anchor="mm")
    if not looks_the_same(path, image):
        image.save(path, optimize=True)


def looks_the_same(path, image):
    """The renderer rounds a few pixels up or down by one shade from run to run. That's no reason to change a file."""
    if not Path(path).exists():
        return False
    old, new = np.asarray(Image.open(path).convert("RGB"), dtype=int), np.asarray(image.convert("RGB"), dtype=int)
    return old.shape == new.shape and abs(old - new).max() <= 2
