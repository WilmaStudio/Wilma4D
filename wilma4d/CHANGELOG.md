# Changelog

## 0.7.1
- Removed the logo icon next to the "Wilma4D" panel title and the Shift+A menu entry.

## 0.7.0
- Sweep: **Growth Start / End** (animate to grow the sweep), **Taper** (start/end scale and an optional taper curve),
  **Twist** (total angle and an optional twist curve), Smooth Shading. Curve inputs use the height (Y) of the curve
  along its own length: taper curve = scale multiplier, twist curve = twist progress 0..1.
- NEW Deformer **Spline Wrap** (Cinema 4D): Spline, Axis, Size, **Fit Spline**, Offset, Start/End, Strength, Scale,
  Banking, Tangential, Loop; works with the field list and weight map. Select a mesh and a curve, then
  Deformer > Spline Wrap (a small spline is created if none is selected).
- Loft: **Smooth Shading** (end caps stay flat) and **Generate UV** (U along the curves, V curve to curve).
- Lathe: Smooth Shading and Generate UV; Sweep: Smooth Shading.

## 0.6.0
- Fields panel: dedicated list of the field layers of the active Effector / Deformer. Reorder layers (up / down),
  enable / disable, remove, change blend mode, opacity, shape and shape settings. Top of the list is applied last.
  Selecting a row selects the layer's Empty so it can be moved in the viewport.
- Camera Morph: Target picker (the morph camera looks at the chosen object) with an animatable Target Influence.
- Stale drivers of removed constraints are cleaned up when the Camera Morph is rebuilt.

## 0.5.0
- Fields: every Effector / Deformer now has a field LIST (8 layers). Each layer has its own shape, blend mode
  (Normal, Add, Subtract, Multiply, Min, Max, Difference) and opacity; disabled layers cost nothing.
- Camera Morph: any number of cameras (add / remove / reorder in a list), motion Linear / Smooth (Catmull-Rom) /
  Very Smooth (B-spline), thin red path preview with an on/off switch, still fully driver based (no handlers).
- NEW generator: Lathe (axis, angle, subdivisions, move, scale; closed profiles weld automatically).
- Tracer removed.
- Note: field settings of 0.4.x modifiers are not carried over (new layered inputs).

## 0.4.0
- Viewport: Fields draw their real shape (Sphere, Box, Cylinder, Linear, Radial, Torus with its tube radius, Sound,
  Shader, Noise/Random) with an inner "full strength" shape; Deformers draw their box through the actual
  deformation (bright) over the undeformed box (dim), live. Toggle: panel > Show Field / Deformer Shapes.
- Collections: every Cloner / Sweep / Loft / Text / Tracer / Camera Morph gets its own coloured collection;
  Fields and Deformer helpers go into "Fields" / "Deformers" sub-collections of their owner.
- Loft: closed curves are sealed automatically, new Close Curve / Close Loft / Fill Ends options.
- Sweep: Radius and Resolution also work with a custom profile (Profile Scale, optional Resample Profile).
- Atom Array: optional custom atom object; its size is controlled only by Atom Radius.
- Self-Test removed. Maintainer / website: Wilma Studio, wilmastudio.co (About panel).

## 0.3.0
- Blender 5.x support: modifier inputs are read/written/drawn/keyframed through RNA on 5.2+ (mod.properties.inputs)
  and through ID properties on <= 5.1.
- Node enum properties that newer Blender turned into menu sockets (Mesh to Volume "Resolution Mode",
  Distribute Points in Volume "Mode", ...) are set through the menu socket automatically.
- Self-Test now also runs functional tests on temporary objects (every Cloner mode, Effector, Field shape,
  Deformer, Generator, Camera Morph), writes Text "Wilma4D_Report" and cleans up after itself.

## 0.2.1
- FIX: Mesh to Volume has no `resolution_mode` property in newer Blender -> Volume cloner works again.
- Builds no longer abort on a missing node property/socket: problems are collected and reported.
- NEW: "Self-Test" button builds every group and writes a report (Text Editor > Wilma4D_Report).

## 0.2.0
- FIX: node group creation failed on Blender 4.2 ("NodeSocketFloatFactor not found"): subtypes are now set via socket.subtype.
- FIX: Cloner collection sources used a wrong Collection Info socket name.
- NEW Fields: Torus, Sound (bake a WAV into the Audio Level), Shader (image driven).
- NEW Effector: Push Apart (KD-tree based, two random groups; stack two with different seeds for full coverage).
- Automatic Vector <-> Rotation conversion nodes; broken links are reported in the Info bar instead of silently failing.
- Icon generator now ships inside the add-on (tools/make_icons.py).

## 0.1.0
- Cloner (Linear, Radial, Grid, Honeycomb, Object, Curve, Surface, Volume), instance based.
- Effectors: Plain, Random, Step, Delay (time stagger), Wave, Target.
- Fields: Sphere, Box, Cylinder, Linear, Radial, Noise, Random with falloff/invert/strength.
- Deformer stack: Bend, Twist, Taper, Bulge, Shear, Squash, Wave, Displacer, Spherify (+ Field, Weight Map).
- Generators: Tracer (bake), Loft, Sweep, Atom Array, Text.
- Camera Morph (driver based) + Bake Output Camera.
