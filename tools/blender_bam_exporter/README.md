# Toontown BAM Exporter

Small Blender 2.92 add-on for exporting Toontown prop meshes and classic Cog
armature animations directly to Panda3D `.bam` files from inside Blender.

It writes a temporary Panda `.egg` file and converts it with Panda3D's
`egg2bam.exe`, so it does not require `blend2bam`.

Cog animation export uses YABEE in animation-only mode, so enable the YABEE
Panda3D EGG exporter before using that export mode.

## Install

In Blender:

1. Open `Edit > Preferences > Add-ons`.
2. Click `Install...`.
3. Select `tools/blender_bam_exporter/blender_bam_exporter.py`.
4. Enable `Import-Export: Toontown BAM Exporter`.

The add-on appears in:

- `File > Export > Panda3D BAM (.bam)`
- 3D View sidebar, `Toontown > Panda3D BAM Export`

## Settings

The exporter preferences contain:

- `egg2bam Path`: defaults to `B:\Panda3D-1.11.0-x64\bin\egg2bam.exe`
- `bam2egg Path`: defaults to `B:\Panda3D-1.11.0-x64\bin\bam2egg.exe`
- `Resources Root`: defaults to this repo's `resources` folder

Texture images saved under `resources` are written as game-relative paths like:

```text
phase_5/maps/toy_squeak_hammer.png
```

That is the safest path format for Toontown assets.

## Hammer Prop Workflow

1. Save your painted texture PNG, for example:

   `resources/phase_5/maps/toy_squeak_hammer.png`

2. Make sure each hammer material uses an `Image Texture` node connected to
   `Principled BSDF > Base Color`.

3. Select the hammer mesh object(s).

4. Export to:

   `resources/phase_5/models/props/toy_squeak_hammer.bam`

5. Launch the game and use the hammer gag.

## Animated Battle Prop Workflow

Use this for battle props that need their own visual animation, like the bottle
rocket flight.

The exporter writes the same kind of files that `BattleProps.py` expects for
Actor props:

```text
resources/phase_5/models/props/bottlerocket-mod.bam
resources/phase_5/models/props/bottlerocket-chan.bam
```

### Bottle rocket

1. In the 3D View sidebar, open `Toontown > Panda3D BAM Export`.

2. Click **Create Battle Stage Anchors**.

   This creates:

   ```text
   TT_launch_anchor
   TT_target_anchor
   ```

3. Put your Toon/Cog reference models in the scene if you want them. They are
   preview only; the exporter cares about the two anchors.

   - Move `TT_launch_anchor` to the point where the prop leaves the Toon's hand.
   - Move `TT_target_anchor` to the Cog impact point.

4. Click **Import Toontown Battle Prop** and pick:

   ```text
   resources/phase_5/models/props/bottlerocket.bam
   ```

   The addon imports the BAM and automatically creates a root Empty named:

   ```text
   bottlerocket_root
   ```

5. Animate `bottlerocket_root`, not the mesh. You can move it visually around
   the staged Toon/Cog scene.

6. Set the scene to 24 FPS and set the frame range to the launch flight only.
   For the current bottle rocket battle timing, use about:

   ```text
   Start: 1
   End: 27
   FPS: 24
   ```

   Do not include the in-hand fuse wait. The battle movie already holds the
   prop in the Toon's hand until launch.

7. Animate in the staged scene:

   - Frame 1: put `bottlerocket_root` at the release pose where the prop leaves the hand.
   - Middle frames: fly wildly through the free space, loop, spin, wobble, etc.
   - Final frame: put it at `TT_target_anchor`.

   The exporter uses the anchors for the battle-lane axes, but the first sampled
   root frame becomes `(0, 0, 0)` in the Actor channel. In game, `MovieBoom.py`
   places the Actor at the real Toon hand and aims that local +Y lane at the real
   Cog target.

8. Select the rocket mesh and `bottlerocket_root`, with `bottlerocket_root`
   active.

9. Export with:

   ```text
   Export Mode: Animated Prop Actor Pair
   Actor/Anim Name: bottlerocket
   Use Battle Stage Anchors: on
   Launch Anchor: TT_launch_anchor
   Target Anchor: TT_target_anchor
   Authored Distance: 18
   Use Scene Frame Range: on
   Output: resources/phase_5/models/props/bottlerocket.bam
   ```

   Even if the output path says `bottlerocket.bam`, the exporter writes:

   ```text
   bottlerocket-mod.bam
   bottlerocket-chan.bam
   ```

10. Restart the client. `BattleProps.py` will automatically use the animated
    pair when both files exist. If either file is missing, it falls back to the
    static `bottlerocket.bam`.

### Why the anchors matter

The Toon and Cog preview models can be anywhere in Blender, but the exporter
needs two exact points:

```text
TT_launch_anchor = where the prop starts
TT_target_anchor = where the prop hits
```

The game creates the same launch-to-target space at runtime. This keeps the
animation visually authored while still working for different Toon/Cog battle
slots.

## Cog Animation Workflow

The classic body A, B, and C models are separate skeletons, not three scales of
one interchangeable rig. Export one animation per body:

1. Import and animate a classic `suitA`, `suitB`, or `suitC` armature. The Toon
   Animation Pipeline addon can assemble the correct Cog model and load a stock
   animation as a starting action.
2. Make the body armature active and choose **File > Export > Panda3D BAM**.
3. Set **Export Mode** to **Cog Animation**.
4. Leave **Cog Body** on **Auto Detect** for armatures imported by the pipeline,
   or choose A, B, or C explicitly.
5. Enter a short **Animation Name**, set the frame range/FPS, and export. The
   exporter corrects both the filename and internal Panda bundle automatically.

For animation name `custom-taunt`, the per-body files are:

```text
suitA-custom-taunt.bam
suitB-custom-taunt.bam
suitC-custom-taunt.bam
```

Repeat the animation on each body rig when all Cog sizes need it. The exporter
restores required rest-position tracks and validates that YABEE produced a real
joint animation table before running `egg2bam`. Scale/shear tracks are preserved
by default for Cog squash/stretch; use **Remove Scale/Shear Channels** only to
clean accidental YABEE tracks.

## Notes

Static export writes mesh geometry, normals, UVs, material diffuse color, and
image texture references.

Animated prop export is intentionally simple: one active root object drives all
selected mesh geometry. It is ideal for props that move as one object. Cog
Animation mode exports animation tables for an existing classic Cog rig; it
does not export a new skinned character model. Other props that need bending or
multi-joint deformation, like a flexible hose, still need a rigged Actor model
export path.
