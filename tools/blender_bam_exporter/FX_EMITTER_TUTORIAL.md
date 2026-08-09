# Particle Emitters on Toontown Props (`joint_attachEmitter`)

How to author a particle-emitter locator in Blender so the fuse/spark FX stays
glued to the right spot — on a static prop **and** on an animated prop that flies
(like the bottle rocket) — and how the BAM exporter now writes it.

This is the write-up of the bottle-rocket fuse investigation. The short version:

> **A static prop's emitter must be an exposed `<Group>` (`<DCS>`). An animated
> prop's emitter must be a real bone/`<Joint>`. A plain empty that becomes a
> group *under* a joint gets frozen at the rest pose and the sparks get left
> behind.**

---

## 1. Why the structure matters

Panda3D treats "a node in the model" and "a bone in the skeleton" very
differently, and particle FX care about the difference.

| Prop type | What the emitter must be | Why |
|-----------|--------------------------|-----|
| **Static** (no `-chan`) | a `<Group>` with `<DCS> { net }` | The prop never animates, so a plain node is fine — but it needs `<DCS>` or Panda **flattens the empty marker away** when the model loads, and `find('**/joint_attachEmitter')` returns nothing. |
| **Animated** (`-mod` + `-chan`) | a real `<Joint>` (bone) with its own sampled channel in the `-chan` | A group *under* a joint is baked to rest pose and never moves. A passive child joint can drift when the root animation is converted into battle-stage space, so the exporter samples locator motion directly. |

This was proven directly with `egg2bam` + Panda: a plain group under a joint
reported the **same world position on every animation frame**. A real animated
locator joint tracks the authored marker frame-for-frame.

### How the game finds it

The battle movie code (`MovieBoom` for the rocket, `MovieTrap` for TNT) attaches
the spark `ParticleEffect` to whatever node the emitter resolves to:

- **Animated props** — `MovieBoom` calls `actor.exposeJoint(None, 'modelRoot',
  'joint_attachEmitter')`. This only follows the animation if the emitter is a
  **real joint**.
- **Static props** — `MovieTrap` calls `prop.find('**/joint_attachEmitter')`,
  which needs the exposed `<DCS>` group to survive loading/flattening.

Either way the effect is started **locally** on that node (`fuseFx.start(tip)`),
so the sparks render relative to the tip and stay stuck to it instead of being
dumped into world space.

---

## 2. Naming rules (read this first)

The exporter treats an **Empty** as an FX locator when its name starts with
`joint_` or `fx_` (case-insensitive). Blender duplicate suffixes are stripped,
so `joint_attachEmitter.001` still exports as `joint_attachEmitter`.

- For a **fuse/spark emitter that battle code drives**, the Empty **must be named
  exactly** `joint_attachEmitter`. That is the literal string the game searches
  for (`boomBottleRocketFuseJoint = 'joint_attachEmitter'`).
- Use `fx_...` names only for markers your own code looks up by a different name.

---

## 3. Static prop — step by step

Example: a prop that sits still and sparks from one point.

1. **Add the marker.** `Add ▸ Empty ▸ Plain Axes`. Place its origin exactly where
   the sparks should come from (e.g. the fuse tip).
2. **Name it** `joint_attachEmitter` (Object name, in the Outliner).
3. **Parent it to the prop mesh** (`select Empty, then shift-select mesh, Ctrl+P
   ▸ Object`). This keeps the marker locked to the prop if the prop is later
   moved or reparented by game code.
