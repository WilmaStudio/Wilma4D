"""Geometry Nodes groups for Wilma4D.

Everything heavy runs inside Blender's C++ geometry nodes: clones are *instances*,
effectors/deformers are field based, and groups are only built the first time they are used.
"""
import math
from functools import partial

import bpy

from .nodeutil import Builder, nin, nout, add_in, add_out, start, finish
from .version import VERSION_STR

TAU = math.tau
GEO = "NodeSocketGeometry"

LAYERS = 8  # field layers per Effector / Deformer

# Inputs of one Field (shape) node group
FIELD_INPUTS = [
    ("Object", "NodeSocketObject", None, None, None),
    ("Shape", "NodeSocketInt", 0, 0, 9),
    ("Falloff", "NodeSocketFloatFactor", 0.5, 0.0, 1.0),
    ("Invert", "NodeSocketBool", False, None, None),
    ("Strength", "NodeSocketFloat", 1.0, 0.0, 10.0),
    ("Noise Scale", "NodeSocketFloat", 2.0, 0.01, 100.0),
    ("Seed", "NodeSocketInt", 0, 0, 100000),
    ("Tube", "NodeSocketFloat", 0.35, 0.01, 10.0),
    ("Audio Level", "NodeSocketFloat", 1.0, 0.0, 10.0),
    ("Image", "NodeSocketImage", None, None, None),
]
# Inputs of one layer of the field stack (Field inputs + layer controls)
LAYER_SPECS = [("Use", "NodeSocketBool", False, None, None)] + FIELD_INPUTS + [
    ("Blend", "NodeSocketInt", 0, 0, 6),
    ("Opacity", "NodeSocketFloatFactor", 1.0, 0.0, 1.0),
]
LAYER_INPUT_NAMES = [f"F{n} {suffix}" for n in range(1, LAYERS + 1) for suffix, *_ in LAYER_SPECS]
BLEND_MODES = ["Normal", "Add", "Subtract", "Multiply", "Min", "Max", "Difference"]

EFFECTOR_KINDS = ["Plain", "Random", "Step", "Delay", "Wave", "Target", "PushApart"]
DEFORMER_KINDS = ["Bend", "Twist", "Taper", "Bulge", "Shear", "Squash", "Wave", "Displacer", "Spherify"]


def _geo_io(ng):
    add_in(ng, "Geometry", GEO)
    add_out(ng, "Geometry", GEO)


def _field_inputs(ng):
    """The 8 field layers of an Effector / Deformer (grouped in interface panels where supported)."""
    for n in range(1, LAYERS + 1):
        panel = None
        try:
            panel = ng.interface.new_panel(f"Field Layer {n}", default_closed=True)
        except Exception:  # noqa: BLE001 - panels are cosmetic
            panel = None
        for suffix, st, d, mn, mx in LAYER_SPECS:
            add_in(ng, f"F{n} {suffix}", st, d, mn, mx, parent=panel)


# ---------------------------------------------------------------------------
# shared maths
# ---------------------------------------------------------------------------
def frame(b, obj_sock):
    """Local frame of a helper object, expressed in the modifier object's space."""
    info = b.n("GeometryNodeObjectInfo", transform_space="RELATIVE")
    b.put(nin(info, "Object"), obj_sock)
    loc = nout(info, "Location")
    rot = nout(info, "Rotation")
    scl = nout(info, "Scale")
    ssafe = b.vm("MAXIMUM", scl, (1e-4, 1e-4, 1e-4))
    valid = b.m("GREATER_THAN", b.vms("LENGTH", scl), 1e-6)

    def to_local(p):
        d = b.vm("SUBTRACT", p, loc)
        r = b.n("ShaderNodeVectorRotate", rotation_type="EULER_XYZ", invert=True)
        b.put(nin(r, "Vector"), d)
        b.put(nin(r, "Rotation"), rot)
        return b.vm("DIVIDE", nout(r, 0), ssafe)

    def from_local(v):
        s = b.vm("MULTIPLY", v, ssafe)
        r = b.n("ShaderNodeVectorRotate", rotation_type="EULER_XYZ", invert=False)
        b.put(nin(r, "Vector"), s)
        b.put(nin(r, "Rotation"), rot)
        return b.vm("ADD", nout(r, 0), loc)

    return {"to_local": to_local, "from_local": from_local, "valid": valid, "loc": loc}


def _stack_value(b, gi, stack_group):
    """Nested FieldStack node fed by this group's layer inputs -> float field 0..1."""
    fn = b.n("GeometryNodeGroup")
    fn.node_tree = stack_group
    for name in LAYER_INPUT_NAMES:
        b.put(fn.inputs[name], gi.outputs[name])
    return nout(fn, "Value")


# ---------------------------------------------------------------------------
# FIELD  (float field 0..1, shared by effectors and deformers)
# ---------------------------------------------------------------------------
def build_field():
    ng, b = start("Field", "field", "Field", "field", modifier=False)
    for name, st, d, mn, mx in FIELD_INPUTS:
        add_in(ng, name, st, d, mn, mx)
    add_out(ng, "Value", "NodeSocketFloat")
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]

    fr = frame(b, G("Object"))
    pos = nout(b.n("GeometryNodeInputPosition"), "Position")
    q = fr["to_local"](pos)
    qx, qy, qz = b.sep(q)
    ax, ay, az = (b.m("ABSOLUTE", v) for v in (qx, qy, qz))

    d_sphere = b.vms("LENGTH", q)
    d_box = b.m("MAXIMUM", b.m("MAXIMUM", ax, ay), az)
    d_cyl = b.m("MAXIMUM", b.vms("LENGTH", b.comb(qx, qy, 0.0)), az)
    d_lin = qz
    ang = b.m("ARCTAN2", qy, qx)
    d_rad = b.m("FRACT", b.m("ADD", b.m("DIVIDE", ang, TAU), 1.0))

    # Torus: distance to a ring of radius 1 in the XY plane, relative to the tube radius
    lxy = b.vms("LENGTH", b.comb(qx, qy, 0.0))
    d_tor = b.m("DIVIDE", b.vms("LENGTH", b.comb(b.m("SUBTRACT", lxy, 1.0), qz, 0.0)),
                b.m("MAXIMUM", G("Tube"), 0.01))

    shape = G("Shape")
    sel = [b.m("COMPARE", shape, float(k), 0.5) for k in range(10)]
    acc = None
    # 0 sphere, 1 box, 2 cylinder, 3 linear, 4 radial, 7 torus, 8 sound (spherical, scaled by audio)
    for k, d in ((0, d_sphere), (1, d_box), (2, d_cyl), (3, d_lin), (4, d_rad), (7, d_tor), (8, d_sphere)):
        acc = b.m("MULTIPLY_ADD", sel[k], d, acc if acc is not None else 0.0)

    falloff = b.m("MAXIMUM", G("Falloff"), 0.001)
    mr = b.n("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP", clamp=True)
    b.put(nin(mr, "Value"), acc)
    b.put(nin(mr, "From Min"), 1.0)
    b.put(nin(mr, "From Max"), b.m("SUBTRACT", 1.0, falloff))
    b.put(nin(mr, "To Min"), 0.0)
    b.put(nin(mr, "To Max"), 1.0)
    base = nout(mr, "Result")

    seed_off = b.vm("SCALE", (17.31, 5.77, 11.13), scale=G("Seed"))
    nz = b.n("ShaderNodeTexNoise", noise_dimensions="3D")
    b.put(nin(nz, "Vector"), b.vm("ADD", q, seed_off))
    b.put(nin(nz, "Scale"), G("Noise Scale"))
    v_noise = b.m("MULTIPLY_ADD", b.m("SUBTRACT", nout(nz, "Fac"), 0.5), 2.5, 0.5, clamp=True)

    rv = b.n("FunctionNodeRandomValue", data_type="FLOAT")
    b.put(nin(rv, "Seed"), G("Seed"))
    v_rand = nout(rv, "Value")

    # Shader: image luminance projected on the field's local XY plane (-1..1 -> 0..1)
    tile = b.m("MULTIPLY", G("Noise Scale"), 0.25)
    uv = b.vm("ADD", b.vm("SCALE", b.comb(qx, qy, 0.0), scale=tile), (0.5, 0.5, 0.0))
    it = b.n("GeometryNodeImageTexture")
    b.put(nin(it, "Image"), G("Image"))
    b.put(nin(it, "Vector"), uv)
    v_shader = b.m("ADD", nout(it, "Color"), 0.0, clamp=True)  # colour -> grey (implicit conversion)

    extra = b.m("ADD", b.m("ADD", sel[5], sel[6]), sel[9])
    v = b.m("MULTIPLY", base, b.m("SUBTRACT", 1.0, extra))
    v = b.m("MULTIPLY_ADD", v_noise, sel[5], v)
    v = b.m("MULTIPLY_ADD", v_rand, sel[6], v)
    v = b.m("MULTIPLY_ADD", v_shader, sel[9], v)
    # Sound: audio level scales the result (1.0 when nothing is baked)
    v = b.m("MULTIPLY", v, b.m("MULTIPLY_ADD", b.m("SUBTRACT", G("Audio Level"), 1.0), sel[8], 1.0))

    inv = G("Invert")
    k = b.m("SUBTRACT", 1.0, b.m("MULTIPLY", inv, 2.0))
    v = b.m("MULTIPLY_ADD", v, k, inv)
    v = b.m("MULTIPLY", v, G("Strength"))
    b.put(go.inputs["Value"], v)
    return finish(ng)


