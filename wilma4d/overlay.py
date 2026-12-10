"""Viewport display of Field shapes and Deformer previews.

One light POST_VIEW draw callback (no frame / depsgraph handlers). It only draws helper Empties that
Wilma4D created, reads their parameters live from the owning modifier and draws:
  * Fields: the exact shape that the node maths evaluates (outer = value 0, inner = full strength)
  * Deformers: the Empty's box, once undeformed (dim) and once *through the same deformation* (bright)
"""
import math
import traceback

import bpy
import numpy as np
from bpy.app.handlers import persistent

from . import palette
from . import morph
from .core import get_input

_tracked = set()
_count = -1
_handle = None
_broken = False
_shader = None
TAU = math.tau

FIELD_NAMES = ["Sphere", "Box", "Cylinder", "Linear", "Radial", "Noise", "Random", "Torus", "Sound", "Shader"]


# ---------------------------------------------------------------------------
# registry (no per-redraw scan of the whole scene)
# ---------------------------------------------------------------------------
def track(obj):
    _tracked.add(obj.name)


def _rescan():
    global _count
    _tracked.clear()
    for o in bpy.data.objects:
        if o.get("w4d_role") in ("field", "deformer", "morph"):
            _tracked.add(o.name)
    _count = len(bpy.data.objects)


@persistent
def _on_load(_dummy=None):
    global _count
    _count = -1


# ---------------------------------------------------------------------------
# line builders (local space, unit shapes)
# ---------------------------------------------------------------------------
def _poly(pts, closed=False):
    pts = np.asarray(pts, dtype=np.float32)
    if closed:
        pts = np.vstack([pts, pts[:1]])
    return np.stack([pts[:-1], pts[1:]], axis=1).reshape(-1, 3)


def _circle(r, plane="xy", c=(0.0, 0.0, 0.0), n=40):
    t = np.linspace(0, TAU, n, endpoint=False)
    a, b, z = np.cos(t) * r, np.sin(t) * r, np.zeros_like(t)
    p = {"xy": np.stack([a, b, z], 1), "xz": np.stack([a, z, b], 1), "yz": np.stack([z, a, b], 1)}[plane]
    return _poly(p + np.array(c, dtype=np.float32), True)


def _box(sx, sy=None, sz=None):
    sy = sx if sy is None else sy
    sz = sx if sz is None else sz
    c = np.array([(x, y, z) for x in (-sx, sx) for y in (-sy, sy) for z in (-sz, sz)], dtype=np.float32)
    edges = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
    return np.array([c[i] for e in edges for i in e], dtype=np.float32)


def _sphere(r):
    return np.vstack([_circle(r, "xy"), _circle(r, "xz"), _circle(r, "yz")])


def _cylinder(s):
    ls = [_circle(s, "xy", (0, 0, s)), _circle(s, "xy", (0, 0, -s))]
    for x, y in ((s, 0), (-s, 0), (0, s), (0, -s)):
        ls.append(_poly([(x, y, -s), (x, y, s)]))
    return np.vstack(ls)


def _torus(T, meridians):
    ls = [_circle(1.0 + T, "xy"), _circle(max(1.0 - T, 0.001), "xy"),
          _circle(1.0, "xy", (0, 0, T)), _circle(1.0, "xy", (0, 0, -T))]
    u = np.linspace(0, TAU, 20, endpoint=False)
    for k in range(meridians):
        th = TAU * k / meridians
        rad = np.array([math.cos(th), math.sin(th), 0.0])
        pts = rad[None, :] * (1.0 + T * np.cos(u))[:, None] + np.array([0, 0, 1.0])[None, :] * (T * np.sin(u))[:, None]
        ls.append(_poly(pts, True))
    return np.vstack(ls)


