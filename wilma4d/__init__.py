"""Wilma4D - Cinema 4D style procedural tools for Blender (instance based, handler free)."""
from .version import VERSION_STR, VERSION  # noqa: F401
from . import icons, morph, operators, overlay, ui


def register():
    icons.register()
    morph.register()
    overlay.register()
    operators.register()
    ui.register()


def unregister():
    ui.unregister()
    operators.unregister()
    overlay.unregister()
    morph.unregister()
    icons.unregister()