def _with_uv(b, grid, enable):
    """Store the grid's UV map ('UVMap', corner domain) when `enable` is on."""
    st = b.n("GeometryNodeStoreNamedAttribute", data_type="FLOAT2", domain="CORNER")
    b.put(nin(st, "Geometry"), nout(grid, "Mesh"))
    b.put(nin(st, "Name"), "UVMap")
    b.put(nin(st, "Value"), nout(grid, "UV Map"))
    sw = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sw, "Switch"), enable)
    b.put(nin(sw, "False"), nout(grid, "Mesh"))
    b.put(nin(sw, "True"), nout(st, "Geometry"))
    return nout(sw, "Output")


def _smooth(b, geo, enable):
    n = b.n("GeometryNodeSetShadeSmooth")
    b.put(nin(n, "Geometry"), geo)
    b.put(nin(n, "Shade Smooth"), enable)
    return nout(n, "Geometry")


# ---------------------------------------------------------------------------
# FIELD STACK  (layers with blend modes, like the Cinema 4D field list)
# ---------------------------------------------------------------------------
def build_fieldstack():
    field = ensure("Field")
    ng, b = start("FieldStack", "field", "FieldStack", "field", modifier=False)
    for n in range(1, LAYERS + 1):
        for suffix, st, d, mn, mx in LAYER_SPECS:
            add_in(ng, f"F{n} {suffix}", st, d, mn, mx)
    add_out(ng, "Value", "NodeSocketFloat")
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    acc = 0.0
    anyuse = 0.0
    for n in range(1, LAYERS + 1):
        use = G(f"F{n} Use")
        fn = b.n("GeometryNodeGroup")
        fn.node_tree = field
        for name, *_ in FIELD_INPUTS:
            b.put(fn.inputs[name], G(f"F{n} {name}"))
        v = nout(fn, "Value")
        blend = G(f"F{n} Blend")
        sel = [b.m("COMPARE", blend, float(k), 0.5) for k in range(7)]
        modes = [v, b.m("ADD", acc, v), b.m("SUBTRACT", acc, v), b.m("MULTIPLY", acc, v),
                 b.m("MINIMUM", acc, v), b.m("MAXIMUM", acc, v), b.m("ABSOLUTE", b.m("SUBTRACT", acc, v))]
        res = 0.0
        for s_k, m_k in zip(sel, modes):
            res = b.m("MULTIPLY_ADD", s_k, m_k, res)
        mixed = b.m("MULTIPLY_ADD", b.m("SUBTRACT", res, acc), G(f"F{n} Opacity"), acc, clamp=True)
        # lazy: a disabled layer never evaluates its field
        sw = b.n("GeometryNodeSwitch", input_type="FLOAT")
        b.put(nin(sw, "Switch"), use)
        b.put(nin(sw, "False"), acc)
        b.put(nin(sw, "True"), mixed)
        acc = nout(sw, "Output")
        anyuse = b.m("MAXIMUM", anyuse, use)
    out = b.m("MULTIPLY_ADD", b.m("SUBTRACT", acc, 1.0), anyuse, 1.0)  # no layer enabled -> 1
    b.put(go.inputs["Value"], out)
    return finish(ng)


