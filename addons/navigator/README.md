# Nakan Navigator

Organize Blender's long, loose lists into groups and reach them from a menu that opens right under your mouse: scenes and view layers everywhere, actions in the Dope Sheet, Graph Editor and NLA, and materials in the Shader Editor.

It started as Scene Switcher. Some of my files end up with lots of scenes, so I wanted them in groups and the scene switch right where my mouse is, instead of going up to the top bar every time. Then the action and material lists got just as messy, so the same menu learned to organize them too. Whenever I find another list like that, it goes here.

## Features

- **Shortcut everywhere**: Ctrl+Alt+Shift+S by default (changeable in the add-on preferences), working in every editor and every mode.
- **Scenes in groups**: click a scene to switch to it. Organize scenes into groups that open as submenus, with groups inside groups as deep as you need. Groups are saved in the .blend.
- **Clone scenes**: Shift, Ctrl or Cmd + click a scene to make a copy, choosing its name, its group and the type of copy (full, linked or settings only).
- **View layers**: a scene with more than one view layer opens a submenu, so you can jump straight to the layer you want or add a new one. Shift, Ctrl or Cmd + click a view layer to rename, duplicate or delete it.
- **Video Sequencer**: Shift+A > Scene uses the same groups, and a scene with view layers lets you pick which one the strip will use.
- **Actions menu**: in the Dope Sheet, Graph Editor and NLA the shortcut opens Actions instead, with a red hint at the top so you know which menu you are in. It follows your scene groups: scene, then each animated object, then its actions.
- **Open an action for editing**: in the Dope Sheet or Graph Editor, clicking an action selects its object (switching scene if needed) and opens it. If the action is already in the NLA, it enters tweak mode on its strip, so it does not cover the rest of the NLA.
- **Add actions to the NLA**: in the NLA, clicking an action adds it as a strip to the active object's active track, stuck to the mouse until you click, like Blender's own Add menus. If it was the object's active action, it leaves that slot like with Push Down, so it doesn't play on top of the NLA and hide the strip.
- **Replace a strip**: select a strip in the NLA or the Video Sequencer and pick an action or scene from the menu: it takes the strip's place and keeps its edit, like Alt+dragging footage onto a layer in After Effects. In the NLA the strip keeps its timing, scale, repeat, influence and blend; in the Sequencer it keeps its in and out points, channel, modifiers, transform, keyframes and the effects plugged into it. Alt + click adds a new strip instead.
- **New action**: start a new, empty action from the object's submenu. The one you were working on gets a fake user, so it is kept and stays listed under the object.
- **Action groups**: each object can have its own groups of actions. Shift, Ctrl or Cmd + click an action to clone it, rename it, or move it in or out of a group.
- **Materials menu**: in the Shader Editor the shortcut opens Materials, organized only by your groups, with the ungrouped ones in Unassigned. Clicking a material always acts on the active object: if it already has the material, its slot becomes active for editing; if not, the same material (shared, not a copy) goes into an empty slot or a new one. In Edit Mode it is also assigned to the selected faces.
- **Type to search**: with any Navigator menu open, just start typing to find an item, even inside submenus.
- **Right-click to group**: right-click the scene selector in the top bar, the material selector in the Shader Editor or the action selector in the Action Editor, and use **Navigator Group** to move what is open right now to a group, without looking for it in the menu.
- **Optional submenu mode**: each scene opens its own submenu with Open and group options.
- Scenes whose name starts with a dot are treated as internal and hidden from the menu.

## How to use

### Scenes

