# Motion Path

A motion path you can grab: the movement becomes a real Bezier curve, and editing the curve changes the animation. Point radius sets the easing, point tilt shifts it in time.

Coming from other animation tools, I missed shaping a trajectory directly. Blender's motion paths show the movement, but you can't touch them. So I made this add-on to turn the movement into a curve I edit like any other curve, with the animation coming from it. It also works when the object moves with a parent: the curve rides along with the parent.

## Features

- **Curve from movement.** Samples the world position of the active object or pose bone and fits a smooth Bezier curve through your rough poses: one point per location key, or automatic points where the motion bends.
- **Smooth Path.** Rough poses make a wobbly path. **Smooth Handles** keeps every point exactly where you placed it (handy when the points are set by the camera framing) and turns the handles into the smoothest curve through them. **Smooth Points + Handles** also pulls the points toward their neighbours, for very rough poses. Either way, every point keeps its frame and your time shifts stay. In Edit Mode, only the selected points.
- **Two-way.** Moving points and handles in Edit Mode rewrites the location keys live, and moving the object or bone by hand (Object or Pose Mode) edits the path: the point on that frame moves, or a new point is made on that frame, with the rest of the curve untouched. Past the ends, the path grows. You can turn this off with **Edit from Target** in Options. You can move the whole curve too.
- **Ease by radius.** Alt+S on a point: at radius 1 the speed flows through the point; bigger makes the frames next to it stick to it (all the way, if you want); smaller makes it pass faster. With proportional editing on, the neighbour points also slide along the path toward it, by their influence, and the curve keeps its drawing (the handles adjust). Only the two stretches next to the point change, and every point stays on its frame. Moving a point in space doesn't change its frame either. **Smooth Easing** recalculates the radii so the speed flows through the points without jumps, keeping every frame; **Reset Easing** puts them back to 1; **Even Speed** gives constant speed along the whole path.
- **Shift points in time.** Ctrl+T drags points earlier or later on the timeline (Ctrl snaps to whole frames, or type a number). **Local** (default): only the selected points move; with proportional editing the neighbours on both sides follow with the falloff, and a point that reaches its neighbour pushes it. **Ripple**: the selected points and everything after them move by the same amount, pushing the rest of the animation along, while the points before stay on their frames. Either way the easing set with Alt+S stays.
- **Proportional editing.** Press O and both Alt+S (easing) and Ctrl+T (time) also affect the neighbor points, with Blender's falloff types and the mouse wheel for size. In Edit Mode the points turn red by how much they will change (black = not at all), live while you scroll. On motion paths it works **Along the Path** by default: the influence follows the order of the points instead of the nearest points in space, which matters on spirals and loops. Turn it off per path in Timing or Time Shift. Other curves and meshes keep Blender's normal behaviour.
- **Start from nothing.** An object without animation gets a starter curve from where it is, lasting the scene range. Shape it and it moves.
- **Start from your own curve.** Draw any curve (Bezier, NURBS or Poly), press **Make Motion Path**, and bind an object or bone to it.
- **Keeps your timing.** When the path is created, the radii are set so the object passes each point on the frame of your original pose. Adding or deleting points doesn't change the timing of the rest: the other points stay on their frames. Deleting an end point moves the start or end of the animation to the new end point, and extruding past the end makes the animation longer at the same speed.
- **Works with parents.** When the object or bone has a parent that also moves, the curve is parented to that parent and holds the movement relative to it. Both move together, and you keep editing the curve as usual. Prefer a reference of where it goes in the world? **Trace World Movement** makes a curve that doesn't drive anything.
- **Smart bake.** When you're done, Bake Animation swaps the one-key-per-frame animation for the fewest Bezier keys and handles that follow the path. **Tolerance** sets how close they stay to it, and **Merge Frames** puts the X, Y and Z keys that are close together on the same frame, so the Graph Editor stays easy to edit. Where the movement has a sharp turn, the handles are broken.
- **Frame dots.** A dot per frame along the curve, the current frame highlighted, and the frame number at each point.
- **Safe.** Your rough keys are kept in a backup action, and **Restore Rough Animation** puts them back. The result is plain keyframes, so render farms don't need the add-on.

## How to use

1. Animate the object (or pose bone) roughly with a few location keys: where it should be, more or less, on each frame.
2. Select it (for a bone, select it in Pose Mode) and open the **Motion Path** tab in the sidebar (N).
3. Click **Create Motion Path**. Choose the frame range and whether points come from your keys or are placed automatically. If it has a parent, the curve is parented to it too, so the path travels with the parent.
4. Rough poses? In **Shape**, press **Smooth Handles (keep points)** to round the curve without moving any point, or **Smooth Points + Handles** to also even out the points. Adjust Strength in the operator panel at the bottom left. In Edit Mode, only the selected points are smoothed.
5. Select the new curve and press Tab. Move points and handles: the animation updates.
6. Select a point and press **Alt+S**: move the mouse away to make the frames stick to it, toward it to let them go. Press O for proportional editing and use the wheel: the neighbour points slide toward it too, less the farther they are. The points keep their frames. On motion paths Alt+S is the add-on's own tool (same feel as Blender's), so the proportional colours follow the mouse wheel live. If the speed feels jerky, press **Smooth Easing** in Timing; **Reset Easing** puts the selected points (or all) back to radius 1.
7. Press **Ctrl+T** on a point to shift it in time: drag left or right, or type a number (Ctrl+T, 10, Enter = 10 frames later). Press **O** for proportional editing and use the mouse wheel for its size.
8. Add points with Subdivide or Extrude, or delete them: the other points stay on their frames. You can also go to any frame, select the object (or the bone in Pose Mode) and move it: a point is made on that frame.
9. In **Timing**, use **Even Speed** for constant speed and **Match Pose Timing** to go back to your pose frames. **Clear Time Shifts** (in **Time Shift**) clears Ctrl+T, and **Restore Keys** puts your original keys back.
10. When the movement is done, open **Bake**, set **Tolerance** (how far the keys may drift from the path) and **Merge Frames** (X, Y and Z keys closer than this share a frame), and press **Bake Animation**. Tweak both in the operator panel at the bottom left to see the key count change. The curve stays as a reference; **Link to Target** makes it drive the animation again.

### Starting from a curve you drew

1. Select the object to animate (for a bone: the armature, with that bone active), then Shift-click your curve so it is the active one.
2. In the **Motion Path** tab, press **Make Motion Path**. The object follows the curve over the scene range. If it has a parent, the curve is parented to it as well, keeping its current shape.
3. Or convert the curve alone, then pick a **Target** in the panel and press **Link to Target**.

Only location is driven by the curve: rotation is not touched.

Requires Blender 4.4 or newer. Install the `.zip` from Releases with **Edit > Preferences > Get Extensions > ▾ > Install from Disk**.