# ---------------------------------------------------------------------------
# EFFECTORS  (operate on instances: scale -> rotate -> translate)
# ---------------------------------------------------------------------------
def build_effector(kind):
    stack = ensure("FieldStack")
    ng, b = start(f"Effector_{kind}", "effector", kind, "effector")
    _geo_io(ng)
    add_in(ng, "Strength", "NodeSocketFloat", 1.0, -10.0, 10.0)
    add_in(ng, "Position", "NodeSocketVectorTranslation", (0.0, 0.0, 0.0))
    if kind == "Target":
        add_in(ng, "Rotation", "NodeSocketVector", (0.0, 0.0, 0.0))
    else:
        add_in(ng, "Rotation", "NodeSocketVectorEuler", (0.0, 0.0, 0.0))
    add_in(ng, "Scale", "NodeSocketVector", (0.0, 0.0, 0.0))
    add_in(ng, "Uniform Scale", "NodeSocketBool", True)
    if kind == "Random":
        add_in(ng, "Seed", "NodeSocketInt", 0, 0, 100000)
    elif kind == "Delay":
        add_in(ng, "Start Frame", "NodeSocketFloat", 1.0)
        add_in(ng, "Delay", "NodeSocketFloat", 1.0, 0.0, 1000.0)
        add_in(ng, "Duration", "NodeSocketFloat", 20.0, 1.0, 10000.0)
    elif kind == "Wave":
        add_in(ng, "Wavelength", "NodeSocketFloatDistance", 4.0, 0.01, 1000.0)
        add_in(ng, "Speed", "NodeSocketFloat", 0.5)
        add_in(ng, "Direction", "NodeSocketVector", (1.0, 0.0, 0.0))
    elif kind == "Target":
        add_in(ng, "Target Object", "NodeSocketObject")
    elif kind == "PushApart":
        add_in(ng, "Radius", "NodeSocketFloatDistance", 1.0, 0.0, 10000.0)
        add_in(ng, "Axis Mask", "NodeSocketVector", (1.0, 1.0, 1.0))
        add_in(ng, "Seed", "NodeSocketInt", 0, 0, 100000)
    _field_inputs(ng)

    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    P, R, S = G("Position"), G("Rotation"), G("Scale")

    wf = b.m("MULTIPLY", _stack_value(b, gi, stack), G("Strength"))
    idx = nout(b.n("GeometryNodeInputIndex"), "Index")
    pos = nout(b.n("GeometryNodeInputPosition"), "Position")

    def by(vec, f):
        return b.vm("SCALE", vec, scale=f)

    if kind == "Random":
        def rvec(add):
            rv = b.n("FunctionNodeRandomValue", data_type="FLOAT_VECTOR")
            b.put(nin(rv, "Min"), (-1.0, -1.0, -1.0))
            b.put(nin(rv, "Max"), (1.0, 1.0, 1.0))
            b.put(nin(rv, "Seed"), b.m("ADD", G("Seed"), float(add)))
            return nout(rv, "Value")
        pos_o = by(b.vm("MULTIPLY", P, rvec(0)), wf)
        rot_o = by(b.vm("MULTIPLY", R, rvec(1)), wf)
        sc_o = by(b.vm("MULTIPLY", S, rvec(2)), wf)
    elif kind == "Target":
        tinfo = b.n("GeometryNodeObjectInfo", transform_space="RELATIVE")
        b.put(nin(tinfo, "Object"), G("Target Object"))
        tloc = nout(tinfo, "Location")
        ok = b.m("GREATER_THAN", b.vms("LENGTH", nout(tinfo, "Scale")), 1e-6)
        wt = b.m("MULTIPLY", wf, ok)
        d = b.vm("SUBTRACT", tloc, pos)
        dx, dy, dz = b.sep(d)
        yaw = b.m("ARCTAN2", dy, dx)
        hyp = b.m("SQRT", b.m("ADD", b.m("MULTIPLY", dx, dx), b.m("MULTIPLY", dy, dy)))
        pitch = b.m("MULTIPLY", b.m("ARCTAN2", dz, hyp), -1.0)
        eul = b.comb(0.0, pitch, yaw)
        pos_o = b.vm("MULTIPLY", by(d, wt), P)
        rot_o = b.vm("MULTIPLY", by(eul, wt), R)
        sc_o = by(S, wt)
    elif kind == "PushApart":
        # Instances -> point cloud, split in two random groups; every instance is pushed away from
        # its nearest neighbour of the *other* group (stack two with different seeds for full cover).
        ds = b.n("GeometryNodeAttributeDomainSize", component="INSTANCES")
        b.put(nin(ds, "Geometry"), G("Geometry"))
        smp = b.n("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="INSTANCE")
        b.put(nin(smp, "Geometry"), G("Geometry"))
        b.put(nin(smp, "Value"), pos)
        b.put(nin(smp, "Index"), idx)
        cloud = b.n("GeometryNodePoints")
        b.put(nin(cloud, "Count"), nout(ds, "Instance Count"))
        b.put(nin(cloud, "Position"), nout(smp, "Value"))
        rv = b.n("FunctionNodeRandomValue", data_type="FLOAT")
        b.put(nin(rv, "Seed"), G("Seed"))
        bit = b.m("GREATER_THAN", nout(rv, "Value"), 0.5)

        def half(selection):
            dg = b.n("GeometryNodeDeleteGeometry", domain="POINT")
            b.put(nin(dg, "Geometry"), nout(cloud, "Points"))
            b.put(nin(dg, "Selection"), selection)
            return nout(dg, "Geometry")

        def neighbour(cl):
            sn = b.n("GeometryNodeSampleNearest", domain="POINT")
            b.put(nin(sn, "Geometry"), cl)
            si = b.n("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="POINT")
            b.put(nin(si, "Geometry"), cl)
            b.put(nin(si, "Value"), nout(b.n("GeometryNodeInputPosition"), "Position"))
            b.put(nin(si, "Index"), nout(sn, "Index"))
            return nout(si, "Value")

        nb_bit0 = neighbour(half(bit))                         # cloud holding group 0
        nb_bit1 = neighbour(half(b.m("SUBTRACT", 1.0, bit)))   # cloud holding group 1
        nbr = b.vlerp(nb_bit1, nb_bit0, bit)                   # group1 instances query group0
        away = b.vm("SUBTRACT", pos, nbr)
        dist = b.vms("LENGTH", away)
        amount = b.m("MULTIPLY", b.m("MAXIMUM", b.m("SUBTRACT", G("Radius"), dist), 0.0), 0.5)
        push = b.vm("MULTIPLY", by(b.vm("NORMALIZE", away), b.m("MULTIPLY", amount, wf)), G("Axis Mask"))
        pos_o = b.vm("ADD", push, by(P, wf))
        rot_o, sc_o = by(R, wf), by(S, wf)
    else:
        if kind == "Plain":
            f = wf
        elif kind == "Step":
            ds = b.n("GeometryNodeAttributeDomainSize", component="INSTANCES")
            b.put(nin(ds, "Geometry"), G("Geometry"))
            cnt = nout(ds, "Instance Count")
            r = b.m("DIVIDE", idx, b.m("MAXIMUM", b.m("SUBTRACT", cnt, 1.0), 1.0))
            f = b.m("MULTIPLY", r, wf)
        elif kind == "Delay":
            st = b.n("GeometryNodeInputSceneTime")
            frm = nout(st, "Frame")
            t = b.m("SUBTRACT", b.m("SUBTRACT", frm, G("Start Frame")), b.m("MULTIPLY", idx, G("Delay")))
            u = b.m("DIVIDE", t, G("Duration"), clamp=True)
            ease = b.m("MULTIPLY", b.m("MULTIPLY", u, u), b.m("SUBTRACT", 3.0, b.m("MULTIPLY", u, 2.0)))
            f = b.m("MULTIPLY", ease, wf)
        elif kind == "Wave":
            st = b.n("GeometryNodeInputSceneTime")
            secs = nout(st, "Seconds")
            dirn = b.vm("NORMALIZE", G("Direction"))
            dot = b.vms("DOT_PRODUCT", pos, dirn)
            ph = b.m("SUBTRACT", b.m("DIVIDE", dot, G("Wavelength")), b.m("MULTIPLY", secs, G("Speed")))
            f = b.m("MULTIPLY", b.m("SINE", b.m("MULTIPLY", ph, TAU)), wf)
        else:
            raise ValueError(kind)
        pos_o, rot_o, sc_o = by(P, f), by(R, f), by(S, f)

    sx = b.sep(sc_o)[0]
    sc_o = b.vlerp(sc_o, b.comb(sx, sx, sx), G("Uniform Scale"))
    sc_final = b.vm("ADD", sc_o, (1.0, 1.0, 1.0))

    n_sc = b.n("GeometryNodeScaleInstances")
    b.put(nin(n_sc, "Instances"), G("Geometry"))
    b.put(nin(n_sc, "Scale"), sc_final)
    b.put(nin(n_sc, "Local Space"), True)

    n_rt = b.n("GeometryNodeRotateInstances")
    b.put(nin(n_rt, "Instances"), nout(n_sc, "Instances"))
    b.put(nin(n_rt, "Rotation"), rot_o)
    b.put(nin(n_rt, "Local Space"), True)

    n_tr = b.n("GeometryNodeTranslateInstances")
    b.put(nin(n_tr, "Instances"), nout(n_rt, "Instances"))
    b.put(nin(n_tr, "Translation"), pos_o)
    b.put(nin(n_tr, "Local Space"), False)

    b.put(go.inputs["Geometry"], nout(n_tr, "Instances"))
    return finish(ng)


# ---------------------------------------------------------------------------
# CLONER
# ---------------------------------------------------------------------------
def build_cloner():
    ng, b = start("Cloner", "cloner", "Cloner", "cloner")
    _geo_io(ng)
    add_in(ng, "Mode", "NodeSocketInt", 0, 0, 7)
    add_in(ng, "Source Object", "NodeSocketObject")
    add_in(ng, "Source Collection", "NodeSocketCollection")
    add_in(ng, "Random Pick", "NodeSocketBool", False)
    add_in(ng, "Seed", "NodeSocketInt", 0, 0, 100000)
    add_in(ng, "Target Object", "NodeSocketObject")
    add_in(ng, "Count", "NodeSocketInt", 10, 1, 1000000)
    add_in(ng, "Count X", "NodeSocketInt", 5, 1, 2000)
    add_in(ng, "Count Y", "NodeSocketInt", 5, 1, 2000)
    add_in(ng, "Count Z", "NodeSocketInt", 1, 1, 2000)
    add_in(ng, "Offset", "NodeSocketVectorTranslation", (2.0, 0.0, 0.0))
    add_in(ng, "Spacing", "NodeSocketVectorTranslation", (2.0, 2.0, 2.0))
    add_in(ng, "Radius", "NodeSocketFloatDistance", 3.0, 0.0, 10000.0)
    add_in(ng, "Density", "NodeSocketFloat", 10.0, 0.0, 100000.0)
    add_in(ng, "Resolution", "NodeSocketInt", 64, 8, 512)
    add_in(ng, "Center", "NodeSocketBool", True)
    add_in(ng, "Align", "NodeSocketBool", True)
    add_in(ng, "Instance Scale", "NodeSocketFloat", 1.0, 0.0, 1000.0)

    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    mode = G("Mode")
    idx = lambda: nout(b.n("GeometryNodeInputIndex"), "Index")

    def to_points(mesh):
        n = b.n("GeometryNodeMeshToPoints", mode="VERTICES")
        b.put(nin(n, "Mesh"), mesh)
        return nout(n, "Points")

    def store_rot(geo, vec):
        s = b.n("GeometryNodeStoreNamedAttribute", data_type="FLOAT_VECTOR", domain="POINT")
        b.put(nin(s, "Geometry"), geo)
        b.put(nin(s, "Name"), "w4d_rot")
        b.put(nin(s, "Value"), vec)
        return nout(s, "Geometry")

    def target_geo():
        oi = b.n("GeometryNodeObjectInfo", transform_space="RELATIVE")
        b.put(nin(oi, "Object"), G("Target Object"))
        return nout(oi, "Geometry")

    # 0 Linear
    ml = b.n("GeometryNodeMeshLine", mode="OFFSET", count_mode="TOTAL")
    b.put(nin(ml, "Count"), G("Count"))
    b.put(nin(ml, "Offset"), G("Offset"))
    half = b.m("MULTIPLY", b.m("MULTIPLY", b.m("SUBTRACT", G("Count"), 1.0), -0.5), G("Center"))
    b.put(nin(ml, "Start Location"), b.vm("SCALE", G("Offset"), scale=half))
    p_lin = to_points(nout(ml, "Mesh"))

    # 1 Radial
    mc = b.n("GeometryNodeMeshCircle", fill_type="NONE")
    b.put(nin(mc, "Vertices"), G("Count"))
    b.put(nin(mc, "Radius"), G("Radius"))
    ang = b.m("MULTIPLY", b.m("DIVIDE", idx(), b.m("MAXIMUM", G("Count"), 1.0)), TAU)
    p_rad = store_rot(to_points(nout(mc, "Mesh")), b.comb(0.0, 0.0, ang))

    # 2 Grid / 3 Honeycomb
    nx, ny, nz = G("Count X"), G("Count Y"), G("Count Z")
    total = b.m("MAXIMUM", b.m("MULTIPLY", b.m("MULTIPLY", nx, ny), nz), 1.0)
    ml2 = b.n("GeometryNodeMeshLine", mode="OFFSET", count_mode="TOTAL")
    b.put(nin(ml2, "Count"), total)
    b.put(nin(ml2, "Offset"), (1.0, 0.0, 0.0))
    pts = to_points(nout(ml2, "Mesh"))
    honey = b.m("COMPARE", mode, 3.0, 0.5)
    i = idx()
    ix = b.m("FLOORED_MODULO", i, nx)
    iy = b.m("FLOORED_MODULO", b.m("FLOOR", b.m("DIVIDE", i, nx)), ny)
    iz = b.m("FLOOR", b.m("DIVIDE", i, b.m("MULTIPLY", nx, ny)))
    odd = b.m("FLOORED_MODULO", iy, 2.0)
    yf = b.m("SUBTRACT", 1.0, b.m("MULTIPLY", honey, 0.1339746))
    gx = b.m("ADD", ix, b.m("MULTIPLY", b.m("MULTIPLY", odd, 0.5), honey))
    gy = b.m("MULTIPLY", iy, yf)
    raw = b.comb(gx, gy, iz)
    size = b.comb(
        b.m("ADD", b.m("MULTIPLY", b.m("SUBTRACT", nx, 1.0), 0.5), b.m("MULTIPLY", honey, 0.25)),
        b.m("MULTIPLY", b.m("MULTIPLY", b.m("SUBTRACT", ny, 1.0), 0.5), yf),
        b.m("MULTIPLY", b.m("SUBTRACT", nz, 1.0), 0.5),
    )
    centered = b.vm("SUBTRACT", raw, b.vm("SCALE", size, scale=G("Center")))
    sp = b.n("GeometryNodeSetPosition")
    b.put(nin(sp, "Geometry"), pts)
    b.put(nin(sp, "Position"), b.vm("MULTIPLY", centered, G("Spacing")))
    p_grid = nout(sp, "Geometry")

    # 4 Object (vertices of target)
    p_obj = to_points(target_geo())

    # 5 Curve
    cp = b.n("GeometryNodeCurveToPoints", mode="COUNT")
    b.put(nin(cp, "Curve"), target_geo())
    b.put(nin(cp, "Count"), G("Count"))
    tx, ty, tz = b.sep(nout(cp, "Tangent"))
    yaw = b.m("ARCTAN2", ty, tx)
    hyp = b.m("SQRT", b.m("ADD", b.m("MULTIPLY", tx, tx), b.m("MULTIPLY", ty, ty)))
    pitch = b.m("MULTIPLY", b.m("ARCTAN2", tz, hyp), -1.0)
    p_cur = store_rot(nout(cp, "Points"), b.comb(0.0, pitch, yaw))

    # 6 Surface
    dp = b.n("GeometryNodeDistributePointsOnFaces", distribute_method="RANDOM")
    b.put(nin(dp, "Mesh"), target_geo())
    b.put(nin(dp, "Density"), G("Density"))
    b.put(nin(dp, "Seed"), G("Seed"))
    nrx, nry, nrz = b.sep(nout(dp, "Normal"))
    tilt = b.m("ARCCOSINE", b.m("MAXIMUM", b.m("MINIMUM", nrz, 1.0), -1.0))
    p_sur = store_rot(nout(dp, "Points"), b.comb(0.0, tilt, b.m("ARCTAN2", nry, nrx)))

    # 7 Volume
    mv = b.n("GeometryNodeMeshToVolume", resolution_mode="VOXEL_AMOUNT")  # property or menu socket, depending on version
    b.put(nin(mv, "Mesh"), target_geo())
    b.put(nin(mv, "Voxel Amount"), G("Resolution"))
    b.put(nin(mv, "Voxel Size"), 0.1)
    b.put(nin(mv, "Density"), 1.0)
    b.put(nin(mv, "Interior Band Width"), 1000.0)
    dv = b.n("GeometryNodeDistributePointsInVolume", mode="DENSITY_RANDOM")
    b.put(nin(dv, "Volume"), nout(mv, "Volume"))
    b.put(nin(dv, "Density"), G("Density"))
    b.put(nin(dv, "Seed"), G("Seed"))
    p_vol = nout(dv, "Points")

    # lazy mode selection (only the active branch is evaluated)
    branches = [p_lin, p_rad, p_grid, p_grid, p_obj, p_cur, p_sur, p_vol]
    sw = branches[7]
    for k in range(6, -1, -1):
        c = b.n("FunctionNodeCompare", data_type="INT", operation="EQUAL")
        b.put(nin(c, "A"), mode)
        b.put(nin(c, "B"), k)
        s = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
        b.put(nin(s, "Switch"), nout(c, "Result"))
        b.put(nin(s, "False"), sw)
        b.put(nin(s, "True"), branches[k])
        sw = nout(s, "Output")

    # what gets cloned
    o_src = b.n("GeometryNodeObjectInfo", transform_space="ORIGINAL")
    b.put(nin(o_src, "Object"), G("Source Object"))
    b.put(nin(o_src, "As Instance"), True)
    c_src = b.n("GeometryNodeCollectionInfo", transform_space="ORIGINAL")
    b.put(nin(c_src, "Collection"), G("Source Collection"))
    b.put(nin(c_src, "Separate Children"), True)
    b.put(nin(c_src, "Reset Children"), True)
    jn = b.n("GeometryNodeJoinGeometry")
    b.put(jn.inputs[0], nout(o_src, "Geometry"))
    b.put(jn.inputs[0], nout(c_src, "Instances"))
    ds = b.n("GeometryNodeAttributeDomainSize", component="INSTANCES")
    b.put(nin(ds, "Geometry"), nout(jn, "Geometry"))
    cnt = b.m("MAXIMUM", nout(ds, "Instance Count"), 1.0)
    cyc = b.m("FLOORED_MODULO", idx(), cnt)
    rnd = b.n("FunctionNodeRandomValue", data_type="INT")
    b.put(nin(rnd, "Min"), 0)
    b.put(nin(rnd, "Max"), b.m("SUBTRACT", cnt, 1.0))
    b.put(nin(rnd, "Seed"), G("Seed"))
    pick = b.m("MULTIPLY_ADD", b.m("SUBTRACT", nout(rnd, "Value"), cyc), G("Random Pick"), cyc)

    rot_attr = b.n("GeometryNodeInputNamedAttribute", data_type="FLOAT_VECTOR")
    b.put(nin(rot_attr, "Name"), "w4d_rot")
    rot = b.vm("SCALE", nout(rot_attr, "Attribute"), scale=G("Align"))
    sc = G("Instance Scale")

    iop = b.n("GeometryNodeInstanceOnPoints")
    b.put(nin(iop, "Points"), sw)
    b.put(nin(iop, "Instance"), nout(jn, "Geometry"))
    b.put(nin(iop, "Pick Instance"), True)
    b.put(nin(iop, "Instance Index"), pick)
    b.put(nin(iop, "Rotation"), rot)
    b.put(nin(iop, "Scale"), b.comb(sc, sc, sc))
    b.put(go.inputs["Geometry"], nout(iop, "Instances"))
    return finish(ng)


def build_realize():
    ng, b = start("Realize", "realize", "Realize", "cloner")
    _geo_io(ng)
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    r = b.n("GeometryNodeRealizeInstances")
    b.put(nin(r, "Geometry"), gi.outputs["Geometry"])
    b.put(go.inputs["Geometry"], nout(r, "Geometry"))
    return finish(ng)


# ---------------------------------------------------------------------------
# DEFORMERS  (Set Position in the local frame of an Empty, masked by Field + Weight Map)
# ---------------------------------------------------------------------------
_DEF_STRENGTH = {
    "Bend": ("NodeSocketFloatAngle", math.radians(90.0)),
    "Twist": ("NodeSocketFloatAngle", math.radians(90.0)),
    "Taper": ("NodeSocketFloat", 0.5),
    "Bulge": ("NodeSocketFloat", 0.5),
    "Shear": ("NodeSocketFloat", 0.5),
    "Squash": ("NodeSocketFloat", 0.5),
    "Wave": ("NodeSocketFloat", 0.25),
    "Displacer": ("NodeSocketFloat", 0.3),
    "Spherify": ("NodeSocketFloatFactor", 1.0),
}


def build_deformer(kind):
    stack = ensure("FieldStack")
    ng, b = start(f"Deformer_{kind}", "deformer", kind, "deformer")
    _geo_io(ng)
    add_in(ng, "Deformer Object", "NodeSocketObject")
    st_type, st_def = _DEF_STRENGTH[kind]
    add_in(ng, "Strength", st_type, st_def)
    add_in(ng, "Size", "NodeSocketFloatDistance", 2.0, 0.001, 100000.0)
    if kind == "Wave":
        add_in(ng, "Speed", "NodeSocketFloat", 0.5)
    if kind == "Displacer":
        add_in(ng, "Noise Scale", "NodeSocketFloat", 1.0, 0.01, 100.0)
        add_in(ng, "Seed", "NodeSocketInt", 0, 0, 100000)
    add_in(ng, "Weight Map", "NodeSocketString", "")
    _field_inputs(ng)

    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    fr = frame(b, G("Deformer Object"))
    pos = nout(b.n("GeometryNodeInputPosition"), "Position")
    L = fr["to_local"](pos)
    x, y, z = b.sep(L)
    size, st = G("Size"), G("Strength")
    h = b.m("MULTIPLY", size, 0.5)
    zc = b.m("MINIMUM", b.m("MAXIMUM", z, b.m("MULTIPLY", h, -1.0)), h)

    if kind == "Bend":
        k = b.m("DIVIDE", st, size)
        fix = b.m("MULTIPLY", b.m("SUBTRACT", 1.0, b.m("ABSOLUTE", b.m("SIGN", k))), 1e-5)
        kk = b.m("ADD", k, fix)
        th = b.m("MULTIPLY", kk, zc)
        c, s = b.m("COSINE", th), b.m("SINE", th)
        rem = b.m("SUBTRACT", z, zc)
        x2 = b.m("ADD", b.m("ADD", b.m("MULTIPLY", x, c), b.m("DIVIDE", b.m("SUBTRACT", 1.0, c), kk)),
                 b.m("MULTIPLY", rem, s))
        z2 = b.m("ADD", b.m("MULTIPLY", b.m("SUBTRACT", b.m("DIVIDE", 1.0, kk), x), s), b.m("MULTIPLY", rem, c))
        Lnew = b.comb(x2, y, z2)
    elif kind == "Twist":
        a = b.m("MULTIPLY", st, b.m("DIVIDE", zc, size))
        c, s = b.m("COSINE", a), b.m("SINE", a)
        x2 = b.m("SUBTRACT", b.m("MULTIPLY", x, c), b.m("MULTIPLY", y, s))
        y2 = b.m("ADD", b.m("MULTIPLY", x, s), b.m("MULTIPLY", y, c))
        Lnew = b.comb(x2, y2, z)
    elif kind == "Taper":
        t = b.m("ADD", b.m("DIVIDE", zc, size), 0.5)
        f = b.m("SUBTRACT", 1.0, b.m("MULTIPLY", st, t))
        Lnew = b.comb(b.m("MULTIPLY", x, f), b.m("MULTIPLY", y, f), z)
    elif kind == "Bulge":
        u = b.m("DIVIDE", zc, size)
        halfc = b.m("MULTIPLY", b.m("ADD", b.m("COSINE", b.m("MULTIPLY", u, TAU)), 1.0), 0.5)
        f = b.m("MULTIPLY_ADD", st, halfc, 1.0)
        Lnew = b.comb(b.m("MULTIPLY", x, f), b.m("MULTIPLY", y, f), z)
    elif kind == "Shear":
        Lnew = b.comb(b.m("MULTIPLY_ADD", st, z, x), y, z)
    elif kind == "Squash":
        f = b.m("MAXIMUM", b.m("ADD", st, 1.0), 0.01)
        g = b.m("DIVIDE", 1.0, b.m("SQRT", f))
        Lnew = b.comb(b.m("MULTIPLY", x, g), b.m("MULTIPLY", y, g), b.m("MULTIPLY", z, f))
    elif kind == "Wave":
        secs = nout(b.n("GeometryNodeInputSceneTime"), "Seconds")
        r = b.vms("LENGTH", b.comb(x, y, 0.0))
        ph = b.m("SUBTRACT", b.m("DIVIDE", r, size), b.m("MULTIPLY", secs, G("Speed")))
        Lnew = b.comb(x, y, b.m("ADD", z, b.m("MULTIPLY", st, b.m("SINE", b.m("MULTIPLY", ph, TAU)))))
    elif kind == "Displacer":
        seed_off = b.vm("SCALE", (17.31, 5.77, 11.13), scale=G("Seed"))
        nz = b.n("ShaderNodeTexNoise", noise_dimensions="3D")
        b.put(nin(nz, "Vector"), b.vm("ADD", L, seed_off))
        b.put(nin(nz, "Scale"), G("Noise Scale"))
        off = b.vm("SCALE", b.vm("SUBTRACT", nout(nz, "Color"), (0.5, 0.5, 0.5)), scale=b.m("MULTIPLY", st, 2.0))
        Lnew = b.vm("ADD", L, off)
    elif kind == "Spherify":
        target = b.vm("SCALE", b.vm("NORMALIZE", L), scale=h)
        Lnew = b.vlerp(L, target, b.m("MINIMUM", b.m("MAXIMUM", st, 0.0), 1.0))
    else:
        raise ValueError(kind)

    world = fr["from_local"](Lnew)

    attr = b.n("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    b.put(nin(attr, "Name"), G("Weight Map"))
    has = b.n("FunctionNodeCompare", data_type="STRING", operation="NOT_EQUAL")
    b.put(nin(has, "A"), G("Weight Map"))
    b.put(nin(has, "B"), "")
    wmap = b.m("MULTIPLY_ADD", b.m("SUBTRACT", nout(attr, "Attribute"), 1.0), nout(has, "Result"), 1.0)
    w = b.m("MULTIPLY", b.m("MULTIPLY", _stack_value(b, gi, stack), wmap), fr["valid"])

    sp = b.n("GeometryNodeSetPosition")
    b.put(nin(sp, "Geometry"), G("Geometry"))
    b.put(nin(sp, "Position"), b.vlerp(pos, world, w))
    b.put(go.inputs["Geometry"], nout(sp, "Geometry"))
    return finish(ng)


def build_splinewrap():
    """Cinema 4D Spline Wrap: bend a mesh along a spline (Axis, Size, Offset, Start/End, Strength, Scale,
    Banking, Tangential, Loop, Fit Spline)."""
    stack = ensure("FieldStack")
    ng, b = start("Deformer_SplineWrap", "deformer", "SplineWrap", "deformer")
    _geo_io(ng)
    add_in(ng, "Deformer Object", "NodeSocketObject")
    add_in(ng, "Spline Object", "NodeSocketObject")
    add_in(ng, "Axis", "NodeSocketInt", 2, 0, 2, desc="Axis of the object that runs along the spline")
    add_in(ng, "Size", "NodeSocketFloatDistance", 2.0, 0.001, 100000.0, desc="Length of the object that maps to the whole spline")
    add_in(ng, "Fit Spline", "NodeSocketBool", False,
           desc="Stretch the object over the whole spline (uses the mesh bounds, ignores the Empty)")
    add_in(ng, "Offset", "NodeSocketFloat", 0.0, -1000.0, 1000.0, desc="Slide the object along the spline (animate)")
    add_in(ng, "Start", "NodeSocketFloatFactor", 0.0, 0.0, 1.0)
    add_in(ng, "End", "NodeSocketFloatFactor", 1.0, 0.0, 1.0)
    add_in(ng, "Strength", "NodeSocketFloatFactor", 1.0, 0.0, 1.0)
    add_in(ng, "Scale", "NodeSocketFloat", 1.0, 0.0, 1000.0, desc="Cross-section scale")
    add_in(ng, "Banking", "NodeSocketFloatAngle", 0.0, -TAU * 20.0, TAU * 20.0, desc="Roll around the spline")
    add_in(ng, "Tangential", "NodeSocketBool", True, desc="Orient the object along the spline")
    add_in(ng, "Loop", "NodeSocketBool", False, desc="Wrap around when the object leaves the spline (closed splines)")
    add_in(ng, "Weight Map", "NodeSocketString", "")
    _field_inputs(ng)

    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    fr = frame(b, G("Deformer Object"))
    pos = nout(b.n("GeometryNodeInputPosition"), "Position")
    L = fr["to_local"](pos)
    fit = G("Fit Spline")

    bb = b.n("GeometryNodeBoundBox")
    b.put(nin(bb, "Geometry"), G("Geometry"))
    axis = G("Axis")
    c0, c1, c2 = (b.m("COMPARE", axis, float(k), 0.5) for k in range(3))
    ax, nx, ny = b.comb(c0, c1, c2), b.comb(c2, c0, c1), b.comb(c1, c2, c0)
    V = b.vlerp(L, pos, fit)                       # coordinates used: local frame, or raw mesh when fitting
    along = b.vms("DOT_PRODUCT", V, ax)
    lo = b.vms("DOT_PRODUCT", nout(bb, "Min"), ax)
    extent = b.m("MAXIMUM", b.m("SUBTRACT", b.vms("DOT_PRODUCT", nout(bb, "Max"), ax), lo), 1e-6)
    u_free = b.m("ADD", b.m("DIVIDE", along, b.m("MAXIMUM", G("Size"), 0.001)), 0.5)
    u_fit = b.m("DIVIDE", b.m("SUBTRACT", along, lo), extent)
    u0 = b.lerp(u_free, u_fit, fit)
    u = b.m("ADD", b.m("MULTIPLY_ADD", b.m("SUBTRACT", G("End"), G("Start")), u0, G("Start")), G("Offset"))
    uc = b.m("MINIMUM", b.m("MAXIMUM", u, 0.0), 1.0)
    loop = G("Loop")
    ue = b.lerp(uc, b.m("FRACT", u), loop)

    sp_info = b.n("GeometryNodeObjectInfo", transform_space="RELATIVE")
    b.put(nin(sp_info, "Object"), G("Spline Object"))
    curve = nout(sp_info, "Geometry")
    clen = b.n("GeometryNodeCurveLength")
    b.put(nin(clen, "Curve"), curve)
    length = nout(clen, "Length")
    smp = b.n("GeometryNodeSampleCurve", mode="FACTOR")
    b.put(nin(smp, "Curves"), curve)
    b.put(nin(smp, "Factor"), ue)
    P, T, N = nout(smp, "Position"), nout(smp, "Tangent"), nout(smp, "Normal")
    B_ = b.vm("CROSS_PRODUCT", T, N)

    ext = b.m("MULTIPLY", b.m("MULTIPLY", b.m("SUBTRACT", u, uc), length), b.m("SUBTRACT", 1.0, loop))
    l1, l2 = b.vms("DOT_PRODUCT", V, nx), b.vms("DOT_PRODUCT", V, ny)
    ca, sa = b.m("COSINE", G("Banking")), b.m("SINE", G("Banking"))
    l1b = b.m("SUBTRACT", b.m("MULTIPLY", l1, ca), b.m("MULTIPLY", l2, sa))
    l2b = b.m("ADD", b.m("MULTIPLY", l1, sa), b.m("MULTIPLY", l2, ca))
    sc = G("Scale")
    base = b.vm("ADD", P, b.vm("SCALE", T, scale=ext))
    tang = b.vm("ADD", b.vm("ADD", base, b.vm("SCALE", N, scale=b.m("MULTIPLY", l1b, sc))),
                b.vm("SCALE", B_, scale=b.m("MULTIPLY", l2b, sc)))
    lateral = b.vm("SUBTRACT", V, b.vm("SCALE", ax, scale=along))
    flat = b.vm("ADD", base, b.vm("SCALE", lateral, scale=sc))
    wrapped = b.vlerp(flat, tang, G("Tangential"))

    attr = b.n("GeometryNodeInputNamedAttribute", data_type="FLOAT")
    b.put(nin(attr, "Name"), G("Weight Map"))
    has = b.n("FunctionNodeCompare", data_type="STRING", operation="NOT_EQUAL")
    b.put(nin(has, "A"), G("Weight Map"))
    b.put(nin(has, "B"), "")
    wmap = b.m("MULTIPLY_ADD", b.m("SUBTRACT", nout(attr, "Attribute"), 1.0), nout(has, "Result"), 1.0)
    ok = b.m("GREATER_THAN", length, 1e-6)
    w = b.m("MULTIPLY", b.m("MULTIPLY", b.m("MULTIPLY", _stack_value(b, gi, stack), wmap), ok), G("Strength"))
    sp = b.n("GeometryNodeSetPosition")
    b.put(nin(sp, "Geometry"), G("Geometry"))
    b.put(nin(sp, "Position"), b.vlerp(pos, wrapped, w))
    b.put(go.inputs["Geometry"], nout(sp, "Geometry"))
    return finish(ng)


# ---------------------------------------------------------------------------
# GENERATORS
# ---------------------------------------------------------------------------
def build_sweep():
    ng, b = start("Sweep", "generator", "Sweep", "generator")
    _geo_io(ng)
    add_in(ng, "Path Object", "NodeSocketObject")
    add_in(ng, "Profile Object", "NodeSocketObject")
    add_in(ng, "Use Profile Object", "NodeSocketBool", False)
    add_in(ng, "Radius", "NodeSocketFloatDistance", 0.2, 0.0, 1000.0,
           desc="Circle profile: radius. Custom profile: scale of the profile")
    add_in(ng, "Resolution", "NodeSocketInt", 12, 3, 256)
    add_in(ng, "Resample Profile", "NodeSocketBool", False,
           desc="Custom profile only: rebuild the profile with 'Resolution' points")
    add_in(ng, "Fill Caps", "NodeSocketBool", True)
    add_in(ng, "Growth Start", "NodeSocketFloatFactor", 0.0, 0.0, 1.0, desc="Start of the swept part of the path")
    add_in(ng, "Growth End", "NodeSocketFloatFactor", 1.0, 0.0, 1.0, desc="End of the swept part of the path (animate to grow)")
    add_in(ng, "Taper Start", "NodeSocketFloat", 1.0, 0.0, 100.0, desc="Profile scale at the start of the path")
    add_in(ng, "Taper End", "NodeSocketFloat", 1.0, 0.0, 100.0, desc="Profile scale at the end of the path")
    add_in(ng, "Use Taper Curve", "NodeSocketBool", False,
           desc="Scale along the path follows the height (Y) of a curve")
    add_in(ng, "Taper Curve", "NodeSocketObject")
    add_in(ng, "Twist", "NodeSocketFloatAngle", 0.0, -TAU * 50.0, TAU * 50.0, desc="Total twist of the profile along the path")
    add_in(ng, "Use Twist Curve", "NodeSocketBool", False,
           desc="Twist progress along the path follows the height (Y) of a curve (0..1)")
    add_in(ng, "Twist Curve", "NodeSocketObject")
    add_in(ng, "Smooth Shading", "NodeSocketBool", True)
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    path = b.n("GeometryNodeObjectInfo", transform_space="RELATIVE")
    b.put(nin(path, "Object"), G("Path Object"))
    trim = b.n("GeometryNodeTrimCurve", mode="FACTOR")
    b.put(nin(trim, "Curve"), nout(path, "Geometry"))
    b.put(nin(trim, "Start"), G("Growth Start"))
    b.put(nin(trim, "End"), G("Growth End"))

    # progress along the swept path 0..1 (field on the path's points)
    t = nout(b.n("GeometryNodeSplineParameter"), "Factor")

    def curve_height(obj_sock):
        oi = b.n("GeometryNodeObjectInfo", transform_space="ORIGINAL")
        b.put(nin(oi, "Object"), obj_sock)
        sc = b.n("GeometryNodeSampleCurve", mode="FACTOR")
        b.put(nin(sc, "Curves"), nout(oi, "Geometry"))
        b.put(nin(sc, "Factor"), t)
        return b.sep(nout(sc, "Position"))[1]

    taper_num = b.lerp(G("Taper Start"), G("Taper End"), t)
    taper_crv = b.m("MULTIPLY_ADD", b.m("SUBTRACT", b.m("MAXIMUM", curve_height(G("Taper Curve")), 0.0), 1.0),
                    G("Use Taper Curve"), 1.0)
    taper = b.m("MULTIPLY", taper_num, taper_crv)
    progress = b.m("MULTIPLY_ADD", b.m("SUBTRACT", curve_height(G("Twist Curve")), t), G("Use Twist Curve"), t)
    tilt = b.n("GeometryNodeSetCurveTilt")
    b.put(nin(tilt, "Curve"), nout(trim, "Curve"))
    b.put(nin(tilt, "Tilt"), b.m("MULTIPLY", G("Twist"), progress))

    prof = b.n("GeometryNodeObjectInfo", transform_space="ORIGINAL")
    b.put(nin(prof, "Object"), G("Profile Object"))
    rsp = b.n("GeometryNodeResampleCurve", mode="COUNT")
    b.put(nin(rsp, "Curve"), nout(prof, "Geometry"))
    b.put(nin(rsp, "Count"), G("Resolution"))
    sw_r = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sw_r, "Switch"), G("Resample Profile"))
    b.put(nin(sw_r, "False"), nout(prof, "Geometry"))
    b.put(nin(sw_r, "True"), nout(rsp, "Curve"))
    circ = b.n("GeometryNodeCurvePrimitiveCircle")
    b.put(nin(circ, "Resolution"), G("Resolution"))
    b.put(nin(circ, "Radius"), G("Radius"))
    sw = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sw, "Switch"), G("Use Profile Object"))
    b.put(nin(sw, "False"), nout(circ, "Curve"))
    b.put(nin(sw, "True"), nout(sw_r, "Output"))
    # circle: radius is built in (scale 1); custom profile: Radius scales it
    scale = b.m("MULTIPLY", b.m("MULTIPLY_ADD", b.m("SUBTRACT", G("Radius"), 1.0), G("Use Profile Object"), 1.0), taper)
    c2m = b.n("GeometryNodeCurveToMesh")
    b.put(nin(c2m, "Curve"), nout(tilt, "Curve"))
    b.put(nin(c2m, "Profile Curve"), nout(sw, "Output"))
    b.put(nin(c2m, "Scale"), scale)
    b.put(nin(c2m, "Fill Caps"), G("Fill Caps"))
    b.put(go.inputs["Geometry"], _smooth(b, nout(c2m, "Mesh"), G("Smooth Shading")))
    return finish(ng)