1. Press **Ctrl+Alt+Shift+S** in any editor. The menu opens under your mouse.
2. Click a scene to switch to it. The current one has a check mark.
3. Create a group from the menu and give it a name. Groups show up as submenus. Inside a group, use **New group here** to create a subgroup, or **New scene here** to add a scene.
4. To move a scene into a group, Shift, Ctrl or Cmd + click it in the menu and pick the group. Subgroups are listed with their full path, like Shots / Intro.
5. Rename or delete groups from inside the group. Deleting a group moves its scenes and subgroups up one level, no scene is deleted.
6. To clone a scene, Shift, Ctrl or Cmd + click it and pick **Clone**. Type a name, choose the group and the type of copy: Full Copy (everything independent), Linked Copy (new objects sharing the same meshes and materials) or Copy Settings (only the scene settings, no objects). Blender switches to the copy right away. For a scene with view layers, **Clone scene** is in its submenu.
7. If a scene has more than one view layer, hover it to see its layers and click one to open the scene on that layer. Shift, Ctrl or Cmd + click a view layer to rename, duplicate or delete it. To add a view layer, use **New View Layer** in the same submenu, or Shift + click a scene that has only one.
8. In the Video Sequencer, press **Shift+A > Scene**. Scenes are shown with your groups, and a scene with view layers opens a submenu to pick the layer for the strip.
9. To replace strips in the Video Sequencer, select them, press **Ctrl+Alt+Shift+S** with the mouse over the Sequencer and click a scene (or one of its view layers). A scene strip just switches its scene, so everything on it stays, retiming included, and its in and out points stay where they were. A movie, image, clip or mask strip becomes a scene strip with the same in and out points, channel, blend, transform, crop, modifiers and keyframes, and effects that used it now use the new strip (retiming is not carried over in this case). Alt + click a scene to add a new strip instead. With no strip selected, the shortcut opens the regular scene menu.

### Actions

1. With the mouse over the **Dope Sheet** or the **Graph Editor**, press **Ctrl+Alt+Shift+S**. The Actions menu opens: your scene groups, then the scene, then each animated object with its number of actions.
2. Hover an object to see its actions and click one to open it for editing. The object is selected, and the Dope Sheet switches to the Action Editor. If the action is used by an NLA strip, the add-on enters tweak mode on that strip; press Tab in the NLA to leave it when you are done. Otherwise it becomes the object's active action.
3. The icon next to each action shows where it is: a check mark for the one being edited, the NLA icon for actions used by strips, and the action icon for the rest.
4. To start a new action, use **New action...** in the object's submenu, or **New action here...** inside one of its groups. The current action gets a fake user and the new, empty one is ready to key.
5. To add an action to the NLA, select the object that gets the strip and click one of its tracks to make it active. Then, with the mouse over the **NLA**, press the shortcut and click the action. The strip is added at the current frame and follows the mouse until you click. If there is no room there, or no active track, a new track is created above. If the action was the object's active action, it stops being active, since it now lives in the strip.
6. Shift, Ctrl or Cmd + click an action to **Clone** it, **Rename** it, or move it to a group, a **New group**, or out of its group. Groups only exist inside their object. Rename or delete a group from inside it; deleting a group never deletes its actions.
7. To replace a strip, click it in the NLA (it can be several), press the shortcut and click the action. The strip keeps its place, length, scale, repeat, influence (animated too), blend and extrapolation. If it showed the whole old action, it now shows the whole new one, stopping before the next strip; if you had trimmed it, the trim stays. A strip with the old action's name gets the new name. To add a new strip while strips are selected, Alt + click the action.
8. Actions that no object uses are listed in **Actions without object**, at the end of the menu.

### Materials

1. With the mouse over the **Shader Editor**, press **Ctrl+Alt+Shift+S**. The Materials menu opens with your groups and **Unassigned**, where the materials without a group are. The red line at the top shows which object the click acts on.
2. Click a material to use it on the active object. If the object already has it, its slot becomes active and the material opens for editing. If not, it goes into an empty slot or a new one, as the same shared material. In Edit Mode it is also assigned to the selected faces.
3. Shift, Ctrl or Cmd + click a material to **Clone** it (by default the copy replaces the original on the active object), **Rename** it, or move it to a group, a **New group**, or out of its group. Material groups are shared by every object. Rename or delete a group from inside it; deleting a group never deletes its materials.

### Search and right-click

1. With any Navigator menu open, type part of a name to search, including inside submenus.
2. Right-click the scene, material or action selector and open **Navigator Group** to move the current scene, material or action to a group, create a new group for it, or take it out of its group.

### Preferences

To use another shortcut, the mode where each scene opens its own submenu, or to turn off the Video Sequencer, Actions or Materials menu or the strip replacing, go to **Edit > Preferences > Add-ons > Nakan Navigator**.

Coming from Scene Switcher: disable Scene Switcher Menu before enabling Nakan Navigator, since both use the same shortcut. Your scene groups are kept.

Requires Blender 4.0 or newer (the Actions menu was tested on Blender 5.3). Install `nakan_navigator.py`.
