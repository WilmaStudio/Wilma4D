import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
PKG = _os.path.join(ROOT, "wilma4d")
TESTS = _os.path.join(ROOT, "tests")
import sys, runpy
ns = runpy.run_path(TESTS + '/strict_mock.py')
from wilma4d import nodeutil
class MenuSock:
    def __init__(s,name,items): s.name=name; s._v=items[0]; s.items=items
    @property
    def default_value(s): return s._v
    @default_value.setter
    def default_value(s,v):
        if v not in s.items: raise TypeError(f"bpy_struct: item.attr = val: enum \"{v}\" not found in ({', '.join(repr(i) for i in s.items)})")
        s._v=v
class N:
    bl_idname='GeometryNodeMeshToVolume'
    def __init__(s,items): s.inputs=[MenuSock('Resolution Mode',items)]
    def __setattr__(s,k,v):
        if k=='resolution_mode': raise AttributeError("no attribute 'resolution_mode'")
        object.__setattr__(s,k,v)
for items in (['Amount','Size'], ['VOXEL_AMOUNT','VOXEL_SIZE'], ['Voxel Amount','Voxel Size']):
    n=N(items); nodeutil.ISSUES.clear()
    ok=nodeutil.set_node_prop(n,'resolution_mode','VOXEL_AMOUNT')
    print(items, '->', n.inputs[0].default_value, ok, nodeutil.ISSUES)
    assert ok and 'mount' in n.inputs[0].default_value.lower()
print("MENU FALLBACK OK")