def build_loft():
    ng, b = start("Loft", "generator", "Loft", "generator")
    _geo_io(ng)
    add_in(ng, "Curves Collection", "NodeSocketCollection")
    add_in(ng, "Resolution", "NodeSocketInt", 32, 2, 1024)
    add_in(ng, "Close Curve", "NodeSocketBool", False,
           desc="Join the end of every curve to its start (closed curves are detected automatically)")
    add_in(ng, "Close Loft", "NodeSocketBool", False, desc="Join the last curve to the first one")
    add_in(ng, "Fill Ends", "NodeSocketBool", True,
           desc="Cap the first and last curve when they are closed shapes")
    add_in(ng, "Smooth Shading", "NodeSocketBool", True, desc="Smooth the loft surface (end caps stay flat)")
    add_in(ng, "Generate UV", "NodeSocketBool", True, desc="Create a UV map: U along the curves, V from curve to curve")
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    ci = b.n("GeometryNodeCollectionInfo", transform_space="RELATIVE")
    b.put(nin(ci, "Collection"), G("Curves Collection"))
    b.put(nin(ci, "Separate Children"), True)
    b.put(nin(ci, "Reset Children"), False)
    rl = b.n("GeometryNodeRealizeInstances")
    b.put(nin(rl, "Geometry"), nout(ci, "Instances"))
    rs = b.n("GeometryNodeResampleCurve", mode="COUNT")
    b.put(nin(rs, "Curve"), nout(rl, "Geometry"))
    b.put(nin(rs, "Count"), G("Resolution"))
    curves = nout(rs, "Curve")
    ds = b.n("GeometryNodeAttributeDomainSize", component="CURVE")
    b.put(nin(ds, "Geometry"), curves)
    spl = b.m("MAXIMUM", nout(ds, "Spline Count"), 1.0)
    M = G("Resolution")

    # is the first curve a closed shape?  -> close U automatically and allow caps
    cyc_in = b.n("GeometryNodeInputSplineCyclic")
    cyc = b.n("GeometryNodeSampleIndex", data_type="BOOLEAN", domain="CURVE")
    b.put(nin(cyc, "Geometry"), curves)
    b.put(nin(cyc, "Value"), nout(cyc_in, "Cyclic"))
    b.put(nin(cyc, "Index"), 0)
    cyc0 = nout(cyc, "Value")
    close_u = b.m("MAXIMUM", G("Close Curve"), cyc0)
    close_v = b.m("ADD", G("Close Loft"), 0.0)
    vx = b.m("ADD", M, close_u)
    vy = b.m("ADD", spl, close_v)

    grid = b.n("GeometryNodeMeshGrid")
    b.put(nin(grid, "Vertices X"), vx)
    b.put(nin(grid, "Vertices Y"), vy)
    b.put(nin(grid, "Size X"), b.m("SUBTRACT", vx, 1.0))
    b.put(nin(grid, "Size Y"), b.m("SUBTRACT", vy, 1.0))
    gp = nout(b.n("GeometryNodeInputPosition"), "Position")
    gx, gy, _gz = b.sep(gp)
    ix = b.m("ROUND", b.m("ADD", gx, b.m("MULTIPLY", b.m("SUBTRACT", vx, 1.0), 0.5)))
    iy = b.m("ROUND", b.m("ADD", gy, b.m("MULTIPLY", b.m("SUBTRACT", vy, 1.0), 0.5)))
    # wrap the extra row/column onto the first one, then weld the seam
    index = b.m("MULTIPLY_ADD", b.m("FLOORED_MODULO", iy, spl), M, b.m("FLOORED_MODULO", ix, M))
    smp = b.n("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="POINT")
    b.put(nin(smp, "Geometry"), curves)
    b.put(nin(smp, "Value"), nout(b.n("GeometryNodeInputPosition"), "Position"))
    b.put(nin(smp, "Index"), index)
    sp = b.n("GeometryNodeSetPosition")
    b.put(nin(sp, "Geometry"), _with_uv(b, grid, G("Generate UV")))
    b.put(nin(sp, "Position"), nout(smp, "Value"))
    weld = b.n("GeometryNodeMergeByDistance")
    b.put(nin(weld, "Geometry"), nout(sp, "Geometry"))
    b.put(nin(weld, "Distance"), 0.00001)
    sw_w = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sw_w, "Switch"), b.m("MAXIMUM", close_u, close_v))
    b.put(nin(sw_w, "False"), nout(sp, "Geometry"))
    b.put(nin(sw_w, "True"), nout(weld, "Geometry"))
    surface = _smooth(b, nout(sw_w, "Output"), G("Smooth Shading"))

    # end caps: fill only the first and the last curve
    ci_idx = nout(b.n("GeometryNodeInputIndex"), "Index")
    is_end = b.m("MAXIMUM", b.m("COMPARE", ci_idx, 0.0, 0.5),
                 b.m("COMPARE", ci_idx, b.m("SUBTRACT", spl, 1.0), 0.5))
    dg = b.n("GeometryNodeDeleteGeometry", domain="CURVE")
    b.put(nin(dg, "Geometry"), curves)
    b.put(nin(dg, "Selection"), b.m("SUBTRACT", 1.0, is_end))
    fc = b.n("GeometryNodeFillCurve", mode="TRIANGLES")
    b.put(nin(fc, "Curve"), nout(dg, "Geometry"))
    sw_c = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sw_c, "Switch"), b.m("MULTIPLY", G("Fill Ends"), cyc0))
    b.put(nin(sw_c, "True"), nout(fc, "Mesh"))
    jn = b.n("GeometryNodeJoinGeometry")
    b.put(jn.inputs[0], surface)
    b.put(jn.inputs[0], nout(sw_c, "Output"))
    b.put(go.inputs["Geometry"], nout(jn, "Geometry"))
    return finish(ng)