def field_lines(shape, falloff, tube):
    """-> (outer, inner) arrays of line-segment end points in the field's local space."""
    inner_s = max(1.0 - falloff, 0.0)
    show_inner = falloff > 0.01
    if shape in (0, 8):
        return _sphere(1.0), (_sphere(inner_s) if show_inner and inner_s > 0.01 else None)
    if shape == 1:
        return _box(1.0), (_box(inner_s) if show_inner and inner_s > 0.01 else None)
    if shape == 2:
        return _cylinder(1.0), (_cylinder(inner_s) if show_inner and inner_s > 0.01 else None)
    if shape == 3:  # linear: full strength up to z = 1 - falloff, zero at z = 1
        def plane(z):
            return _poly([(-1, -1, z), (1, -1, z), (1, 1, z), (-1, 1, z)], True)
        outer = [plane(1.0), plane(0.0)]
        outer += [_poly([(x, y, -1.0), (x, y, 1.0)]) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        outer += [_poly([(0, 0, -1.0), (0, 0, 1.0)]), _poly([(0, 0, 1.0), (0.12, 0, 0.8)]),
                  _poly([(0, 0, 1.0), (-0.12, 0, 0.8)])]
        return np.vstack(outer), (plane(inner_s) if show_inner else None)
    if shape == 4:  # radial: value follows the angle, 0 -> 1 counter-clockwise from +X
        arc_t = np.linspace(0, TAU * inner_s, 40)
        inner = _poly(np.stack([0.7 * np.cos(arc_t), 0.7 * np.sin(arc_t), np.zeros_like(arc_t)], 1)) \
            if show_inner and inner_s > 0.01 else None
        outer = [_circle(1.0, "xy"), _poly([(0, 0, 0), (1.0, 0, 0)]),
                 _poly([(1.0, 0, 0), (0.88, 0.1, 0)]), _poly([(1.0, 0, 0), (0.88, -0.1, 0)]),
                 _poly([(0, 0, 0), (math.cos(TAU * inner_s), math.sin(TAU * inner_s), 0)])]
        return np.vstack(outer), inner
    if shape == 7:
        tube = max(tube, 0.01)
        return _torus(tube, 12), (_torus(tube * inner_s, 6) if show_inner and inner_s > 0.01 else None)
    if shape == 9:  # shader: image projected on the XY plane
        outer = [_poly([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], True),
                 _poly([(-1, -1, 0), (1, 1, 0)]), _poly([(-1, 1, 0), (1, -1, 0)])]
        return np.vstack(outer), None
    # noise / random: unbounded in space, show a reference cube and axes
    axes = np.vstack([_poly([(-0.3, 0, 0), (0.3, 0, 0)]), _poly([(0, -0.3, 0), (0, 0.3, 0)]),
                      _poly([(0, 0, -0.3), (0, 0, 0.3)])])
    return _box(1.0), axes


# ---------------------------------------------------------------------------
# deformation preview (same maths as the node groups)
# ---------------------------------------------------------------------------
def deform_points(kind, L, strength, size, speed, noise_scale, seed, secs):
    x, y, z = L[:, 0], L[:, 1], L[:, 2]
    h = size * 0.5
    zc = np.clip(z, -h, h)
    if kind == "Bend":
        k = strength / size
        k = k if abs(k) > 1e-5 else 1e-5
        th = k * zc
        c, s = np.cos(th), np.sin(th)
        rem = z - zc
        return np.stack([x * c + (1 - c) / k + rem * s, y, (1.0 / k - x) * s + rem * c], 1)
    if kind == "Twist":
        a = strength * zc / size
        c, s = np.cos(a), np.sin(a)
        return np.stack([x * c - y * s, x * s + y * c, z], 1)
    if kind == "Taper":
        f = 1.0 - strength * (zc / size + 0.5)
        return np.stack([x * f, y * f, z], 1)
    if kind == "Bulge":
        f = 1.0 + strength * 0.5 * (np.cos(TAU * zc / size) + 1.0)
        return np.stack([x * f, y * f, z], 1)
    if kind == "Shear":
        return np.stack([x + strength * z, y, z], 1)
    if kind == "Squash":
        f = max(1.0 + strength, 0.01)
        g = 1.0 / math.sqrt(f)
        return np.stack([x * g, y * g, z * f], 1)
    if kind == "Wave":
        r = np.hypot(x, y)
        return np.stack([x, y, z + strength * np.sin(TAU * (r / size - secs * speed))], 1)
    if kind == "Displacer":  # preview uses Blender's noise (close to, not identical with, the node noise)
        from mathutils import Vector, noise
        off = np.array([noise.noise_vector(Vector(p * noise_scale + np.array([17.31, 5.77, 11.13]) * seed))
                        for p in L], dtype=np.float32) * 2.0 * strength
        return L + off
    if kind == "Spherify":
        n = np.linalg.norm(L, axis=1, keepdims=True)
        n[n < 1e-9] = 1.0
        f = min(max(strength, 0.0), 1.0)
        return L + (L / n * h - L) * f
    return L


def lattice_lines(kind, mod, secs):
    size = max(float(get_input(mod, "Size", 2.0)), 0.001)
    st = float(get_input(mod, "Strength", 0.0))
    speed = float(get_input(mod, "Speed", 0.5))
    ns = float(get_input(mod, "Noise Scale", 1.0))
    seed = float(get_input(mod, "Seed", 0))
    h = size * 0.5
    zs = np.linspace(-h, h, 28)
    undeformed, deformed = [], []

    def add(line_pts):
        pts = np.asarray(line_pts, dtype=np.float32)
        undeformed.append(_poly(pts))
        deformed.append(_poly(deform_points(kind, pts, st, size, speed, ns, seed, secs)))

    for x in (-1.0, 0.0, 1.0):
        for y in (-1.0, 0.0, 1.0):
            add(np.stack([np.full_like(zs, x), np.full_like(zs, y), zs], 1))
    side = np.linspace(-1.0, 1.0, 14)
    for zr in np.linspace(-h, h, 7):
        ring = np.vstack([
            np.stack([side, np.full_like(side, -1.0), np.full_like(side, zr)], 1),
            np.stack([np.full_like(side, 1.0), side, np.full_like(side, zr)], 1),
            np.stack([side[::-1], np.full_like(side, 1.0), np.full_like(side, zr)], 1),
            np.stack([np.full_like(side, -1.0), side[::-1], np.full_like(side, zr)], 1),
            np.array([[-1.0, -1.0, zr]]),
        ])
        add(ring)
    return np.vstack(undeformed), np.vstack(deformed)


# ---------------------------------------------------------------------------
# drawing
# ---------------------------------------------------------------------------
def _to_world(obj, pts):
    m = np.array(obj.matrix_world, dtype=np.float32)
    return pts @ m[:3, :3].T + m[:3, 3]


def _draw():
    global _broken, _shader, _count
    if _broken:
        return
    try:
        import gpu
        from gpu_extras.batch import batch_for_shader
        ctx = bpy.context
        if not getattr(ctx.window_manager, "w4d_show_overlay", True):
            return
        if len(bpy.data.objects) != _count:
            _rescan()
        if not _tracked:
            return
        if _shader is None:
            _shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        gpu.state.blend_set("ALPHA")
        gpu.state.depth_test_set("NONE")
        scene = ctx.scene
        secs = scene.frame_current / (scene.render.fps / scene.render.fps_base)
        missing = False

        def draw(obj, pts, color):
            batch = batch_for_shader(_shader, "LINES", {"pos": _to_world(obj, pts)})
            _shader.bind()
            _shader.uniform_float("color", color)
            batch.draw(_shader)

        for name in list(_tracked):
            obj = bpy.data.objects.get(name)
            if obj is None:
                missing = True
                continue
            try:
                if not obj.visible_get():
                    continue
            except (ReferenceError, RuntimeError):
                continue
            host = bpy.data.objects.get(obj.get("w4d_owner", ""))
            mod = host.modifiers.get(obj.get("w4d_mod", "")) if host else None
            a = 1.0 if obj.select_get() else 0.6
            if obj.get("w4d_role") == "morph":
                if getattr(obj, "w4d_show_path", False):
                    cams = morph.morph_cameras(obj)
                    if len(cams) >= 2:
                        locs = [tuple(c.matrix_world.translation) for c in cams]
                        pts = morph.path_points(obj.w4d_morph_mode, locs).astype(np.float32)
                        seg = np.stack([pts[:-1], pts[1:]], axis=1).reshape(-1, 3)
                        gpu.state.line_width_set(1.0)
                        batch = batch_for_shader(_shader, "LINES", {"pos": seg})
                        _shader.bind()
                        _shader.uniform_float("color", (1.0, 0.15, 0.15, 0.95))
                        batch.draw(_shader)
                continue
            if obj.get("w4d_role") == "field":
                n = int(obj.get("w4d_layer", 1))
                pre = f"F{n} "
                shape = int(get_input(mod, pre + "Shape", 0)) if mod else 0
                fo = float(get_input(mod, pre + "Falloff", 0.5)) if mod else 0.5
                tube = float(get_input(mod, pre + "Tube", 0.35)) if mod else 0.35
                if mod is not None and not get_input(mod, pre + "Use"):
                    a *= 0.35  # disabled layer
                outer, inner = field_lines(shape, fo, tube)
                r, g, b = palette.rgb("field")
                draw(obj, outer, (r, g, b, a))
                if inner is not None:
                    draw(obj, inner, (r, g, b, a * 0.45))
            elif obj.get("w4d_role") == "deformer" and mod is not None and mod.node_group is not None:
                kind = mod.node_group.get("w4d_name", "Bend")
                r, g, b = palette.rgb("deformer")
                if kind == "SplineWrap":  # the spline itself is the preview; show the mapped box only
                    draw(obj, _box(1.0, 1.0, max(float(get_input(mod, "Size", 2.0)), 0.001) * 0.5), (r, g, b, a * 0.6))
                    continue
                und, dfm = lattice_lines(kind, mod, secs)
                draw(obj, und, (r, g, b, a * 0.25))
                draw(obj, dfm, (r, g, b, a))
        if missing:
            _count = -1
        gpu.state.blend_set("NONE")
    except Exception:  # noqa: BLE001 - never spam the console, disable instead
        _broken = True
        print("[Wilma4D] viewport overlay disabled:\n" + traceback.format_exc())


def register():
    global _handle, _broken, _count
    _broken = False
    _count = -1
    bpy.types.WindowManager.w4d_show_overlay = bpy.props.BoolProperty(
        name="Show Field / Deformer shapes", default=True,
        description="Draw the real shape of Fields and a live deformation preview of Deformers")
    _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_VIEW")
    bpy.app.handlers.load_post.append(_on_load)


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    if hasattr(bpy.types.WindowManager, "w4d_show_overlay"):
        del bpy.types.WindowManager.w4d_show_overlay
