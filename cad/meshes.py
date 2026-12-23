"""Turns shapes into meshes, and measures them."""

import manifold3d
import numpy as np
import trimesh

FINE = 0.02  # mm between a curve and its triangles
BED = (180.0, 180.0, 180.0)  # the Prusa Mini


def to_mesh(shape, tolerance=FINE):
    points, triangles = shape.tessellate(tolerance, 0.3)
    mesh = trimesh.Trimesh(np.array([tuple(v) for v in points]), np.array(triangles), process=True)
    mesh.merge_vertices(digits_vertex=5)
    mesh.update_faces(mesh.nondegenerate_faces())
    return mesh


def solid(mesh):
    """For fast intersections."""
    made = manifold3d.Manifold(manifold3d.Mesh64(np.asarray(mesh.vertices, dtype=np.float64), np.asarray(mesh.faces, dtype=np.uint64)))
    assert made.status() == manifold3d.Error.NoError, made.status()
    return made


def shared_volume(a, b):
    low = np.maximum(a.bounding_box()[:3], b.bounding_box()[:3])
    high = np.minimum(a.bounding_box()[3:], b.bounding_box()[3:])
    return (a ^ b).volume() if (low < high).all() else 0.0


def gap(a, b, up_to=5.0):
    return a.min_gap(b, up_to)


def thicknesses(mesh, count=2000, seed=1):
    """How thick the part is at random points, where two faces are back to back. Returns points and thicknesses."""
    points, faces = trimesh.sample.sample_surface(mesh, count, seed=seed)
    normals = mesh.face_normals[faces]
    starts = points - normals * 1e-4
    corner, b, c = (mesh.triangles[:, i] for i in range(3))
    edge1, edge2 = b - corner, c - corner
    found_points, found = [], []
    for start, normal, point in zip(starts, normals, points):
        # Möller-Trumbore, for one ray against every triangle
        direction = -normal
        cross = np.cross(direction, edge2)
        det = np.einsum("ij,ij->i", edge1, cross)
        ok = det < -1e-12
        ok |= det > 1e-12
        inverse = np.where(ok, 1 / np.where(ok, det, 1), 0)
        to_start = start - corner
        u = np.einsum("ij,ij->i", to_start, cross) * inverse
        other = np.cross(to_start, edge1)
        v = other @ direction * inverse
        distance = np.einsum("ij,ij->i", edge2, other) * inverse
        hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (distance > 1e-3)
        if not hit.any():
            continue
        nearest = np.flatnonzero(hit)[np.argmin(distance[hit])]
        if mesh.face_normals[nearest] @ normal < -0.94:  # within 20 degrees of parallel, so not a sharp edge
            found_points.append(point)
            found.append(distance[nearest])
    return np.array(found_points), np.array(found)
