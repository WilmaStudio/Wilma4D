import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
PKG = _os.path.join(ROOT, "wilma4d")
TESTS = _os.path.join(ROOT, "tests")
import sys, types, numpy as np
bpy = types.ModuleType("bpy")
props = types.ModuleType("bpy.props"); 
for nme in ("BoolProperty","CollectionProperty","EnumProperty","IntProperty","PointerProperty","FloatProperty"): setattr(props, nme, lambda *a, **k: None)
tys = types.ModuleType("bpy.types"); tys.PropertyGroup = object; tys.Object = object
bpy.types = tys; bpy.props = props
sys.modules.update({"bpy": bpy, "bpy.props": props, "bpy.types": tys})
pkg = types.ModuleType("wilma4d"); pkg.__path__ = [PKG]; sys.modules["wilma4d"] = pkg
import importlib; m = importlib.import_module("wilma4d.morph")
worst = 0.0; longest = 0
for mode in ("LINEAR","SMOOTH","BSPLINE"):
    for n in (2,3,4,7,12):
        for name, expr, vars_ in m.build_plan(mode, n):
            longest = max(longest, len(expr))
        bl = np.linspace(0, n-1, 41)
        W = m.weights(mode, n, bl); R = m.rot_weights(mode, n, bl)
        assert np.allclose(W.sum(1), 1.0, atol=1e-5), (mode, n, W.sum(1))
        assert np.allclose(R.sum(1), 1.0, atol=1e-5) and (R >= -1e-7).all(), (mode, n)
        for b in bl:
            w, r = m.eval_plan(mode, n, b)
            i = int(round(b/(bl[1]-bl[0])))
            worst = max(worst, abs(w - W[i]).max(), abs(r - R[i]).max())
        # endpoints hit the first / last camera
        locs = np.arange(n, dtype=float)[:, None] * np.array([[1.0, 2.0, 3.0]])
        p = m.path_points(mode, locs, 8)
        assert np.allclose(p[0], locs[0], atol=1e-4) and np.allclose(p[-1], locs[-1], atol=1e-4), (mode, n, p[0], p[-1])
        if mode in ("LINEAR","SMOOTH"):  # these pass through every camera
            for k in range(n):
                assert np.allclose(m.weights(mode, n, [k])[0], np.eye(n)[k], atol=1e-6), (mode, n, k)
print("driver expressions == python weights, max diff", worst, "| longest expression", longest, "chars (limit 255)")
assert longest < 255 and worst < 1e-6
# smoothness: B-spline path has no velocity jump, linear has
for mode in ("LINEAR","SMOOTH","BSPLINE"):
    locs = np.array([[0,0,0],[1,0,0],[1,1,0],[2,1,0]], float)
    p = m.path_points(mode, locs, 40); v = np.diff(p, axis=0); acc = np.abs(np.diff(v, axis=0)).max()
    print(f"{mode:8s} max step change {acc:.4f}")
print("MORPH MATH OK")
