# Toontown Blender Animation Add-ons

This patch adds three separate Blender 2.92 add-ons plus a shared internal
backend:

- **Toontown Toon IK Animation** for Toon models, Tall Toon controls, stock clips,
  splicing, and Toon export.
- **Toontown Cog Animation** for Cog import, clip editing, splicing, and Cog
  export.
- **Toontown Prop Animation** for static hand placement and animated battle
  props.

The three frontends can be enabled or disabled independently. Shared settings,
asset scanning, and file conversion code are registered once and remain alive
until the last enabled frontend is disabled.

The important design choice is that it **does not replace Toontown's existing Actor part system**.  The game still loads split Toon parts:

- `legs`
- `torso`
- dog `head`

The Blender tool lets you bring those parts into one Blender scene so you can edit them as a full body, then export them back into the split filenames that Toontown expects.

## Main files

- `tools/toon_anim_pipeline/toon_ik_animation_addon.py` - Toon IK frontend.
- `tools/toon_anim_pipeline/toon_cog_animation_addon.py` - Cog frontend.
- `tools/toon_anim_pipeline/toon_prop_animation_addon.py` - static and animated
  Props frontend.
- `tools/toon_anim_pipeline/toon_anim_blender_addon.py` - shared implementation;
  installed as the hidden `addons/modules/toon_anim_core.py` dependency.
- `tools/toon_anim_pipeline/toon_anim_manifest.py` - command-line scanner for Toon BAM/EGG assets.
- `tools/toon_anim_pipeline/toon_egg_anim_cleaner.py` - conservative EGG cleanup utility for removing unwanted Blender scale/shear animation channels.
- `tools/toon_anim_pipeline/custom_toon_anims.example.json` - sample registry file.
- `toontown/toon/ToonAnimUserRegistry.py` - game-side loader for custom animation entries.
- `toontown/toon/Toon.py` - patched to call the registry after building the stock animation dictionaries.

## Requirements

1. Blender 2.92.
2. Your working Blender EGG importer/exporter addon.
3. Panda3D command-line tools: `bam2egg` and `egg2bam`.

The addon can import `.egg` directly.  For `.bam`, it uses Panda3D's `bam2egg`.  For exported animations, it can convert `.egg` back to `.bam` with `egg2bam`.

## Install the Blender add-ons

In Blender 2.92:

1. `Edit` -> `Preferences` -> `Add-ons` -> `Install...`
2. Pick `tools/toon_anim_pipeline/toontown_animation_addons.zip`.
3. Enable any or all of:
   - `Toontown Toon IK Animation`
   - `Toontown Cog Animation`
   - `Toontown Prop Animation`
4. Open the 3D View sidebar with `N`. Each enabled workflow has its own tab:
   `Toon IK`, `Cog Anim`, or `Props`.

Do not also enable the old combined `Toontown Toon Animation Pipeline` entry.
The bundle installs its shared implementation under Blender's hidden
`addons/modules` directory so only the three workflow add-ons appear in normal
use.

## Basic workflow (bone-first, v0.11+)

The animation now lives as **one ordinary set of keyframes on the real Toon
part bones**.  The Tall IK rig never owns keys; it is a posing helper you turn
on and off.  There are no separate "IK frames" and "bone frames" to keep in
sync anymore.

1. **Resource Root** defaults to `B:\open-toontown-develop\resources`.
2. **Panda3D Bin Dir** defaults to `B:\Panda3D-1.11.0-x64\bin`.
3. Click **Scan Toon BAMs**.
4. Choose species, head, tall torso, tall legs, bottom, and LOD, then click
   **Import / Replace Tall Toon**.
5. Under **Stock Toon Animations**, choose a source and click **Load Animation
   onto Toon**.  The complete legs/torso/head animation binds as plain bone
   keys, immediately editable in the dope sheet like any Blender action.
   Or click **New Bone Animation** to start from a keyed rest pose.
6. Animate:
   - **Directly on bones**: select the Toon, pose bones, key them normally
     (auto-key works, Bone Shortcuts hotkeys still select groups).
   - **With the IK helper**: click **Start IK Posing**.  The colored controls
     snap onto the current pose.  Pose hands/feet/body naturally, then click
     **Key Pose to Bones** - the solved pose is written to the bones and the
     helper keeps zero keys.  Scrubbing the timeline re-aims the helper at
     your bone keys automatically.  Click **Done Posing** to go back to direct
     bone editing (playback is faster with posing off).
7. Set the export name and frame range, then click **Export Toon Animation**.

Trimming, clearing, or splicing is now ordinary Blender key editing: box-select
keys in the dope sheet and delete/move/copy them.  There are no hidden driver
channels left to desync.

## Tall Toon full-body control rig

