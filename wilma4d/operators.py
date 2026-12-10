import bpy
import numpy as np
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty
from bpy.types import Operator

from . import morph, overlay, palette
from .groups import LAYERS
from .core import (LAYER_SUFFIXES, active_layers, CLONER_MODES, DEFORMERS, EFFECTORS, FIELDS, add_modifier, cursor_loc, enum_id,
                   get_input, helper_collection, input_path, is_w4d, key_of, make_active, make_collection,
                   move_to, new_cube_object, new_point_object, owner_of, safe_icon, set_input, w4d_mods,
                   warnings_for)

CLONER_MODE_ITEMS = [(enum_id(l), l, "") for l, _ in CLONER_MODES]
EFFECTOR_ITEMS = [(enum_id(l), l, "") for l, _ in EFFECTORS]
FIELD_ITEMS = [(enum_id(l), l, "", safe_icon(ic), i) for i, (l, ic, _) in enumerate(FIELDS)]
DEFORMER_ITEMS = [(enum_id(l), l, "") for l, _ in DEFORMERS]

EFFECTOR_DEFAULTS = {
    "Plain": {"Position": (0.0, 0.0, 1.0)},
    "Random": {"Position": (1.0, 1.0, 1.0)},
    "Step": {"Position": (0.0, 0.0, 2.0)},
    "Delay": {"Position": (0.0, 0.0, 2.0), "Delay": 2.0},
    "Wave": {"Position": (0.0, 0.0, 1.0)},
    "Target": {"Position": (0.3, 0.3, 0.3), "Rotation": (0.0, 1.0, 1.0)},
    "Push Apart": {"Radius": 1.0},
}


def _tag_color(obj, key):
    r, g, b = palette.rgb(key)
    obj.color = (r, g, b, 1.0)


def _warn(op, mod):
    w = warnings_for(mod)
    if w:
        op.report({"WARNING"}, "Wilma4D: node setup problem - " + w)


def _error(op, e):
    op.report({"ERROR"}, f"Wilma4D: {e}")
    return {"CANCELLED"}


# ---------------------------------------------------------------------------
class W4D_OT_set_input(Operator):
    bl_idname = "w4d.set_input"
    bl_label = "Set Value"
    bl_description = "Choose this option"
    bl_options = {"INTERNAL", "UNDO"}

    obj: StringProperty()
    mod: StringProperty()
    socket: StringProperty()
    value: IntProperty()

    def execute(self, context):
        o = bpy.data.objects.get(self.obj)
        m = o.modifiers.get(self.mod) if o else None
        if m is None or not is_w4d(m):
            return {"CANCELLED"}
        set_input(m, self.socket, self.value)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
class W4D_OT_add_cloner(Operator):
    bl_idname = "w4d.add_cloner"
    bl_label = "Add Cloner"
    bl_description = "Create a Cloner (instances of the selected object(s)) in its own collection"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(name="Mode", items=CLONER_MODE_ITEMS, default="LINEAR")

    def execute(self, context):
        try:
            mode_i = [i for i, (l, _) in enumerate(CLONER_MODES) if enum_id(l) == self.mode][0]
            sel = [o for o in context.selected_objects if not w4d_mods(o, "cloner")]
            active = context.view_layer.objects.active
            target = None
            sources = sel
            if mode_i >= 4:  # needs a target object (stays where it is)
                target = active if active in sel else (sel[0] if sel else None)
                sources = [o for o in sel if o is not target]

            col = make_collection(context, "Cloner", "cloner")
            host = new_point_object(context, "Cloner", col)
            mod = add_modifier(host, "Cloner")
            set_input(mod, "Mode", mode_i)
            _warn(self, mod)
            _tag_color(host, "cloner")
            if target is not None:
                set_input(mod, "Target Object", target)

            if not sources:
                cube = new_cube_object(context, collection=col)
                cube.hide_set(True)
                sources = [cube]
                self.report({"INFO"}, "No source selected: a hidden 'Clone Cube' was created. "
                                      "Change 'Source' in the Cloner panel.")
            if len(sources) == 1:
                move_to(sources[0], col)
                sources[0].hide_set(True)
                set_input(mod, "Source Object", sources[0])
            else:
                sub = make_collection(context, "Sources", "cloner", parent=col)
                for o in sources:
                    move_to(o, sub)
                    o.hide_set(True)
                set_input(mod, "Source Collection", sub)
            make_active(context, host)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_add_effector(Operator):
    bl_idname = "w4d.add_effector"
    bl_label = "Add Effector"
    bl_description = "Add an Effector modifier to the active Cloner"
    bl_options = {"REGISTER", "UNDO"}

    kind: EnumProperty(name="Effector", items=EFFECTOR_ITEMS, default="PLAIN")

    def execute(self, context):
        obj = owner_of(context.active_object)
        if obj is None:
            self.report({"WARNING"}, "Select a Cloner first")
            return {"CANCELLED"}
        try:
            label = [l for l, _ in EFFECTORS if enum_id(l) == self.kind][0]
            mod = add_modifier(obj, f"Effector_{key_of(label)}", f"{label} Effector")
            for k, v in EFFECTOR_DEFAULTS[label].items():
                set_input(mod, k, v)
            _warn(self, mod)
            make_active(context, obj)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


