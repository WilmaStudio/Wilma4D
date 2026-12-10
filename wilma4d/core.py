"""Shared helpers: modifier access, input get/set, menu data."""
import bpy
import bmesh

from .groups import LAYERS, LAYER_SPECS, ensure

# (label, builtin icon)
CLONER_MODES = [
    ("Linear", "MOD_ARRAY"), ("Radial", "MESH_CIRCLE"), ("Grid", "MESH_GRID"),
    ("Honeycomb", "MOD_WIREFRAME"), ("Object", "OBJECT_DATA"), ("Curve", "CURVE_PATH"),
    ("Surface", "MOD_SHRINKWRAP"), ("Volume", "MESH_CUBE"),
]
EFFECTORS = [
    ("Plain", "FORCE_FORCE"), ("Random", "FORCE_TURBULENCE"), ("Step", "MOD_BUILD"),
    ("Delay", "TIME"), ("Wave", "MOD_WAVE"), ("Target", "CON_TRACKTO"),
    ("Push Apart", "FORCE_LENNARDJONES"),
]
# (label, builtin icon, empty display type)
FIELDS = [
    ("Sphere", "MESH_UVSPHERE", "SPHERE"), ("Box", "MESH_CUBE", "CUBE"),
    ("Cylinder", "MESH_CYLINDER", "CIRCLE"), ("Linear", "IPO_LINEAR", "SINGLE_ARROW"),
    ("Radial", "MESH_CIRCLE", "ARROWS"), ("Noise", "FORCE_TURBULENCE", "PLAIN_AXES"),
    ("Random", "FORCE_CHARGE", "PLAIN_AXES"), ("Torus", "MESH_TORUS", "CIRCLE"),
    ("Sound", "SOUND", "SPHERE"), ("Shader", "TEXTURE", "PLAIN_AXES"),
]
DEFORMERS = [
    ("Bend", "MOD_SIMPLEDEFORM"), ("Twist", "FORCE_VORTEX"), ("Taper", "MOD_LATTICE"),
    ("Bulge", "MOD_CAST"), ("Shear", "MOD_WARP"), ("Squash", "MOD_MESHDEFORM"),
    ("Wave", "MOD_WAVE"), ("Displacer", "MOD_DISPLACE"), ("Spherify", "MESH_UVSPHERE"),
    ("Spline Wrap", "CURVE_PATH"),
]
# (key, label, icon)
GENERATORS = [
    ("Loft", "Loft", "SURFACE_NSURFACE"), ("Lathe", "Lathe", "MOD_SCREW"),
    ("Sweep", "Sweep", "MOD_CURVE"), ("Atom", "Atom Array", "MOD_PARTICLES"),
    ("Text", "Text", "FONT_DATA"),
]
# Lathe axis choices
AXES = [("X", "EVENT_X"), ("Y", "EVENT_Y"), ("Z", "EVENT_Z")]
# Field layer blend modes (same order as groups.BLEND_MODES)
BLEND_MODES = [("Normal", "NONE"), ("Add", "ADD"), ("Subtract", "REMOVE"), ("Multiply", "X"),
               ("Min", "TRIA_DOWN"), ("Max", "TRIA_UP"), ("Diff", "ARROW_LEFTRIGHT")]

_valid_icons = None


def safe_icon(name, fallback="DOT"):
    global _valid_icons
    if _valid_icons is None:
        try:
            _valid_icons = set(
                bpy.types.UILayout.bl_rna.functions["prop"].parameters["icon"].enum_items.keys())
        except Exception:
            _valid_icons = set()
    return name if (not _valid_icons or name in _valid_icons) else fallback


# ---- modifiers ------------------------------------------------------------
def is_w4d(mod, kind=None):
    if mod.type != "NODES" or mod.node_group is None:
        return False
    k = mod.node_group.get("w4d_kind")
    return k is not None and (kind is None or k == kind)


def w4d_mods(obj, kind=None):
    return [m for m in obj.modifiers if is_w4d(m, kind)] if obj else []


def inputs_info(ng):
    """name -> (identifier, socket_type) for the group's inputs."""
    d = {}
    for it in ng.interface.items_tree:
        if it.item_type == "SOCKET" and it.in_out == "INPUT":
            d[it.name] = (it.identifier, it.socket_type)
    return d


def coerce(stype, v):
    if v is None:
        return None
    if stype == "NodeSocketBool":
        return bool(v)
    if stype == "NodeSocketInt":
        return int(v)
    if stype.startswith("NodeSocketFloat"):
        return float(v)
    if stype.startswith("NodeSocketVector"):
        return tuple(float(x) for x in v)
    return v


