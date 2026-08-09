# Creating A New Fish

This repo's fishing system is split into two parts:

- The fish Actor assets live under `resources/phase_4/models/char`.
- The fish data lives in `toontown/fishing/FishGlobals.py`, `toontown/toonbase/TTLocalizerEnglish.py`, and, for Fish Bingo, `toontown/fishing/BingoGlobals.py`.

The game does not use per-fish pond objects. Ponds are generated from DNA nodes named `fishing_pond_*`, and fish availability is built from `FishGlobals.__fishDict` when `FishGlobals.py` imports.

## 1. Pick A Genus ID

Stock fish use genus IDs `0` through `34`, mostly even numbers. Use the next unused ID, usually `36`.

Do not reuse an existing genus/species pair. Fish collections store genus, species, and weight as network/database values, so reusing IDs can make old saved collection entries display as the wrong fish.

## 2. Create The Model And Animation

Install the helper addon:

1. Open Blender 2.92.
2. Go to `Edit > Preferences > Add-ons > Install...`.
3. Pick `tools/fish_creator_for_toontown/fish_creator_for_toontown.py`.
4. Enable `Fish Creator For Toontown`.
5. In the addon preferences, check:
   - `egg2bam Path`: `B:\Panda3D-1.11.0-x64\bin\egg2bam.exe`
   - `Resources Root`: `B:\open-toontown-develop\resources`

In Blender:

1. Open the `Toontown Fish` sidebar tab.
2. Set `File Key`, for example `rainbowGuppy`.
3. Set `Genus ID`, `Genus Name`, and comma-separated `Species Names`.
4. Click `Create Fish Template`.
5. Edit the body, tail, fins, materials, and keyframes as desired.
6. Click `Export Fish Actor`.

The addon writes:

```text
resources/phase_4/models/char/rainbowGuppy-zero.bam
resources/phase_4/models/char/rainbowGuppy-swim.bam
```

The generated fish is a simple Panda Actor with rigid body parts. That is enough for a wagging tail and fins. For stock-quality smooth body bending, use a full Panda/YABEE skeletal workflow and still export the same two files: one model BAM and one animation BAM.

## 3. Add The Fish Files To `FishGlobals.py`

Open `toontown/fishing/FishGlobals.py`.

Add one `FishFileDict` entry:

```python
36: (4,
     'rainbowGuppy-zero',
     'rainbowGuppy-swim',
     'rainbowGuppy-swim',
     None,
     (0, 0, 0),
     0.45,
     -35,
     20),
```

Tuple fields are:

```text
(phase, model, intro_anim, swim_anim, unused, photo_pos, photo_scale, photo_h, photo_p)
```

Audio is optional. If you want a temporary stock sound, add this to `FishAudioFileDict`:

```python
36: ('Clownfish.ogg', 1, 0.0, 1.0),
```

## 4. Add Names To `TTLocalizerEnglish.py`

Open `toontown/toonbase/TTLocalizerEnglish.py`.

Add the genus:

```python
36: 'Rainbow Guppy',
```

Add the species list:

```python
36: ('Rainbow Guppy',
     'Stormy Rainbow Guppy'),
```

If you add multiple species, their tuple order becomes the species ID: species `0`, species `1`, and so on. Do not reorder species later if players may already have caught them.

## 5. Add Species And Pond Availability

In `FishGlobals.py`, add a new `__fishDict` entry before `__pondInfoDict` is built:

```python
36: ((1,
      5,
      3,
      (Anywhere,)),
     (2,
      8,
      5,
      (TTG.ToontownCentral, TTG.DaisyGardens))),
```

Each species tuple is:

```text
(min_weight_lbs, max_weight_lbs, rarity_1_to_10, zone_tuple)
```

Zone options:

- `Anywhere`: every generated pond.
- Hood IDs like `TTG.ToontownCentral`: that playground and all streets in `ToontownGlobals.HoodHierarchy`.
- Street IDs like `TTG.SillyStreet`: only that street pond.
- `TTG.MyEstate`: estate ponds.

Examples:

```python
(1, 5, 3, (Anywhere,))
(1, 5, 3, (TTG.ToontownCentral,))
(1, 5, 3, (TTG.SillyStreet, TTG.LoopyLane))
(1, 5, 3, (TTG.MyEstate,))
```

## 6. Add A Fish Bingo Icon Entry

If the fish can appear in any pond used by Fish Bingo, add a `BingoGlobals.FishButtonDict` entry or Bingo card generation can hit a missing key.

Temporary safe entry:

```python
36: ('mickeyButton',),
```

For a real icon, add a button node to `resources/phase_4/models/gui/FishBingo.bam` and use that node name instead.

## 7. Verify

Restart the AI server and client after changing `FishGlobals.py`; pond fish lists are calculated at import time.

Useful checks:

```python
from toontown.fishing import FishGlobals
print(FishGlobals.getTotalNumFish())
print(FishGlobals.getSimplePondInfo()[2000])
```

In game, open the Shticker Book fish collection page. The collection browser is built from `FishGlobals.getGenera()`, so the new genus should appear once the localizer entries exist.

## Troubleshooting

- Fish does not appear in a pond: check the species zone tuple and restart the AI process.
- Fish loads as the fallback clown fish: check the genus key in `FishFileDict`.
- Actor load error: make sure both `*-zero.bam` and `*-swim.bam` are in the phase folder named in `FishFileDict`.
- Bingo crashes or shows no icon: add `BingoGlobals.FishButtonDict[genus]`.
- Fish is tiny, huge, or off-center in the catch panel: tune `photo_pos`, `photo_scale`, `photo_h`, and `photo_p` in `FishFileDict`.
