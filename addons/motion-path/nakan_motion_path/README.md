# Motion Path

A motion path you can grab: the movement becomes a real Bezier curve, and editing the curve changes the animation. Point radius sets the easing, point tilt shifts it in time.

Coming from other animation tools, I missed shaping a trajectory directly. Blender's motion paths show the movement, but you can't touch them. So I made this add-on to turn the movement into a curve I edit like any other curve, with the animation coming from it. When the object only moves because of a parent, it works as a "spline from movement" tracer, like in Cinema 4D.

## Features

- **Curve from movement.** Samples the world position of the active object or pose bone and fits a smooth Bezier curve through your rough poses: one point per location key, or automatic points where the motion bends.
- **The curve drives the animation.** If the object or bone has no parent, moving points and handles in Edit Mode rewrites its location keys live. You can move the whole curve too.
- **Easing by radius.** Alt+S on a point: a bigger radius slows the object down near that point and speeds up the rest, so the total duration stays the same. **Even Speed** puts every radius back to 1.
- **Shift points in time.** Ctrl+T drags points earlier or later on the timeline (Ctrl snaps to whole frames, or type a number). In **Ripple** mode the points after it move too; in **Local** mode only that point moves. Bumping into a neighbor pushes it.
- **Proportional editing.** Press O and both Alt+S (easing) and Ctrl+T (time) also affect the neighbor points, with Blender's falloff types and the mouse wheel for size.
- **Start from nothing.** An object without animation gets a starter curve from where it is, lasting the scene range. Shape it and it moves.
- **Start from your own curve.** Draw any curve (Bezier, NURBS or Poly), press **Make Motion Path**, and bind an object or bone to it.
- **Keeps your timing.** When the path is created, the radii are set so the object passes each point on the frame of your original pose. Adding or deleting points doesn't change the timing of the rest.
- **Trace for parented motion.** A bone or object moved by its parent still gets a curve from its world movement, as a reference. Clear the parent later and **Link to Target** binds it to the curve.
- **Frame dots.** A dot per frame along the curve, the current frame highlighted, and the frame number at each point.
- **Safe.** Your rough keys are kept in a backup action, and **Restore Rough Animation** puts them back. The result is plain keyframes, so render farms don't need the add-on.

## How to use

1. Animate the object (or pose bone) roughly with a few location keys: where it should be, more or less, on each frame.
2. Select it (for a bone, select it in Pose Mode) and open the **Motion Path** tab in the sidebar (N).
3. Click **Create Motion Path**. Choose the frame range and whether points come from your keys or are placed automatically.
4. Select the new curve and press Tab. Move points and handles: the animation updates.
5. Select a point and press **Alt+S** to scale its radius. Bigger = slower around that point.
6. Press **Ctrl+T** on a point to shift it in time: drag left or right, or type a number (Ctrl+T, 10, Enter = 10 frames later). Press **O** for proportional editing and use the mouse wheel for its size.
7. Add points with Subdivide or Extrude: the rest of the timing stays the same.
8. Use **Even Speed** for constant speed, **Reset Time Shifts** to clear Ctrl+T, **Match Original Timing** to go back to your pose frames, and **Restore Rough Animation** to undo everything.

### Starting from a curve you drew

1. Select the object to animate (for a bone: the armature, with that bone active), then Shift-click your curve so it is the active one.
2. In the **Motion Path** tab, press **Make Motion Path**. The object follows the curve over the scene range.
3. Or convert the curve alone, then pick a **Target** in the panel and press **Link to Target**.

Only location is driven by the curve: rotation is not touched.

Requires Blender 4.4 or newer. Install the `.zip` from Releases with **Edit > Preferences > Get Extensions > ▾ > Install from Disk**.
