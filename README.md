<p align="center">
  <img src="media/poster.jpg" alt="Wilma4D — Powerful Tools. In One Panel." width="100%">
</p>

# Wilma4D

**Cinema 4D style procedural tools for Blender** — Cloner, Effectors, layered Fields, Deformers, Generators and
Camera Morph, built on Geometry Nodes so they stay light on heavy scenes.

[![Tests](https://github.com/WilmaStudio/Wilma4D/actions/workflows/tests.yml/badge.svg)](https://github.com/WilmaStudio/Wilma4D/actions/workflows/tests.yml)
[![Release](https://img.shields.io/github/v/release/WilmaStudio/Wilma4D)](https://github.com/WilmaStudio/Wilma4D/releases)
![License](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)

By [Wilma Studio](https://wilmastudio.co) · License: GPL-3.0-or-later · Current version: **1.1.0**

> Blender 4.2 LTS or newer. The add-on adapts to Blender 5.x (menu sockets, modifier inputs moved to RNA in 5.2).

---

## Why it is light

* Clones are **instances** — nothing is duplicated until you choose *Realize Instances*.
* All maths runs inside Blender's C++ Geometry Nodes. Python only builds the UI and the node groups.
* **No frame or depsgraph handlers.** Playback never calls Python. (The viewport overlay is one small draw callback.)
* Node groups are built the first time you use a tool, so enabling the add-on costs nothing.
* The Cloner evaluates only the active distribution mode; disabled field layers are never evaluated.
* Camera Morph is driven by native drivers and constraints.

## Install

1. Download `wilma4d-<version>.zip` from the [Releases](../../releases) page (do not unzip it).
2. Blender → *Edit → Preferences → Get Extensions → ⌄ → Install from Disk…* → choose the zip.
3. Open the 3D viewport sidebar (**N**) → tab **Wilma4D**, or press **Shift+A → Wilma4D**.

## Quick start

1. Select an object, then **Cloner → Grid**. A coloured collection is created with the Cloner and a hidden source.
2. Select the Cloner, **Effector → Random** (stack as many as you like; they are modifiers on the Cloner).
3. In the **Fields** panel press **Add → Sphere** — a field is created and limits the Effector. Add more layers and
   combine them with blend modes.
4. For deformers: **Realize Instances**, then **Deformer → Bend**. The viewport shows the deformation live.
5. Cameras: select two or more, **Camera Morph**, add more with **+**, animate **Blend**, **Bake Output Camera**.

## Features

### Cloner
Linear · Radial · Grid · Honeycomb · Object · Curve · Surface · Volume. Several sources (random or cycling),
align to path/normal, scale. Each Cloner lives in its own collection.

### Effectors
Plain · Random · Step · Delay · Wave · Target · Push Apart. Position / rotation / scale, uniform scale option. Every
effector shows a one-line explanation in its panel.
*Delay* makes clones start one after another: drag *Progress* (0 → 1) to see it, set *Spread* and *Order*, or tick
*Use Timeline* to play it from *Start Frame* over *Duration* frames. It is a stagger, not a physical spring. *Push Apart* pushes each clone away from its nearest neighbour of a
second random group — stack two with different seeds for complete coverage.

### Fields (layered, like Cinema 4D)
Every Effector and Deformer has up to **8 field layers**. Shapes: Sphere · Box · Cylinder · Linear · Radial · Noise ·
Random · Torus · Sound · Shader.
* Each layer: object (Empty), shape, falloff, strength, invert, **blend mode** (Normal, Add, Subtract, Multiply, Min,
  Max, Difference) and **opacity**.
* The **Fields** panel lists the layers — move up/down, enable, remove, select (selects the Empty). The top of the list
  is applied last.
* *Sound*: bake a PCM WAV into the layer's Audio Level (frequency band selectable).
* *Shader*: image luminance projected on the field's XY plane.
* The viewport draws the **real field shape** (e.g. the torus with its tube radius) plus the full-strength inner shape.

### Deformers
Bend · Twist · Taper · Bulge · Shear · Resize · Wave · Displacer · Spherify · **Spline Wrap**. Each deformer is controlled by
an Empty (move / rotate / scale it), a box, the field list and an optional vertex-group *Weight Map*.
* **Box:** *Size* is X (width) · Y (depth) · Z (height, the axis the deformation runs along); it is created to fit your
  object. *Mode*: **Limited** (clamped along Z), **Within Box** (only points inside the box are deformed) or **Unlimited**.
* **Resize** scales X / Y / Z independently (use it for squash and stretch).
* **Bend** and **Shear** have a *Direction*, **Wave** a *Wavelength*, **Spherify** a *Radius*.
* **Deformer Group:** select several objects, then *Add Deformer*. They are gathered (hidden originals in an *Objects*
  collection, *Add Selected* adds more) and deformed together by one stack, so everything inside the box is affected. The viewport shows the Empty's box **through the
actual deformation** so you can see how much it bends.

**Spline Wrap** bends a mesh along a curve like the Cinema 4D deformer: *Spline*, *Axis*, *Size*, *Fit Spline* (stretch over the
whole spline), *Offset* (animate to slide), *Start / End*, *Strength*, *Scale*, *Banking*, *Tangential*, *Loop*. Select a
mesh and a curve, then **Deformer → Spline Wrap**. Its viewport preview is the spline plus the mapped box.

### Generators
* **Loft** — through several curves; closed curves seal automatically; *Close Loft*, *Fill Ends*, *Smooth Shading*,
  *Generate UV* (U along the curves, V curve to curve).
* **Lathe** — revolve a profile around X / Y / Z: angle, subdivisions, move (spiral), scale; seams weld automatically;
  smooth shading and UV.
* **Sweep** — circle or custom profile; radius / profile scale, resolution, optional profile resampling, caps,
  **Growth Start / End**, **Taper** (start/end + optional taper curve), **Twist** (total angle + optional twist curve),
  smooth shading. A curve input uses its height (Y) along its own length (taper curve = scale, twist curve = progress 0..1).
* **Atom Array** — spheres on vertices + cylinders on edges; optional custom atom object sized only by *Atom Radius*.
* **Text** — 3D text whose letters stay separate instances, so Effectors can animate them.
* **Fracture** — works on a **collection**. *Add Fracture* creates a *Fracture* collection with a *Pieces* sub-collection:
  every object inside is one piece that pivots around **its own origin** (the top-level object), so Effectors — and the
  Fields on them — can move, rotate and scale the objects. *Add Selected* moves and hides the selected objects in;
  *Hide Originals* hides objects you dragged in yourself. *A piece is*: **Objects** (default), **Islands** or **Faces**
  (break every object further). Put the objects directly in *Pieces* (not in a sub-collection).
* **Voronoi Fracture** — works on a **collection** too: every closed mesh inside *Sources* is cut into **solid shards**
  with inner faces. Options: seed points (volume / surface / vertices of an object), pieces per object, seed, gap, accuracy,
  inner material. The shards of all sources are movable pieces for Effectors and Fields. *Auto Update* rebuilds shortly
  after a change (turn it off for heavy scenes), *Update* does it by hand. Sources must be closed meshes.

### Camera Morph
* Any number of cameras in a list (add / remove / reorder).
* Motion: **Linear**, **Smooth** (passes through every camera) or **Very Smooth** (B-spline).
* **Target**: the morph camera looks at any object, with an animatable *Target Influence*.
* Thin **red path preview** (toggle *Show Path*).
* Animate **Blend** (0 = first camera … last = last camera), then **Bake Output Camera** for an independent keyframed
  camera without drivers.

## Removing a tool / going back

Nothing is one-way. *Remove and Restore* (in the Cloner, Generator and Camera Morph panels) deletes the objects Wilma4D
created and puts your objects back: visible again and in their original collections. The **X** of a modifier box
removes the modifier together with its Empties and helper collections, and **About → Remove ALL Wilma4D** cleans the
whole file (with a confirmation).

## Colours

Cloner green · Effector purple · Field orange · Deformer blue · Generator teal · Camera red.
Edit `wilma4d/palette.py` and run `python wilma4d/tools/make_icons.py` to regenerate the icons.

## Limitations (v1.1.0)

* Deformers work on meshes/curves, not directly on instances (use *Realize Instances* first).
* *Voronoi Fracture* uses Blender's bmesh bisect: keep the number of shards moderate (tens to a few hundred in total) and use closed meshes.
* *Displacer* preview in the viewport uses Blender's noise, close to but not identical with the node noise.
* Camera Morph rotation uses constraint blending; *Smooth* mode eases rotation per segment.
* *Very Smooth* paths do not touch the middle cameras (that is what a B-spline does).
* Field settings saved with 0.4.x are not carried over (inputs changed to layers in 0.5.0).

## Development & tests

```
wilma4d/   the add-on (Blender extension: blender_manifest.toml at its root)
tests/     offline test-suite, no Blender required
```

```bash
python tests/run_all.py       # field maths, blend modes, deformers, effectors, grid, lathe, loft, camera weights, UI
```

The tests execute the generated node graphs with a small interpreter and compare against analytic results
(about 2000 numeric checks, plus checks of the restore and collection logic on a fake scene), and draw every panel with a fake UI. They cannot replace trying the add-on in Blender —
please open an issue with the Blender version and the message from the Info bar if something misbehaves.

## فارسی (خلاصه)

Wilma4D مجموعهٔ ابزارهای MoGraph به سبک سینما فوردی برای بلندر است: Cloner، Effector، Fieldهای لایه‌ای با Blend Mode،
Deformer، Generator (Loft، Lathe، Sweep، Atom Array، Text) و Camera Morph. همه‌چیز بر پایهٔ Geometry Nodes و Instance
است و هیچ handler سنگینی روی فریم ندارد. نصب: فایل zip را از بخش Releases بگیرید و در Preferences ← Get Extensions ←
Install from Disk نصب کنید؛ پنل در N-panel تب Wilma4D است.

## Reporting problems

Please open an [issue](https://github.com/WilmaStudio/Wilma4D/issues/new/choose) with your **Blender version**, what you did,
and the message from the Info bar (or a screenshot). That is usually enough to reproduce a problem.

## Releases

Pushing a tag like `v1.1.0` builds the installable zip and attaches it to a GitHub release automatically
(`.github/workflows/release.yml`).

## License

GPL-3.0-or-later © 2026 Wilma Studio — see [LICENSE](LICENSE).
