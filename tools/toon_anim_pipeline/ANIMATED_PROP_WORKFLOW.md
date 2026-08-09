# Animated Battle Prop Workflow

This is the clean workflow for Toontown animated props such as the bottle rocket, spring hammer heads, or any prop that leaves the Toon's hand and moves toward a Cog.

## What changed in the addon

The **Battle Prop Staging** panel now has the important debug tools:

- **Real 1v1 Anchors**: creates the real Toontown one-Toon/one-Cog battle spacing from the uploaded source: Toon point `Y=-6`, initial Cog point `Y=5`, total distance `11` Panda units.
- **Toon + Mr Hollywood**: imports the default preview Toon at the launch point and a Mr. Hollywood at the target point.
- **Import -mod + -chan**: imports an existing animated prop `*-mod.bam`, finds the matching `*-chan.bam`, turns the channel into a Blender Action, and plays it in the same staged scene.
- **Cog floor target**: creates `TT_cog_floor_target` and a wire floor guide. Use that marker as the in-game Cog feet/floor reference instead of eyeballing the imported Cog ankles.

This is meant to answer the exact question: "does my exported animated prop pair actually contain the motion I think it contains?"

## The big rule

For the game to play the prop animation correctly, animate the animated prop root Empty, for example:

```text
bottlerocket_root
```

Keyframe that root Empty's **location and rotation**. Do not animate only the visible mesh child and expect the game to play that child animation. The exporter writes a one-joint Panda Actor pair: the `-chan` file contains the root joint motion, and the `-mod` file contains the visible prop rigid-bound to that root.

If the prop "follows the path but does not rotate/loop the way it did in Blender," that usually means the path was on the root but the twisting/looping was keyed on a mesh or helper child that is not part of the exported channel. Put the flight rotation on the root Empty itself.

For hand-launched props, the first exported frame is the zero point of the runtime Actor animation. The game places the Actor at the Toon's hand on the swap frame, aims that release point at the Cog, then plays the root channel from `(0, 0, 0)`. The exporter now matches that exactly: it measures from the prop root's frame-1 release position to the target, not from the Toon root anchor to the Cog root anchor.

Use **Export Battle Prop Actor Pair** from the Toon Anim panel, or make sure the BAM exporter has **Use Battle Stage Anchors** enabled. If the exporter samples relative to the prop's first full transform instead, a can that starts rotated in the hand can turn forward travel into local X/Z channel motion and land short or below the floor.

If an older exported prop looks right in Blender but twisted in game, re-export it with the updated exporter. The actor-pair exporter now writes Panda H/P/R using Panda's real Z/X/Y axes, and the `Import -mod + -chan` debug preview converts those channels back the same way the game plays them.

## Starting from a finished static hand prop

Use this when you already made a static prop BAM and it sits correctly in the Toon's hand when spawned.

1. Open a fresh Blender 2.92 scene.
2. Enable both addons:
   - `Toontown Toon Animation Pipeline`
   - `Toontown BAM Exporter`
3. Open the 3D viewport sidebar with `N`, then go to **Toon Anim**.
4. In **Setup**, confirm:
   - **Resource Root** points at your source `resources` folder.
   - **Panda3D Bin Dir** points at your Panda3D `bin` folder.
5. Click **Scan Toon BAMs**.
6. Open **Battle Prop Staging**.
7. Click **Real 1v1 Anchors**.
8. Click **Toon + Mr Hollywood**.

You now have a real battle preview scene: the Toon is at the launch side and Mr. Hollywood is at the target side, using the same 11-unit root spacing from `BattleBase.py`. That 11-unit number is only the actor root spacing; a hand-launched prop's exported distance is measured from the prop root on frame 1 to the target marker.

## Authoring a new animated prop pair

1. In **Battle Prop Staging**, click **Import Static/Author New**.
2. Pick the static prop BAM you want to animate, for example:

```text
resources/phase_5/models/props/bottlerocket.bam
```

3. The addon wraps the imported prop in a root Empty named like:

```text
bottlerocket_root
```
NOTE FROM LANDON MOVE THE PROP TO THE TOONS HAND AT THE POINT THE PROP DOES THE ANIMATION
4. Select that root Empty.
5. Set frame `1` as the launch/rest frame.
6. Keyframe the root Empty's location and rotation. For a hand-launched prop, this is the pose at the release frame, not a separate static hand-fit job.
7. Move the root through the staged battle space toward Mr. Hollywood.
8. Use `TT_cog_floor_target` or **Snap Root To Cog Floor** for the real in-game landing/floor reference.
9. Rotate the root Empty itself so the prop nose leads the motion.
10. Set the scene end frame to your final animation frame.
11. Click **Export Battle Prop Actor Pair**.

The exporter writes:

```text
<name>-mod.bam
<name>-chan.bam
```

Copy both files into the matching runtime folder, usually:

```text
resources/phase_5/models/props/
```

## Debugging an already exported animated prop

Use this after you export the pair and want to see exactly what the runtime pair contains.

1. Open a fresh Blender scene.
2. Go to **Battle Prop Staging**.
3. Click **Real 1v1 Anchors**.
4. Click **Toon + Mr Hollywood**.
5. Click **Import -mod + -chan**.
6. Select your prop model file, for example:

```text
resources/phase_5/models/props/bottlerocket-mod.bam
```

7. The addon looks beside it for:

```text
resources/phase_5/models/props/bottlerocket-chan.bam
```

8. Click **Play Prop**.

If this preview is wrong, the exported pair is wrong. Fix the Blender source animation before changing movie code.

## Distance checklist

Use this checklist before blaming the movie code:

