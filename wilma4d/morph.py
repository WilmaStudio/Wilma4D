"""Camera Morph: blend any number of cameras with Linear / Smooth / Very Smooth (B-spline) motion.

Everything is driven natively (drivers + constraints, no Python handler at playback):
  * location, lens, shift and focus distance are weighted sums of the source cameras,
  * rotation is a chain of Copy Rotation constraints with non-negative weights.
The weights come from a kernel of the animatable "Blend" value (0 = first camera ... n-1 = last).
"""
import math

import bpy
import numpy as np
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty)
from bpy.types import PropertyGroup

MODES = [
    ("LINEAR", "Linear", "Straight line between cameras"),
    ("SMOOTH", "Smooth", "Smooth curve that passes through every camera (Catmull-Rom)"),
    ("BSPLINE", "Very Smooth", "Very smooth B-spline: cameras pull the path, it does not touch the middle ones"),
]
PREFIX = "w4d_m_"


# ---------------------------------------------------------------------------
# maths (used for the driver expressions AND for the red path preview)
# ---------------------------------------------------------------------------
def virtual_indices(mode, n):
    if mode == "LINEAR":
        return list(range(0, n))
    if mode == "SMOOTH":
        return list(range(-1, n + 1))
    return list(range(-2, n + 2))


def kernel(mode, x):
    x = np.abs(x)
    if mode == "LINEAR":
        return np.maximum(0.0, 1.0 - x)
    a = np.minimum(x, 1.0)
    b = np.minimum(np.maximum(x, 1.0), 2.0)
    if mode == "SMOOTH":
        return 1.5 * a * a * a - 2.5 * a * a + 1 - 0.5 * b * b * b + 2.5 * b * b - 4 * b + 2
    return (4 - 6 * a * a + 3 * a * a * a) / 6 + (2 - b) ** 3 / 6 - 0.16666667


def to_param(mode, n, blend):
    blend = np.asarray(blend, dtype=np.float64)
    return blend * ((n + 1.0) / (n - 1.0)) - 1.0 if mode == "BSPLINE" else blend


def weights(mode, n, blends):
    """(len(blends), n) matrix of camera weights."""
    u = to_param(mode, n, blends)
    w = np.zeros((len(u), n))
    for v in virtual_indices(mode, n):
        w[:, min(max(v, 0), n - 1)] += kernel(mode, u - v)
    return w


def rot_weights(mode, n, blends):
    """Non-negative weights for the rotation constraint chain."""
    blends = np.asarray(blends, dtype=np.float64)
    if mode == "BSPLINE":
        return weights(mode, n, blends)
    hat = np.maximum(0.0, 1.0 - np.abs(blends[:, None] - np.arange(n)[None, :]))
    return hat * hat * (3.0 - 2.0 * hat) if mode == "SMOOTH" else hat


def vid(v):
    return v + 2


def build_plan(mode, n):
    """Ordered driver definitions for the helper properties.
    -> list of (prop name, expression, [(variable, source prop)]); source 'w4d_blend' is the user value."""
    plan = []
    blend = ("blend", "w4d_blend")
    for v in virtual_indices(mode, n):
        i = vid(v)
        if mode == "BSPLINE":
            x = f"abs(blend*{(n + 1.0) / (n - 1.0):.9f}-1-({v}))"
        else:
            x = f"abs(blend-({v}))"
        if mode == "LINEAR":
            plan.append((f"{PREFIX}k{i}", f"max(0,1-{x})", [blend]))
            continue
        plan.append((f"{PREFIX}a{i}", f"min({x},1)", [blend]))
        plan.append((f"{PREFIX}b{i}", f"min(max({x},1),2)", [blend]))
        av, bv = ("a", f"{PREFIX}a{i}"), ("b", f"{PREFIX}b{i}")
        if mode == "SMOOTH":
            expr = "1.5*a*a*a-2.5*a*a+1-0.5*b*b*b+2.5*b*b-4*b+2"
        else:
            expr = "(4-6*a*a+3*a*a*a)/6+(2-b)*(2-b)*(2-b)/6-0.16666667"
        plan.append((f"{PREFIX}k{i}", expr, [av, bv]))
    for k in range(n):
        vs = [v for v in virtual_indices(mode, n) if min(max(v, 0), n - 1) == k]
        names = [f"k{vid(v)}" for v in vs]
        plan.append((f"{PREFIX}w{k}", "+".join(names), [(nm, f"{PREFIX}{nm}") for nm in names]))
    for k in range(n):
        if mode == "BSPLINE":
            plan.append((f"{PREFIX}r{k}", "w", [("w", f"{PREFIX}w{k}")]))
        elif mode == "SMOOTH":
            t = f"max(0,1-abs(blend-{k}))"
            plan.append((f"{PREFIX}r{k}", f"({t})*({t})*(3-2*({t}))", [blend]))
        else:
            plan.append((f"{PREFIX}r{k}", "w", [("w", f"{PREFIX}w{k}")]))
    return plan