def free_layer(mod):
    for n in range(1, LAYERS + 1):
        if not get_input(mod, f"F{n} Use") and get_input(mod, f"F{n} Object") is None:
            return n
    return None


class W4D_OT_add_field(Operator):
    bl_idname = "w4d.add_field"
    bl_label = "Add Field"
    bl_description = "Add a Field layer (with its own Empty) to an Effector / Deformer"
    bl_options = {"REGISTER", "UNDO"}

    shape: EnumProperty(name="Shape", items=FIELD_ITEMS, default="SPHERE")
    host_mod: StringProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        try:
            host_obj = owner_of(context.active_object)
            host = None
            if host_obj is not None:
                if self.host_mod:
                    host = host_obj.modifiers.get(self.host_mod)
                else:
                    for m in reversed(host_obj.modifiers):
                        if (is_w4d(m, "effector") or is_w4d(m, "deformer")) and free_layer(m):
                            host = m
                            break
            layer = free_layer(host) if host is not None else None
            if host is not None and layer is None:
                self.report({"WARNING"}, f"All {LAYERS} field layers are used")
                return {"CANCELLED"}
            idx = [i for i, (l, _, _) in enumerate(FIELDS) if enum_id(l) == self.shape][0]
            label, _, disp = FIELDS[idx]
            emp = bpy.data.objects.new(f"{label} Field", None)
            emp.empty_display_type = "PLAIN_AXES"  # the real shape is drawn by the Wilma4D overlay
            emp.empty_display_size = 0.3
            col = helper_collection(context, host_obj, "Fields", "field") if host_obj else context.collection
            col.objects.link(emp)
            emp.location = host_obj.matrix_world.translation if host_obj else cursor_loc(context)
            _tag_color(emp, "field")
            emp["w4d_role"] = "field"
            overlay.track(emp)
            if host is not None:
                emp["w4d_owner"] = host_obj.name
                emp["w4d_mod"] = host.name
                emp["w4d_layer"] = layer
                set_input(host, f"F{layer} Object", emp)
                set_input(host, f"F{layer} Shape", idx)
                set_input(host, f"F{layer} Use", True)
                set_input(host, f"F{layer} Blend", 0 if layer == 1 else 1)  # first Normal, then Add
            make_active(context, emp)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_remove_field_layer(Operator):
    bl_idname = "w4d.remove_field_layer"
    bl_label = "Remove Field Layer"
    bl_description = "Remove this field layer (and its Empty)"
    bl_options = {"REGISTER", "UNDO"}

    obj: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    mod: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    layer: IntProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        o = bpy.data.objects.get(self.obj)
        m = o.modifiers.get(self.mod) if o else None
        if m is None:
            return {"CANCELLED"}
        emp = get_input(m, f"F{self.layer} Object")
        set_input(m, f"F{self.layer} Use", False)
        set_input(m, f"F{self.layer} Object", None)
        if emp is not None and emp.get("w4d_role") == "field":
            bpy.data.objects.remove(emp, do_unlink=True)
        make_active(context, o)
        return {"FINISHED"}


