import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
PKG = _os.path.join(ROOT, "wilma4d")
TESTS = _os.path.join(ROOT, "tests")
"""Draw every panel / menu with a fake Blender UI (both input-access styles) to catch runtime errors."""
import sys, types, runpy
import numpy as np
ns = runpy.run_path(TESTS + '/strict_mock.py')
bpy = sys.modules['bpy']

class Fake:                       # absorbs any layout call, records operators' property assignments
    def __init__(s): s.calls = []
    def __getattr__(s, n):
        if n.startswith('__'): raise AttributeError(n)
        def f(*a, **k):
            s.calls.append((n, a, k)); return Fake()
        return f
class Base:  # bpy.types.* bases
    pass
for nm in ('Operator', 'Panel', 'Menu', 'UIList', 'PropertyGroup', 'Object', 'WindowManager', 'Collection'):
    setattr(bpy.types, nm, type(nm, (Base,), {}))
tm = types.ModuleType('bpy.types'); tm.__dict__.update(vars(bpy.types)); bpy.types = tm; sys.modules['bpy.types'] = tm
bpy.props = types.ModuleType('bpy.props')
for nm in ('BoolProperty', 'CollectionProperty', 'EnumProperty', 'IntProperty', 'PointerProperty', 'StringProperty', 'FloatProperty'):
    setattr(bpy.props, nm, lambda *a, **k: None)
sys.modules['bpy.props'] = bpy.props
um = types.ModuleType('bpy.utils'); um.register_class = lambda c: None; um.unregister_class = lambda c: None
pm = types.ModuleType('bpy.utils.previews'); um.previews = pm; bpy.utils = um
sys.modules['bpy.utils'] = um; sys.modules['bpy.utils.previews'] = pm
bpy.app = types.SimpleNamespace(handlers=types.SimpleNamespace(persistent=lambda f: f, load_post=[]))
hh = types.ModuleType('bpy.app.handlers'); hh.persistent = lambda f: f
sys.modules['bpy.app'] = bpy.app; sys.modules['bpy.app.handlers'] = hh
bpy.path = types.SimpleNamespace(abspath=lambda p: p)
sys.modules['bmesh'] = types.ModuleType('bmesh')
sys.modules['gpu'] = types.ModuleType('gpu')
bpy.data.objects = {}   # replaced below
import importlib
core = importlib.import_module('wilma4d.core'); groups = importlib.import_module('wilma4d.groups')
ui = importlib.import_module('wilma4d.ui'); ops = importlib.import_module('wilma4d.operators')
morph = importlib.import_module('wilma4d.morph'); ov = importlib.import_module('wilma4d.overlay')
print("modules import OK")

class FakeMod:
    type = 'NODES'
    def __init__(s, ng, name, vals, style):
        s.node_group = ng; s.name = name; s.show_expanded = True; s.show_viewport = True; s.vals = vals
        s.id_data = types.SimpleNamespace(update_tag=lambda: None)
        if style == 'rna52':
            class Item:
                def __init__(i, k): i.k = k
                @property
                def value(i): return vals[i.k]
                @value.setter
                def value(i, v): vals[i.k] = v
                def path_from_id(i, a): return f'modifiers["{name}"].properties.inputs.{i.k}.{a}'
            s.properties = types.SimpleNamespace(inputs=types.SimpleNamespace(**{k: Item(k) for k in vals}))
    # ID-property style access (<= 5.1)
    def get(s, k, d=None): return s.vals.get(k, d)
    def __getitem__(s, k): return s.vals[k]
    def __setitem__(s, k, v): s.vals[k] = v
def make_mod(key, style):
    ng = groups.ensure(key)
    vals = {it.identifier: it.default_value for it in ng.interface.items_tree if it.in_out == 'INPUT'}
    return FakeMod(ng, ng['w4d_name'], vals, style)
class Mods(list):
    active = None
    def get(self, name, d=None):
        return next((m for m in self if m.name == name), d)