def eval_plan(mode, n, blend):
    """Evaluate the driver expressions in plain Python (used by the tests)."""
    env = {"w4d_blend": float(blend)}
    fn = {"abs": abs, "min": min, "max": max}
    for name, expr, vars_ in build_plan(mode, n):
        local = {v: env[src] for v, src in vars_}
        env[name] = float(eval(expr, {"__builtins__": {}, **fn}, local))  # noqa: S307 (own expressions)
    return np.array([env[f"{PREFIX}w{k}"] for k in range(n)]), np.array([env[f"{PREFIX}r{k}"] for k in range(n)])


def path_points(mode, locs, per_segment=24):
    """Sampled camera path (world space) for the red preview line."""
    n = len(locs)
    b = np.linspace(0.0, n - 1.0, per_segment * (n - 1) + 1)
    return weights(mode, n, b) @ np.asarray(locs, dtype=np.float64)


# ---------------------------------------------------------------------------
# data
# ---------------------------------------------------------------------------
class W4D_MorphItem(PropertyGroup):
    camera: PointerProperty(name="Camera", type=bpy.types.Object,
                            poll=lambda self, obj: obj.type == "CAMERA")


def _mode_update(self, context):
    rebuild(self)


def morph_cameras(obj):
    return [it.camera for it in obj.w4d_morph if it.camera is not None and it.camera.type == "CAMERA"]


# ---------------------------------------------------------------------------
# (re)build drivers + constraints of the morph camera
# ---------------------------------------------------------------------------
def _var(drv, name, id_type, idb, path, transform=None, space=None):
    v = drv.variables.new()
    v.name = name
    if transform:
        v.type = "TRANSFORMS"
        t = v.targets[0]
        t.id = idb
        t.transform_type = transform
        t.transform_space = space
    else:
        v.type = "SINGLE_PROP"
        t = v.targets[0]
        t.id_type = id_type
        t.id = idb
        t.data_path = path
    return v


def _driver(owner, path, expr, index=-1):
    fc = owner.driver_add(path, index) if index >= 0 else owner.driver_add(path)
    d = fc.driver
    d.type = "SCRIPTED"
    d.expression = expr
    return d


def _clear(obj):
    for c in list(obj.constraints):
        if c.name.startswith("W4D "):
            obj.constraints.remove(c)
    owners = [obj] + ([obj.data] if obj.data is not None else [])
    ours = ("location", "lens", "shift_x", "shift_y", "dof.focus_distance")
    for o in owners:
        ad = o.animation_data
        if ad is None:
            continue
        for fc in list(ad.drivers):
            if (fc.data_path.startswith('["' + PREFIX) or fc.data_path in ours
                    or fc.data_path.startswith('constraints["W4D ')):
                ad.drivers.remove(fc)
    for k in list(obj.keys()):
        if k.startswith(PREFIX):
            del obj[k]


def rebuild(obj):
    """Create all helper props, drivers and constraints from obj.w4d_morph (list) and obj.w4d_morph_mode."""
    if obj is None or obj.type != "CAMERA":
        return
    cams = morph_cameras(obj)
    _clear(obj)
    n = len(cams)
    obj["w4d_count"] = n
    if n >= 2:
        _build_blend(obj, cams, n)
    _build_target(obj)
    obj.update_tag()


