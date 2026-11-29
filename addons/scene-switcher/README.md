# Scene Switcher Menu

Group your scenes and switch between them and their view layers from a menu that opens right where your mouse is.

Some of my files end up with lots of scenes. I wanted to put them in groups and bring the groups and the scene switch right to where my mouse is, with a shortcut, instead of going up to the top bar every time. More practical and more organized.

## Features

- **Shortcut everywhere**: Ctrl+Alt+Shift+S by default (changeable in the add-on preferences), working in every editor and every mode.
- **Click to switch**: the current scene is marked with a check.
- **Groups inside groups**: organize scenes into groups that open as submenus, and nest groups inside other groups as deep as you need. Create, rename and delete groups, or add a new scene or subgroup directly inside one. Shift, Ctrl or Cmd + click a scene to move it to a group. Groups are saved in the .blend.
- **Clone scenes**: Shift, Ctrl or Cmd + click a scene to make a copy, choosing its name, its group and the type of copy (full, linked or settings only).
- **View layers**: a scene with more than one view layer opens a submenu, so you can jump straight to the layer you want or add a new one. Shift, Ctrl or Cmd + click a view layer to rename, duplicate or delete it.
- **Video Sequencer**: Shift+A > Scene uses the same groups, and a scene with view layers lets you pick which one the strip will use.
- **Optional submenu mode**: each scene opens its own submenu with Open and group options.
- Scenes whose name starts with a dot are treated as internal and hidden from the menu.

## How to use

1. Press **Ctrl+Alt+Shift+S** in any editor. The menu opens under your mouse.
2. Click a scene to switch to it. The current one has a check mark.
3. Create a group from the menu and give it a name. Groups show up as submenus. Inside a group, use **New group here** to create a subgroup, or **New scene here** to add a scene.
4. To move a scene into a group, Shift, Ctrl or Cmd + click it in the menu and pick the group. Subgroups are listed with their full path, like Shots / Intro.
5. Rename or delete groups from inside the group. Deleting a group moves its scenes and subgroups up one level, no scene is deleted.
6. To clone a scene, Shift, Ctrl or Cmd + click it and pick **Clone**. Type a name, choose the group and the type of copy: Full Copy (everything independent), Linked Copy (new objects sharing the same meshes and materials) or Copy Settings (only the scene settings, no objects). Blender switches to the copy right away. For a scene with view layers, **Clone scene** is in its submenu.
7. If a scene has more than one view layer, hover it to see its layers and click one to open the scene on that layer. Shift, Ctrl or Cmd + click a view layer to rename, duplicate or delete it. To add a view layer, use **New View Layer** in the same submenu, or Shift + click a scene that has only one.
8. In the Video Sequencer, press **Shift+A > Scene**. Scenes are shown with your groups, and a scene with view layers opens a submenu to pick the layer for the strip.
9. To use another shortcut, the mode where each scene opens its own submenu, or to turn off the Video Sequencer menu, go to **Edit > Preferences > Add-ons > Scene Switcher Menu**.

Requires Blender 4.0 or newer. Install `nakan_scene_switcher.py`.