mu = types.ModuleType('mathutils'); mu.Vector = lambda v: np.array(v, float)
mu.noise = types.SimpleNamespace(noise_vector=lambda v: np.array([0.5, 0.5, 0.5]))
sys.modules['mathutils'] = mu
class Obj(types.SimpleNamespace):
    def get(s, k, d=None): return s.__dict__.get('_props', {}).get(k, d)
def make_obj(name, mods, typ='MESH', **props):
    o = Obj(name=name, type=typ, modifiers=Mods(mods), _props=props, vertex_groups=[], users_collection=[], w4d_morph=[], w4d_morph_index=0,
            w4d_morph_mode='SMOOTH', w4d_show_path=True, constraints=[], w4d_morph_target=None, w4d_morph_target_influence=1.0)
    return o
class Ctx(types.SimpleNamespace): pass

problems = 0
def run(label, fn):
    global problems
    try: fn(); print("  ok  ", label)
    except Exception as e:
        import traceback; problems += 1; print("  FAIL", label, "->", type(e).__name__, e); traceback.print_exc(limit=3)

def draw(cls, obj, active=None):
    inst = cls.__new__(cls); inst.layout = Fake()
    cls.draw(inst, Ctx(object=obj, active_object=obj, window_manager=types.SimpleNamespace(w4d_show_overlay=True)))
    return inst.layout