def _build_target(obj):
    """Optional 'look at' target: Track To after the rotation chain, influence is animatable."""
    tgt = obj.w4d_morph_target
    if tgt is None or tgt == obj:
        return
    con = obj.constraints.new("TRACK_TO")
    con.name = "W4D Target"
    con.target = tgt
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"
    d = _driver(con, "influence", "t")
    _var(d, "t", "OBJECT", obj, "w4d_morph_target_influence")


def _build_blend(obj, cams, n):
    mode = obj.w4d_morph_mode
    plan = build_plan(mode, n)
    for name, _e, _v in plan:
        obj[name] = 0.0
    obj.id_properties_ui("w4d_blend").update(min=0.0, max=float(n - 1), soft_min=0.0, soft_max=float(n - 1))
    if obj["w4d_blend"] > n - 1:
        obj["w4d_blend"] = float(n - 1)
    for name, expr, vars_ in plan:
        d = _driver(obj, f'["{name}"]', expr)
        for vn, src in vars_:
            _var(d, vn, "OBJECT", obj, f'["{src}"]')
    # location: weighted sum of the cameras' world positions
    for axis, ch in enumerate(("LOC_X", "LOC_Y", "LOC_Z")):
        d = _driver(obj, "location", "+".join(f"p{k}*w{k}" for k in range(n)), axis)
        for k, c in enumerate(cams):
            _var(d, f"p{k}", "OBJECT", c, None, transform=ch, space="WORLD_SPACE")
            _var(d, f"w{k}", "OBJECT", obj, f'["{PREFIX}w{k}"]')
    # lens / shift / focus distance
    for path in ("lens", "shift_x", "shift_y", "dof.focus_distance"):
        d = _driver(obj.data, path, "+".join(f"v{k}*w{k}" for k in range(n)))
        for k, c in enumerate(cams):
            _var(d, f"v{k}", "CAMERA", c.data, path)
            _var(d, f"w{k}", "OBJECT", obj, f'["{PREFIX}w{k}"]')
    # rotation: chain of Copy Rotation constraints, influence_k = r_k / (r_0 + ... + r_k)
    for k, c in enumerate(cams):
        con = obj.constraints.new("COPY_ROTATION")
        con.name = f"W4D Rot {k + 1}"
        con.target = c
        if k > 0:
            names = [f"r{j}" for j in range(k + 1)]
            d = _driver(con, "influence", f"r{k}/max({'+'.join(names)},0.000001)")
            for j in range(k + 1):
                _var(d, f"r{j}", "OBJECT", obj, f'["{PREFIX}r{j}"]')


def register():
    bpy.utils.register_class(W4D_MorphItem)
    bpy.types.Object.w4d_morph = CollectionProperty(type=W4D_MorphItem)
    bpy.types.Object.w4d_morph_index = IntProperty(default=0)
    bpy.types.Object.w4d_morph_mode = EnumProperty(name="Motion", items=MODES, default="SMOOTH",
                                                   update=_mode_update)
    bpy.types.Object.w4d_morph_target = PointerProperty(
        name="Target", type=bpy.types.Object, update=_mode_update,
        description="Object the morph camera looks at (leave empty to use the cameras' own rotation)")
    bpy.types.Object.w4d_morph_target_influence = FloatProperty(
        name="Target Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR",
        description="0 = cameras' rotation, 1 = fully aimed at the target (can be animated)")
    bpy.types.Object.w4d_show_path = BoolProperty(
        name="Show Path", default=True, description="Draw the morphed camera path as a thin red line")


def unregister():
    for attr in ("w4d_morph", "w4d_morph_index", "w4d_morph_mode", "w4d_show_path", "w4d_morph_target",
                 "w4d_morph_target_influence"):
        if hasattr(bpy.types.Object, attr):
            delattr(bpy.types.Object, attr)
    bpy.utils.unregister_class(W4D_MorphItem)
