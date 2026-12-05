# Changelog

## 1.8.1 — Materials, live collections, nulls
- **Collection order = Outliner order**: the clones (IDs, ID Cascade, Tracer) follow the order of the objects in
  the collection, including a custom order dragged in the Outliner, and follow it live when you reorder.
- **Fix: a collection whose objects weren't in name order could instance the wrong object on a clone** (Geometry
  Nodes orders the instances by name with Blender's own natural sort; the add-on now uses exactly the same order).
- **Collection sources are live**: add an object to the collection (or a null, for the Tracer) and it becomes a clone;
  remove or delete one and its clone goes away. No need to make the MoGraph again.
- **A collection of Empties (nulls) becomes a MoGraph**: each null is a clone (its position, rotation and scale) and a
  **Tracer** connecting them is created with it. The nulls stay visible to move or animate, and the clones follow them
  live (animated objects in any collection source are now read every frame). Before: "no objects with geometry".
- **Effectors change materials.** New **Material** toggle on the effectors: the clones the effector reaches take the
  material you pick. **Smooth** (on by default) mixes the two materials by the effector weight, like a Mix Shader, so the
  falloff edge is a soft transition; off, each clone switches when the weight passes half. Works with Falloffs, ID
  Cascade and animation, live and baked, in Cycles and EEVEE. Your objects and materials stay untouched: each piece
  gets a copy that shares its mesh, with a mixed copy of the material.
- The **Color** toggle left the effectors (it showed nothing without a special material); Material replaces it.
- **The original object goes into the MoGraph's Helpers collection** when you create a MoGraph (still hidden; Show
  Original works as before).
- **Fix: Blender stayed busy while idle.** After dragging a slider on a MoGraph that had needed history (Delay,
  Spring, Dynamics, Push Apart) and later no longer did, the deferred pre-roll never cleared and the MoGraph
  recomputed (and re-evaluated the scene) every 50 ms forever: 6 CPU cores busy doing nothing. It now resolves as
  soon as you stop editing.

## 1.8.0 — Cloner > Volume, fixed panels, faster
- A MoGraph made from Geometry Nodes points switches by itself to one clone per instance when the tree starts making
  instances (e.g. you add Instance on Points later).
- **Trail**: short trails no longer swell (round caps with Tip Radius 0 blew up on a near-zero curve): the trail is
  born thin, reaches Scale and thins out when the clone stops. New **Whole Path**: the trail keeps the whole path from
  the start of the scene, so only the head moves.
- **Apply on Geometry Nodes that output only points** (Points, Distribute…): one clone per point ("Clone Each Point")
  instead of the "No pieces found" error.
- **Generator > Trail**: a motion trail behind each clone. Every move leaves a curve through the clone's last
  positions (Trail Frames sets the length), live and from the bake. Tube turns it into a mesh with 'Curve to hair shape',
  rooted at the clone, so Tip Radius thins the tail. Tracer, MoSpline and Trail now live in Generator > Curves.
- Fracture, Cloner and Parts are only in the Generator **+** menu (the duplicate button row is gone).
- **Tube with all your 'Curve to hair shape' settings** in the MoGraph panel (Tracer and MoSpline): Profile (Width,
  Height), Resample, Caps (Round, Merge), UV Map, Shape and Normalize UV, in the same panels as the node group. A panel's
  on/off sits in its header, and settings that only apply to one mode show only in that mode.
- **Inheritance > Match**: *Index* (clone 1 to place 1, as before) or *Nearest*: each clone goes to the place in the same
  relative spot of the target (top to top, left to left), one per place when it can. Morphing one filled shape into
  another (Suzanne into a sphere) now flows instead of every clone crossing the whole shape. Computed once, then cached.
- **Clearer panel**: every section (Generator, Effectors, Dynamics, Bake, Output) sits in its own outlined frame.
- **Cloner > Volume**: fills the volume of another object with clones, like bricks or Lego. Pick the
  **Fill Object**; **Spacing** starts at the clone's size (touching), **Stagger** shifts every other layer
  by half a step and **Shell** keeps only a crust near the surface. **Rotation** turns every clone and **Scale** sizes
  them with the spacing following: smaller clones = more of them filling the volume, always touching. Any mesh is read as solid: open,
  non-manifold, in many parts or with flipped normals. The grid follows the object's axes; moving,
  rotating or animating the Fill Object carries the clones with it without recomputing the volume.
