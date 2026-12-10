import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
PKG = _os.path.join(ROOT, "wilma4d")
TESTS = _os.path.join(ROOT, "tests")
import sys, math, runpy, numpy as np
ns = runpy.run_path(TESTS + '/strict_mock.py')
sys.path.insert(0, TESTS)
import importlib
bpy = sys.modules['bpy']
from graph_eval import Ev, Ctx, euler_matrix
from wilma4d import groups as g
from wilma4d.nodeutil import nin

def tree(key): return bpy.data.node_groups['W4D_' + key]
def find(t, idname, k=0): return [n for n in t.nodes if n.bl_idname == idname][k]
def val(t, node, name, ctx): return Ev.of(t).socket(nin(node, name), ctx)
OBJ0 = {'loc': np.zeros(3), 'rot': np.zeros(3), 'scl': np.ones(3)}
fails = []; passed = 0
def check(name, got, want, tol=1e-4):
    global passed
    ok = np.allclose(got, want, atol=tol)
    if ok: passed += 1
    else: fails.append(f"{name}: got {np.round(got,4)} want {np.round(want,4)}")

def smooth(d, f):
    f = max(f, 0.001); t = min(1, max(0, (1 - d) / f)); return t*t*(3-2*t)
def dist(shape, q):
    x, y, z = q
    return {0: math.sqrt(x*x+y*y+z*z), 1: max(abs(x), abs(y), abs(z)), 2: max(math.hypot(x, y), abs(z)), 3: z,
            4: (math.atan2(y, x)/math.tau + 1) % 1.0, 8: math.sqrt(x*x+y*y+z*z)}.get(shape)

# ------------------------------------------------------------------ Field shapes
F = tree('Field'); go = find(F, 'NodeGroupOutput')
rng = np.random.default_rng(3)
frames = [OBJ0, {'loc': np.array([1., 2., 3.]), 'rot': np.array([0.2, -0.4, 1.1]), 'scl': np.array([2., 1., 0.5])}]
for obj in frames:
    M = euler_matrix(obj['rot'])
    for shape in (0, 1, 2, 3, 4, 7, 8):
        for fo in (0.0, 0.5, 1.0):
            for _ in range(6):
                p = obj['loc'] + M @ (obj['scl'] * rng.uniform(-1.4, 1.4, 3))
                q = np.linalg.inv(M) @ (p - obj['loc']) / obj['scl']
                if shape == 7:
                    d = math.hypot(math.hypot(q[0], q[1]) - 1.0, q[2]) / 0.35
                else:
                    d = dist(shape, q)
                strength, inv, audio = 1.3, False, 0.6
                want = smooth(d, fo)
                if shape == 8: want *= audio
                want = (1 - want if inv else want) * strength
                inputs = {'Object': obj, 'Shape': shape, 'Falloff': fo, 'Invert': inv, 'Strength': strength, 'Noise Scale': 2.0,
                          'Seed': 0, 'Tube': 0.35, 'Audio Level': audio, 'Image': None}
                got = val(F, go, 'Value', Ctx(inputs, pos=p))
                check(f"field shape {shape} fo={fo}", got, want)
# invert
inputs = {'Object': OBJ0, 'Shape': 0, 'Falloff': 0.5, 'Invert': True, 'Strength': 1.0, 'Noise Scale': 2.0, 'Seed': 0, 'Tube': .35, 'Audio Level': 1.0, 'Image': None}
check("field invert", val(F, go, 'Value', Ctx(inputs, pos=(0.2, 0, 0))), 1 - smooth(0.2, 0.5))
print("field shapes checked")

