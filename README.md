# Nakan Blender Add-ons

Free Blender add-ons I made for my own motion design, illustration and 3D work. Most of them come from things I was used to in other software (After Effects, Cinema 4D, Photoshop, Affinity Designer) and missed in Blender. My goal is to solve as much as I can inside Blender, without jumping to other programs and breaking the workflow. I hope they help you too.

Each add-on lives in its own folder under [`addons/`](addons), with a step-by-step guide in its README. More about them, and other freebies, on [my Freebies page](https://nakanart.notion.site/Freebies-2133933fe80180b9bbf7ff2888aac685).

| Add-on | What it does | Blender |
|---|---|---|
| [Texturing Tools](addons/texturing-tools) | Painting tools for the artist: editable round brushes, color variation per stroke, seamless blur, normals from your painting | 5.2+ |
| [Vector Draw](addons/vector-draw) | Illustrator-style vector drawing on curves: pen, live shapes, Shape Builder, Repeat, snapping | 4.2+ |
| [Vector Texturing](addons/vector-texturing) | Illustrate with vectors directly on the mesh, projected into the texture, with blur and roughen edges on top | 4.2+ |
| [Curve Sync](addons/curve-sync) | See the final NLA curve in the Graph Editor, and a scene's curves right on its strip in the Video Sequencer, to sync timing | 4.4+ |
| [Motion Path](addons/motion-path) | A motion path you can grab: the movement becomes a Bezier curve, and editing it changes the animation; the timing is one Progress curve in the Graph Editor. Works with parents | 4.4+ |
| [Motion Tools](addons/motion-tools) | After Effects' speed graph in the Dope Sheet and Graph Editor, plus Easy Ease (F9), Cascade offset, Clone, Time-Reverse, Ease Copy and Time Offset | 4.4+ |
| [MoGraph Live](addons/mograph-live) | Cinema 4D's MoGraph in Blender: Voronoi fracture, effectors with falloff fields and Push Apart, live while you tweak, baked into the .blend | 5.2+ |
| [Paintover PSD](addons/paintover-psd) | Render straight to a layered PSD with the render, flat colors, shadows and a mask per object and material, ready to paint over | 4.2+ |
| [Text Animator Tools](addons/text-animator-tools) | After Effects' text animators, plus animated materials, extrude and bevel per character, and floating letters | 5.0+ |
| [GP Tools](addons/gp-tools) | Photoshop-like comforts for Grease Pencil: flip canvas, live mirror, select by layer | 4.3+ |
| [Bone Tools](addons/bone-tools) | More from the Bone Collections panel: copy a collection with its bones, rename in sequence, sides | 4.1+ |
| [Collect Files](addons/collect-files) | After Effects' Collect Files: gather everything a project uses into the .blend, and unpack it again | 4.2+ |
| [Session Recorder](addons/session-recorder) | Procreate-style timelapse: records every Blender session in the background | 4.2+ |
| [Navigator](addons/navigator) | Organize long lists into groups in a menu under the mouse: scenes and view layers everywhere, actions in the Dope Sheet, Graph Editor and NLA, materials in the Shader Editor (ex-Scene Switcher) | 4.0+ |
| [Add Geometry Nodes Object](addons/add-geometry-nodes-object) | Add > Geometry Nodes: an object ready for nodes in one step | 4.0+ |

## Install

Download the add-on's file from [Releases](../../releases) (or from its folder here), then in Blender go to **Edit > Preferences > Add-ons > Install from Disk**, pick the file and enable it.

- Single `.py` add-ons can be installed as they are.
- Folder add-ons (Vector Texturing, Vector Draw, Paintover PSD, Curve Sync, Motion Path, Motion Tools, Session Recorder) install from the `.zip` in Releases.
- MoGraph Live and Texturing Tools have one `.zip` per system (macOS Apple Silicon, Windows, Linux), because they ship a compiled engine. Install them with **Edit > Preferences > Get Extensions > Install from Disk**.

## Feedback

Found a bug or have an idea? Open an [issue](../../issues) and say which add-on and Blender version you are using.

## License

All add-ons are free software under the [GNU GPL v3 or later](LICENSE), like Blender itself.
