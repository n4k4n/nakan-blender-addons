# Motion Path

A motion path you can grab: the movement becomes a real Bezier curve, and editing the curve changes the animation. The timing is a single Progress curve (0–100 % along the path) that you shape in the Graph Editor, like Trim Paths in After Effects.

Coming from other animation tools, I missed shaping a trajectory directly. Blender's motion paths show the movement, but you can't touch them. So I made this add-on to turn the movement into a curve I edit like any other curve, with the animation coming from it. The where lives in the curve, the when lives in one F-Curve. It also works when the object moves with a parent: the curve rides along with the parent.

## Features

- **Curve from movement.** Samples the world position of the active object or pose bone and fits a smooth Bezier curve through your rough poses: one point per location key, or automatic points where the motion bends.
- **Timing as Progress.** The object or bone gets an animatable **Path Progress** property: 0 % is the first point, 100 % the last. Its curve in the Graph Editor is the whole timing, so you ease, hold, speed up or go back with the keys and handles you already know. Created from your poses, it starts with one key per pose, at its point.
- **Keeps the places.** Moving points or handles, adding or deleting points: the Progress keys are adjusted so the object keeps passing the same places on the same frames (only the % changes, because the path got longer or shorter). Extruding past the end (or before the start) makes the animation longer: Progress gets a new last key, so the object reaches the new end at the average speed it had.
- **Follow Curve.** Optional: the target turns with the path, as if it were parented to something following the curve. Pick which axis points forward and which points up (toward the curve's Z). Your own rotation stays free: animate it on top. On objects the turn goes in the Delta Rotation; on bones, a hidden helper and a "Path Follow" constraint (Before Original). All native, so render farms don't need the add-on.
- **Out of the way.** The path only shows while its object is selected, or, for a bone, while that bone is selected in Pose Mode. **Alt+Tab** jumps from the object or bone straight into its path's Edit Mode, and back (Pose Mode for bones, the bone selected).
- **Marks.** Select a point in Edit Mode, press **Mark Point**, give it a name and a color. In the Graph Editor you get a line at that point's % and a dot where Progress passes it, with the frame, so you can put the easing exactly there without guessing. It's also a marker in the Timeline, and the panel jumps to it.
- **Smooth from the start.** A new path already comes with the smoothest handles through your poses (the points stay where you posed them, handy when they're set by the camera framing) and smooth Progress handles, so the speed flows from key to key without overshooting (keys stay on their frames and values). For very rough poses, **Smooth Points** also pulls the points toward their neighbours, keeping every point on its frame. In Edit Mode, only the selected points.
- **Two-way.** Moving points and handles in Edit Mode rewrites the location keys live, and moving the object or bone by hand (Object or Pose Mode) edits the path: the point on that frame moves, or a new point is made on that frame, and Progress gets a key there. Past the ends, the path grows. Turn it off with **Edit from Target** in Options.
- **Start from nothing or from your own curve.** An object without animation gets a starter curve from where it is. Any curve you draw (Bezier, NURBS or Poly) becomes a motion path with **Make Motion Path**.
- **Local or World.** When the object or bone has a parent that moves, you choose when creating the path. **Local**: the curve is the movement relative to the parent, hangs from it and travels with it; **Freeze Parent** holds it still while you edit (the animation doesn't change). **World**: the curve is where it really goes, parent's movement included, and stays put in the scene; the parent's movement is taken out on each frame, so the target still lands on the curve.
- **Smart bake.** When you're done, Bake Animation swaps the one-key-per-frame animation for the fewest Bezier keys and handles that follow the path. **Tolerance** sets how close they stay to it, and **Merge Frames** puts the X, Y and Z keys that are close together on the same frame.
- **Frame dots.** A dot per frame along the curve, the current frame highlighted, the frame number at each point and the marks.
- **Safe.** Your rough keys are kept in a backup action, and **Restore Keys** puts them back. The result is plain keyframes, so render farms don't need the add-on.

Paths made with versions before 2.0 (radius easing and Ctrl+T) are turned into Progress keys with the same timing the first time they update.

## How to use

1. Animate the object (or pose bone) roughly with a few location keys: where it should be, more or less, on each frame.
2. Select it (for a bone, select it in Pose Mode) and open the **Motion Path** tab in the sidebar (N).
3. The panel shows what goes in and what comes out: **from** its location keys, **to** a Bezier curve that drives its location plus a Path Progress timing (your keys are backed up). If it has a parent, pick **Local** (the curve travels with the parent) or **World** (the curve stays put). Click **Create Path from Movement**; in the operator panel at the bottom left you can change the frame range and whether points come from your keys or are placed automatically.
4. The curve and its timing come out smooth. Very rough poses? In **Shape**, press **Smooth Points** to also even out the points (Strength in the operator panel at the bottom left). In Edit Mode, only the selected points are smoothed.
5. With the object or bone selected, press **Alt+Tab**: you're in the path's Edit Mode. Move points and handles: the animation updates, and the object still passes each point on its frame. **Alt+Tab** again takes you back to the object or bone.
6. To mark a point, select it and press **Mark Point** (in **Marks**): type a name, pick a color.
7. Select the object (or the bone in Pose Mode) and open the Graph Editor. **Path Progress** is its timing: move keys, shape handles, add keys (the Progress slider in the sidebar is keyable with I). The marks show as colored lines at their %, with the frame where Progress passes them. The location keys the path writes are hidden there, so only Progress shows.
8. Add points with Subdivide or Extrude, or delete them: the rest keeps its timing. You can also go to any frame and move the object or bone: a point is made there and Progress gets a key on that frame.
9. To make it turn with the path, open **Rotation** and tick it (Follow Curve). Set **Forward** (the axis that points where it goes) and **Up**. Keep animating its rotation as usual: it goes on top of the turn.
10. In **Timing**, **Frame Start / End** stretch the whole timing, **Even Speed** gives constant speed from the first to the last key, and **Match Pose Timing** puts a key on each original pose. **Restore Keys** puts your original keys back.
11. When the movement is done, open **Bake**, set **Tolerance** (how far the keys may drift from the path) and **Merge Frames** (X, Y and Z keys closer than this share a frame), and press **Bake Animation**. The curve stays as a reference; **Link to Target** makes it drive the animation again.

### Starting from a curve you drew

1. Select the object to animate (for a bone: the armature, with that bone active), then Shift-click your curve so it is the active one.
2. In the **Motion Path** tab, press **Make Motion Path**. The object goes from 0 to 100 % over the scene range. If it has a parent, the curve is hung from it as well (Local), keeping its current shape.
3. Or convert the curve alone, then pick a **Target** in the panel and press **Link to Target**.

The curve drives location; with **Follow Curve** it also turns the target, under your own rotation.

Requires Blender 4.4 or newer. Install the `.zip` from Releases with **Edit > Preferences > Get Extensions > ▾ > Install from Disk**.