The Tall IK rig is an animator-only layer for the supported tall torso and tall
legs.  It leaves the original three game skeletons, hierarchy, and bone names
unchanged so the final animation still exports in Toontown's split format.

Normal imports prepare the rig automatically.  **Prepare / Repair Tall IK** is
only a recovery command for an older or manually assembled file.

While **IK Posing** is on, use the colored controls:

- `CTRL_master` moves the complete authoring rig.
- Hips, Body, Spine, Chest, Neck, and Head pose the body and attached head.
- Move a hand control to solve its shoulder/elbow. Rotate it to orient the
  wrist, palm, and prop hold joint.
- Move an elbow pole to aim the bend direction. Use its **Elbow Bend** slider
  when the arm should fold farther. A rigid arm cannot keep the shoulder and
  wrist fixed while changing only the elbow angle, so extra bend moves the
  solved hand inward while keeping wrist and hand connected.
- Move a foot control to solve its hip/knee. Rotate it to orient the ankle and
  use the Toe control for foot roll.
- Move a knee pole to aim the knee bend.

**Key Pose to Bones** stores the whole solved pose as bone keys on the current
frame.  Unkeyed control changes are discarded when the frame changes, exactly
like unkeyed pose changes on any Blender rig.

### Legacy IK clips (pre-v0.11 files)

Older files store the animation as a `TT_Clip_*` action on the rig with dense
control keys plus hidden `DRV_*` correction keys.  When such a clip is live,
the panel shows **Legacy IK clip is driving the Toon** with a one-click
**Switch to Bone Animation (Recommended)** button: it bakes the clip's visible
motion onto the Toon bones (verified lossless by the validation suite), keeps
the old clip behind a fake user as a backup, and puts you in the bone-first
workflow.  The old legacy tools (New IK Clip, Trim, Clear, Key Selected/Whole
Pose) stay available while a legacy clip is active, and **Load as Legacy IK
Clip** remains under **Advanced / Recovery**.

Stock clips are sampled on integer frames.  A clip that intentionally uses
squash, stretch, scale, or shear may be approximated when driven through the
rigid IK limbs; bone-first loading binds the original channels directly and
has no such approximation.

### Splicing

The **Animation Splicer** still copies sections between actions.  In bone-first
mode the part actions are plain Blender actions, so you can also simply
copy/paste keys in the dope sheet across the three part armatures.

### Exporting

**Export Toon Animation** is the normal export command in bone-first mode.

1. Set the Blender timeline **Start** and **End** to the frames that should be
   exported.  Both endpoints are included.  Also verify the scene frame rate;
   Toontown clips normally use 24 FPS.
2. Under **Setup**, choose **Export Folder**.  Set **Panda3D Bin Dir** when
   `egg2bam` is not already on `PATH`, and enable **Use phase folder tree** if
   the files should be written into a phase resource layout.
3. Under **Export**, set **Export Phase** and **Export Anim Name**.  Leave
   **Clean scale/shear channels** enabled for the rigid Toon rig.  Enable
   **Convert EGG to BAM** when game-ready BAM files are wanted.
4. Click **Export Toon Animation**.  IK posing is stopped automatically (your
   keys are already on the bones), the three part armatures are selected, and
   the split legs/body/head files are written.  A part with no channels of its
   own (a static head, for example) is completed with a held pose key so the
   split export set stays complete.

Files that still use a live legacy IK clip export through the old
**Bake + Export Editable IK** button instead, which appears automatically in
that state.

For an animation named `my-animation`, the split exports are:

```text
legs_my-animation.egg
body_my-animation.egg
head_my-animation.egg
```

When **Convert EGG to BAM** is enabled, matching `legs_my-animation.bam`,
`body_my-animation.bam`, and `head_my-animation.bam` files are also created.
They are written directly into **Export Folder**, or into
`<Export Folder>/<Export Phase>/models/char/` when **Use phase folder tree** is
enabled.  The registry is updated at
`<Export Folder>/custom_toon_anims.json`.

The arm and leg solvers use clean two-bone chains built from the real joint
positions, not the arbitrary Blender bone tails invented while importing old
Panda joints.  IK stretching and control scale are disabled.  Targets outside
the reachable limb length stop at full extension instead of lengthening the
arm or leg.  Hidden solved-endpoint sockets keep the wrists, palms, ankles,
and toes attached to those fully extended limbs even when a hand or foot IK
target is moved much farther away.

Older-file repair, explicit clip activation, manual inspection bake/resume, and
rig removal remain under the default-closed **Advanced / Recovery** panel. The
ordinary split export remains blocked while live Tall controls are active.