# Blender <= 5.1 keeps Geometry Nodes modifier inputs as ID properties (mod["Socket_2"]);
# Blender 5.2+ moved them to RNA (mod.properties.inputs.Socket_2.value). Support both.
def runtime_item(mod, ident):
    try:
        props = getattr(mod, "properties", None)
        inputs = getattr(props, "inputs", None) if props is not None else None
        if inputs is not None:
            return getattr(inputs, ident, None)
    except (AttributeError, ReferenceError, TypeError):
        pass
    return None


def set_input(mod, name, value):
    ident, st = inputs_info(mod.node_group)[name]
    value = coerce(st, value)
    item = runtime_item(mod, ident)
    if item is not None:
        item.value = value
    elif value is None:  # clearing an object / image pointer stored as ID property
        try:
            mod[ident] = None
        except (TypeError, ValueError, KeyError):
            try:
                del mod[ident]
            except (TypeError, ValueError, KeyError):
                pass
    else:
        mod[ident] = value
    mod.id_data.update_tag()


def get_input(mod, name, default=None):
    info = inputs_info(mod.node_group)
    if name not in info:
        return default
    ident = info[name][0]
    item = runtime_item(mod, ident)
    if item is not None:
        return getattr(item, "value", default)
    return mod.get(ident, default)


def input_path(mod, name):
    """Keyframe / driver data path of one input, relative to the owning object."""
    ident = inputs_info(mod.node_group)[name][0]
    item = runtime_item(mod, ident)
    if item is not None:
        try:
            return item.path_from_id("value")
        except (AttributeError, ValueError, TypeError):
            return f'modifiers["{mod.name}"].properties.inputs.{ident}.value'
    return f'modifiers["{mod.name}"]["{ident}"]'



def key_of(label):
    """'Push Apart' -> 'PushApart' (node group key); also enum identifier helper."""
    return label.replace(" ", "")


def enum_id(label):
    return label.upper().replace(" ", "_")


def add_modifier(obj, key, label=None):
    ng = ensure(key)
    mod = obj.modifiers.new(label or ng["w4d_name"], "NODES")
    mod.node_group = ng
    return mod


def warnings_for(mod):
    """Text describing broken links in the groups used by this modifier (empty if fine)."""
    out = []
    for name in (mod.node_group.name, "W4D_Field"):
        ng = bpy.data.node_groups.get(name)
        if ng is not None and ng.get("w4d_warn"):
            out.append(f"{name}: {ng['w4d_warn']}")
    return " | ".join(out)


# ---- objects --------------------------------------------------------------
def cursor_loc(context):
    return context.scene.cursor.location.copy()


# Outliner colour tags per section
COLOR_TAGS = {"cloner": "COLOR_04", "generator": "COLOR_03", "deformer": "COLOR_05",
              "field": "COLOR_02", "camera": "COLOR_01"}


def make_collection(context, name, section=None, parent=None):
    col = bpy.data.collections.new(name)
    (parent or context.collection).children.link(col)
    if section in COLOR_TAGS:
        col.color_tag = COLOR_TAGS[section]
    return col


def move_to(obj, col):
    """Make `col` the only collection of `obj`."""
    for c in list(obj.users_collection):
        if c is not col:
            c.objects.unlink(obj)
    if obj.name not in col.objects:
        col.objects.link(obj)


def helper_collection(context, owner, label, section):
    """Collection for Field / Deformer helper empties of `owner` (created once, inside owner's collection)."""
    key = f"w4d_col_{label}"
    col = bpy.data.collections.get(owner.get(key, ""))
    if col is None:
        parent = owner.users_collection[0] if owner.users_collection else context.collection
        col = make_collection(context, label, section, parent)
        owner[key] = col.name
    return col


def new_point_object(context, name, collection=None):
    """One-vertex mesh used as the 'host' of generators / cloners."""
    me = bpy.data.meshes.new(name)
    me.from_pydata([(0.0, 0.0, 0.0)], [], [])
    me.update()
    o = bpy.data.objects.new(name, me)
    (collection or context.collection).objects.link(o)
    o.location = cursor_loc(context)
    return o


def new_cube_object(context, name="Clone Cube", size=0.5, collection=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=size)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    (collection or context.collection).objects.link(o)
    return o


def make_active(context, obj):
    for o in list(context.selected_objects):
        o.select_set(False)
    obj.select_set(True)
    context.view_layer.objects.active = obj


def owner_of(obj):
    """Host object of a Field / Deformer helper empty (or the object itself)."""
    if obj is not None and obj.get("w4d_role") in ("field", "deformer"):
        return bpy.data.objects.get(obj.get("w4d_owner", ""))
    return obj


LAYER_SUFFIXES = [suffix for suffix, *_ in LAYER_SPECS]


def active_layers(mod):
    """Field layers of an Effector / Deformer that are enabled or hold an object."""
    return [n for n in range(1, LAYERS + 1)
            if get_input(mod, f"F{n} Use") or get_input(mod, f"F{n} Object") is not None]
