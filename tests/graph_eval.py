"""Tiny interpreter for the (mock) node graphs built by Wilma4D: evaluates field/math nodes numerically."""
import math, numpy as np
from wilma4d.nodeutil import nin, nout

def vec(x):
    if isinstance(x, (tuple, list, np.ndarray)) and np.size(x) == 3: return np.array(x, dtype=float)
    return np.full(3, float(np.mean(x)) if np.size(x) > 1 else float(x))
def fl(x):
    return float(np.mean(x)) if np.size(x) > 1 else float(x)

def euler_matrix(e):
    x, y, z = e
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    Rx = np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]]); Ry = np.array([[cy,0,sy],[0,1,0],[-sy,0,cy]]); Rz = np.array([[cz,-sz,0],[sz,cz,0],[0,0,1]])
    return Rz @ Ry @ Rx
def axis_matrix(ax, a):
    ax = ax / (np.linalg.norm(ax) or 1.0); x, y, z = ax; c, s = math.cos(a), math.sin(a); C = 1 - c
    return np.array([[c+x*x*C, x*y*C-z*s, x*z*C+y*s],[y*x*C+z*s, c+y*y*C, y*z*C-x*s],[z*x*C-y*s, z*y*C+x*s, c+z*z*C]])

class Ctx:
    def __init__(self, inputs=None, pos=(0,0,0), index=0, count=1, secs=0.0, frame=1.0, profile=None, cyclic=False, spl=1):
        self.inputs = inputs or {}; self.pos = np.array(pos, float); self.index = index; self.count = count
        self.secs = secs; self.frame = frame; self.profile = profile or []; self.cyclic = cyclic; self.spl = spl; self.t = 0.0; self.memo = {}