The Neck and Head controls move every head species as one attached piece.
Most non-dog expressions in Toontown are separate muzzle meshes, eye textures,
and runtime pupil nodes rather than deform bones, so those remain in the
existing head/face workflow.  Dog ear and pupil bones also remain directly
animatable through **Bone Shortcuts**.

## Cog animation workflow

Classic Cogs use three different body rigs. Body A, B, and C contain different
joint names and hierarchies, so one animation BAM cannot bind correctly to all
three. The addon therefore uses the reliable workflow: author and export one
clip per body while enforcing the correct Panda bundle and filename.

1. Scan the resources, open **Models > Cogs**, and choose a **Normal** Cog.
   The Cog type determines its body rig; the animation list shows that body's
   existing clips.
2. Click **Import Selected Cog**. Use **Load Cog Animation** if you want a stock
   animation as a starting point, or click **New Cog Animation** to bind a blank
   action to the imported body armature.
3. Animate the Cog body armature. The attached head follows `joint_head` and
   does not need a separate animation file.
4. Set the scene frame range and FPS. Under **Export**, enter the short
   **Export Anim Name** (for example `custom-taunt`) and click
   **Export Current Cog Animation**.
5. Repeat with a body A, body B, and body C Cog when the animation must work on
   every classic Cog size.

The three outputs are:

```text
suitA-custom-taunt.bam
suitB-custom-taunt.bam
suitC-custom-taunt.bam
```

Their internal Panda bundle names are forced to `suitA`, `suitB`, and `suitC`
respectively. Enable **Use phase folder tree** to write them directly under
`<Export Folder>/<phase>/models/char/`. Intentional Cog squash/stretch is kept
by default; enable **Remove Cog scale/shear channels** only when YABEE has added
unwanted scale tracks.

To play a custom clip in game, add the matching per-body path to the Suit
animation dictionary used by your feature, then call `suit.play('custom-taunt')`.
The exported filename omits `.bam` in Panda Actor animation dictionaries.

## Hand prop preview

The **Hand Prop Preview** panel lets you bring any static prop into the same
assembled Toon scene and parent it to the in-game hand hold joint.

1. Import a full Toon model.
2. Load or select the Toon animation you want to inspect.
3. Click **Scan Toon BAMs**.  This fills the prop browser from
   `phase_*/models/props/` under the Resource Root.
4. Use the prop search box to filter the list, then select a prop.
5. Choose **Right** or **Left** in **Hand**.
6. Click **Import Prop**.  Importing another prop hotswaps the old imported
   preview prop out of the hand.
7. Scrub or play the Blender timeline and tweak the held prop with normal
   Blender transforms if you want to test a custom offset.
8. When the held prop sits correctly, click **Copy Held Prop Values**.
9. In the clean prop Blender file, select the prop mesh/root and click
   **Paste Values** to set the copied offset, or **Paste + Bake** to set the
   offset and apply it into the selected mesh data.

**Copy** records the prop's `joint_*` / `fx_*` locator names. **Paste + Bake**
then moves matching locator Empties by the same complete transform, whether
they are parented below the mesh or imported as top-level siblings in the same
prop collection. This includes both position and orientation for markers such
as `joint_attachEmitter`, so particle attachment points remain aligned after a
translated or rotated hand fit. The matched locators are selected with the prop
afterward so a selection-only static export includes them.

Props imported as several top-level mesh pieces are treated as one logical hand
prop. Copy stores a desired matrix for every piece, and Paste/Bake resolves and
transforms all matching roots in the clean prop collection together.

The attachment uses the same hold bones as the game (`def_joint_right_hold` /
`def_joint_left_hold`, falling back to the old `joint_Rhold` / `joint_Lhold`)
and compensates for Blender bone parenting so the prop sits at Panda's joint
origin, not the Blender bone tail.

The copied values are the prop's complete visible hand placement minus the
addon's clean hand-attach baseline, including any non-identity root transform
that came from the imported BAM/EGG.  That means the automatic Blender
bone-parenting offset is not baked into the clean prop model, while the prop's
own clean root transform is preserved.


## Animated battle prop workflow

For bottle rockets and other props that leave the Toon hand, see:

```text
tools/toon_anim_pipeline/ANIMATED_PROP_WORKFLOW.md
```

The short version: use **Battle Prop Staging -> Real 1v1 Anchors** to stage the real Toontown 1v1 spacing, **Toon + Mr Hollywood** to place preview actors, and **Import -mod + -chan** to verify an already-exported animated prop pair. The uploaded source places a one-Toon battle Toon at `Y=-6` and the Cog at `Y=5`, so the exporter default is now `11.0` Panda units instead of `18.0`.

When authoring a flight, key the animated prop root Empty, such as `bottlerocket_root`. The runtime `-chan` file only contains that root motion.

## Bone selection shortcuts

