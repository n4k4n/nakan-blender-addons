# Paintover PSD

Build the scene in Blender, paint it in Photoshop or Affinity. One click renders a layered PSD with every object, material, instance and side of a shape already selectable.

Painting over a 3D layout is a great way to make illustrations and static backgrounds: Blender gives you perspective, proportions and light, and the painting happens in a 2D app. What slowed me down was the handoff. Cryptomatte is the best way to get object masks out of a render, but Photoshop and Affinity can't read it, and the magic wand leaves jagged edges. So I made this add-on to render straight to a PSD with everything I need to start painting.

## Features

- **One PSD, ready to paint**: the render, the flat colors and the shadows on their own layers.
- **A mask per object and per material**, with clean antialiased edges, organized in groups. Each mask has its own color: show the group and click an object with the Move tool (Auto-Select) to jump to its layer, or Ctrl/Cmd + click the layer thumbnail to load it as a selection.
- **Split Instances**: copies made with Geometry Nodes, collection instances (Empties) and particles get one mask each (Box 1, Box 2...), instead of one mask for all of them. Works with Nakan MoGraph Live too: one mask per clone or per fracture piece.
- **Normal Masks**: masks by the direction of the surfaces, so you can paint the light and shadow side of each shape separately.
  - **Surfaces** works like Smooth by Angle: every flat or gently curved part of each object gets its own mask, named by object and direction (Cube Top, Cube Front Left...).
  - **Direction**: faces pointing the same way share one mask, even on different objects (all the tops, all the left sides...).
  - **Angle** sets how many masks you get, and the eye button next to it previews the groups in the viewport, one color each.
  - Transparent parts of a material (like a leaf texture with alpha) stay out of the mask.
- **Shadows as a layer**: black with transparency, so you can recolor, soften or repaint them.
  - **Shadow Catcher** (Cycles): shadows on the floor or walls you mark, with the catcher invisible in the render. One render. Perfect for objects on a transparent background.
  - **All Surfaces**: shadows on every surface. Renders twice, with and without shadows, and also gives you the render without shadows as a layer.
- **Extended Canvas**: one wide PSD that covers what the camera sees across several frames of a pan, with every frame outlined in a **Camera Frames** group. Rendered in one pass, so the masks and shadows come out whole, without seams.
  - Exact when a perspective camera only **rotates** (pan, tilt, roll, zoom, like a tripod) or an orthographic camera only **slides**.
  - A perspective camera that **moves** has parallax, so no flat image is exact: the canvas is seen from the middle of the move, and the frames are lined up at the depth they look at. Things nearer or farther than that shift a little against the outlines.
- Fast with big scenes: hundreds of instances and a thousand masks in a few seconds.
- Your materials, meshes, passes and render settings are put back exactly as they were after rendering.

## How to use

1. Set up your scene and camera as usual. Cycles or EEVEE both work.
2. Go to **Properties > Output > Paintover PSD**.
3. Under **Layers**, choose what you want: **Render**, **Flat Colors**, **Object Masks**, **Material Masks** and **Normal Masks**. Keep **Split Instances** on to get a mask per copy.
4. For **Normal Masks**, pick **Surfaces** or **Direction** and set the **Angle** (higher = fewer masks). Click the eye to see the groups in the viewport (in Material Preview); the colors update as you move the slider. Click it again to turn the preview off.
5. Turn on **Shadows** if you want a shadow layer, and choose the **Method**:
   - **Auto** uses the Shadow Catcher when the scene has one (in Cycles), and All Surfaces otherwise.
   - To use a Shadow Catcher, select the floor (or a wall) and click **Selected as Shadow Catcher**. Turn on **Film > Transparent** in the render settings if you want only the objects and their shadows.
   - **All Surfaces** renders twice, so it takes twice as long.
6. Pick the **Folder** (// is the folder of the .blend) and, if you want, a **Name**. Empty uses the .blend name and the frame number.
7. For a wide canvas, open **Extended Canvas**, check it, and click **Add Frame** for each frame you want (it starts at the current frame). The scene is rendered as it is on the current frame; the frames only decide where the camera looks. Frames of a rotating camera show up as tilted outlines (keystoned): that is how a turned view lands on a flat canvas.
8. Click **Render Paintover PSD** at the bottom of the panel (also in the **Render** menu). Blender renders the current frame and saves the PSD.
9. Open the PSD in Photoshop, Affinity Photo or any app that reads layered PSDs:
   - **Render** is the final image. **Flat Colors** (hidden) has the base colors without light.
   - **Shadows** is a black layer with transparency. It is hidden when the render already includes the shadows (All Surfaces), and visible when they come from a Shadow Catcher.
   - In **Object Masks**, **Material Masks** and **Normal Masks**, Ctrl/Cmd + click a layer thumbnail to select it, then paint on a new layer. A Normal Mask has the same name as the Object Mask under it (Box 3 Top is on Box 3).

Use **Skip** to leave masks out by name, separated by commas, like `Light, Camera*, *_helper`.

Good to know:
- With EEVEE as the render engine, a material in Blended mode gets no Object or Material Mask (EEVEE doesn't write Cryptomatte for it). Use Cycles, or switch the material to Dithered.
- Geometry Nodes instances inside other instances are split only at the top level.
- Extended Canvas: a flat canvas holds up to about 150 degrees of rotation. Lens distortion done in the compositor is not part of the render, so paint on the undistorted canvas and distort afterwards.

Requires Blender 4.2 or newer. Install the `.zip` from Releases.