# ------------------------------------------------------------------ Field stack with blend modes
S = tree('FieldStack'); sgo = find(S, 'NodeGroupOutput')
def stack_inputs(layers):
    d = {}
    for n in range(1, 9):
        d.update({f"F{n} Use": False, f"F{n} Object": OBJ0, f"F{n} Shape": 0, f"F{n} Falloff": 0.5, f"F{n} Invert": False,
                  f"F{n} Strength": 1.0, f"F{n} Noise Scale": 2.0, f"F{n} Seed": 0, f"F{n} Tube": .35, f"F{n} Audio Level": 1.0,
                  f"F{n} Image": None, f"F{n} Blend": 0, f"F{n} Opacity": 1.0})
    for n, kw in layers.items():
        for k, v in kw.items(): d[f"F{n} {k}"] = v
    return d
BOX_OBJ = {'loc': np.array([1.0, 0, 0]), 'rot': np.zeros(3), 'scl': np.array([1., 1., 1.])}
def lay(p, l1, l2, op=1.0):
    a = smooth(dist(0, p), 0.5)
    b = smooth(dist(1, p - np.array([1., 0, 0])), 0.5)
    return a, b
clampf = lambda x: min(1.0, max(0.0, x))
for mode, fn in enumerate([lambda a, b: b, lambda a, b: a+b, lambda a, b: a-b, lambda a, b: a*b, min, max, lambda a, b: abs(a-b)]):
    for p in ([0.3, 0.1, 0], [0.8, 0.2, 0.1], [1.5, 0, 0]):
        p = np.array(p, float); a, b = lay(p, 0, 0)
        for opacity in (1.0, 0.4):
            ins = stack_inputs({1: {'Use': True, 'Shape': 0}, 2: {'Use': True, 'Shape': 1, 'Object': BOX_OBJ, 'Blend': mode, 'Opacity': opacity}})
            got = val(S, sgo, 'Value', Ctx(ins, pos=p))
            res = clampf(a + (clampf(fn(a, b)) - a) * opacity) if True else 0
            want = clampf(a + (fn(a, b) - a) * opacity)
            check(f"stack blend mode {mode} opacity {opacity}", got, want)
check("stack: no layer enabled = 1", val(S, sgo, 'Value', Ctx(stack_inputs({}), pos=(5, 5, 5))), 1.0)
ins = stack_inputs({1: {'Use': False}, 3: {'Use': True, 'Shape': 0}})
check("stack: layer 3 only", val(S, sgo, 'Value', Ctx(ins, pos=(0.1, 0, 0))), smooth(0.1, 0.5))
print("field stack checked")

# ------------------------------------------------------------------ Deformers vs python replica (+ transformed frame)
ov = sys.modules.get('wilma4d.overlay')
import types
if ov is None:
    sys.modules['bpy.app'] = types.ModuleType('bpy.app'); hh = types.ModuleType('bpy.app.handlers'); hh.persistent = lambda f: f
    sys.modules['bpy.app.handlers'] = hh; bpy.app = types.SimpleNamespace(handlers=types.SimpleNamespace(persistent=lambda f: f, load_post=[]))
    sys.modules.setdefault('wilma4d.core', types.ModuleType('wilma4d.core')); sys.modules['wilma4d.core'].get_input = lambda *a, **k: None
    mm = types.ModuleType('wilma4d.morph'); sys.modules['wilma4d.morph'] = mm
    ov = importlib.import_module('wilma4d.overlay')