class Ev:
    cache = {}
    def __init__(self, tree):
        self.tree = tree; self.links = {id(l.to_socket): l.from_socket for l in tree.links}
    @classmethod
    def of(cls, tree):
        if id(tree) not in cls.cache: cls.cache[id(tree)] = Ev(tree)
        return cls.cache[id(tree)]
    def socket(self, sock, ctx):
        src = self.links.get(id(sock))
        if src is not None: return self.out(src, ctx)
        return sock.default_value
    def idx(self, node, sock, outputs=False):
        return (node.outputs if outputs else node.inputs).l.index(sock)
    def inp(self, node, i, ctx):
        if i >= len(node.inputs.l): return 0.0
        return self.socket(node.inputs.l[i], ctx)
    def out(self, so, ctx):
        key = id(so)
        if key in ctx.memo: return ctx.memo[key]
        r = self._out(so, ctx); ctx.memo[key] = r; return r
    def _out(self, so, ctx):
        n = so.node; t = n.bl_idname
        N = lambda name: self.socket(nin(n, name), ctx)
        if t == 'NodeGroupInput': return ctx.inputs[so.name]
        if t == 'GeometryNodeInputPosition': return ctx.pos
        if t == 'GeometryNodeInputIndex': return float(ctx.index)
        if t == 'GeometryNodeInputSceneTime': return ctx.secs if so.name == 'Seconds' else ctx.frame
        if t == 'GeometryNodeObjectInfo':
            o = N('Object')
            if so.name == 'Geometry': return o.get('geom') if o else None
            return {'Location': o['loc'], 'Rotation': o['rot'], 'Scale': o['scl']}[so.name]
        if t == 'ShaderNodeCombineXYZ': return np.array([fl(self.inp(n, i, ctx)) for i in range(3)])
        if t == 'ShaderNodeSeparateXYZ': return float(vec(self.inp(n, 0, ctx))[self.idx(n, so, True)])
        if t == 'ShaderNodeMath':
            a = fl(self.inp(n, 0, ctx)); b = fl(self.inp(n, 1, ctx)); c = fl(self.inp(n, 2, ctx)); op = n.operation
            f = {'ADD': lambda: a+b, 'SUBTRACT': lambda: a-b, 'MULTIPLY': lambda: a*b, 'DIVIDE': lambda: a/b if b else 0.0,
                 'MULTIPLY_ADD': lambda: a*b+c, 'SINE': lambda: math.sin(a), 'COSINE': lambda: math.cos(a),
                 'ARCTAN2': lambda: math.atan2(a, b), 'ARCCOSINE': lambda: math.acos(max(-1, min(1, a))), 'ABSOLUTE': lambda: abs(a),
                 'MINIMUM': lambda: min(a, b), 'MAXIMUM': lambda: max(a, b), 'GREATER_THAN': lambda: float(a > b),
                 'COMPARE': lambda: float(abs(a-b) <= max(c, 0)), 'FRACT': lambda: a - math.floor(a), 'SQRT': lambda: math.sqrt(a) if a > 0 else 0.0,
                 'SIGN': lambda: float((a > 0) - (a < 0)), 'FLOOR': lambda: float(math.floor(a)), 'ROUND': lambda: float(math.floor(a + 0.5)),
                 'FLOORED_MODULO': lambda: a - b*math.floor(a/b) if b else 0.0}[op]()
            return min(1.0, max(0.0, f)) if getattr(n, 'use_clamp', False) else f
        if t == 'ShaderNodeVectorMath':
            a = vec(self.inp(n, 0, ctx)); b = vec(self.inp(n, 1, ctx)); sc = fl(self.inp(n, 3, ctx)); op = n.operation
            if op in ('LENGTH', 'DOT_PRODUCT', 'DISTANCE'):
                return float(np.linalg.norm(a) if op == 'LENGTH' else a @ b if op == 'DOT_PRODUCT' else np.linalg.norm(a-b))
            if op == 'CROSS_PRODUCT': return np.cross(a, b)
            return {'ADD': lambda: a+b, 'SUBTRACT': lambda: a-b, 'MULTIPLY': lambda: a*b,
                    'DIVIDE': lambda: np.where(b != 0, a/np.where(b != 0, b, 1), 0.0), 'SCALE': lambda: a*sc,
                    'NORMALIZE': lambda: a/np.linalg.norm(a) if np.linalg.norm(a) else a*0, 'MAXIMUM': lambda: np.maximum(a, b)}[op]()
        if t == 'ShaderNodeMapRange':
            v, fmin, fmax, tmin, tmax = (fl(N(k)) for k in ('Value', 'From Min', 'From Max', 'To Min', 'To Max'))
            x = (v - fmin)/(fmax - fmin) if fmax != fmin else 0.0
            if n.clamp: x = min(1.0, max(0.0, x))
            if n.interpolation_type == 'SMOOTHSTEP': x = x*x*(3-2*x)
            return tmin + x*(tmax - tmin)
        if t == 'FunctionNodeCompare':
            a, b = N('A'), N('B')
            if n.data_type == 'STRING': return float(a != b) if n.operation == 'NOT_EQUAL' else float(a == b)
            return float(fl(a) == fl(b))
        if t == 'GeometryNodeSwitch':
            return N('True') if fl(N('Switch')) else N('False')
        if t == 'ShaderNodeVectorRotate':
            v = vec(N('Vector'))
            if n.rotation_type == 'EULER_XYZ':
                R = euler_matrix(vec(N('Rotation'))); return (R.T if n.invert else R) @ v
            return axis_matrix(vec(N('Axis')), fl(N('Angle'))) @ v
        if t == 'ShaderNodeTexNoise': return 0.5 if so.name == 'Fac' else np.full(3, 0.5)
        if t == 'FunctionNodeRandomValue': return 0.5
        if t == 'GeometryNodeImageTexture': return 0.0
        if t == 'GeometryNodeInputNamedAttribute': return 0.0
        if t == 'GeometryNodeAttributeDomainSize':
            return float({'Instance Count': ctx.count, 'Point Count': len(ctx.profile), 'Spline Count': ctx.spl}[so.name])
        if t == 'GeometryNodeSplineParameter': return float(ctx.t)
        if t in ('GeometryNodeTrimCurve', 'GeometryNodeSetCurveTilt'): return N('Curve')
        if t == 'GeometryNodeCurveLength':
            g = N('Curve'); return float(g['length']) if g else 0.0
        if t == 'GeometryNodeSampleCurve':
            g = N('Curves'); f = fl(N('Factor'))
            if not g: return np.zeros(3)
            P, T_, N_ = g['fn'](f); return np.array({'Position': P, 'Tangent': T_, 'Normal': N_}[so.name], float)
        if t == 'GeometryNodeBoundBox':
            g = N('Geometry'); return np.array(g['min' if so.name == 'Min' else 'max'], float)
        if t == 'GeometryNodeInputSplineCyclic': return float(ctx.cyclic)
        if t == 'GeometryNodeSampleIndex':
            i = int(round(fl(N('Index'))))
            if n.data_type == 'BOOLEAN': return float(ctx.cyclic)
            return np.array([float(i), 0.0, 0.0]) if not ctx.profile else np.array(ctx.profile[i], float)
        if t == 'GeometryNodeGroup':
            tree = n.node_tree; sub = Ctx(inputs={s.name: self.socket(s, ctx) for s in n.inputs},
                                         pos=ctx.pos, index=ctx.index, count=ctx.count, secs=ctx.secs, frame=ctx.frame); sub.t = ctx.t
            ev = Ev.of(tree); go = next(x for x in tree.nodes if x.bl_idname == 'NodeGroupOutput')
            return ev.socket(nin(go, so.name), sub)
        raise NotImplementedError(f"{t}.{so.name}")
