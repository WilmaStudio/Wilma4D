"""Tiny helpers to build Geometry Nodes groups from Python."""
import re

import bpy
from . import palette


# Compatibility problems found while building a group (missing properties / sockets ...).
# They are collected instead of aborting, then reported by finish() / the Self-Test button.
ISSUES = []


class _Null:
    """Stand-in for a socket that does not exist in this Blender version."""
    type = None
    name = "<missing>"


def _usable(s):
    return getattr(s, "enabled", True) and not getattr(s, "is_unavailable", False)


def nin(node, key):
    """Input socket by index or name (prefers enabled sockets, e.g. Switch / Random Value)."""
    if isinstance(key, int):
        return node.inputs[key]
    for s in node.inputs:
        if s.name == key and _usable(s):
            return s
    for s in node.inputs:
        if s.name == key:
            return s
    try:
        return node.inputs[key]
    except (KeyError, IndexError):
        ISSUES.append(f"{node.bl_idname}: missing input '{key}'")
        return _Null()


def nout(node, key):
    if isinstance(key, int):
        return node.outputs[key]
    for s in node.outputs:
        if s.name == key and _usable(s):
            return s
    for s in node.outputs:
        if s.name == key:
            return s
    try:
        return node.outputs[key]
    except (KeyError, IndexError):
        ISSUES.append(f"{node.bl_idname}: missing output '{key}'")
        return _Null()


def _norm(x):
    return re.sub("[^a-z0-9]", "", str(x).lower())


def _set_menu_socket(node, prop, value):
    """Newer Blender versions turn some node enum *properties* into *menu sockets*
    (e.g. Mesh to Volume 'Resolution Mode'). Find that socket and pick the matching item,
    whatever spelling this version uses ('VOXEL_AMOUNT' / 'Amount' / 'Voxel Amount' ...)."""
    sname = prop.replace("_", " ").title()
    sock = next((s for s in node.inputs if s.name == sname), None)
    if sock is None or not hasattr(sock, "default_value"):
        return False
    words = str(value).split("_")
    cands = [value, " ".join(w.title() for w in words)]
    cands += [" ".join(w.title() for w in words[i:]) for i in range(1, len(words))]
    err = None
    for c in cands:
        try:
            sock.default_value = c
            if str(sock.default_value) == c:
                return True
        except (TypeError, ValueError) as e:
            err = e
    if err is not None:  # the error text lists the valid items: match them loosely
        items = re.findall(r"'([^']+)'", str(err))
        nv = _norm(value)
        best = ([i for i in items if _norm(i) == nv] or [i for i in items if _norm(i) and _norm(i) in nv]
                or [i for i in items if nv in _norm(i)])
        for c in best:
            try:
                sock.default_value = c
                if str(sock.default_value) == c:
                    return True
            except (TypeError, ValueError):
                pass
    return False


def set_node_prop(node, prop, value):
    try:
        setattr(node, prop, value)
        return True
    except (AttributeError, TypeError, ValueError) as e:
        if isinstance(value, str) and _set_menu_socket(node, prop, value):
            return True
        ISSUES.append(f"{node.bl_idname}.{prop}={value!r}: {str(e)[:60]}")
        return False