STR = {"Bend": math.pi/2, "Twist": math.pi/2, "Taper": 0.5, "Bulge": 0.5, "Shear": 0.5, "Squash": 0.5, "Wave": 0.25, "Displacer": 0.3, "Spherify": 1.0}
for kind in g.DEFORMER_KINDS:
    T = tree(f'Deformer_{kind}'); sp = find(T, 'GeometryNodeSetPosition')
    for obj in (OBJ0, {'loc': np.array([0.5, -1., 2.]), 'rot': np.array([0.3, 0.2, -0.7]), 'scl': np.array([1.5, 1.5, 1.5])}):
        M = euler_matrix(obj['rot'])
        for _ in range(8):
            p = rng.uniform(-1.5, 1.5, 3)
            ins = {'Deformer Object': obj, 'Strength': STR[kind], 'Size': 2.0, 'Speed': 0.5, 'Noise Scale': 1.0, 'Seed': 0, 'Weight Map': ''}
            ins.update(stack_inputs({}))
            got = val(T, sp, 'Position', Ctx(ins, pos=p, secs=0.37))
            q = (np.linalg.inv(M) @ (p - obj['loc']) / obj['scl'])[None, :]
            if kind == 'Displacer':
                want = p  # noise stub returns 0.5 -> zero offset
            else:
                d = ov.deform_points(kind, q, STR[kind], 2.0, 0.5, 1.0, 0, 0.37)[0]
                want = obj['loc'] + M @ (d * obj['scl'])
            check(f"deformer {kind} (frame {'identity' if obj is OBJ0 else 'moved/rotated/scaled'})", got, want)
# independent analytic check of Bend: arc of a circle
T = tree('Deformer_Bend'); sp = find(T, 'GeometryNodeSetPosition')
ins = {'Deformer Object': OBJ0, 'Strength': math.pi/2, 'Size': 2.0, 'Weight Map': ''}; ins.update(stack_inputs({}))
got = val(T, sp, 'Position', Ctx(ins, pos=(0, 0, 1.0)))   # top of the axis, h = 1, k = pi/4, R = 4/pi
R = 4/math.pi; th = math.pi/4
check("bend analytic arc end", got, [R*(1-math.cos(th)), 0, R*math.sin(th)])
# field gating a deformer: sphere field at the origin, point outside is untouched
ins2 = dict(ins); ins2.update(stack_inputs({1: {'Use': True, 'Shape': 0, 'Falloff': 0.0}}))
check("deformer gated by field (outside)", val(T, sp, 'Position', Ctx(ins2, pos=(3.0, 0, 0.5))), [3.0, 0, 0.5])
check("deformer gated by field (inside)", val(T, sp, 'Position', Ctx(ins2, pos=(0.0, 0, 0.5))), val(T, sp, 'Position', Ctx(ins, pos=(0.0, 0, 0.5))))
print("deformers checked")

# ------------------------------------------------------------------ Effectors
def eff_inputs(**kw):
    d = {'Strength': 1.0, 'Position': np.array([0, 0, 1.]), 'Rotation': np.zeros(3), 'Scale': np.zeros(3), 'Uniform Scale': True,
         'Wavelength': 4.0, 'Speed': 0.5, 'Direction': np.array([1., 0, 0]), 'Target Object': {'loc': np.array([0., 0, 5.]), 'rot': np.zeros(3), 'scl': np.ones(3)},
         'Start Frame': 1.0, 'Delay': 2.0, 'Duration': 10.0, 'Seed': 0, 'Radius': 1.0, 'Axis Mask': np.ones(3)}
    d.update(stack_inputs(kw.pop('layers', {}))); d.update(kw); return d
T = tree('Effector_Plain'); tr = find(T, 'GeometryNodeTranslateInstances')
check("Plain no field", val(T, tr, 'Translation', Ctx(eff_inputs(), pos=(2, 0, 0))), [0, 0, 1])
lay1 = {1: {'Use': True, 'Shape': 0, 'Falloff': 0.0}}
check("Plain inside field", val(T, tr, 'Translation', Ctx(eff_inputs(layers=lay1), pos=(0.2, 0, 0))), [0, 0, 1])
check("Plain outside field", val(T, tr, 'Translation', Ctx(eff_inputs(layers=lay1), pos=(5, 0, 0))), [0, 0, 0])
check("Plain strength 0.5", val(T, tr, 'Translation', Ctx(eff_inputs(Strength=0.5), pos=(0, 0, 0))), [0, 0, 0.5])
T = tree('Effector_Step'); tr = find(T, 'GeometryNodeTranslateInstances')
for i in range(5): check(f"Step index {i}", val(T, tr, 'Translation', Ctx(eff_inputs(Position=np.array([0, 0, 4.])), index=i, count=5)), [0, 0, 4.0*i/4])
T = tree('Effector_Delay'); tr = find(T, 'GeometryNodeTranslateInstances')
for frame, idx in ((1, 0), (6, 0), (11, 0), (11, 3), (30, 3)):
    t = min(1, max(0, (frame - 1 - idx*2.0)/10.0)); want = t*t*(3-2*t)
    check(f"Delay frame {frame} idx {idx}", val(T, tr, 'Translation', Ctx(eff_inputs(), index=idx, frame=float(frame))), [0, 0, want])