Blender also has a general **Bone Selection Sets** addon, but this pipeline addon includes Toon-specific shortcuts so you do not have to hunt through the armature hierarchy.

The **Bone Shortcuts** panel buttons select matching bones across the imported Toon armatures.  The same selectors are bound in Pose Mode:

```text
Alt+Shift+1  Head
Alt+Shift+2  Face
Alt+Shift+3  Ears
Alt+Shift+4  Torso
Alt+Shift+5  Arms
Alt+Shift+6  Hands
Alt+Shift+7  Legs
Alt+Shift+8  Feet
Alt+Shift+9  Roots
Alt+Shift+0  All
```

To edit the bone groups, open `tools/toon_anim_pipeline/toon_anim_blender_addon.py` and change `TOON_BONE_SELECT_GROUPS` near the top of the file.  Each group has `parts` and `keywords`:

```python
"hands": {
    "label": "Hands",
    "parts": ("torso",),
    "keywords": ("hand", "finger", "thumb", "wrist", "hold"),
},
```

Add another keyword if a bone is missing from a group.  Leave `keywords` empty to select every bone on the listed part.  To change hotkeys, edit `TOON_BONE_SELECT_HOTKEYS` in the same area, then disable and re-enable the addon in Blender.

The Toon export creates these files in the export folder, or under
`<Export Folder>/<Export Phase>/models/char/` when **Use phase folder tree** is
enabled:

```text
legs_<anim>.egg
body_<anim>.egg
head_<anim>.egg
<Export Folder>/custom_toon_anims.json
```

Matching `.bam` files are also created when **Convert EGG to BAM** is enabled.
Body size and bottom style are recorded in `custom_toon_anims.json` rather than
encoded in these filenames, so the friendly names can bind to the correct
internal Toontown legs, torso, and head styles.

Copy the exported `phase_*` folder contents into your game's resources folder, and copy `custom_toon_anims.json` to one of these locations:

```text
<game root>/custom_toon_anims.json
<game root>/resources/custom_toon_anims.json
<game root>/tools/toon_anim_pipeline/custom_toon_anims.json
```

You can also set this Panda config variable:

```text
custom-toon-anims-file C:/path/to/custom_toon_anims.json
```

Restart the game after changing the registry.

## Game-side use

Once the registry file is present, the custom animation name is added to the same dictionaries as stock animations.  Code can play it like any other Toon animation:

```python
toon.play('my-full-body-test')
```

For a torso-only special animation, either export/register only the torso part and play it with `partName='torso'`, or make matching legs/head companions if you want a true full-body animation.

## Import/export notes

The scanner ignores `.toon_anim_cache`, so converted EGG files are not listed as duplicate assets.  Model imports use the resource root for texture lookup, which lets `phase_*/maps/...` paths resolve even when the BAM was converted into the cache first.

Animation BAMs are animation tables, not visible model files.  The addon groups the split head/torso/legs files into one visible animation row, parses those tables, and creates Blender Actions on the existing imported armatures instead of importing empty objects. Cog animation tables are bound to the imported suit body armature in the same way. For export, the addon drives YABEE in animation-only mode, restores required rest translation channels, forces the expected Actor bundle name, and optionally runs scale/shear cleanup before `egg2bam` conversion.

If you already imported a Toon before this assembly behavior existed, use **Assemble Imported Toon** to bone-parent the current legs/torso/head armatures without reimporting.

## Why the cleaner exists

The old Toontown rigs are very sensitive to extra scale/shear channels.  Some Blender exports add channels that look harmless in Blender but cause stretching, squishing, or one-pant-leg weirdness in Panda3D.  The addon defaults to removing scale/shear animation channels on export.  You can also run the cleaner manually:

```bat
python tools\toon_anim_pipeline\toon_egg_anim_cleaner.py input.egg output_clean.egg
```

Then convert the cleaned EGG:

```bat
egg2bam -o output.bam output_clean.egg
```

## Command-line manifest scan

You can scan resources outside Blender:

```bat
python tools\toon_anim_pipeline\toon_anim_manifest.py scan B:\open-toontown-develop\resources --out toon_anim_manifest.json
```

You can also generate a registry for an animation that already exists in resources:

```bat
python tools\toon_anim_pipeline\toon_anim_manifest.py custom-registry B:\open-toontown-develop\resources --anim hypnotize --out custom_toon_anims.json
```

## Notes

- This is meant as a Blender-based version of the same idea described in TTR's post: get the artist into animation quickly, and automate the repetitive rig/file work.
- The game still expects split part files.  The addon makes the editing session feel full-body, then exports back to the split format.
- Medium dog shorts (`dgm shorts`) is the safest starting point because your uploaded phase 3 and phase 5 samples include the most complete head/torso/legs animation coverage for that style.
