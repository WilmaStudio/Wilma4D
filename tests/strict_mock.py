import os as _os
ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
PKG = _os.path.join(ROOT, "wilma4d")
TESTS = _os.path.join(ROOT, "tests")
"""Strict-ish fake bpy: validates interface socket types and socket names against Blender 4.2 tables."""
import sys, types, ast, os

BASE_TYPES = {'NodeSocketFloat','NodeSocketInt','NodeSocketBool','NodeSocketVector','NodeSocketRotation','NodeSocketColor',
 'NodeSocketString','NodeSocketMenu','NodeSocketObject','NodeSocketGeometry','NodeSocketCollection','NodeSocketImage',
 'NodeSocketMaterial','NodeSocketTexture','NodeSocketMatrix'}
SUBT = {'FACTOR','ANGLE','DISTANCE','NONE','TRANSLATION','EULER'}
T = lambda ins, outs: (set(ins.split('|')) if ins else set(), set(outs.split('|')) if outs else set())
TABLE = {
 'GeometryNodeObjectInfo': T('Object|As Instance','Transform|Location|Rotation|Scale|Geometry'),
 'GeometryNodeInputPosition': T('','Position'), 'GeometryNodeInputIndex': T('','Index'),
 'GeometryNodeInputSceneTime': T('','Seconds|Frame'),
 'GeometryNodeAttributeDomainSize': T('Geometry','Point Count|Edge Count|Face Count|Face Corner Count|Spline Count|Instance Count|Layer Count'),
 'GeometryNodeScaleInstances': T('Instances|Selection|Scale|Center|Local Space','Instances'),
 'GeometryNodeRotateInstances': T('Instances|Selection|Rotation|Pivot Point|Local Space','Instances'),
 'GeometryNodeTranslateInstances': T('Instances|Selection|Translation|Local Space','Instances'),
 'GeometryNodeMeshLine': T('Count|Resolution|Start Location|Offset','Mesh'),
 'GeometryNodeMeshToPoints': T('Mesh|Selection|Position|Radius','Points'),
 'GeometryNodeMeshCircle': T('Vertices|Radius','Mesh'),
 'GeometryNodeStoreNamedAttribute': T('Geometry|Selection|Name|Value','Geometry'),
 'GeometryNodeSetPosition': T('Geometry|Selection|Position|Offset','Geometry'),
 'GeometryNodeCurveToPoints': T('Curve|Count|Length','Points|Tangent|Normal|Rotation'),
 'GeometryNodeDistributePointsOnFaces': T('Mesh|Selection|Distance Min|Density Max|Density|Density Factor|Seed','Points|Normal|Rotation'),
 'GeometryNodeMeshToVolume': T('Mesh|Density|Voxel Size|Voxel Amount|Interior Band Width','Volume'),
 'GeometryNodeDistributePointsInVolume': T('Volume|Density|Seed|Spacing|Threshold','Points'),
 'FunctionNodeCompare': T('A|B|Epsilon','Result'),
 'GeometryNodeSwitch': T('Switch|False|True','Output'),
 'GeometryNodeCollectionInfo': T('Collection|Separate Children|Reset Children','Instances'),
 'GeometryNodeJoinGeometry': T('Geometry','Geometry'),
 'GeometryNodeInputNamedAttribute': T('Name','Attribute|Exists'),
 'GeometryNodeInstanceOnPoints': T('Points|Selection|Instance|Pick Instance|Instance Index|Rotation|Scale','Instances'),
 'GeometryNodeRealizeInstances': T('Geometry|Selection|Realize All|Depth','Geometry'),
 'GeometryNodeCurvePrimitiveCircle': T('Resolution|Radius','Curve|Center'),
 'GeometryNodeCurveToMesh': T('Curve|Profile Curve|Scale|Fill Caps','Mesh'),
 'GeometryNodeResampleCurve': T('Curve|Selection|Count|Length','Curve'),
 'GeometryNodeMeshGrid': T('Size X|Size Y|Vertices X|Vertices Y','Mesh|UV Map'),
 'GeometryNodeSampleIndex': T('Geometry|Value|Index','Value'),
 'GeometryNodeMeshUVSphere': T('Segments|Rings|Radius','Mesh|UV Map'),
 'GeometryNodeMeshToCurve': T('Mesh|Selection','Curve'),
 'GeometryNodeStringToCurves': T('String|Size|Character Spacing|Word Spacing|Line Spacing|Text Box Width','Curve Instances|Remainder|Line|Pivot Point'),
 'GeometryNodeFillCurve': T('Curve|Group ID','Mesh'),
 'GeometryNodeExtrudeMesh': T('Mesh|Selection|Offset|Offset Scale|Individual','Mesh|Top|Side'),
 'GeometryNodeImageTexture': T('Image|Vector|Frame','Color|Alpha'),
 'GeometryNodeBoundBox': T('Geometry','Bounding Box|Min|Max'),
 'GeometryNodeInputSplineCyclic': T('','Cyclic'),
 'GeometryNodeMergeByDistance': T('Geometry|Selection|Distance','Geometry'),
 'GeometryNodeSetShadeSmooth': T('Geometry|Selection|Shade Smooth','Geometry'),
 'GeometryNodeSplineParameter': T('','Factor|Length|Index'),
 'GeometryNodeSetCurveTilt': T('Curve|Selection|Tilt','Curve'),
 'GeometryNodeTrimCurve': T('Curve|Selection|Start|End','Curve'),
 'GeometryNodeSampleCurve': T('Curves|Value|Factor|Length|Curve Index','Value|Position|Tangent|Normal'),
 'GeometryNodeCurveLength': T('Curve','Length'),
 'GeometryNodePoints': T('Count|Position|Radius','Points'),
 'GeometryNodeDeleteGeometry': T('Geometry|Selection','Geometry'),
 'GeometryNodeSampleNearest': T('Geometry|Sample Position','Index'),
 'ShaderNodeMapRange': T('Value|From Min|From Max|To Min|To Max|Steps','Result|Vector'),
 'ShaderNodeTexNoise': T('Vector|W|Scale|Detail|Roughness|Lacunarity|Distortion','Fac|Color'),
 'FunctionNodeRandomValue': T('Min|Max|ID|Seed|Probability','Value'),
 'ShaderNodeVectorRotate': T('Vector|Center|Axis|Angle|Rotation','Vector'),
 'FunctionNodeEulerToRotation': T('Euler','Rotation'), 'FunctionNodeRotationToEuler': T('Rotation','Euler'),
}
errors = []
class Sock:
    def __init__(s,name,node): s.name=name; s.node=node; s.enabled=True; s.default_value=0; s.type='VALUE'