- **Real 1v1 Anchors** places the Toon root at `Y=-6` and the Cog/root floor at `Y=5`.
- The `11.0` root spacing is not the hand-launched prop distance. The exporter uses the prop root's frame-1 release position as zero and aims from there to the target.
- The prop root starts at the release pose on frame `1` of the exported clip.
- The prop root reaches `TT_cog_floor_target` around the impact frame if the gag should land at the Cog's feet.
- The prop's rotation is keyed on the root Empty, not only on the mesh.
- The exported `-mod` and `-chan` are both copied into `resources/phase_5/models/props/`.
- If the prop lands short in game, inspect the exported `-chan`: forward travel should be mostly in the `y` channel. Large `x` movement with small `y` movement usually means the clip was exported in the prop's launch rotation instead of battle-lane space.
- Do not patch distance by scaling the wrong channel in the `-chan`; re-export through the fixed actor-pair workflow.
- Keep animated battle props low-poly. A skinned prop with tens of thousands of vertices can make only the prop animation look like it is running at a low frame rate.
- The current one-joint prop channel carries root translation and rotation. If a grow/shrink beat is important, add it in the movie script with scale intervals or verify a future exporter path preserves scale before relying on Blender scale keys.

## Two-part animated props (static base + moving part)

Use this for props like the garden sprinkler squirt gag: the base sits still on the battlefield while the head spins, the same split as the birthday cake's static cake + animated flames.

How it works: every mesh directly under the prop root exports skinned to the **root joint** as before. Any mesh parented under a `joint_*` Empty exports skinned to **that Empty's joint** instead, and the `-chan` file carries that joint's motion. One `-mod` + one `-chan`, one Actor, any number of moving parts.

### Garden sprinkler, step by step

1. Fresh scene, both addons enabled, **Scan Toon BAMs**.
2. Model (or import) the sprinkler as two separate mesh objects: `sprinkler_base_mesh` and `sprinkler_head_mesh`. Keep the head low-poly - all Actor prop geometry is CPU-skinned.
3. Wrap it in a prop root: **Import Static/Author New** for an existing BAM, or manually add an Empty named `gardensprinkler_root` at the world origin and parent both meshes to it. Keep the root **un-rotated at frame 1** for stationary props.
4. Set the scene frame range to the loop length, for example `1` to `72` at 24 fps for a 3-second spin.
5. Select the head mesh(es) - a part can be several mesh objects - then in **Battle Prop Staging** click **Make Selected Meshes A Moving Part**. In the operator options (bottom-left panel / F9):
   - Part Name: `head` (creates `joint_head`)
   - Pivot: where the part should rotate around. Active Mesh Origin if the active mesh origin is on the spin post, otherwise place the 3D cursor on the post and pick 3D Cursor.
   The button only builds the part: `joint_head` Empty under the root with the meshes parented to it. No keys are inserted by default.
6. Animate the `joint_head` Empty itself (NOT the meshes) - keyframe its rotation/location like any object. For a plain looping spin, select `joint_head` and click **Key Looping Spin On Part**: it keys a linear spin with the 360-degree key placed one frame PAST the scene end, so the exported clip loops seamlessly with `Actor.loop()` (it replaces any existing rotation keys on that Empty). Scrub the timeline to confirm.
   Repeat step 5 with a different part name for each additional moving part.
7. Do NOT animate the root Empty for a stationary prop; it exports constant channels and the base stays put.
8. Make the root Empty active, click **Export Battle Prop Actor Pair**, save as `gardensprinkler.bam`. Copy `gardensprinkler-mod.bam` + `gardensprinkler-chan.bam` into `resources/phase_5/models/props/`.

### Rules for moving parts

- A moving part is any mesh parented (directly or through other meshes) under a `joint_*` or `fx_*` Empty that is itself under the prop root.
- Part joint names must be unique inside one prop; the button enforces this.
- The part Empty is parented with an identity parent-inverse so its local transform IS its transform in root space. Do not re-parent it with Ctrl+P (that writes a parent-inverse and desyncs export vs. viewport); use the button, or replicate that setup manually.
- You can hand-key the part Empty however you like (wobble, pulse via scale, etc.); the exporter bakes its full transform per frame, same as the root.
- The stale-model-cache rule applies: if a re-export "doesn't take" in game, delete the Panda model cache.

### Previewing the exported pair

**Import -mod + -chan** / **Attach -chan To Selected** now parse every joint table in the `-chan`. Part channels are applied to a direct child Empty of the root whose name matches the joint (`joint_head`). In your authoring scene that Empty exists, so **Play Prop** shows the real exported spin; your authored action is kept (fake-user) and can be restored from the `tt_prop_part_authored_action` custom property. A freshly imported `-mod` has no part Empties, so only the root motion previews there - check the console for skipped joints.

### Game-side quick reference

Register the pair in `toontown/battle/BattleProps.py` like the cake:

```python
(5, 'garden-sprinkler', 'gardensprinkler-mod', 'gardensprinkler-chan'),
```

Then in the squirt movie code, place it and loop the spin:

```python
sprinkler = globalPropPool.getProp('garden-sprinkler')
sprinkler.reparentTo(battle)
sprinkler.setPos(spot)
sprinkler.loop('garden-sprinkler')   # or ActorInterval for a fixed number of spins
```

`globalPropPool` copies Actors, so `getProp` returns a ready Actor with the anim bound under the prop name.

## Hand placement versus flight animation

Treat these as two separate jobs:

1. **Static hand fit**: the prop sits correctly in the Toon's hand before launch.
2. **Animated flight**: the animated root moves and rotates from launch to target.

The static hand fit belongs in the `-mod` model. The flight belongs in the `-chan` animation. Mixing those together is what causes the prop to be correct in the hand but wrong once the animation starts.
