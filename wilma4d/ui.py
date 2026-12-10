import bpy
from bpy.types import Menu, Panel, UIList

from .core import (runtime_item, active_layers, AXES, BLEND_MODES, CLONER_MODES, DEFORMERS, EFFECTORS, FIELDS, GENERATORS, enum_id, get_input, inputs_info,
                   owner_of, safe_icon, w4d_mods)
from .groups import LAYERS
from .icons import icon
from .version import VERSION_STR


# ---------------------------------------------------------------------------
# drawing helpers
# ---------------------------------------------------------------------------
def p(layout, mod, name, label=None):
    """Draw one modifier input by its socket name."""
    info = inputs_info(mod.node_group)
    if name not in info:
        return
    key = f'["{info[name][0]}"]'
    st = info[name][1]
    item = runtime_item(mod, info[name][0])
    if item is not None:  # Blender 5.2+
        layout.prop(item, "value", text=label or name)
        return
    coll = {"NodeSocketObject": "objects", "NodeSocketCollection": "collections",
            "NodeSocketImage": "images"}.get(st)
    if coll:
        layout.prop_search(mod, key, bpy.data, coll, text=label or name)
    else:
        layout.prop(mod, key, text=label or name)


def draw_choice(layout, obj, mod, name, items, cols=2):
    cur = int(get_input(mod, name, 0) or 0)
    grid = layout.grid_flow(row_major=True, columns=cols, even_columns=True, align=True)
    for i, it in enumerate(items):
        op = grid.operator("w4d.set_input", text=it[0], icon=safe_icon(it[1]), depress=(i == cur))
        op.obj, op.mod, op.socket, op.value = obj.name, mod.name, name, i


def draw_field_detail(layout, obj, mod, n):
    """Parameters of one field layer (object, blend, opacity, shape, shape settings)."""
    pre = f"F{n} "
    box = layout.box()
    p(box, mod, pre + "Object", "Object")
    box.label(text="Blend with the layers below")
    draw_choice(box, obj, mod, pre + "Blend", BLEND_MODES, cols=4)
    p(box, mod, pre + "Opacity", "Opacity")
    draw_choice(box, obj, mod, pre + "Shape", FIELDS, cols=3)
    shape = int(get_input(mod, pre + "Shape", 0))
    col = box.column(align=True)
    if shape in (0, 1, 2, 3, 4, 7, 8):
        p(col, mod, pre + "Falloff", "Falloff")
    p(col, mod, pre + "Strength", "Strength")
    if shape == 5:
        p(col, mod, pre + "Noise Scale", "Noise Scale")
    if shape in (5, 6):
        p(col, mod, pre + "Seed", "Seed")
    if shape == 7:
        p(col, mod, pre + "Tube", "Tube Radius")
    if shape == 8:
        p(col, mod, pre + "Audio Level", "Audio Level")
        op = col.operator("w4d.bake_sound", text="Bake Sound (WAV)", icon=safe_icon("SOUND"))
        op.obj, op.mod, op.layer = obj.name, mod.name, n
    if shape == 9:
        p(col, mod, pre + "Image", "Image")
        p(col, mod, pre + "Noise Scale", "Tiling")
    p(col, mod, pre + "Invert", "Invert")


def draw_field_rows(layout, obj, mod, used, sel):
    """Layer list, top = applied last (like layers in a paint program)."""
    col = layout.column(align=True)
    for n in reversed(used):
        row = col.row(align=True)
        p(row, mod, f"F{n} Use", "")
        o = get_input(mod, f"F{n} Object")
        shape = FIELDS[min(int(get_input(mod, f"F{n} Shape", 0)), len(FIELDS) - 1)]
        op = row.operator("w4d.field_select", text=o.name if o is not None else f"Field {n}",
                          icon=safe_icon(shape[1]), depress=(n == sel))
        op.obj, op.mod, op.layer = obj.name, mod.name, n
        blend = BLEND_MODES[min(int(get_input(mod, f"F{n} Blend", 0)), len(BLEND_MODES) - 1)][0]
        row.label(text=blend)
        for icon_name, direction in (("TRIA_UP", 1), ("TRIA_DOWN", -1)):
            op = row.operator("w4d.field_move", text="", icon=icon_name)
            op.obj, op.mod, op.layer, op.direction = obj.name, mod.name, n, direction
        op = row.operator("w4d.remove_field_layer", text="", icon="X")
        op.obj, op.mod, op.layer = obj.name, mod.name, n


def draw_mod_header(layout, obj, mod, color_key, label):
    row = layout.row(align=True)
    row.prop(mod, "show_expanded", text="", emboss=False,
             icon="TRIA_DOWN" if mod.show_expanded else "TRIA_RIGHT")
    row.label(text=label, icon_value=icon(color_key))
    row.prop(mod, "show_viewport", text="")
    row.operator("object.modifier_move_up", text="", icon="TRIA_UP").modifier = mod.name
    row.operator("object.modifier_move_down", text="", icon="TRIA_DOWN").modifier = mod.name
    row.operator("object.modifier_remove", text="", icon="X").modifier = mod.name