class Socks:
    def __init__(s,node,out): s.l=[]; s.node=node; s.out=out
    def __getitem__(s,k):
        if isinstance(k,int):
            while len(s.l)<=k: s.l.append(Sock(f"S{len(s.l)}",s.node))
            return s.l[k]
        tab=TABLE.get(s.node.bl_idname)
        if tab and k not in tab[1 if s.out else 0]:
            errors.append(f"{s.node.bl_idname}: no {'output' if s.out else 'input'} '{k}'")
        for x in s.l:
            if x.name==k: return x
        x=Sock(k,s.node); s.l.append(x); return x
    def __iter__(s): return iter(list(s.l))
class Node:
    def __init__(s,idn): s.bl_idname=idn; s.inputs=Socks(s,False); s.outputs=Socks(s,True); s.name=idn
class Link:
    is_valid=True
    def __init__(s,a,b): s.from_socket=a;s.to_socket=b;s.from_node=a.node;s.to_node=b.node
class Nodes(list):
    def new(s,idn): n=Node(idn); s.append(n); return n
    def clear(s): del s[:]
class Links(list):
    def new(s,a,b): l=Link(a,b); s.append(l); return l
class Iface:
    def __init__(s): s.items=[]
    def new_socket(s,**kw):
        if kw['socket_type'] not in BASE_TYPES: errors.append(f"bad socket_type {kw['socket_type']}")
        kw.pop('parent', None)
        o=types.SimpleNamespace(item_type='SOCKET', **kw); s.items.append(o); return o
    def new_panel(s,name,**kw): return types.SimpleNamespace(item_type='PANEL', name=name)
    def clear(s): s.items.clear()
    @property
    def items_tree(s):
        out=[]; i=0
        for it in s.items:
            out.append(types.SimpleNamespace(item_type='SOCKET', in_out=it.in_out, name=it.name, identifier=f"Socket_{i}", socket_type=it.socket_type,
                                             default_value=getattr(it,'default_value',None))); i+=1
        return out
class Tree(dict):
    def __init__(s,name): super().__init__(); s.name=name; s.nodes=Nodes(); s.links=Links(); s.interface=Iface()
class NG(dict):
    def get(s,k,d=None): return dict.get(s,k,d)
    def new(s,name,t): s[name]=Tree(name); return s[name]

bpy=types.ModuleType("bpy"); bpy.types=types.SimpleNamespace(NodeSocket=Sock); bpy.data=types.SimpleNamespace(node_groups=NG())
sys.modules["bpy"]=bpy
pkg=types.ModuleType("wilma4d"); pkg.__path__=[PKG]; sys.modules["wilma4d"]=pkg
import importlib
g=importlib.import_module("wilma4d.groups")
for k in g.BUILDERS:
    ng=g.ensure(k)
print(len(g.BUILDERS),"groups built")
# every input name referenced through the group interface must exist: collect interface names per group
print("ERRORS:", len(errors))
for e in sorted(set(errors)): print(" ",e)