class _FieldOp:
    """Shared lookup of host object + modifier for the field list operators."""

    def lookup(self):
        o = bpy.data.objects.get(self.obj)
        m = o.modifiers.get(self.mod) if o else None
        return (o, m) if m is not None and is_w4d(m) else (None, None)


class W4D_OT_field_select(_FieldOp, Operator):
    bl_idname = "w4d.field_select"
    bl_label = "Select Field"
    bl_description = "Edit this field layer (selects its Empty)"
    bl_options = {"INTERNAL", "UNDO"}

    obj: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    mod: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    layer: IntProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        o, m = self.lookup()
        if m is None:
            return {"CANCELLED"}
        o[f"w4d_fsel_{m.name}"] = self.layer
        emp = get_input(m, f"F{self.layer} Object")
        make_active(context, emp if emp is not None else o)
        return {"FINISHED"}


class W4D_OT_field_edit(_FieldOp, Operator):
    bl_idname = "w4d.field_edit"
    bl_label = "Edit Fields"
    bl_description = "Show the field list of this modifier in the Fields panel"
    bl_options = {"INTERNAL", "UNDO"}

    obj: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    mod: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    layer: IntProperty(options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        o, m = self.lookup()
        if m is None:
            return {"CANCELLED"}
        make_active(context, o)
        o.modifiers.active = m
        return {"FINISHED"}


class W4D_OT_field_move(_FieldOp, Operator):
    bl_idname = "w4d.field_move"
    bl_label = "Move Field Layer"
    bl_description = "Move the layer up (applied later, on top) or down in the list"
    bl_options = {"REGISTER", "UNDO"}

    obj: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    mod: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    layer: IntProperty(options={"HIDDEN", "SKIP_SAVE"})
    direction: IntProperty(default=1)  # +1 = up (towards the top of the list)

    def execute(self, context):
        o, m = self.lookup()
        if m is None:
            return {"CANCELLED"}
        used = active_layers(m)
        if self.layer not in used:
            return {"CANCELLED"}
        i = used.index(self.layer)
        j = i + self.direction
        if not 0 <= j < len(used):
            return {"CANCELLED"}
        a, b = self.layer, used[j]
        for suffix in LAYER_SUFFIXES:  # swap every parameter of the two layers
            va, vb = get_input(m, f"F{a} {suffix}"), get_input(m, f"F{b} {suffix}")
            if hasattr(va, "__len__") and not isinstance(va, str):
                va = tuple(va)
            if hasattr(vb, "__len__") and not isinstance(vb, str):
                vb = tuple(vb)
            set_input(m, f"F{a} {suffix}", vb)
            set_input(m, f"F{b} {suffix}", va)
        for layer in (a, b):  # keep the Empties' bookkeeping in sync
            emp = get_input(m, f"F{layer} Object")
            if emp is not None and emp.get("w4d_role") == "field":
                emp["w4d_layer"] = layer
        o[f"w4d_fsel_{m.name}"] = b
        return {"FINISHED"}


def _default_spline(context, near, col):
    """A small Bezier arc used when Spline Wrap is added without a curve."""
    cu = bpy.data.curves.new("Wrap Spline", "CURVE")
    cu.dimensions = "3D"
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(2)
    for pt, co in zip(sp.bezier_points, ((-3.0, 0.0, 0.0), (0.0, 2.0, 0.0), (3.0, 0.0, 0.0))):
        pt.co = co
        pt.handle_left_type = pt.handle_right_type = "AUTO"
    o = bpy.data.objects.new("Wrap Spline", cu)
    col.objects.link(o)
    o.location = near.matrix_world.translation
    return o


class W4D_OT_add_deformer(Operator):
    bl_idname = "w4d.add_deformer"
    bl_label = "Add Deformer"
    bl_description = "Add a Deformer to the active object together with its control Empty"
    bl_options = {"REGISTER", "UNDO"}

    kind: EnumProperty(name="Deformer", items=DEFORMER_ITEMS, default="BEND")

    def execute(self, context):
        label = [l for l, _ in DEFORMERS if enum_id(l) == self.kind][0]
        obj = owner_of(context.active_object)
        spline = None
        if label == "Spline Wrap":  # mesh + curve selected: the curve is the spline, the mesh is deformed
            curves = [o for o in context.selected_objects if o.type == "CURVE"]
            meshes = [o for o in context.selected_objects if o.type == "MESH"]
            if curves:
                spline = curves[0]
                if obj is None or obj.type == "CURVE":
                    obj = meshes[0] if meshes else None
        if obj is None or obj.type not in {"MESH", "CURVE", "CURVES", "POINTCLOUD"}:
            self.report({"WARNING"}, "Select a mesh / curve object (realize a Cloner first)")
            return {"CANCELLED"}
        try:
            mod = add_modifier(obj, f"Deformer_{key_of(label)}", label)
            emp = bpy.data.objects.new(f"{label} Deformer", None)
            emp.empty_display_type = "PLAIN_AXES"  # box + live deformation preview come from the overlay
            emp.empty_display_size = 0.3
            dims = max(obj.dimensions) if max(obj.dimensions) > 1e-6 else 2.0
            sc = dims * 0.5
            emp.scale = (sc, sc, sc)
            col = helper_collection(context, obj, "Deformers", "deformer")
            col.objects.link(emp)
            emp.location = obj.matrix_world.translation
            _tag_color(emp, "deformer")
            emp["w4d_role"] = "deformer"
            overlay.track(emp)
            emp["w4d_owner"] = obj.name
            emp["w4d_mod"] = mod.name
            set_input(mod, "Deformer Object", emp)
            if label == "Spline Wrap":
                if spline is None:
                    spline = _default_spline(context, obj, col)
                else:
                    move_to(spline, col)
                set_input(mod, "Spline Object", spline)
            _warn(self, mod)
            make_active(context, emp)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_add_realize(Operator):
    bl_idname = "w4d.add_realize"
    bl_label = "Realize Instances"
    bl_description = "Convert instances to real geometry (needed before deformers)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = owner_of(context.active_object)
        if obj is None:
            return {"CANCELLED"}
        try:
            _warn(self, add_modifier(obj, "Realize", "Realize Instances"))
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_bake_sound(Operator):
    bl_idname = "w4d.bake_sound"
    bl_label = "Bake Sound (WAV)"
    bl_description = "Analyse a WAV file and keyframe the Field's Audio Level over the scene range"
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.wav", options={"HIDDEN"})
    obj: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    mod: StringProperty(options={"HIDDEN", "SKIP_SAVE"})
    layer: IntProperty(default=1, options={"HIDDEN", "SKIP_SAVE"})
    low: bpy.props.FloatProperty(name="Low Hz", default=20.0, min=0.0)
    high: bpy.props.FloatProperty(name="High Hz", default=250.0, min=1.0)
    smooth: bpy.props.FloatProperty(name="Smooth", default=0.5, min=0.0, max=0.95)
    gain: bpy.props.FloatProperty(name="Gain", default=1.0, min=0.0, max=10.0)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        import wave
        o = bpy.data.objects.get(self.obj)
        m = o.modifiers.get(self.mod) if o else None
        if m is None:
            self.report({"ERROR"}, "Modifier not found")
            return {"CANCELLED"}
        try:
            with wave.open(bpy.path.abspath(self.filepath), "rb") as wf:
                ch, sw, sr = wf.getnchannels(), wf.getsampwidth(), wf.getframerate()
                raw = wf.readframes(wf.getnframes())
            if sw == 1:
                data = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128.0) / 128.0
            elif sw == 2:
                data = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
            elif sw == 4:
                data = np.frombuffer(raw, np.int32).astype(np.float32) / 2147483648.0
            elif sw == 3:
                b3 = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(np.int32)
                v = b3[:, 0] | (b3[:, 1] << 8) | (b3[:, 2] << 16)
                v = np.where(v >= 1 << 23, v - (1 << 24), v)
                data = v.astype(np.float32) / 8388608.0
            else:
                raise ValueError("unsupported WAV format")
            data = data.reshape(-1, ch).mean(axis=1)
        except Exception as e:  # noqa: BLE001
            self.report({"ERROR"}, f"Could not read WAV (PCM only): {e}")
            return {"CANCELLED"}
        sc = context.scene
        fps = sc.render.fps / sc.render.fps_base
        win = 1 << int(np.ceil(np.log2(max(int(sr / fps) * 2, 256))))
        freqs = np.fft.rfftfreq(win, 1.0 / sr)
        band = (freqs >= self.low) & (freqs <= self.high)
        if not band.any():
            self.report({"ERROR"}, "Frequency band is empty")
            return {"CANCELLED"}
        frames = list(range(sc.frame_start, sc.frame_end + 1))
        win_fn = np.hanning(win)
        lv = np.zeros(len(frames), dtype=np.float32)
        for n, f in enumerate(frames):
            i0 = int((f - sc.frame_start) / fps * sr)
            seg = data[i0:i0 + win]
            if len(seg) < win:
                seg = np.pad(seg, (0, win - len(seg)))
            lv[n] = np.abs(np.fft.rfft(seg * win_fn))[band].mean()
        ref = np.percentile(lv, 99) if lv.max() > 0 else 1.0
        lv = np.clip(lv / max(ref, 1e-9), 0.0, 1.0)
        for n in range(1, len(lv)):
            lv[n] = self.smooth * lv[n - 1] + (1.0 - self.smooth) * lv[n]
        name = f"F{self.layer} Audio Level"
        path = input_path(m, name)
        for n, f in enumerate(frames):
            set_input(m, name, float(lv[n] * self.gain))
            o.keyframe_insert(data_path=path, frame=f)
        try:  # make the sound audible while scrubbing
            sc.sequence_editor_create()
            sc.sequence_editor.sequences.new_sound("Wilma Audio", bpy.path.abspath(self.filepath), 1,
                                                   sc.frame_start)
        except Exception:  # noqa: BLE001
            pass
        self.report({"INFO"}, f"Baked {len(frames)} frames of audio level")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Generators
