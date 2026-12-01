# Motion Path

A motion path you can grab: the movement becomes a real Bezier curve, and editing the curve changes the animation. The timing is a single Progress curve (0–100 % along the path) that you shape in the Graph Editor, like Trim Paths in After Effects.

Coming from other animation tools, I missed shaping a trajectory directly. Blender's motion paths show the movement, but you can't touch them. So I made this add-on to turn the movement into a curve I edit like any other curve, with the animation coming from it. The where lives in the curve, the when lives in one F-Curve. It also works when the object moves with a parent: the curve rides along with the parent.

## Features

- **Curve from movement.** Samples the world position of the active object or pose bone and fits a smooth Bezier curve through your rough poses: one point per location key, or automatic points where the motion bends.
- **Timing as Progress.** The object or bone gets an animatable **Path Progress** property: 0 % is the first point, 100 % the last. Its curve in the Graph Editor is the whole timing, so you ease, hold, speed up or go back with the keys and handles you already know. Created from your poses, it starts with one key per pose, at its point.
- **Keeps the places.** Moving points or handles, adding or deleting points: the Progress keys are adjusted so the object keeps passing the same places on the same frames (only the % changes, because the path got longer or shorter). Extruding past the end (or before the start) makes the animation longer: Progress gets a new last key, so the object reaches the new end at the average speed it had.
- **Smooth Progress.** One click smooths the handles of the Progress curve so the speed flows from key to key, without overshooting (it never goes back between two keys that go forward). The keys stay on their frames and values. With keys selected in the Graph Editor, only those; the first and last keys keep their handles unless you turn that off. Also in the Graph Editor's Key menu.
- **Marks.** Select a point in Edit Mode, press **Mark Point**, give it a name and a color. In the Graph Editor you get a line at that point's % and a dot where Progress passes it, with the frame, so you can put the easing exactly there without guessing. It's also a marker in the Timeline, and the panel jumps to it.
- **Smooth Path.** Rough poses make a wobbly path. **Smooth Handles** keeps every point exactly where you placed it (handy when the points are set by the camera framing) and turns the handles into the smoothest curve through them. **Smooth Points + Handles** also pulls the points toward their neighbours, for very rough poses. Every point keeps its frame. In Edit Mode, only the selected points.
- **Two-way.** Moving points and handles in Edit Mode rewrites the location keys live, and moving the object or bone by hand (Object or Pose Mode) edits the path: the point on that frame moves, or a new point is made on that frame, and Progress gets a key there. Past the ends, the path grows. Turn it off with **Edit from Target** in Options.
- **Start from nothing or from your own curve.** An object without animation gets a starter curve from where it is. Any curve you draw (Bezier, NURBS or Poly) becomes a motion path with **Make Motion Path**.
- **Works with parents.** When the object or bone has a parent that also moves, the curve is parented to that parent and holds the movement relative to it. Both move together. Prefer a reference of where it goes in the world? **Trace World Movement** makes a curve that doesn't drive anything.
- **Smart bake.** When you're done, Bake Animation swaps the one-key-per-frame animation for the fewest Bezier keys and handles that follow the path. **Tolerance** sets how close they stay to it, and **Merge Frames** puts the X, Y and Z keys that are close together on the same frame.
- **Frame dots.** A dot per frame along the curve, the current frame highlighted, the frame number at each point and the marks.
- **Safe.** Your rough keys are kept in a backup action, and **Restore Keys** puts them back. The result is plain keyframes, so render farms don't need the add-on.

Paths made with versions before 2.0 (radius easing and Ctrl+T) are turned into Progress keys with the same timing the first time they update.

## How to use

1. Animate the object (or pose bone) roughly with a few location keys: where it should be, more or less, on each frame.
2. Select it (for a bone, select it in Pose Mode) and open the **Motion Path** tab in the sidebar (N).
3. Click **Create Motion Path**. Choose the frame range and whether points come from your keys or are placed automatically. If it has a parent, the curve is parented to it too, so the path travels with the parent.
4. Rough poses? In **Shape**, press **Smooth Handles (keep points)** to round the curve without moving any point, or **Smooth Points + Handles** to also even out the points.
5. Select the curve and press Tab. Move points and handles: the animation updates, and the object still passes each point on its frame.
6. To mark a point, select it and press **Mark Point** (in **Marks**): type a name, pick a color.
7. Select the object (or the bone in Pose Mode) and open the Graph Editor. **Path Progress** is its timing: move keys, shape handles, add keys (the Progress slider in the sidebar is keyable with I). The marks show as colored lines at their %, with the frame where Progress passes them. The location keys the path writes are hidden there, so only Progress shows. **Smooth Progress** (Key menu, or the sidebar) evens out the handles without moving any key.
8. Add points with Subdivide or Extrude, or delete them: the rest keeps its timing. You can also go to any frame and move the object or bone: a point is made there and Progress gets a key on that frame.
9. In **Timing**, **Frame Start / End** stretch the whole timing, **Even Speed** gives constant speed from the first to the last key, and **Match Pose Timing** puts a key on each original pose. **Restore Keys** puts your original keys back.
10. When the movement is done, open **Bake**, set **Tolerance** (how far the keys may drift from the path) and **Merge Frames** (X, Y and Z keys closer than this share a frame), and press **Bake Animation**. The curve stays as a reference; **Link to Target** makes it drive the animation again.

### Starting from a curve you drew

1. Select the object to animate (for a bone: the armature, with that bone active), then Shift-click your curve so it is the active one.
2. In the **Motion Path** tab, press **Make Motion Path**. The object goes from 0 to 100 % over the scene range. If it has a parent, the curve is parented to it as well, keeping its current shape.
3. Or convert the curve alone, then pick a **Target** in the panel and press **Link to Target**.

Only location is driven by the curve: rotation is not touched.

Requires Blender 4.4 or newer. Install the `.zip` from Releases with **Edit > Preferences > Get Extensions > ▾ > Install from Disk**.