def build_atom():
    ng, b = start("Atom", "generator", "Atom Array", "generator")
    _geo_io(ng)
    add_in(ng, "Atom Radius", "NodeSocketFloatDistance", 0.1, 0.0, 1000.0,
           desc="Size of every atom (the only control of its size, also for a custom atom object)")
    add_in(ng, "Bond Radius", "NodeSocketFloatDistance", 0.03, 0.0, 1000.0)
    add_in(ng, "Resolution", "NodeSocketInt", 8, 3, 64)
    add_in(ng, "Show Atoms", "NodeSocketBool", True)
    add_in(ng, "Show Bonds", "NodeSocketBool", True)
    add_in(ng, "Use Atom Object", "NodeSocketBool", False, desc="Use an object as atom shape instead of a sphere")
    add_in(ng, "Atom Object", "NodeSocketObject")
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    mp = b.n("GeometryNodeMeshToPoints", mode="VERTICES")
    b.put(nin(mp, "Mesh"), G("Geometry"))
    sph = b.n("GeometryNodeMeshUVSphere")
    b.put(nin(sph, "Segments"), b.m("MULTIPLY", G("Resolution"), 2.0))
    b.put(nin(sph, "Rings"), G("Resolution"))
    b.put(nin(sph, "Radius"), 1.0)

    # custom atom: its own object scale is ignored (original space) and its size is normalised to a
    # sphere of radius 1, so the Atom Radius is the only size control
    oi_b = b.n("GeometryNodeObjectInfo", transform_space="ORIGINAL")
    b.put(nin(oi_b, "Object"), G("Atom Object"))
    bb = b.n("GeometryNodeBoundBox")
    b.put(nin(bb, "Geometry"), nout(oi_b, "Geometry"))
    ex, ey, ez = b.sep(b.vm("SUBTRACT", nout(bb, "Max"), nout(bb, "Min")))
    biggest = b.m("MAXIMUM", b.m("MAXIMUM", ex, ey), ez)
    norm = b.m("DIVIDE", 2.0, b.m("MAXIMUM", biggest, 1e-6))
    oi_i = b.n("GeometryNodeObjectInfo", transform_space="ORIGINAL")
    b.put(nin(oi_i, "Object"), G("Atom Object"))
    b.put(nin(oi_i, "As Instance"), True)
    sw_a = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sw_a, "Switch"), G("Use Atom Object"))
    b.put(nin(sw_a, "False"), nout(sph, "Mesh"))
    b.put(nin(sw_a, "True"), nout(oi_i, "Geometry"))
    r = b.m("MULTIPLY", G("Atom Radius"),
            b.m("MULTIPLY_ADD", b.m("SUBTRACT", norm, 1.0), G("Use Atom Object"), 1.0))
    iop = b.n("GeometryNodeInstanceOnPoints")
    b.put(nin(iop, "Points"), nout(mp, "Points"))
    b.put(nin(iop, "Instance"), nout(sw_a, "Output"))
    b.put(nin(iop, "Scale"), b.comb(r, r, r))

    m2c = b.n("GeometryNodeMeshToCurve")
    b.put(nin(m2c, "Mesh"), G("Geometry"))
    circ = b.n("GeometryNodeCurvePrimitiveCircle")
    b.put(nin(circ, "Resolution"), G("Resolution"))
    b.put(nin(circ, "Radius"), G("Bond Radius"))
    c2m = b.n("GeometryNodeCurveToMesh")
    b.put(nin(c2m, "Curve"), nout(m2c, "Curve"))
    b.put(nin(c2m, "Profile Curve"), nout(circ, "Curve"))
    sa = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sa, "Switch"), G("Show Atoms"))
    b.put(nin(sa, "True"), nout(iop, "Instances"))
    sb = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sb, "Switch"), G("Show Bonds"))
    b.put(nin(sb, "True"), nout(c2m, "Mesh"))
    jn = b.n("GeometryNodeJoinGeometry")
    b.put(jn.inputs[0], nout(sa, "Output"))
    b.put(jn.inputs[0], nout(sb, "Output"))
    b.put(go.inputs["Geometry"], nout(jn, "Geometry"))
    return finish(ng)