# ---------------------------------------------------------------------------
def _curves(context):
    return sorted([o for o in context.selected_objects if o.type == "CURVE"], key=lambda o: o.name)


class W4D_OT_add_sweep(Operator):
    bl_idname = "w4d.add_sweep"
    bl_label = "Add Sweep"
    bl_description = "Sweep a profile along the active curve (a second selected curve = custom profile)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            cur = _curves(context)
            act = context.view_layer.objects.active
            if not cur:
                self.report({"WARNING"}, "Select a curve (and optionally a profile curve)")
                return {"CANCELLED"}
            path = act if act in cur else cur[0]
            others = [c for c in cur if c is not path]
            col = make_collection(context, "Sweep", "generator")
            host = new_point_object(context, "Sweep", col)
            host.location = (0.0, 0.0, 0.0)
            mod = add_modifier(host, "Sweep")
            set_input(mod, "Path Object", path)
            move_to(path, col)
            if others:
                set_input(mod, "Profile Object", others[0])
                set_input(mod, "Use Profile Object", True)
                set_input(mod, "Radius", 1.0)  # scale of the custom profile
                move_to(others[0], col)
            _warn(self, mod)
            _tag_color(host, "generator")
            make_active(context, host)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_add_lathe(Operator):
    bl_idname = "w4d.add_lathe"
    bl_label = "Add Lathe"
    bl_description = "Revolve the selected curve (profile) around an axis"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            cur = _curves(context)
            act = context.view_layer.objects.active
            if not cur:
                self.report({"WARNING"}, "Select a curve to use as profile")
                return {"CANCELLED"}
            prof = act if act in cur else cur[0]
            col = make_collection(context, "Lathe", "generator")
            host = new_point_object(context, "Lathe", col)
            host.location = (0.0, 0.0, 0.0)
            mod = add_modifier(host, "Lathe")
            set_input(mod, "Profile Object", prof)
            move_to(prof, col)
            _warn(self, mod)
            _tag_color(host, "generator")
            make_active(context, host)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_add_loft(Operator):
    bl_idname = "w4d.add_loft"
    bl_label = "Add Loft"
    bl_description = "Loft a surface through the selected curves (ordered by name)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            cur = _curves(context)
            if len(cur) < 2:
                self.report({"WARNING"}, "Select at least two curves")
                return {"CANCELLED"}
            col = make_collection(context, "Loft", "generator")
            sub = make_collection(context, "Loft Curves", "generator", parent=col)
            for c in cur:
                move_to(c, sub)
            host = new_point_object(context, "Loft", col)
            host.location = (0.0, 0.0, 0.0)
            mod = add_modifier(host, "Loft")
            set_input(mod, "Curves Collection", sub)
            _warn(self, mod)
            _tag_color(host, "generator")
            make_active(context, host)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_add_atom(Operator):
    bl_idname = "w4d.add_atom"
    bl_label = "Add Atom Array"
    bl_description = ("Spheres on vertices and cylinders on edges of the active mesh "
                      "(another selected mesh becomes the atom shape)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            self.report({"WARNING"}, "Select a mesh object")
            return {"CANCELLED"}
        try:
            mod = add_modifier(obj, "Atom", "Atom Array")
            shapes = [o for o in context.selected_objects if o is not obj and o.type == "MESH"]
            if shapes:
                set_input(mod, "Atom Object", shapes[0])
                set_input(mod, "Use Atom Object", True)
                shapes[0].hide_set(True)
                if obj.users_collection:
                    move_to(shapes[0], obj.users_collection[0])
            _warn(self, mod)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_add_text(Operator):
    bl_idname = "w4d.add_text"
    bl_label = "Add Text"
    bl_description = "3D text; letters stay separate instances so Effectors can animate them"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            col = make_collection(context, "Text", "generator")
            host = new_point_object(context, "Text", col)
            _warn(self, add_modifier(host, "Text"))
            _tag_color(host, "generator")
            make_active(context, host)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# Camera Morph
# ---------------------------------------------------------------------------
def _driver(owner, path, expr, vars_):
    """vars_: list of (name, id_type, id, data_path)."""
    fc = owner.driver_add(path)
    d = fc.driver
    d.type = "SCRIPTED"
    d.expression = expr
    for name, idt, idb, dp in vars_:
        v = d.variables.new()
        v.name = name
        v.type = "SINGLE_PROP"
        t = v.targets[0]
        t.id_type = idt
        t.id = idb
        t.data_path = dp
    return fc


def _morph_host(context):
    o = context.active_object
    return o if (o is not None and o.type == "CAMERA" and o.get("w4d_role") == "morph") else None


class W4D_OT_camera_morph_create(Operator):
    bl_idname = "w4d.camera_morph_create"
    bl_label = "Camera Morph"
    bl_description = "Create a morph camera that blends the selected cameras (add more later in the panel)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        cams = sorted([o for o in context.selected_objects if o.type == "CAMERA"], key=lambda o: o.name)
        if len(cams) < 2:
            self.report({"WARNING"}, "Select at least two cameras")
            return {"CANCELLED"}
        try:
            src0 = cams[0].data
            data = bpy.data.cameras.new("Morph Cam")
            data.type = src0.type
            data.sensor_width = src0.sensor_width
            data.clip_start, data.clip_end = src0.clip_start, src0.clip_end
            obj = bpy.data.objects.new("Morph Cam", data)
            col = make_collection(context, "Camera Morph", "camera")
            col.objects.link(obj)
            for c in cams:
                move_to(c, col)
            obj.matrix_world = cams[0].matrix_world.copy()
            _tag_color(obj, "camera")
            obj["w4d_role"] = "morph"
            obj["w4d_blend"] = 0.0
            obj.id_properties_ui("w4d_blend").update(description="0 = first camera ... last = last camera")
            obj.w4d_morph_mode = "SMOOTH"
            for c in cams:
                obj.w4d_morph.add().camera = c
            morph.rebuild(obj)
            overlay.track(obj)
            make_active(context, obj)
        except Exception as e:  # noqa: BLE001
            return _error(self, e)
        return {"FINISHED"}


class W4D_OT_morph_add(Operator):
    bl_idname = "w4d.morph_add"
    bl_label = "Add Selected Cameras"
    bl_description = "Add the other selected cameras to the active Camera Morph"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _morph_host(context) is not None

    def execute(self, context):
        host = _morph_host(context)
        have = {it.camera for it in host.w4d_morph if it.camera}
        new = sorted([o for o in context.selected_objects
                      if o.type == "CAMERA" and o is not host and o not in have], key=lambda o: o.name)
        if not new:
            self.report({"INFO"}, "Select the cameras to add (the Morph camera stays active)")
            return {"CANCELLED"}
        col = host.users_collection[0] if host.users_collection else context.collection
        for c in new:
            host.w4d_morph.add().camera = c
            move_to(c, col)
        morph.rebuild(host)
        make_active(context, host)
        return {"FINISHED"}


class W4D_OT_morph_remove(Operator):
    bl_idname = "w4d.morph_remove"
    bl_label = "Remove Camera"
    bl_description = "Remove the active camera from the list"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        h = _morph_host(context)
        return h is not None and len(h.w4d_morph) > 0

    def execute(self, context):
        host = _morph_host(context)
        i = min(host.w4d_morph_index, len(host.w4d_morph) - 1)
        host.w4d_morph.remove(i)
        host.w4d_morph_index = max(0, min(i, len(host.w4d_morph) - 1))
        morph.rebuild(host)
        return {"FINISHED"}


class W4D_OT_morph_move(Operator):
    bl_idname = "w4d.morph_move"
    bl_label = "Move Camera"
    bl_description = "Change the order of the cameras"
    bl_options = {"REGISTER", "UNDO"}

    direction: IntProperty(default=1)

    @classmethod
    def poll(cls, context):
        h = _morph_host(context)
        return h is not None and len(h.w4d_morph) > 1

    def execute(self, context):
        host = _morph_host(context)
        i = host.w4d_morph_index
        j = i + self.direction
        if 0 <= j < len(host.w4d_morph):
            host.w4d_morph.move(i, j)
            host.w4d_morph_index = j
            morph.rebuild(host)
        return {"FINISHED"}


class W4D_OT_camera_bake(Operator):
    bl_idname = "w4d.camera_bake"
    bl_label = "Bake Output Camera"
    bl_description = "Bake the morph into an independent, keyframed camera (no drivers, no constraints)"
    bl_options = {"REGISTER", "UNDO"}

    step: IntProperty(name="Step", default=1, min=1)
    make_scene_camera: BoolProperty(name="Set as Scene Camera", default=True)

    @classmethod
    def poll(cls, context):
        o = context.active_object
        return o is not None and o.type == "CAMERA" and o.get("w4d_role") == "morph"

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        src = context.active_object
        scene = context.scene
        cur = scene.frame_current
        data = bpy.data.cameras.new("Baked Cam")
        obj = bpy.data.objects.new("Baked Cam", data)
        (src.users_collection[0] if src.users_collection else context.collection).objects.link(obj)
        _tag_color(obj, "camera")
        prev = None
        try:
            for f in range(scene.frame_start, scene.frame_end + 1, self.step):
                scene.frame_set(f)
                ev = src.evaluated_get(context.evaluated_depsgraph_get())
                loc, quat, sc = ev.matrix_world.decompose()
                eul = quat.to_euler("XYZ", prev) if prev is not None else quat.to_euler("XYZ")
                prev = eul
                obj.location, obj.rotation_euler, obj.scale = loc, eul, sc
                for p in ("location", "rotation_euler", "scale"):
                    obj.keyframe_insert(p, frame=f)
                data.type = ev.data.type
                data.sensor_width = ev.data.sensor_width
                data.clip_start, data.clip_end = ev.data.clip_start, ev.data.clip_end
                data.lens = ev.data.lens
                data.shift_x, data.shift_y = ev.data.shift_x, ev.data.shift_y
                data.dof.focus_distance = ev.data.dof.focus_distance
                for p in ("lens", "shift_x", "shift_y", "dof.focus_distance"):
                    data.keyframe_insert(p, frame=f)
        finally:
            scene.frame_set(cur)
        if self.make_scene_camera:
            scene.camera = obj
        make_active(context, obj)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
classes = (
    W4D_OT_set_input, W4D_OT_add_cloner, W4D_OT_add_effector, W4D_OT_add_field,
    W4D_OT_add_deformer, W4D_OT_add_realize, W4D_OT_bake_sound, W4D_OT_add_sweep, W4D_OT_add_loft,
    W4D_OT_add_atom, W4D_OT_add_text, W4D_OT_add_lathe, W4D_OT_camera_morph_create,
    W4D_OT_morph_add, W4D_OT_morph_remove, W4D_OT_morph_move, W4D_OT_remove_field_layer,
    W4D_OT_field_select, W4D_OT_field_edit, W4D_OT_field_move,
    W4D_OT_camera_bake,
)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