# ---- undefined-name check for all modules
import builtins
bad=0
for fn in os.listdir(PKG):
    if not fn.endswith(".py"): continue
    src=open(f"{PKG}/{fn}").read(); tree=ast.parse(src)
    defined=set(dir(builtins))
    for n in ast.walk(tree):
        if isinstance(n,(ast.Import,ast.ImportFrom)):
            for a in n.names: defined.add((a.asname or a.name).split('.')[0])
        elif isinstance(n,(ast.FunctionDef,ast.ClassDef)): defined.add(n.name); 
        if isinstance(n,ast.FunctionDef):
            for a in n.args.args+n.args.kwonlyargs: defined.add(a.arg)
            if n.args.vararg: defined.add(n.args.vararg.arg)
            if n.args.kwarg: defined.add(n.args.kwarg.arg)
        elif isinstance(n,ast.Lambda):
            for a in n.args.args: defined.add(a.arg)
        elif isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)): defined.add(n.id)
        elif isinstance(n,ast.ExceptHandler) and n.name: defined.add(n.name)
        elif isinstance(n,ast.comprehension):
            for t in ast.walk(n.target):
                if isinstance(t,ast.Name): defined.add(t.id)
        elif isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name): defined.add(n.target.id)
    for n in ast.walk(tree):
        if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load) and n.id not in defined:
            print("UNDEFINED",fn,n.id,n.lineno); bad+=1
print("undefined names:",bad)

# ---- interface consistency (run): group input/output sockets and nested-group links must match declared names
class_names = {}
def declared(tree):
    ins, outs = set(), set()
    for it in tree.interface.items:
        (ins if it.in_out=='INPUT' else outs).add(it.name)
    return ins, outs

bad2=0
for name,tree in bpy.data.node_groups.items():
    ins,outs=declared(tree)
    for n in tree.nodes:
        if n.bl_idname=='NodeGroupInput':
            for sk in n.outputs:
                if sk.name not in ins: print("GROUP INPUT MISSING",name,sk.name); bad2+=1
        if n.bl_idname=='NodeGroupOutput':
            for sk in n.inputs:
                if sk.name not in outs: print("GROUP OUTPUT MISSING",name,sk.name); bad2+=1
        if n.bl_idname=='GeometryNodeGroup':
            nt=getattr(n,'node_tree',None); i2,_=declared(nt)
            for sk in n.inputs:
                if sk.name not in i2: print("NESTED INPUT MISSING",name,sk.name); bad2+=1
            for sk in n.outputs:
                if sk.name!='Value': print("NESTED OUT?",sk.name)
print("interface problems:",bad2)

# ---- names used by operators / ui must exist on the right groups
need = {
 'Cloner': ['Mode','Target Object','Source Object','Source Collection','Random Pick','Count','Count X','Count Y','Count Z','Offset','Spacing','Radius','Density','Seed','Resolution','Center','Align','Instance Scale'],
 'Sweep': ['Path Object','Profile Object','Use Profile Object','Radius','Resolution','Resample Profile','Fill Caps','Growth Start','Growth End','Taper Start','Taper End','Use Taper Curve','Taper Curve','Twist','Use Twist Curve','Twist Curve','Smooth Shading'],
 'Loft': ['Curves Collection','Close Curve','Close Loft','Fill Ends','Resolution','Smooth Shading','Generate UV'],
 'Lathe': ['Profile Object','Axis','Angle','Subdivisions','Move','Scale','Smooth Shading','Generate UV'],
 'Deformer_SplineWrap': ['Deformer Object','Spline Object','Axis','Size','Fit Spline','Offset','Start','End','Strength','Scale','Banking','Tangential','Loop','Weight Map','F1 Use'],
 'Atom': ['Atom Object','Use Atom Object','Atom Radius','Show Atoms','Show Bonds','Bond Radius','Resolution'],
 'Text': ['Text','Size','Depth','Letter Spacing','Realize'],
 'Effector_PushApart': ['Radius','Axis Mask','Seed','Position','F1 Use','F1 Object','F8 Blend','F3 Opacity','F2 Audio Level','F5 Image','F4 Tube'],
 'Effector_Delay': ['Position','Delay','Start Frame','Duration'], 'Effector_Target': ['Position','Rotation','Target Object'],
 'Deformer_Bend': ['Deformer Object','Weight Map','F1 Object','Strength','Size'],
 'FieldStack': [f'F{n} {k}' for n in (1,8) for k in ('Use','Object','Shape','Falloff','Invert','Strength','Noise Scale','Seed','Tube','Audio Level','Image','Blend','Opacity')],
 'Field': ['Object','Shape','Falloff','Invert','Strength','Noise Scale','Seed','Tube','Audio Level','Image'],
}
miss=0
for key,names in need.items():
    ins,_=declared(bpy.data.node_groups['W4D_'+key])
    for n in names:
        if n not in ins: print("MISSING",key,n); miss+=1
print("operator/ui name problems:",miss)
