# Changelog

## 1.7.2
- ID Cascade: Invert is back next to Last to First (for clones appearing one by one).

## 1.7.1 — Simpler ID Cascade
- ID Cascade (Offset mode) is now: **Offset**, **Overlap** (0 = one clone at a time, 1 = all together),
  **Ease** (smooth start and arrival of each clone), **ID Offset** (starts at another clone; the ones before
  it go last), **Last to First** and **Invert**. The Shape menu, Remap and Weight are hidden for it.

## 1.7.0 — Cloner (Array / Matrix)
- Generators > **Cloner** now copies the object itself, like the C4D Cloner: **Linear** (Count, Offset,
  Rotation Step, Scale Step), **Grid** (Count X/Y/Z, Spacing), **Radial** (Count, Radius, Plane, Start/End
  Angle, Align) and **Honeycomb**. The spacing starts from the object's size. **On Points** keeps the old
  mode (clones on the source's vertices). The effectors act on the clones as usual.

## 1.6.5 — Real 4D noise, no slider limits
- Noise **W** is now true 4D Perlin noise (effector and falloff): the pattern changes at an even pace,
  with no stops at whole numbers. Existing setups get a different (but similar) pattern.
- Slider ranges removed from every setting except Strength (Push Apart Distance, Noise Scale, Gravity,
  Max Pieces, Trail Frames…). Only physical limits stay (no negative sizes, 0–1 factors).

## 1.6.4 — Menu tooltips, fixed panel order
- Hovering an item in the effector, falloff and Generators menus now shows what that item does (before,
  every item showed the generic "Adds an effector…").
- The sub-panels keep a fixed order: Generator, Effectors, Tracer and MoSpline, Dynamics, Bake, Output.

## 1.6.3 — Tooltips
- Every effector and falloff in the + menus has a short tooltip saying what it is for (hover over it).
- Tooltips on all settings that had none (around 70), and the outdated ones fixed (Noise is no longer
  "animated", ID Cascade uses Offset).

## 1.6.2 — Every mesh deforms
- **Apply** on any mesh is now Deform Vertices, loose parts included (eyes, buttons…).
- New Generator **Parts**: one clone per loose part (the old behaviour for meshes with loose parts).
- Noise **W** has no slider range anymore.

## 1.6.1 — Cleaner panel
- Removed the explanatory notes from the sidebar; only status and errors remain as text.
- The Apply button says what it will do ("Clone Each Part: Suzanne", "Deform Vertices: Cube"…).
- Clearer names: "Add Effector" button when the stack is empty, "Clones on Curve", "Effectors Below"
  (Group), "Show %", "Projection Empty".

## 1.6.0 — Apply, vertices as clones, Generators, nothing runs on time by itself
- **Apply** replaces the source menu and Generate: it picks the source by itself (Geometry Nodes instances,
  MoGraph Mark, a text, a curve, a mesh with loose parts, or a one-piece mesh). Collections: right-click
  in the Outliner > **MoGraph Apply**.
- **Vertices (Deform)**: a one-piece mesh becomes one clone per vertex and the output is the mesh itself,
  deformed by the effectors (Position and Color; the color is a point attribute "color"). Works live, in the
  bake, and with Tracer/MoSpline/Read Clones.
- **Generators** menu (+ next to Generator): **Fracture** (breaks the source mesh into pieces, keeping the
  effector stack), **Cloner** (an object or collection on each vertex), back to **Vertices**, **Tracer** and
  **MoSpline**.
- **Noise** effector, Noise falloff and the MoGraph Effector node: **W** (fourth dimension) replaces Speed. The
  pattern changes in place while you drag it; keyframe it to animate. Nothing moves with the timeline by
  itself anymore, except what is about time (Time, Delay, Spring, Sound, Freeze/Decay, Dynamics, Trails,
  `t` in a Formula).
- ID Cascade: only Offset is shown (Frames stays for older files).
- Fix: changing the number of clones from 0 (e.g. Cloner before picking an object) no longer fails.

## 1.5.0 — Tubes with Curve to hair shape, ID Cascade by Offset, drawn curves
- **Tube** on Tracer and MoSpline: turns the line into a mesh with the 'Curve to hair shape' node group
  (profile, width/height, tip radius, taper shape, twist, rotation, caps, UV, normalized UV), bundled with
  the add-on. The main controls are in the MoGraph panel; all of them on the object's modifier, in panels.
- **ID Cascade → Offset**: a 0–1 slider moves the cascade (see it while you drag, keyframe it to animate),
  with Width (how many clones move at the same time). New ID Cascades start in Offset; Frames is still there.
- **Curve** contour on every falloff layer: draw how the weight goes from 0 to 1 (in ID Cascade it shapes the
  move of each clone). Editing the curve updates the clones live.

## 1.4.2
- New **Tracer and MoSpline** panel under Effectors: lists the Tracers and MoSplines of the MoGraph with their
  main controls (End, Start, Thickness, Smooth, Closed / Length, Curl, Weight Attribute, Tube), show in
  viewport/render, select and delete, plus buttons to create them. They stay separate objects (own material
  and render), like in Cinema 4D.

## 1.4.1
- Generating from a curve also creates the Tracer, so you see the line right away (the clones of a curve are
  invisible points).
- Tracer: Smooth, Start/End, Closed, Thickness and the other controls are now on its modifier panel.

## 1.4.0 — Curves
- **Curve as a source**: select a curve and Generate (Active Object). Each clone is a point along it, evenly
  spaced and in the curve's order (Points sets how many). The clones are invisible points, made for Create
  Tracer (the line), Inheritance (morph), MoSpline and the GN nodes.
- **Inheritance to a curve**: pick a curve as Target and the clones spread evenly along it, in order. On a
  closed curve (a circle) the last clone lands on the first, so the Tracer line closes.
- Together: a curve that draws itself and turns into another curve, with no Geometry Nodes setup.

## 1.3.1 — Fixes
- Editing the source (its Geometry Nodes, a text, the mesh) updates the clones live again. The MoGraph
  depends on its source, so the update was being mistaken for the MoGraph's own refresh and skipped.
- Moving the MoGraph object updates the result (falloffs and targets stay where they are in the scene).
- Push Apart no longer fails when an effector above it scales clones to 0 (e.g. pop-in with Plain Scale 0).
- Two effectors with the same name get different weight attributes (w_plain and w_plain_2).

## 1.3.0 — Display modes, weight brush, MoSpline, ReEffector
- **Viewport Display** (Output and Utilities): Full, Box (a box the size of each piece) or Points (one dot per
  clone), and Show % to display only part of the clones. Only in the viewport: the render is always full, and
  Read Clones, Clone Info and Tracer keep reading the real clones.
- **Paint** falloff: paint the weight on the clones with a brush in the viewport (Ctrl erases, [ ] size,
  Shift+[ ] strength), with Fill, Clear and Invert. Stored per clone ID in the file.
- **MoSpline**: a curve grows out of each clone, with Length, Curl, Spiral, Noise, Gravity, Taper and an
  optional tube, grown by a weight (a field or an effector's w_<name>). Button in Output and Utilities and
  node in Shift+A > MoGraph.
- **ReEffector**: where its falloff is, the clones go back to how they were before the effectors above it
  (all of them, or the last few).
- **Torus** and **Capsule** falloffs, also in the MoGraph Field node.

## 1.2.1 — Fix
- Push Apart with a falloff: clones the falloff leaves now go back to rest. Before, once pushed they
  stayed pushed wherever the falloff went.

## 1.2.0 — Faster stack, native GN nodes, trails
### Performance
- Plain, Random, Noise, Step, Formula, Time, Shader and Sound apply in one compiled pass (no temporary
  arrays): about 3× faster per effector, Noise about 20× faster than before 1.0.
- Random values are kept per seed instead of drawn every frame.
- The Geometry Nodes effector only resends the data that changed.
- Per-clone data that doesn't change (rest position, ID) isn't rewritten every frame.
### Geometry Nodes
- **MoGraph Field** node: the weight of a Sphere, Box, Cylinder, Cone, Linear or Radial falloff placed by
  an Empty, for any geometry, with the same math as the add-on (same Empty = same result).
- **MoGraph Effector** node: Plain, Random, Noise or Step on the instances of your own tree, weighted by a
  field. Runs natively in Geometry Nodes.
- **Trails**: Trail Frames (Output and Utilities) adds one curve per clone through its last positions,
  live and from the bake. Read Clones has a new Trails output; `trail_age` goes from 0 (now) to 1 (oldest).
- **Strength Attribute** on every effector: a 0–1 attribute from your GN multiplies it per clone.
- Spline effector: a `spline_offset` attribute adds a per-clone offset along the curve.

## 1.1.0 — New effectors and fields, clone data in Geometry Nodes
### Effectors
- **Spline**: moves the clones onto a curve, in ID order (Start/End) or to the nearest point, with Offset to
  slide them along it (loops on closed curves) and Follow Curve to turn them along it. Adding it creates a
  circle to start with.
- **Sound**: an audio file drives Position/Rotation/Scale, by its volume or as a spectrum (one frequency
  band per clone, low to high). Start Frame, Gain, Floor, Smooth, Low/High.
- **Volume**: acts only on the clones inside a mesh, with a soft Edge.
- **Group**: one Strength and falloff that multiply the effectors right below it.
### Fields
- **Radial**: clock wipe around an Empty's Z axis (animate Angle 0→360°).
- **Vertex Map**: the weight of a vertex group of a mesh, at the nearest vertex.
- **Curve**: near a curve, or the position along it.
- Texture field and Shader effector play **image sequences** (frame settings of the image Empty).
### Geometry Nodes
- Every clone now carries `rest_position`, `offset`, `velocity`, `speed`, `progress` (how far it went
  towards its Inheritance target, 0–1) and `clone_id`, live and in the bake.
- New nodes in **Shift+A > MoGraph**: **Clone Info** (all the data of each clone as fields, by index, plus
  any attribute by name, e.g. an effector's weight) and **Nearest Clone** (the same data from the clone
  nearest to each point of any geometry, with the distance).
- Each effector shows the name of its weight attribute in the panel.

## 1.0.0 — Always live, faster, in English
### Always live
- No more Live Edit mode. Every MoGraph recalculates on its own when you change a setting, move an
  Empty, edit the source or play the timeline, like in Cinema 4D.
- Each MoGraph has a **Live** checkbox (on by default). Turn it off to freeze a heavy setup.
- After a **Bake**, the viewport plays the bake. Change anything and it goes back to live, with a
  "Bake out of date" warning until you bake again. Saved files show the bake, so render farms
  still don't need the add-on.
- During playback only the setups that change over time are recalculated, and they are
  calculated on the frame change itself, so the viewport never shows a frame late.
### Performance
- Noise (effector and falloff) runs in the compiled engine: about 20× faster.
- A Geometry Nodes source that doesn't change between frames is no longer rebuilt every frame.
- Editing a setting no longer waits for a full scene evaluation before recalculating.
- 10,000 clones with Plain, Random and Noise effectors and an animated falloff play at about
  10 ms per frame (was about 40 ms).
### Organization
- **Shift+A > MoGraph** in the Geometry Nodes editor: Mark, Read Clones and Tracer.
- Internal node groups are hidden from the Add menu. The output modifier is now
  "MoGraph Output (automatic)" and starts collapsed: there's nothing to edit in it.
- Falloff Empties, targets, projections, sweeps, tracers, readers and Geometry Nodes effector
  helpers go into a "<name> Helpers" collection next to the MoGraph.
### English
- The whole interface is in English. Nodes are now **MoGraph Mark** (Selection, Main, Channel,
  ID, Weight), **MoGraph Read Clones** and **MoGraph Tracer**. Files made with earlier versions
  are renamed when opened, keeping every link and value.

## 0.16.0 — Channels, ID Cascade and Tracer
- The marking node gained **Main** and **Channel**: main instances become clones; the others are
  kept as targets in their channel.
- Inheritance > **Source Channel**: each clone goes to the target with the same ID.
- **ID Cascade** falloff: one clone after another in ID order, with Start, Spacing and Duration.
- **Tracer** node and button: a curve through the clones in ID order, smooth or with rounded
  corners, Start/End to grow it, Closed and Thickness (tube).

## 0.15.x — Geometry Nodes integration
- Geometry Nodes attributes reach the clones and the bake; the GN "color" is the starting color.
- GN Attribute falloff accepts any attribute name.
- Clone count can change over time (clones tracked by ID; the bake keeps one slot per ID).
- Geometry Nodes effector: your own node group acts on the clones inside the stack.
- Read Clones node: the MoGraph result in any Geometry Nodes tree.
- Each effector's weight becomes an attribute (w_<effector name>).
- Geometry falloff: distance to the surface or volume of an object.
- Uniform scale field with a lock to set each axis.

## 0.14.0 — Color per clone and Inheritance
- Color per effector (by weight); Shader uses the image colors, Random random colors, Step a gradient.
- Inheritance: morph to another MoGraph setup or to the vertices of a mesh.

## 0.13.0 — Fields, new effectors and the marking node
- Falloff layers: Random, Formula, Texture, GN Attribute, Freeze and Decay; remap per layer.
- Shader, Formula and Time effectors. Formulas are math only (safe with third-party files).
- Marking node in Geometry Nodes: Selection, ID and Weight.

## 0.12.0 — Scale and fracture details
- Push Apart solver: 20,000 clones converge in about 0.5 s.
- Fracture of thousands of pieces is much faster and uses all CPU cores.
- Cut noise, cell clusters and concentrated fracture around an impact point.

## 0.11.0 — Text / Logo
- Split a text, curve or mesh by letter, word, line or island, in reading order, with transition presets.

## 0.10.0
- Collapsible subpanels; Push Apart became a regular effector in the stack.

## 0.9.0 — Dynamics
- Gravity, floor, bounce, friction, drag and collision between pieces by their real shape, activated by falloff.

## 0.8.0 — Delay and Spring
- Effectors that remember previous frames, with automatic pre-roll when jumping around the timeline.

## 0.7.0 — Falloffs and effectors
- Effector stack (Plain, Random, Noise, Step, Target) and falloff shapes driven by Empties.

## 0.6.0 — Geometry Nodes in and out
- Points source (Cloner) and points output for other Geometry Nodes trees.

## 0.5.0 — Real-time fracture
- Compiled Voronoi fracture: closed pieces with exact volumes, in milliseconds for simple meshes.

## 0.4.0 — Unified Push Apart and compiled engine
- Push Apart by convex hulls with a single Distance slider, per-axis control and the numba engine.

## 0.3.0 — Built-in fracture
- Fracture without booleans, about 10× faster than the node group.

## 0.2.0
- Live reading of any Geometry Nodes instances; fracture settings update live.

## 0.1.0
- First version: clones, Explosion, Push Apart, bake into the .blend, Realize.
