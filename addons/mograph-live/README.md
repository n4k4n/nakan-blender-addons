# MoGraph Live

Cinema 4D's MoGraph inside Blender: Voronoi fracture, effectors with falloff fields and Push Apart, all updating live while you tweak, then baked into the .blend for a light timeline and render farms.

I spent years with MoGraph in Cinema 4D: fracture something, stack a few effectors, sweep a falloff across it and watch it react in real time. When I moved to Blender I rebuilt it with Geometry Nodes, but every slider recalculated the whole tree, so a fracture with a Push Apart on top was too slow to play with. So I made this add-on with its own compiled engine. It does the heavy work outside the node tree, shows the result live in the viewport, and writes a bake that Blender plays back instantly.

## Features

- **Generators**: turn almost anything into clones.
  - **Fracture**: Voronoi pieces from any closed mesh, with Random or Grid seeds, Jitter, Gap, Stretch, inner material, noise on the cut faces (the bumps on one side fit the other), clusters of cells, and more pieces where you want them.
  - **Text / Logo**: split a text, curve or mesh by letter, word, line or island, in reading order, with transition presets. The text stays editable.
  - **Points (Cloner)**: clone an object or a collection on the points of a mesh, curve or point cloud.
  - **Object / Geometry Nodes** and **Collection**: use the instances of any Geometry Nodes setup, or the objects of a collection.
- **Effectors, stacked in order**: Plain, Random, Noise, Step, Target, Delay, Spring, Push Apart, Shader (an image drives the clones), Formula, Time, Inheritance (morph to another MoGraph setup or to the vertices of a logo) and Geometry Nodes (your own node group as an effector). Each one can also color the clones.
- **Push Apart by the real shape**: clones are separated by their convex hulls, not by spheres, with a Distance slider and control per axis. 20,000 clones converge in a fraction of a second.
- **Falloff fields**: Sphere, Box, Cylinder, Cone, Linear and Texture (driven by an Empty you move and animate in the viewport), plus Noise, Random, Formula, distance to another object, any Geometry Nodes attribute, and Freeze/Decay to leave a trail. Combine layers and remap them with a curve.
- **Live Edit**: everything recalculates while you drag a slider or play the timeline, with the weight of the selected effector shown on the clones.
- **Bake into the .blend**: all frames are stored in the file, with motion blur. Render farms don't need the add-on.
- **Deep Geometry Nodes integration**: attributes from your node tree reach the clones and come back out, a node marks which instances become clones, and the result can be read in any other Geometry Nodes tree.
- **Channels**: in one Geometry Nodes tree, tag some instances as the main clones and others as targets in numbered channels. Inheritance sends each clone to the target with the same ID, so you can morph from one arrangement to another without extra objects.
- **ID Cascade falloff**: clones move one after another in ID order, with a start frame, the spacing between them and how long each one takes. Shorter spacing than duration makes the moves overlap.
- **Tracer**: a curve through the clones in ID order, smooth or with rounded corners, that grows with an animated End and can become a tube. It follows the clones live and from the bake, like Cinema 4D's Tracer.

## How to use

1. Download the `.zip` for your system from [Releases](../../releases) (macOS Apple Silicon, Windows or Linux) and install it with **Edit > Preferences > Get Extensions > Install from Disk**.
2. Open the sidebar in the 3D Viewport (**N**) and go to the **MoGraph** tab. The interface is in Portuguese for now.
3. Select an object and choose the **Fonte** (source): **Fratura** to break it, **Texto / Logo**, **Pontos** to clone on its points, **Objeto ativo** for its Geometry Nodes instances, or **Collection**.
4. Set the options (for a fracture: Cell Size, pieces, Seed) and click **Gerar** (Generate). A new `_MoGraph` object is created. The original stays untouched and is hidden (except with Pontos, where the points can stay visible).
5. **Live Edit** starts on its own: every change shows up right away, and the timeline plays the effectors live. The red **LIVE EDIT** label at the top of the panel tells you it's on.
6. In **Effectors**, click **+** and add what you need, like **Push Apart**, **Random** or **Delay**. Reorder them with the arrows: each one works on the result of the ones above it.
7. In each effector, add a **Falloff** to choose where it acts. For Sphere, Box, Linear and the other shapes, an Empty is created: move, scale and animate it in the viewport to sweep the effect across the clones.
8. Animate the parameters with keyframes as usual.
9. When you like it, click **Sair do Live Edit** (exit), set the frame range in **Bake** and click **Bake**. The timeline now plays from the bake, and the file renders anywhere, without the add-on.
10. To change something, click **Live Edit** again, edit, and bake again. **Limpar bake** removes the bake.
11. In **Saída e utilidades** (Output and utilities): send the result to another Geometry Nodes tree, refresh the source after editing it, show or hide the original, or **Realizar** (realize) the clones as real objects.

### Morph between two arrangements, in cascade, with a curve

1. In your Geometry Nodes tree, add the **NMG Marcar MoGraph** node (button in the panel, or Add > Group) after the instances that should be the clones, with **Principal** on.
2. Add another NMG Marcar MoGraph after the target instances, with **Principal** off and **Canal** 1. Join both with Join Geometry. The **ID** input pairs each clone with its target.
3. Generate the MoGraph from that object. Only the main instances become clones; the targets stay hidden.
4. Add an **Inheritance** effector, set it to **Canal da fonte** (source channel) and Canal 1.
5. In its falloff, add **Cascata por ID** (ID cascade): set Início (start frame), Espaçamento (frames between clones) and Duração (frames each one takes).
6. In **Saída e utilidades**, click **Criar Tracer** (create tracer). Animate **Fim** (end) from 0 to 1 to grow the curve, and use **Espessura** (thickness) for a tube.

Tips:
- Fracture works best on closed meshes. For an open mesh, turn on **Watertight**.
- Without the compiled engine (included in the download), the add-on still works with numpy, only slower.

Requires Blender 5.2 or newer.
