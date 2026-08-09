# Visual ToonTask Quest Editor

Run `run_toontask_editor.bat` from your source root.

This editor works directly with your existing `toontown/quest/Quests.py` systems. It edits `QuestDict` and the static `RewardDict` instead of creating a second quest format that the game would ignore.

## Performance-focused visual browsing

This version fixes the slow/freezing behavior from the first visual build.

- The Visual Flow tab now loads **one progress section at a time** instead of drawing every ToonTask chain at once.
- The default section is Tutorial / TTC instead of All Stages.
- The big Reward, NPC, and Advanced List tables are loaded only when their tabs are opened.
- Hover tooltips no longer rebuild constantly while your mouse moves over a card.
- Quest-chain, reward, stage, predecessor, and For Fun checks are cached so clicking cards feels much lighter.
- Search is slightly debounced so the whole section is not redrawn on every single keystroke instantly.

## Main workflow

### Visual Flow

Use this most of the time. It shows ToonTask chain progression visually and lets you edit common fields without digging through a giant table.

Useful controls:

- **View**: Storyline Progression, For Fun Tasks, or All Tasks.
- **Area**: filters by progression area/tier. Only this selected area is drawn.
- **Progress Sections**: left-side section picker for Tutorial/TTC, Donald's Dock, Daisy Gardens, Minnie's Melodyland, The Brrrgh, Donald's Dreamland, HQ tiers, Elder/Endgame, and Other.
- **Search**: searches within the selected section's chains.
- **Show obsolete**: allows old hidden/unused tasks to appear.
- **New Start Chain**: creates a new standalone chain using a high safe ID.
- **New Next Step**: inserts a continuation task after the selected card and links it automatically.

Each card is one ToonTask step. Hover a card to see reward text, final chain reward, NPC route, next step, and dialog expression. Click a card to select it, then use **Previous** and **Next** to walk the chain.

### Edit Selected Task

Detailed editor for the selected ToonTask.

You can edit:

- Tier
- Start/Cont/Obsolete state
- From NPC
- To NPC
- Reward ID
- Next quest link
- Dialog expression
- Task objective type and task arguments
- Raw task tuple for custom quest classes

There is no separate “step count” number in Toontown. A chain’s number of steps comes from the `Next Quest` links. To make a chain longer, use **New Next Step** or manually point `Next Quest` at another task ID. To shorten it, set `Next Quest` to `NA` or delete a linked step.

### Rewards

Browse, create, duplicate, edit, and assign static `RewardDict` rewards. This table is loaded only when you open the Rewards tab.

### NPC Browser

Search NPC IDs by name and see where they are used. This table is loaded only when you open the NPC Browser tab.

### Advanced List

A compact table is still included for power-user navigation, but it is no longer loaded during startup or normal visual browsing.

## For Fun tasks

The editor separates For Fun tasks using:

- `OptionalRewardTrackDict` reward IDs,
- reward classes beginning with `ForFun`,
- classic optional reward ranges such as cheesy effect rewards.

This makes the For Fun section much easier to browse separately from storyline progression.

## Safety

- The editor validates Python expressions before applying changes.
- Saving compiles the generated `Quests.py` before writing.
- Every save creates a timestamped backup in `tools/toontask_editor_backups/`.
- The editor preserves the rest of `Quests.py`; it replaces only the top-level `QuestDict` and static `RewardDict` assignments.

## Tips

- For brand-new custom chains, use the built-in **New Start Chain** button. It allocates the first free ID in the network-safe `60000-65535` range, avoiding both stock task IDs and the uint16 overflow that can crash an AI district.
- Use `Start` for tasks that can begin a pickable chain.
- Use `Cont` for follow-up tasks that should happen after another task.
- Use `NA` for no reward or no next quest.
- Use raw expressions when you need constants like `ToonHQ`, `Same`, `Any`, `ToontownGlobals.SellbotHQ`, or `TTLocalizer.QuestDialogDict[1234]`.
