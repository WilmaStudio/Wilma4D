import os
import bpy
import bpy.utils.previews

_pc = None


def register():
    global _pc
    _pc = bpy.utils.previews.new()
    d = os.path.join(os.path.dirname(__file__), "icons")
    if os.path.isdir(d):
        for f in os.listdir(d):
            if f.lower().endswith(".png"):
                _pc.load(f[:-4], os.path.join(d, f), "IMAGE")


def unregister():
    global _pc
    if _pc is not None:
        bpy.utils.previews.remove(_pc)
        _pc = None


def icon(key):
    if _pc is not None and key in _pc:
        return _pc[key].icon_id
    return 0