def param_rules(mod):
    """(hidden input names, label overrides) for generators whose inputs depend on a switch."""
    kind = mod.node_group.get("w4d_name", "")
    hide, labels = set(), {}
    if kind == "SplineWrap":
        if get_input(mod, "Fit Spline"):
            hide.add("Size")
    elif kind == "Sweep":
        if not get_input(mod, "Use Taper Curve"):
            hide.add("Taper Curve")
        if not get_input(mod, "Use Twist Curve"):
            hide.add("Twist Curve")
        if get_input(mod, "Use Profile Object"):
            labels["Radius"] = "Profile Scale"
            if not get_input(mod, "Resample Profile"):
                hide.add("Resolution")
        else:
            hide.update({"Profile Object", "Resample Profile"})
    elif kind == "Atom Array":
        if not get_input(mod, "Use Atom Object"):
            hide.add("Atom Object")
    return hide, labels


def draw_stack(layout, obj, kind, color_key, skip=()):
    for mod in w4d_mods(obj, kind):
        box = layout.box()
        draw_mod_header(box, obj, mod, color_key, mod.name)
        if not mod.show_expanded:
            continue
        col = box.column(align=True)
        hide, labels = param_rules(mod)
        for name in inputs_info(mod.node_group):
            if name == "Geometry" or (name.startswith("F") and name[1:2].isdigit()) or name in skip \
                    or name in hide:
                continue
            if mod.node_group.get("w4d_name") in ("Lathe", "SplineWrap") and name == "Axis":
                col.label(text="Axis")
                draw_choice(col, obj, mod, "Axis", AXES, cols=3)
                continue
            if name == "Weight Map" and obj.type == "MESH":
                ident = inputs_info(mod.node_group)[name][0]
                item = runtime_item(mod, ident)
                if item is not None:
                    col.prop_search(item, "value", obj, "vertex_groups", text="Weight Map")
                else:
                    col.prop_search(mod, f'["{ident}"]', obj, "vertex_groups", text="Weight Map")
            else:
                p(col, mod, name, labels.get(name))
        if "F1 Use" in inputs_info(mod.node_group):
            r = box.row()
            r.label(text=f"Fields: {len(active_layers(mod))} layer(s)", icon_value=icon("field"))
            op = r.operator("w4d.field_edit", text="Edit Fields")
            op.obj, op.mod = obj.name, mod.name


# ---------------------------------------------------------------------------
# menus
# ---------------------------------------------------------------------------
class W4D_MT_cloner(Menu):
    bl_label = "Cloner"

    def draw(self, context):
        for l, ic in CLONER_MODES:
            self.layout.operator("w4d.add_cloner", text=l, icon=safe_icon(ic)).mode = enum_id(l)


class W4D_MT_effector(Menu):
    bl_label = "Effector"

    def draw(self, context):
        for l, ic in EFFECTORS:
            self.layout.operator("w4d.add_effector", text=l, icon=safe_icon(ic)).kind = enum_id(l)


class W4D_MT_field(Menu):
    bl_label = "Field"

    def draw(self, context):
        for l, ic, _ in FIELDS:
            self.layout.operator("w4d.add_field", text=l, icon=safe_icon(ic)).shape = enum_id(l)


class W4D_MT_deformer(Menu):
    bl_label = "Deformer"

    def draw(self, context):
        for l, ic in DEFORMERS:
            self.layout.operator("w4d.add_deformer", text=l, icon=safe_icon(ic)).kind = enum_id(l)


class W4D_MT_generator(Menu):
    bl_label = "Generator"

    def draw(self, context):
        ops = {"Loft": "w4d.add_loft", "Lathe": "w4d.add_lathe", "Sweep": "w4d.add_sweep",
               "Atom": "w4d.add_atom", "Text": "w4d.add_text"}
        for key, label, ic in GENERATORS:
            self.layout.operator(ops[key], text=label, icon=safe_icon(ic))


class W4D_MT_add(Menu):
    bl_label = "Wilma4D"

    def draw(self, context):
        l = self.layout
        l.menu("W4D_MT_cloner", text="Cloner", icon_value=icon("cloner"))
        l.menu("W4D_MT_effector", text="Effector", icon_value=icon("effector"))
        l.menu("W4D_MT_field", text="Field", icon_value=icon("field"))
        l.menu("W4D_MT_deformer", text="Deformer", icon_value=icon("deformer"))
        l.menu("W4D_MT_generator", text="Generator", icon_value=icon("generator"))
        l.operator("w4d.camera_morph_create", text="Camera Morph", icon_value=icon("camera"))