- **Cloner from a collection**: on a MoGraph applied to a collection, Generator > Cloner clones the collection's
  objects (Random or Sequence), so Cloner > Volume fills another object with them. **Back to Collection**
  returns to one clone per object.
- **Cloner > Sort**: with a collection, the objects follow an axis in bands (first object at one end, last at the
  other; X, Y, Z or reversed).
- **Push Apart on big volumes**: neighbour search compiled on a grid (a dense Volume fill was ~15× slower), smaller
  neighbour margin, hulls with many vertices simplified to 32 (a UV Sphere has ~480) and a guard when Distance is
  far bigger than the clones (the panel says so instead of freezing). In Cloner > Volume, changing Scale scales the
  Push Apart Distance with it. A 29k-clone fill on the Mac went from ~2 s to ~0.16 s per update.
- **Panels**: one panel with fixed sections, always in this order: Generator, Effectors, Dynamics, Bake,
  Output and Utilities. Before, Blender saved the sub-panel order in each file and they came back mixed up.
  **Tracer and MoSpline** now live inside Generator (they are also in its + menu).
- **Viewport Display in Vertices (Deform)**: Points shows only the vertices (with Show %), Box shows the box
  of the deformed mesh. Before, the whole mesh stayed visible.
- **Falloffs follow the clones** (like Cinema 4D): an effector's falloff now measures each clone where it is
  after the effectors above it (move clones up with one Plain, a box up there catches them for the next).
  New effectors do this; effectors from older files keep measuring where the clones started, and the
  arrow icon next to **Falloff** switches it.
- **ID Cascade > Order**: **ID** (as before) or **Falloff**: point by point, by the falloff layers above
  it (the clones they reach the most go first). Good with Inheritance. **Random**: a random order, with Seed.
- **Falloffs fold**: each falloff is a collapsible panel (on/off, shape, blend and remove stay in its header).
- **Weight Dots** toggle in Output and Utilities > Viewport Display (same as the eye in Effectors).
- **Volume effector / Volume falloff**: inside and outside are now right for open or non-manifold meshes
  and flipped normals, and only clones near the edge are searched (faster).
- **Falloff Paint brush**: paints in the 3D View under the mouse (with two viewports it paints in the
  right one), clicks on the sidebar go to the sidebar, and the brush circle shows only where you paint.
- **Performance**: a source made with Geometry Nodes is only read again on frames where it really changes
  (a still GN source cost ~1 ms per frame with 10k clones); Noise reuses the X/Y/Z part between frames
  (~2× faster); Random keeps its values between frames; Push Apart finds pairs by sweep and prune and
  reuses the last separating axis (about twice as many iterations in the same time with 2000 pieces).
- Fix: **Push Apart with moving clones** (e.g. a Plain with ID Cascade bringing them in): the push from earlier
  frames piled up (clones flying through the ones already landed shoved them for good) and scattered the shape.
  Clones that stand still while others move now let go of that push; when nothing moves, nothing changes.
- **Same frame, same result**: with Push Apart (Stabilize above 0), a frame now looks the same whether you
  play up to it, jump to it or render it alone. Jumping to a frame not computed yet fills in the frames
  before it once (like Delay/Spring); Stabilize 0 computes each frame on its own.
- **Follow Clones everywhere**: the Push Apart falloffs, the Dynamics falloffs (arrow next to its Falloff;
  on in new MoGraph objects) and the Shader effector's image and colour also measure where the clone is now.
  In the effector list, an effector still measuring where the clones started shows a back-arrow icon: click
  it to switch.
- **Read Clones**: new **Effector** field (type the effector's name as in the list, e.g. Plain 2) and a **Weight**
  output with its weight on each clone (works on Instances and Points). Instances is the clones themselves
  (the real pieces) with every attribute, ready to edit, realize or shade. Each weight is also stored under
  the effector's exact name (w_Plain 2) next to w_plain_2.
- **Volume effector and Object falloff follow the clones**: with Follow Clones on, they measure each clone
  where it is now (a Plain moves clones into the box, the Volume below catches them). The distance to the
  object is now compiled (faster also in the old mode).
- Fix: an animated Fill Object, shape keys on the source and GN sources that read moving objects update
  during playback.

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
