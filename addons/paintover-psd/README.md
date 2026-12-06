# Paintover PSD

Build the scene in Blender, paint it in Photoshop or Affinity. One click renders a layered PSD with every object, material and side of a shape already selectable.

Painting over a 3D layout is a great way to make illustrations and static backgrounds: Blender gives you perspective, proportions and light, and the painting happens in a 2D app. What slowed me down was the handoff. Cryptomatte is the best way to get object masks out of a render, but Photoshop and Affinity can't read it, and the magic wand leaves jagged edges. So I made this add-on to render straight to a PSD with everything I need to start painting.

## Features

- **One PSD, ready to paint**: the render, the flat colors and the shadows on their own layers.
- **A mask per object and per material**, with clean antialiased edges, organized in groups. Each mask has its own color: show the group and click an object with the Move tool (Auto-Select) to jump to its layer, or Ctrl/Cmd + click the layer thumbnail to load it as a selection.
- **Normal Masks**: masks by the direction of the surfaces, so you can paint the light and shadow side of each shape separately.
  - **Surfaces** works like Smooth by Angle: every flat or gently curved part of each object gets its own mask, named by object and direction (Cube Top, Cube Front Left...).
  - **Direction**: faces pointing the same way share one mask, even on different objects (all the tops, all the left sides...).
  - **Angle** sets how many masks you get, and the eye button next to it previews the groups in the viewport, one color each.
- **Shadows as a layer**: black with transparency, so you can recolor, soften or repaint them.
  - **Shadow Catcher** (Cycles): shadows on the floor or walls you mark, with the catcher invisible in the render. One render. Perfect for objects on a transparent background.
  - **All Surfaces**: shadows on every surface. Renders twice, with and without shadows, and also gives you the render without shadows as a layer.
- **PSD from Last Render**: turn the render already in the render window into a PSD, without rendering again.
- **PSD from EXR File**: turn a multilayer EXR with Cryptomatte, from Blender or another app, into a PSD.
- **Save EXR**: also keep the 32-bit multilayer EXR, with every pass, next to the PSD.
- Your materials, meshes, passes and render settings are put back as they were after rendering.

## How to use

1. Set up your scene and camera as usual. Cycles or EEVEE both work.
2. Go to **Properties > Output > Paintover PSD**.
3. Under **Layers**, choose what you want: **Render**, **Flat Colors**, **Object Masks**, **Material Masks** and **Normal Masks**.
4. For **Normal Masks**, pick **Surfaces** or **Direction** and set the **Angle** (higher = fewer masks). Click the eye to see the groups in the viewport (in Material Preview); the colors update as you move the slider. Click it again to turn the preview off.
5. Turn on **Shadows** if you want a shadow layer, and choose the **Method**:
   - **Auto** uses the Shadow Catcher when the scene has one (in Cycles), and All Surfaces otherwise.
   - To use a Shadow Catcher, select the floor (or a wall) and click **Selected as Shadow Catcher**. Turn on **Film > Transparent** in the render settings if you want only the objects and their shadows.
   - **All Surfaces** renders twice, so it takes twice as long.
6. Pick the **Folder** (// is the folder of the .blend) and, if you want, a **Name**. Empty uses the .blend name and the frame number. Turn on **Save EXR** to also keep the EXR.
7. Click **Render Paintover PSD** (also in the **Render** menu). Blender renders the current frame and saves the PSD.
8. Open the PSD in Photoshop, Affinity Photo or any app that reads layered PSDs:
   - **Render** is the final image. **Flat Colors** (hidden) has the base colors without light.
   - **Shadows** is a black layer with transparency. It is hidden when the render already includes the shadows (All Surfaces), and visible when they come from a Shadow Catcher.
   - In **Object Masks**, **Material Masks** and **Normal Masks**, Ctrl/Cmd + click a layer thumbnail to select it, then paint on a new layer.
9. Already rendered with F12? Click **PSD from Last Render**. Masks, flat colors and catcher shadows only show up if those passes were on when you rendered. Normal Masks need the full render.
10. Have an EXR from elsewhere? Click **PSD from EXR File...** and pick the file. The PSD is saved next to it. The EXR needs Cryptomatte and the ZIP (or no) compression.

Use **Skip** to leave masks out by name, separated by commas, like `Light, Camera*, *_helper`.

Requires Blender 4.2 or newer. Install the `.zip` from Releases.