def add_menu_entry(self, context):
    self.layout.separator()
    self.layout.menu("W4D_MT_add")


# ---------------------------------------------------------------------------
# panels  (N-panel > Wilma4D)
# ---------------------------------------------------------------------------
class _Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Wilma4D"


class W4D_PT_main(_Base, Panel):
    bl_idname = "W4D_PT_main"
    bl_label = f"Wilma4D  v{VERSION_STR}"

    def draw(self, context):
        g = self.layout.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
        g.scale_y = 1.3
        g.menu("W4D_MT_cloner", text="Cloner", icon_value=icon("cloner"))
        g.menu("W4D_MT_effector", text="Effector", icon_value=icon("effector"))
        g.menu("W4D_MT_field", text="Field", icon_value=icon("field"))
        g.menu("W4D_MT_deformer", text="Deformer", icon_value=icon("deformer"))
        g.menu("W4D_MT_generator", text="Generator", icon_value=icon("generator"))
        g.operator("w4d.camera_morph_create", text="Camera Morph", icon_value=icon("camera"))
        self.layout.prop(context.window_manager, "w4d_show_overlay", text="Show Field / Deformer Shapes",
                         icon=safe_icon("OVERLAY"))


class W4D_PT_cloner(_Base, Panel):
    bl_idname = "W4D_PT_cloner"
    bl_label = "Cloner"
    bl_parent_id = "W4D_PT_main"

    @classmethod
    def poll(cls, context):
        return bool(w4d_mods(owner_of(context.object), "cloner"))

    def draw_header(self, context):
        self.layout.label(text="", icon_value=icon("cloner"))

    def draw(self, context):
        obj = owner_of(context.object)
        mod = w4d_mods(obj, "cloner")[0]
        L = self.layout
        mode = int(get_input(mod, "Mode", 0))
        draw_choice(L, obj, mod, "Mode", CLONER_MODES, cols=2)
        col = L.column(align=True)
        p(col, mod, "Source Object", "Source")
        p(col, mod, "Source Collection", "Collection")
        p(col, mod, "Random Pick")
        if mode >= 4:
            p(col, mod, "Target Object", "Target")
        col = L.column(align=True)
        if mode == 0:
            p(col, mod, "Count"); p(col, mod, "Offset"); p(col, mod, "Center")
        elif mode == 1:
            p(col, mod, "Count"); p(col, mod, "Radius"); p(col, mod, "Align")
        elif mode in (2, 3):
            p(col, mod, "Count X"); p(col, mod, "Count Y"); p(col, mod, "Count Z")
            p(col, mod, "Spacing"); p(col, mod, "Center")
        elif mode == 5:
            p(col, mod, "Count"); p(col, mod, "Align")
        elif mode == 6:
            p(col, mod, "Density"); p(col, mod, "Seed"); p(col, mod, "Align")
        elif mode == 7:
            p(col, mod, "Density"); p(col, mod, "Seed"); p(col, mod, "Resolution")
        p(L, mod, "Instance Scale", "Scale")
        L.operator("w4d.add_realize", icon=safe_icon("MESH_DATA"))


class W4D_PT_effector(_Base, Panel):
    bl_idname = "W4D_PT_effector"
    bl_label = "Effectors"
    bl_parent_id = "W4D_PT_main"

    @classmethod
    def poll(cls, context):
        return bool(w4d_mods(owner_of(context.object), "effector"))

    def draw_header(self, context):
        self.layout.label(text="", icon_value=icon("effector"))

    def draw(self, context):
        draw_stack(self.layout, owner_of(context.object), "effector", "effector")
        self.layout.menu("W4D_MT_effector", text="Add Effector", icon="ADD")


def fields_target(context):
    """-> (host object, modifier, forced layer or None) edited by the Fields panel."""
    o = context.object
    if o is None:
        return None
    if o.get("w4d_role") == "field":
        host = owner_of(o)
        mod = host.modifiers.get(o.get("w4d_mod", "")) if host else None
        if mod is not None:
            return host, mod, int(o.get("w4d_layer", 1))
    host = owner_of(o) if o.get("w4d_role") == "deformer" else o
    if host is None:
        return None
    cand = [m for m in w4d_mods(host) if m.node_group.get("w4d_kind") in ("effector", "deformer")]
    if not cand:
        return None
    act = host.modifiers.active
    return host, (act if act in cand else cand[0]), None