def build_lathe():
    ng, b = start("Lathe", "generator", "Lathe", "generator")
    _geo_io(ng)
    add_in(ng, "Profile Object", "NodeSocketObject")
    add_in(ng, "Axis", "NodeSocketInt", 2, 0, 2, desc="0 = X, 1 = Y, 2 = Z (axis the profile revolves around)")
    add_in(ng, "Angle", "NodeSocketFloatAngle", TAU, 0.001, TAU * 10.0)
    add_in(ng, "Subdivisions", "NodeSocketInt", 24, 1, 1024)
    add_in(ng, "Move", "NodeSocketFloatDistance", 0.0, -10000.0, 10000.0, desc="Offset along the axis over the whole angle")
    add_in(ng, "Scale", "NodeSocketFloat", 1.0, 0.0, 1000.0, desc="Radial scale reached at the end of the revolution")
    add_in(ng, "Smooth Shading", "NodeSocketBool", True)
    add_in(ng, "Generate UV", "NodeSocketBool", True, desc="UV: U along the profile, V around the axis")
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    oi = b.n("GeometryNodeObjectInfo", transform_space="RELATIVE")
    b.put(nin(oi, "Object"), G("Profile Object"))
    prof = nout(oi, "Geometry")
    pm = b.n("GeometryNodeCurveToMesh")  # no profile curve -> the profile's own points
    b.put(nin(pm, "Curve"), prof)
    ds = b.n("GeometryNodeAttributeDomainSize", component="MESH")
    b.put(nin(ds, "Geometry"), nout(pm, "Mesh"))
    V = b.m("MAXIMUM", nout(ds, "Point Count"), 1.0)
    S = G("Subdivisions")

    cyc_in = b.n("GeometryNodeInputSplineCyclic")
    cyc = b.n("GeometryNodeSampleIndex", data_type="BOOLEAN", domain="CURVE")
    b.put(nin(cyc, "Geometry"), prof)
    b.put(nin(cyc, "Value"), nout(cyc_in, "Cyclic"))
    b.put(nin(cyc, "Index"), 0)
    vx = b.m("ADD", V, nout(cyc, "Value"))   # closed profile: extra column welded back onto the first
    vy = b.m("ADD", S, 1.0)

    grid = b.n("GeometryNodeMeshGrid")
    b.put(nin(grid, "Vertices X"), vx)
    b.put(nin(grid, "Vertices Y"), vy)
    b.put(nin(grid, "Size X"), b.m("SUBTRACT", vx, 1.0))
    b.put(nin(grid, "Size Y"), b.m("SUBTRACT", vy, 1.0))
    gx, gy, _gz = b.sep(nout(b.n("GeometryNodeInputPosition"), "Position"))
    ix = b.m("ROUND", b.m("ADD", gx, b.m("MULTIPLY", b.m("SUBTRACT", vx, 1.0), 0.5)))
    iy = b.m("ROUND", b.m("ADD", gy, b.m("MULTIPLY", b.m("SUBTRACT", vy, 1.0), 0.5)))
    smp = b.n("GeometryNodeSampleIndex", data_type="FLOAT_VECTOR", domain="POINT")
    b.put(nin(smp, "Geometry"), nout(pm, "Mesh"))
    b.put(nin(smp, "Value"), nout(b.n("GeometryNodeInputPosition"), "Position"))
    b.put(nin(smp, "Index"), b.m("FLOORED_MODULO", ix, V))
    P = nout(smp, "Value")

    t = b.m("DIVIDE", iy, b.m("MAXIMUM", S, 1.0))
    axis = G("Axis")
    ax = b.comb(b.m("COMPARE", axis, 0.0, 0.5), b.m("COMPARE", axis, 1.0, 0.5), b.m("COMPARE", axis, 2.0, 0.5))
    par = b.vm("SCALE", ax, scale=b.vms("DOT_PRODUCT", P, ax))
    perp = b.vm("SUBTRACT", P, par)
    sj = b.m("MULTIPLY_ADD", b.m("SUBTRACT", G("Scale"), 1.0), t, 1.0)
    scaled = b.vm("ADD", par, b.vm("SCALE", perp, scale=sj))
    rot = b.n("ShaderNodeVectorRotate", rotation_type="AXIS_ANGLE")
    b.put(nin(rot, "Vector"), scaled)
    b.put(nin(rot, "Axis"), ax)
    b.put(nin(rot, "Angle"), b.m("MULTIPLY", G("Angle"), t))
    moved = b.vm("ADD", nout(rot, 0), b.vm("SCALE", ax, scale=b.m("MULTIPLY", G("Move"), t)))

    sp = b.n("GeometryNodeSetPosition")
    b.put(nin(sp, "Geometry"), _with_uv(b, grid, G("Generate UV")))
    b.put(nin(sp, "Position"), moved)
    weld = b.n("GeometryNodeMergeByDistance")  # seam of a full revolution + points on the axis
    b.put(nin(weld, "Geometry"), nout(sp, "Geometry"))
    b.put(nin(weld, "Distance"), 0.00001)
    b.put(go.inputs["Geometry"], _smooth(b, nout(weld, "Geometry"), G("Smooth Shading")))
    return finish(ng)


