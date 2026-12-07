# Motion Tools

After Effects' speed graph and the keyframe tools I use every day, in the sidebar of the Dope Sheet and the Graph Editor.

Coming from After Effects, easing in Blender always felt indirect: I had to push Bezier handles around until the curve looked right, when what I really think about is speed and influence. And the little things I do all the time in AE, like Easy Ease, cloning keys to the playhead, reversing them or staggering layers, took several steps here. So I made this add-on to have the speed graph and those tools in one panel, right where I animate.

## Features

- **Speed graph**: the After Effects speed "mountain" between the selected keys. Each side of each key has a point (speed) and a handle (influence). Drag them and the easing changes live on the real keys, which never move in time.
  - Works on three or more keys (each one has its own controls) and on many objects and properties at once, aligned or offset.
  - Out % / In % and the speeds as number fields too, with a link button for symmetric edits.
  - Auto Bezier, Linear and Hold buttons.
  - Zoom and pan with the same shortcuts as the timeline.
- **Cascade**: draw a curve to set how the selected objects or bones are staggered in time, like Lazy's offset in AE. Presets (Linear, Ease In, Ease Out, Ease In Out), frames per item or in total, order by selection, name, current time or random, Reverse, Align Starts and Whole Frames.
- **Keys**:
  - **Easy Ease (F9)**, **Ease In (Shift F9)** and **Ease Out (Ctrl Shift F9)**: speed 0 and 33% influence, as in After Effects.
  - **Clone** the selected keys to the playhead, keeping their spacing, and **Clone Mirror** to paste them reversed (there and back).
  - **Time-Reverse** keys in place, with handles and easing mirrored.
  - **Align** starts or ends to the playhead, or all keys left or right, per object or bone.
  - **Delete Static Keys**: removes only the keys that don't change the curve.
- **Ease Copy**: copy the easing of a key and paste it on both sides, only In or only Out. Copy Values / Paste Values for the values, keeping the easing of the keys that receive them.
- **Time Offset**: push the keys before or after the playhead backward or forward, for the whole scene or only the visible channels, with markers, NLA strips and the scene end. The frames field accepts math like `12*2`.

## How to use

### Speed graph

1. Open the Dope Sheet or the Graph Editor and the sidebar (**N**), tab **Nakan Motion**.
2. Select two or more keys. The speed graph shows the speed between them, starting and ending at 0.
3. Drag a **white handle** to change the influence of that side. Hold **Alt** to change both sides together.
4. Drag a **blue point** up or down to change the speed of that side of the key. The key stays in place: the graph only edits the easing.
5. Press **Esc** or right-click while dragging to cancel. **Ctrl+Z** undoes the edit and keeps the graph view where it was.
6. Over the graph: mouse wheel zooms in time, **Ctrl + wheel** pans sideways, **Shift + wheel** zooms the height, middle mouse pans, **Home** shows everything again.
7. For exact values, type them in **Out %**, **In %** and the speed fields below the graph. Turn on the link button to edit both sides at once.

### Cascade

1. Click the button in the corner of the graph header to switch from **Speed** to **Cascade**.
2. Select the objects or bones you want to stagger, in the order you want (or pick another **Order**).
3. Draw the curve or pick a preset. The orange points show where each item will land in time.
4. Set the frames (per item or in total) and the options, then click **Offset**.

### Keys, Ease Copy and Time Offset

- Select keys and press **F9** (or the buttons in **Keys**) for Easy Ease. The shortcuts work in the Dope Sheet and the Graph Editor and can be turned off in the add-on preferences.
- To repeat a movement, select the keys, move the playhead and click **Clone** (or **Clone Mirror** to go back the same way).
- In **Ease Copy**, select a key with the easing you like, click **Copy**, select other keys and click **Paste**.
- In **Time Offset**, type the frames and use the four buttons to push the keys before or after the playhead. Hold **Shift** for 10 times the value.

The graph is drawn at the top of the first panel of the tab: if you drag another panel above it, the drawing goes out of place. The order of selection used by Cascade is only known for objects and bones selected after the add-on is enabled.

Requires Blender 4.4 or newer. Install the `.zip` from Releases with **Edit > Preferences > Get Extensions > Install from Disk**.