class Builder:
    def __init__(self, nt):
        self.nt = nt
        self._i = 0

    # ---- nodes -------------------------------------------------------
    def n(self, idname, **props):
        node = self.nt.nodes.new(idname)
        for k, v in props.items():
            set_node_prop(node, k, v)
        node.location = ((self._i % 9) * 210, -(self._i // 9) * 190)
        self._i += 1
        return node

    def put(self, sock, v):
        """Link a socket, or assign a constant."""
        if isinstance(v, _Null) or isinstance(sock, _Null):
            return
        if isinstance(v, bpy.types.NodeSocket):
            ft, tt = getattr(v, "type", None), getattr(sock, "type", None)
            if ft == "VECTOR" and tt == "ROTATION":
                c = self.n("FunctionNodeEulerToRotation")
                self.nt.links.new(v, c.inputs[0])
                v = c.outputs[0]
            elif ft == "ROTATION" and tt == "VECTOR":
                c = self.n("FunctionNodeRotationToEuler")
                self.nt.links.new(v, c.inputs[0])
                v = c.outputs[0]
            self.nt.links.new(v, sock)
        elif v is not None:
            try:
                sock.default_value = v
            except (AttributeError, TypeError, ValueError) as e:
                ISSUES.append(f"{sock.node.bl_idname}.{sock.name} <- {v!r}: {str(e)[:50]}")

    def fill(self, node, **kw):
        """node inputs by name; underscores stand for spaces (Start_Location)."""
        for k, v in kw.items():
            self.put(nin(node, k.replace("_", " ")), v)
        return node

    # ---- math --------------------------------------------------------
    def m(self, op, a, b=None, c=None, clamp=False):
        node = self.n("ShaderNodeMath", operation=op)
        if clamp:
            node.use_clamp = True
        for i, v in enumerate((a, b, c)):
            if v is not None:
                self.put(node.inputs[i], v)
        return node.outputs[0]

    def vm(self, op, a, b=None, scale=None, c=None):
        node = self.n("ShaderNodeVectorMath", operation=op)
        self.put(node.inputs[0], a)
        if b is not None:
            self.put(node.inputs[1], b)
        if c is not None:
            self.put(node.inputs[2], c)
        if scale is not None:
            self.put(node.inputs[3], scale)
        return node.outputs[0]

    def vms(self, op, a, b=None):
        """Vector math with a scalar result (LENGTH, DISTANCE, DOT_PRODUCT)."""
        node = self.n("ShaderNodeVectorMath", operation=op)
        self.put(node.inputs[0], a)
        if b is not None:
            self.put(node.inputs[1], b)
        return node.outputs[1]

    def comb(self, x, y, z):
        node = self.n("ShaderNodeCombineXYZ")
        for i, v in enumerate((x, y, z)):
            self.put(node.inputs[i], v)
        return node.outputs[0]

    def sep(self, v):
        node = self.n("ShaderNodeSeparateXYZ")
        self.put(node.inputs[0], v)
        return node.outputs[0], node.outputs[1], node.outputs[2]

    def lerp(self, a, b, t):
        return self.m("MULTIPLY_ADD", self.m("SUBTRACT", b, a), t, a)

    def vlerp(self, a, b, t):
        return self.vm("ADD", a, self.vm("SCALE", self.vm("SUBTRACT", b, a), scale=t))


# ---- interface helpers -------------------------------------------------
# Blender 4.x interface sockets only know the base types; the subtype is a separate property.
SUBTYPES = {
    "NodeSocketFloatFactor": ("NodeSocketFloat", "FACTOR"),
    "NodeSocketFloatAngle": ("NodeSocketFloat", "ANGLE"),
    "NodeSocketFloatDistance": ("NodeSocketFloat", "DISTANCE"),
    "NodeSocketVectorTranslation": ("NodeSocketVector", "TRANSLATION"),
    "NodeSocketVectorEuler": ("NodeSocketVector", "EULER"),
}


def add_in(ng, name, stype, default=None, mn=None, mx=None, desc="", parent=None):
    base, sub = SUBTYPES.get(stype, (stype, None))
    try:
        if parent is not None:
            s = ng.interface.new_socket(name=name, in_out="INPUT", socket_type=base, parent=parent)
        else:
            s = ng.interface.new_socket(name=name, in_out="INPUT", socket_type=base)
    except TypeError:  # no panel support: plain socket
        s = ng.interface.new_socket(name=name, in_out="INPUT", socket_type=base)
    if sub:
        try:
            s.subtype = sub
        except Exception:  # cosmetic only
            pass
    if desc:
        s.description = desc
    if default is not None:
        s.default_value = default
    if mn is not None:
        s.min_value = mn
    if mx is not None:
        s.max_value = mx
    return s


def add_out(ng, name, stype):
    return ng.interface.new_socket(name=name, in_out="OUTPUT", socket_type=stype)


def start(key, kind, label, color, modifier=True):
    """Create (or wipe and reuse) the node group W4D_<key>."""
    name = "W4D_" + key
    ng = bpy.data.node_groups.get(name)
    if ng is None:
        ng = bpy.data.node_groups.new(name, "GeometryNodeTree")
    else:
        ng.nodes.clear()
        ng.interface.clear()
    ISSUES.clear()
    ng.use_fake_user = True
    if modifier:
        try:
            ng.is_modifier = True
        except AttributeError as e:
            ISSUES.append(f"is_modifier: {e}")
    ng["w4d_kind"] = kind
    ng["w4d_name"] = label
    ng["w4d_color"] = color
    return ng, Builder(ng)


def finish(ng):
    """Tint every node with the section colour and report broken links to the console."""
    col = palette.rgb(ng["w4d_color"])
    for node in ng.nodes:
        node.use_custom_color = True
        node.color = col
    bad = [f"{l.from_node.name}.{l.from_socket.name}->{l.to_node.name}.{l.to_socket.name}"
           for l in ng.links if not l.is_valid]
    msgs = []
    if bad:
        msgs.append(f"{len(bad)} invalid link(s): " + ", ".join(bad[:4]))
    if ISSUES:
        msgs.append(f"{len(ISSUES)} compatibility issue(s): " + "; ".join(ISSUES[:10]))
    ISSUES.clear()
    if msgs:
        ng["w4d_warn"] = " | ".join(msgs)
        print(f"[Wilma4D] {ng.name}: {ng['w4d_warn']}")
    elif "w4d_warn" in ng:
        del ng["w4d_warn"]
    return ng