def build_text():
    ng, b = start("Text", "generator", "Text", "generator")
    _geo_io(ng)
    add_in(ng, "Text", "NodeSocketString", "Wilma4D")
    add_in(ng, "Size", "NodeSocketFloatDistance", 1.0, 0.001, 1000.0)
    add_in(ng, "Depth", "NodeSocketFloatDistance", 0.2, 0.0, 1000.0)
    add_in(ng, "Letter Spacing", "NodeSocketFloat", 1.0, 0.0, 10.0)
    add_in(ng, "Realize", "NodeSocketBool", False)
    gi = b.n("NodeGroupInput")
    go = b.n("NodeGroupOutput")
    G = lambda n: gi.outputs[n]
    stc = b.n("GeometryNodeStringToCurves", align_x="CENTER", align_y="MIDDLE")
    b.put(nin(stc, "String"), G("Text"))
    b.put(nin(stc, "Size"), G("Size"))
    b.put(nin(stc, "Character Spacing"), G("Letter Spacing"))
    fc = b.n("GeometryNodeFillCurve", mode="TRIANGLES")
    b.put(nin(fc, "Curve"), nout(stc, "Curve Instances"))
    ex = b.n("GeometryNodeExtrudeMesh", mode="FACES")
    b.put(nin(ex, "Mesh"), nout(fc, "Mesh"))
    b.put(nin(ex, "Offset"), (0.0, 0.0, 1.0))
    b.put(nin(ex, "Offset Scale"), G("Depth"))
    b.put(nin(ex, "Individual"), False)
    rl = b.n("GeometryNodeRealizeInstances")
    b.put(nin(rl, "Geometry"), nout(ex, "Mesh"))
    sw = b.n("GeometryNodeSwitch", input_type="GEOMETRY")
    b.put(nin(sw, "Switch"), G("Realize"))
    b.put(nin(sw, "False"), nout(ex, "Mesh"))
    b.put(nin(sw, "True"), nout(rl, "Geometry"))
    b.put(go.inputs["Geometry"], nout(sw, "Output"))
    return finish(ng)


# ---------------------------------------------------------------------------
BUILDERS = {
    "Field": build_field,
    "FieldStack": build_fieldstack,
    "Cloner": build_cloner,
    "Realize": build_realize,
    "Sweep": build_sweep,
    "Loft": build_loft,
    "Lathe": build_lathe,
    "Deformer_SplineWrap": build_splinewrap,
    "Atom": build_atom,
    "Text": build_text,
}
for _k in EFFECTOR_KINDS:
    BUILDERS[f"Effector_{_k}"] = partial(build_effector, _k)
for _k in DEFORMER_KINDS:
    BUILDERS[f"Deformer_{_k}"] = partial(build_deformer, _k)


def ensure(key):
    """Return the node group W4D_<key>, building it on first use (and after a version bump)."""
    ng = bpy.data.node_groups.get("W4D_" + key)
    if ng is not None and ng.get("w4d_ver") == VERSION_STR:
        return ng
    ng = BUILDERS[key]()
    ng["w4d_ver"] = VERSION_STR
    return ng