for style in ('idprop', 'rna52'):
    print(f"--- input style: {style}")
    def S(m, name, v): core.set_input(m, name, v)
    # cloner, all 8 modes
    cm = make_mod('Cloner', style); host = make_obj('Cloner', [cm])
    for mode in range(8):
        S(cm, 'Mode', mode); run(f"Cloner panel mode {mode}", lambda: draw(ui.W4D_PT_cloner, host))
    assert core.get_input(cm, 'Mode') == 7
    # effector with 3 field layers (mixed shapes), all effector kinds
    for kind in groups.EFFECTOR_KINDS:
        em = make_mod(f'Effector_{kind}', style); eo = make_obj('E', [em])
        for n, shape in ((1, 0), (2, 7), (3, 8)):
            S(em, f'F{n} Use', True); S(em, f'F{n} Shape', shape)
            emp = make_obj(f'Field{n}', [], 'EMPTY', w4d_role='field', w4d_owner='E', w4d_mod=em.name, w4d_layer=n)
            S(em, f'F{n} Object', emp)
        run(f"Effector {kind} panel (3 layers)", lambda: draw(ui.W4D_PT_effector, eo))
        for shape in range(10):
            S(em, 'F2 Shape', shape); run(f"  layer shape {shape}", lambda: draw(ui.W4D_PT_effector, eo))
    # deformers
    for kind in groups.DEFORMER_KINDS:
        dm = make_mod(f'Deformer_{kind}', style); do = make_obj('D', [dm])
        run(f"Deformer {kind} panel", lambda: draw(ui.W4D_PT_deformer, do))
    dm = make_mod('Deformer_SplineWrap', style); do = make_obj('D', [dm])
    for fit in (False, True):
        S(dm, 'Fit Spline', fit); run(f'SplineWrap panel fit={fit}', lambda: draw(ui.W4D_PT_deformer, do))
    # generators
    for key in ('Sweep', 'Loft', 'Lathe', 'Atom', 'Text'):
        gm = make_mod(key, style); go_ = make_obj('G', [gm])
        if key == 'Sweep':
            for use in (False, True):
                S(gm, 'Use Profile Object', use); S(gm, 'Use Taper Curve', use); S(gm, 'Use Twist Curve', use)
                run("Sweep panel use_profile/taper/twist curve=%s" % use, lambda: draw(ui.W4D_PT_generator, go_))
        elif key == 'Atom':
            for use in (False, True):
                S(gm, 'Use Atom Object', use); run("Atom panel use_object=%s" % use, lambda: draw(ui.W4D_PT_generator, go_))
        else:
            run(f"{key} panel", lambda: draw(ui.W4D_PT_generator, go_))
    # Fields panel: from the host (active modifier) and from an active field empty, incl. reorder logic
    for kind in ('Effector_Plain', 'Deformer_Bend'):
        em = make_mod(kind, style); eo = make_obj('E2', [em]); eo.modifiers.active = em
        bpy.data.objects = {'E2': eo}
        for n, shape in ((1, 0), (2, 7), (4, 9)):
            S(em, f'F{n} Use', True); S(em, f'F{n} Shape', shape); S(em, f'F{n} Blend', n % 7)
            S(em, f'F{n} Object', make_obj(f'Fld{n}', [], 'EMPTY', w4d_role='field', w4d_owner='E2', w4d_mod=em.name, w4d_layer=n))
        run(f"Fields panel from host ({kind})", lambda: (ui.W4D_PT_field.poll(Ctx(object=eo)) or (_ for _ in ()).throw(AssertionError('poll false')), draw(ui.W4D_PT_field, eo)))
        emp = core.get_input(em, 'F2 Object')
        run(f"Fields panel from field empty ({kind})", lambda: (ui.W4D_PT_field.poll(Ctx(object=emp)) or (_ for _ in ()).throw(AssertionError('poll false')), draw(ui.W4D_PT_field, emp)))
        assert core.active_layers(em) == [1, 2, 4], core.active_layers(em)
        # simulate the move operator's swap of layer 2 <-> 4 and check consistency
        a_, b_ = 2, 4
        before = {s_: (core.get_input(em, f'F{a_} {s_}'), core.get_input(em, f'F{b_} {s_}')) for s_ in core.LAYER_SUFFIXES}
        for s_ in core.LAYER_SUFFIXES:
            va, vb = core.get_input(em, f'F{a_} {s_}'), core.get_input(em, f'F{b_} {s_}')
            core.set_input(em, f'F{a_} {s_}', vb); core.set_input(em, f'F{b_} {s_}', va)
        for s_, (va, vb) in before.items():
            assert core.get_input(em, f'F{a_} {s_}') == vb and core.get_input(em, f'F{b_} {s_}') == va, s_
        print("  ok   layer swap keeps every parameter")
    # main panel, menus, about, camera morph
    run("Main panel", lambda: draw(ui.W4D_PT_main, None))
    for m in (ui.W4D_MT_cloner, ui.W4D_MT_effector, ui.W4D_MT_field, ui.W4D_MT_deformer, ui.W4D_MT_generator, ui.W4D_MT_add):
        def dm_(m=m):
            inst = m.__new__(m); inst.layout = Fake(); m.draw(inst, Ctx())
        run(f"Menu {m.bl_label}", dm_)
    cam = make_obj('Morph', [], 'CAMERA', w4d_role='morph'); cam.w4d_morph = [types.SimpleNamespace(camera=1), types.SimpleNamespace(camera=2)]
    run("Camera Morph panel", lambda: draw(ui.W4D_PT_camera, cam))
    run("About panel", lambda: draw(ui.W4D_PT_about, None))

# overlay: draw-lines for each field layer + deformer previews, using fake modifiers
for style in ('idprop', 'rna52'):
    em = make_mod('Effector_Plain', style); S = core.set_input
    ov.get_input = core.get_input
    for shape in range(10):
        S(em, 'F1 Shape', shape); S(em, 'F1 Use', True)
        o, i = ov.field_lines(int(core.get_input(em, 'F1 Shape')), float(core.get_input(em, 'F1 Falloff')), float(core.get_input(em, 'F1 Tube')))
        assert np.isfinite(o).all()
    for kind in groups.DEFORMER_KINDS:
        dm = make_mod(f'Deformer_{kind}', style)
        u, d = ov.lattice_lines(kind, dm, 0.3); assert np.isfinite(d).all() and u.shape == d.shape
print("overlay inputs OK (both styles)")
print("\nUI TEST:", "all fine" if problems == 0 else f"{problems} problem(s)")
sys.exit(1 if problems else 0)