4. **Keep it visible** — hidden objects are skipped on export. (It exports as an
   invisible node; visibility here is only Blender's export gate.)
5. **Select** the mesh and the Empty and export with **Export Mode = Static BAM**
   (see §5).

The exporter writes the marker as:

```
<Group> joint_attachEmitter {
  <DCS> { net }
  <Transform> { <Matrix4> { ...full position/rotation/scale matrix... } }
}
```

The `<DCS> { net }` is the important part — it stops Panda from flattening the
marker away.

---

## 4. Animated prop — step by step (the bottle-rocket case)

Here the prop is a Panda **Actor**: a `-mod.bam` (model + skeleton) and a
`-chan.bam` (animation). The exporter builds a one-bone skeleton whose **root
bone is animated by your root object**, and it now writes FX locators as **child
bones** of that root.

Scene layout the exporter expects:

```
bottlerocket_root        (Empty, ARROWS)  ← the ANIMATED object; make it ACTIVE
├── bottlerocket_mesh     (Mesh)          ← the rocket geometry
└── joint_attachEmitter   (Empty)         ← the fuse-tip marker
```

1. **Have your animated root object.** If you imported an existing prop with the
   panel's *Import Toontown Battle Prop* button, it already wrapped the prop in a
   `*_root` Empty — animate that. Otherwise create an Empty, parent the mesh to
   it, and keyframe the Empty along the flight.
2. **Add the emitter Empty** at the fuse tip: `Add ▸ Empty ▸ Plain Axes`, name it
   `joint_attachEmitter`.
3. **Parent the emitter to the animated root** (or to the mesh, which is itself a
   child of the root): select `joint_attachEmitter`, shift-select the root,
   `Ctrl+P ▸ Object`. It must ride the root so it moves with the rocket.
4. **Orientation:** rotate the Empty so its axes point the way you want sparks to
   trail. The exporter writes the Empty's full transform (rotation + position),
   so orientation is preserved. (The stock `tnt` spark file emits radially, so
   orientation is not critical, but it is respected.)
5. **Fuse-tip motion is sampled per frame.** The exporter writes a channel for
   the emitter joint as well as the root. A normally parented emitter therefore
   follows the rocket rigidly, while any deliberate keys on the emitter Empty
   are also preserved in the exported `-chan`.
6. **Set the battle stage anchors** (panel button *Create Battle Stage Anchors*)
   if you use them, so the flight is exported relative to launch/target. Then
   **make the root object active**, select root + mesh + emitter, and export with
   **Export Mode = Animated Prop Actor Pair** (see §5).

The exporter writes the emitter as a real joint in the Actor skeleton and writes
a matching animation table for it in the `-chan`:

```
<Joint> bottlerocket {
  <Transform> { <Matrix4> { ...root... } }
  <VertexRef> { ... }                     ← the mesh, rigged to the root bone
  <Joint> joint_attachEmitter {           ← the emitter bone (sampled in the -chan)
    <Transform>   { <Matrix4> { ...fuse-tip pose... } }
    <DefaultPose> { <Matrix4> { ...fuse-tip pose... } }
  }
}
```

Because the emitter bone has no animation channel of its own, it simply follows
its parent bone — which *is* the flight — and `exposeJoint` returns a node that
tracks the fuse tip along the whole arc.

---

## 4b. Props with several moving pieces

An Actor prop is not limited to one moving body. In an **Animated Prop Actor
Pair** export, every one of these becomes its own skeleton joint with its own
channel in the `-chan`:

* the active **root object** (the root joint);
* every `joint_*` / `fx_*` **Empty**;
* **any other object that carries its own keyframes** — a glove punching out of
  a hammer, springs stretching behind it, a lid flipping open.

Nothing extra to set up: keyframe the pieces directly and export. An object with
*no* keys of its own is rigidly bound to the nearest animated ancestor's joint
(or the root), which is what you want for static detail geometry.

The part joints are written as **siblings** of the root joint, not children, and
each channel carries that part's full transform relative to the prop's first
frame. That is deliberate — a stage-anchored export converts the root into
battle-stage space, and a nested part would be transformed twice.

**Curve objects export too.** A bevelled curve is real geometry (springs,
cables, hoses) and is tessellated like a mesh. Watch the density: curve
`Resolution Preview U` × bevel resolution multiplies fast, and Actor props are
CPU-skinned. For scale, the stock `sledge_hammer` prop is ~1.7k polygons and
`toy_squeak_hammer` ~6.3k; the exporter warns past 10k vertices.

If you animate something the exporter cannot carry — a plain Empty that is not
named `joint_*`/`fx_*`, or a hidden object — the export now reports
`Animated but not exported: <names>` instead of silently dropping the motion.

---

## 5. Exporting

Panel: **View3D ▸ N-panel ▸ Toontown ▸ Panda3D BAM Export**, or
**File ▸ Export ▸ Panda3D BAM (.bam)**.

**Static prop**
1. Select the mesh **and** the `joint_attachEmitter` Empty.
   The Toon Anim panel's hand-fit **Bake** button selects matched locator
   siblings automatically; if you place the marker manually, select it here.
2. Export Mode = **Static BAM**.
3. Choose the output path (e.g. `resources/phase_5/models/props/myprop.bam`).

**Animated prop pair**
1. Make the **animated root object active**; select root + mesh + emitter.
2. Export Mode = **Animated Prop Actor Pair**.
3. Set **Actor/Anim Name** to the prop key (e.g. `bottlerocket` — it must match
   the `BattleProps` key and the `-chan` anim name).
4. Pick the frame range / FPS and (optionally) the stage anchors.
5. Export — you get `<name>-mod.bam` and `<name>-chan.bam`.

> **Re-export note:** any existing animated prop whose emitter was written the
> old way (plain group) must be **re-exported** with this build of the addon to
> turn the emitter into a real joint. Re-export `bottlerocket` after setting up
> the Empty as above.

Tip: tick **Keep Intermediate EGG** to get a `.egg` beside the `.bam` for
inspection.

---

## 6. Verifying it worked

**Quick text check** — convert the model back and look for the structure:

```
bam2egg -o check.egg myprop-mod.bam
```

- Animated prop: you should see `<Joint> joint_attachEmitter { ... }` in the
  Actor skeleton and a matching `<Table> joint_attachEmitter` in the `-chan`.
- Static prop: you should see `<Group> joint_attachEmitter { <DCS> { net } ... }`.

**Behavior check** (headless Panda, no window needed):

```python
from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')
from direct.showbase.ShowBase import ShowBase; base = ShowBase()
from direct.actor.Actor import Actor

a = Actor('myprop-mod.bam', {'myprop': 'myprop-chan.bam'})
tip = a.exposeJoint(None, 'modelRoot', 'joint_attachEmitter')
ctrl = a.getAnimControl('myprop'); n = ctrl.getNumFrames()
for fr in (0, n // 2, n - 1):
    a.pose('myprop', fr); base.graphicsEngine.renderFrame()
    print(fr, tip.getPos(base.render))
```

If the printed position **changes across frames**, the emitter follows the
animation — you're done. If it's identical on every frame, the emitter is still a
static node (see Troubleshooting).

**In-game:** throw the gag. The sparks should start at the fuse in the Toon's
hand and stay on the fuse through the whole flight.

---

## 7. Troubleshooting

| Symptom | Cause | Fix |
|---------|-------|-----|
| Sparks sit at the launch point / trail on the ground | Emitter is a static node, not a joint (old export, or a plain Empty that didn't become a bone) | Re-export the **animated** prop with this addon so the emitter is written as a `<Joint>`. |
| `find('**/joint_attachEmitter')` returns nothing on a static prop | Marker was flattened away | Re-export; the static path now writes `<DCS> { net }`. |
| Sparks appear but don't move with a static prop that game code repositions | Emitter not parented to the mesh | Parent the Empty to the mesh in Blender and re-export. |
| Emitter missing entirely from the BAM | Empty not named `joint_*`/`fx_*`, was hidden, or wasn't selected | Rename to `joint_attachEmitter`, unhide, include it in the selection. |
| Sparks are the wrong shape/"yellow squares" | This is a *rendering* issue, not an emitter one | Make sure the effect is started locally on the tip (`fuseFx.start(tip)`), not with `worldRelative=1` into world space. |

---

## 8. What changed in the exporter

`tools/blender_bam_exporter/blender_bam_exporter.py`:

- `_append_locator_group` (static path) now writes `<DCS> { net }` so the marker
  survives `flattenStrong`.
- New `_append_locator_joint` + `_matrix4_lines` write animated-prop emitters as
  real child `<Joint>`s (with `<Transform>` and `<DefaultPose>`), replacing the
  old plain-group output in `_export_actor_model_egg`.

Matching game-side change in `toontown/battle/MovieBoom.py`: the fuse FX resolves
the emitter with `exposeJoint` (falling back to `find`, then the prop root) and
starts the effect locally on it, mirroring how `MovieTrap` drives the TNT fuse.