class W4D_PT_field(_Base, Panel):
    bl_idname = "W4D_PT_field"
    bl_label = "Fields"
    bl_parent_id = "W4D_PT_main"

    @classmethod
    def poll(cls, context):
        return fields_target(context) is not None

    def draw_header(self, context):
        self.layout.label(text="", icon_value=icon("field"))

    def draw(self, context):
        host, mod, forced = fields_target(context)
        L = self.layout
        used = active_layers(mod)
        head = L.row()
        head.label(text=f"{host.name}  >  {mod.name}", icon="LINKED")
        if len(used) < LAYERS:
            op = head.operator_menu_enum("w4d.add_field", "shape", text="Add", icon="ADD")
            if op is not None:
                op.host_mod = mod.name
        if not used:
            L.label(text="No field: full effect everywhere", icon="INFO")
            return
        key = f"w4d_fsel_{mod.name}"
        sel = forced if forced is not None else host.get(key, used[0])
        if sel not in used:
            sel = used[0]
        L.label(text="Top layers are applied last")
        draw_field_rows(L, host, mod, used, sel)
        draw_field_detail(L, host, mod, sel)


class W4D_PT_deformer(_Base, Panel):
    bl_idname = "W4D_PT_deformer"
    bl_label = "Deformer Stack"
    bl_parent_id = "W4D_PT_main"

    @classmethod
    def poll(cls, context):
        return bool(w4d_mods(owner_of(context.object), "deformer"))

    def draw_header(self, context):
        self.layout.label(text="", icon_value=icon("deformer"))

    def draw(self, context):
        draw_stack(self.layout, owner_of(context.object), "deformer", "deformer", skip=("Deformer Object",))
        self.layout.menu("W4D_MT_deformer", text="Add Deformer", icon="ADD")


class W4D_PT_generator(_Base, Panel):
    bl_idname = "W4D_PT_generator"
    bl_label = "Generator"
    bl_parent_id = "W4D_PT_main"

    @classmethod
    def poll(cls, context):
        return bool(w4d_mods(context.object, "generator"))

    def draw_header(self, context):
        self.layout.label(text="", icon_value=icon("generator"))

    def draw(self, context):
        draw_stack(self.layout, context.object, "generator", "generator")


class W4D_UL_morph(UIList):
    def draw_item(self, context, layout, data, item, icon_id, active_data, active_propname, index):
        layout.prop(item, "camera", text="", emboss=False, icon="CAMERA_DATA")


class W4D_PT_camera(_Base, Panel):
    bl_idname = "W4D_PT_camera"
    bl_label = "Camera Morph"
    bl_parent_id = "W4D_PT_main"

    @classmethod
    def poll(cls, context):
        o = context.object
        return o is not None and o.type == "CAMERA" and o.get("w4d_role") == "morph"

    def draw_header(self, context):
        self.layout.label(text="", icon_value=icon("camera"))

    def draw(self, context):
        o = context.object
        L = self.layout
        row = L.row()
        row.template_list("W4D_UL_morph", "", o, "w4d_morph", o, "w4d_morph_index", rows=4)
        col = row.column(align=True)
        col.operator("w4d.morph_add", text="", icon="ADD")
        col.operator("w4d.morph_remove", text="", icon="REMOVE")
        col.separator()
        op = col.operator("w4d.morph_move", text="", icon="TRIA_UP")
        op.direction = -1
        op = col.operator("w4d.morph_move", text="", icon="TRIA_DOWN")
        op.direction = 1
        L.label(text="Select cameras, keep the Morph camera active, press +", icon="INFO")
        L.label(text="Camera motion")
        L.prop(o, "w4d_morph_mode", expand=True)
        if len(o.w4d_morph) >= 2:
            L.prop(o, '["w4d_blend"]', text="Blend", slider=True)
        else:
            L.label(text="Add at least two cameras", icon="ERROR")
        L.prop(o, "w4d_morph_target", text="Target", icon=safe_icon("TRACKER"))
        if o.w4d_morph_target is not None:
            L.prop(o, "w4d_morph_target_influence", text="Target Influence", slider=True)
        L.prop(o, "w4d_show_path", text="Show Path (thin red line)", icon=safe_icon("CURVE_PATH"))
        L.operator("w4d.camera_bake", icon="REC")


class W4D_PT_about(_Base, Panel):
    bl_idname = "W4D_PT_about"
    bl_label = "About"
    bl_parent_id = "W4D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column(align=True)
        col.label(text=f"Wilma4D  v{VERSION_STR}")
        col.label(text="by Wilma Studio")
        col.operator("wm.url_open", text="wilmastudio.co", icon="URL").url = "https://wilmastudio.co"


classes = (
    W4D_MT_cloner, W4D_MT_effector, W4D_MT_field, W4D_MT_deformer, W4D_MT_generator, W4D_MT_add,
    W4D_PT_main, W4D_PT_cloner, W4D_PT_effector, W4D_PT_field, W4D_PT_deformer, W4D_PT_generator,
    W4D_PT_camera, W4D_PT_about, W4D_UL_morph,
)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.VIEW3D_MT_add.append(add_menu_entry)


def unregister():
    bpy.types.VIEW3D_MT_add.remove(add_menu_entry)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