T = tree('Effector_Wave'); tr = find(T, 'GeometryNodeTranslateInstances')
for x in (0.0, 0.7, 2.5):
    want = math.sin(math.tau*(x/4.0 - 0.3*0.5)); check(f"Wave x={x}", val(T, tr, 'Translation', Ctx(eff_inputs(), pos=(x, 0, 0), secs=0.3)), [0, 0, want])
T = tree('Effector_Target'); tr = find(T, 'GeometryNodeTranslateInstances'); rt = find(T, 'GeometryNodeRotateInstances')
pos = np.array([1., 2., 0.]); tgt = np.array([0, 0, 5.])
check("Target full pull", val(T, tr, 'Translation', Ctx(eff_inputs(Position=np.ones(3)), pos=pos)), tgt - pos)
d = tgt - pos; yaw = math.atan2(d[1], d[0]); pitch = -math.atan2(d[2], math.hypot(d[0], d[1]))
check("Target aim", val(T, rt, 'Rotation', Ctx(eff_inputs(Rotation=np.array([0, 1., 1.])), pos=pos)), [0, pitch, yaw])
T = tree('Effector_Plain'); sc = find(T, 'GeometryNodeScaleInstances')
check("Scale uniform", val(T, sc, 'Scale', Ctx(eff_inputs(Scale=np.array([0.5, 0.1, 0.1])), pos=(0, 0, 0))), [1.5, 1.5, 1.5])
check("Scale non-uniform", val(T, sc, 'Scale', Ctx(eff_inputs(Scale=np.array([0.5, 0.1, 0.2]), **{'Uniform Scale': False}), pos=(0, 0, 0))), [1.5, 1.1, 1.2])
print("effectors checked")

# ------------------------------------------------------------------ Cloner grid / honeycomb index maths
C = tree('Cloner'); sp = find(C, 'GeometryNodeSetPosition')
def cl_inputs(**kw):
    d = {'Mode': 2, 'Count X': 4, 'Count Y': 3, 'Count Z': 2, 'Spacing': np.array([2., 3., 5.]), 'Center': True}; d.update(kw); return d
for mode in (2, 3):
    for center in (True, False):
        nx, ny, nz = 4, 3, 2
        for i in range(nx*ny*nz):
            ix, iy, iz = i % nx, (i // nx) % ny, i // (nx*ny)
            honey = mode == 3
            gx = ix + (0.5 * (iy % 2) if honey else 0); gy = iy * (1 - 0.1339746 * (1 if honey else 0))
            raw = np.array([gx, gy, iz]); size = np.array([(nx-1)/2 + (0.25 if honey else 0), (ny-1)/2*(1 - 0.1339746*(1 if honey else 0)), (nz-1)/2])
            want = (raw - (size if center else 0)) * np.array([2., 3., 5.])
            check(f"grid/honeycomb mode {mode} idx {i}", val(C, sp, 'Position', Ctx(cl_inputs(Mode=mode, Center=center), index=i)), want)
print("cloner grid checked")

# ------------------------------------------------------------------ Lathe maths (profile points stubbed)
L = tree('Lathe'); sp = find(L, 'GeometryNodeSetPosition')
profile = [(1.0, 0.0, 0.0), (1.0, 0.0, 1.0), (0.5, 0.0, 2.0)]
for axis in (0, 1, 2):
    for angle, S_, move, scale in ((math.tau, 8, 0.0, 1.0), (math.pi, 6, 2.0, 0.5)):
        V = len(profile)
        for ix in range(V):
            for iy in range(S_ + 1):
                vx, vy = V, S_ + 1
                gx = ix - (vx-1)/2; gy = iy - (vy-1)/2
                ins = {'Profile Object': OBJ0, 'Axis': axis, 'Angle': angle, 'Subdivisions': S_, 'Move': move, 'Scale': scale}
                got = val(L, sp, 'Position', Ctx(ins, pos=(gx, gy, 0), profile=profile))
                P = np.array(profile[ix]); ax = np.eye(3)[axis]; t = iy / S_
                par = ax * (P @ ax); perp = P - par; q = par + perp * (1 + (scale - 1) * t)
                c, s = math.cos(angle*t), math.sin(angle*t)
                a = ax; K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
                Rm = np.eye(3) + s*K + (1-c)*K@K
                want = Rm @ q + ax * move * t
                check(f"lathe axis {axis} angle {angle:.2f} ix {ix} iy {iy}", got, want)
print("lathe checked")

# ------------------------------------------------------------------ Loft index mapping (curve sampling stubbed: returns the index)
Lf = tree('Loft'); sp = find(Lf, 'GeometryNodeSetPosition')
for M_, spl, cu, cl in ((6, 3, False, False), (6, 3, True, False), (6, 3, False, True), (5, 4, True, True)):
    vx, vy = M_ + (1 if cu else 0), spl + (1 if cl else 0)
    for iy in range(vy):
        for ix in range(vx):
            gx = ix - (vx-1)/2; gy = iy - (vy-1)/2
            ins = {'Curves Collection': None, 'Resolution': M_, 'Close Curve': cu, 'Close Loft': cl, 'Fill Ends': True}
            got = val(Lf, sp, 'Position', Ctx(ins, pos=(gx, gy, 0), spl=spl, cyclic=False))[0]
            check(f"loft U={cu} V={cl} ({ix},{iy}) sample index", got, (iy % spl) * M_ + (ix % M_))
print("loft checked")


# ------------------------------------------------------------------ Sweep taper / twist
SW = tree('Sweep'); c2m = find(SW, 'GeometryNodeCurveToMesh'); tilt = find(SW, 'GeometryNodeSetCurveTilt')
def sweep_inputs(**kw):
    d = {'Path Object': OBJ0, 'Profile Object': OBJ0, 'Use Profile Object': False, 'Radius': 0.2, 'Resolution': 12, 'Resample Profile': False,
         'Fill Caps': True, 'Growth Start': 0.0, 'Growth End': 1.0, 'Taper Start': 1.0, 'Taper End': 1.0, 'Use Taper Curve': False,
         'Taper Curve': dict(OBJ0, geom={'fn': lambda f: ((f, 2*f, 0), (1, 0, 0), (0, 0, 1)), 'length': 1.0}), 'Twist': 0.0,
         'Use Twist Curve': False, 'Twist Curve': dict(OBJ0, geom={'fn': lambda f: ((f, f*f, 0), (1, 0, 0), (0, 0, 1)), 'length': 1.0}),
         'Smooth Shading': True}
    d.update(kw); return d
def at(t, **kw):
    c = Ctx(sweep_inputs(**kw)); c.t = t; return c
for t in (0.0, 0.25, 0.5, 1.0):
    check(f"sweep scale neutral t={t}", val(SW, c2m, 'Scale', at(t)), 1.0)
    check(f"sweep taper numeric t={t}", val(SW, c2m, 'Scale', at(t, **{'Taper Start': 1.0, 'Taper End': 0.2})), 1.0 + (0.2 - 1.0)*t)
    check(f"sweep taper curve t={t}", val(SW, c2m, 'Scale', at(t, **{'Use Taper Curve': True})), max(2*t, 0.0))
    check(f"sweep taper num*curve t={t}", val(SW, c2m, 'Scale', at(t, **{'Use Taper Curve': True, 'Taper Start': 1.0, 'Taper End': 0.2})), (1 - 0.8*t)*2*t)
    check(f"sweep custom profile scale x taper t={t}", val(SW, c2m, 'Scale', at(t, **{'Use Profile Object': True, 'Radius': 0.5, 'Taper End': 0.2})), 0.5*(1 - 0.8*t))
    check(f"sweep twist linear t={t}", val(SW, tilt, 'Tilt', at(t, Twist=math.pi)), math.pi*t)
    check(f"sweep twist curve t={t}", val(SW, tilt, 'Tilt', at(t, Twist=math.pi, **{'Use Twist Curve': True})), math.pi*t*t)
print("sweep checked")

# ------------------------------------------------------------------ Spline Wrap
W = tree('Deformer_SplineWrap'); sp = find(W, 'GeometryNodeSetPosition')
LINE = dict(OBJ0, geom={'fn': lambda f: ((10*f, 0, 0), (1, 0, 0), (0, 0, 1)), 'length': 10.0})
def wrap(pos, **kw):
    ins = {'Geometry': {'min': (-1, -1, -1), 'max': (1, 1, 1)}, 'Deformer Object': OBJ0, 'Spline Object': LINE, 'Axis': 2, 'Size': 2.0,
           'Fit Spline': False, 'Offset': 0.0, 'Start': 0.0, 'End': 1.0, 'Strength': 1.0, 'Scale': 1.0, 'Banking': 0.0,
           'Tangential': True, 'Loop': False, 'Weight Map': ''}
    ins.update(stack_inputs({})); ins.update(kw)
    return val(W, sp, 'Position', Ctx(ins, pos=pos))
check("wrap end of spline", wrap((0.3, 0.2, 1.0)), [10, -0.2, 0.3])
check("wrap start of spline", wrap((0.3, 0.2, -1.0)), [0, -0.2, 0.3])
check("wrap middle", wrap((0.3, 0.2, 0.0)), [5, -0.2, 0.3])
check("wrap clamp extends along tangent", wrap((0.3, 0.2, 2.0)), [15, -0.2, 0.3])
check("wrap loop wraps around", wrap((0.3, 0.2, 2.0), Loop=True), [5, -0.2, 0.3])
check("wrap offset", wrap((0.3, 0.2, 0.0), Offset=0.25), [7.5, -0.2, 0.3])
check("wrap start/end window", wrap((0.3, 0.2, 0.0), Start=0.2, End=0.6), [4, -0.2, 0.3])
check("wrap not tangential", wrap((0.3, 0.2, 1.0), Tangential=False), [10.3, 0.2, 0.0])
check("wrap banking 90deg", wrap((0.3, 0.2, 1.0), Banking=math.pi/2), [10, -0.3, -0.2])
check("wrap axis X", wrap((1.0, 0.2, 0.3), Axis=0), [10, -0.3, 0.2])
check("wrap fit spline", wrap((0.3, 0.2, 0.5), **{'Fit Spline': True}), [7.5, -0.2, 0.3])
check("wrap scale 2", wrap((0.3, 0.2, 1.0), Scale=2.0), [10, -0.4, 0.6])
check("wrap strength 0.5", wrap((0.3, 0.2, 1.0), Strength=0.5), np.array([0.3, 0.2, 1.0]) + (np.array([10, -0.2, 0.3]) - np.array([0.3, 0.2, 1.0]))*0.5)
check("wrap without spline = untouched", wrap((0.3, 0.2, 1.0), **{'Spline Object': dict(OBJ0, geom=None)}), [0.3, 0.2, 1.0])
print("spline wrap checked")

print(f"\nNUMERIC TESTS: {passed} passed, {len(fails)} failed")
for f in fails[:25]: print("  FAIL", f)
sys.exit(1 if fails else 0)
