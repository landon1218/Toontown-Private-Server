# Toontown Editor Suite

One themed window that hosts all four Toontown content editors with a sidebar:

- **Boss Battle Waves** — `boss_battle_wave_editor.py` (cog theme)
- **Cog Building Difficulty** — `cog_building_difficulty_editor.py` (cog theme)
- **Cog Street Spawns** — `cog_street_spawn_editor.py` (cog theme)
- **ToonTask Quests** — `toontask_editor.py` (bright Toontown theme)

## Run it

Double-click **`run_toontown_editor_suite.bat`**, or:

```
py -3 tools\toontown_editor_suite.py
```

Every tool also still runs on its own exactly as before (e.g.
`run_boss_battle_wave_editor.bat`, `run_cog_street_spawn_editor.bat`, etc.).

## How it works

- **Fast startup / smooth switching.** The suite only draws the sidebar and home
  screen at launch. Each tool is built the first time you click it (lazy load),
  so opening the suite is instant and heavy tools (like the quest editor, which
  reads `Quests.py`) only load on demand.
- **Shared code lives in `editor_suite_common.py`:**
  - `EmbeddableEditorMixin` lets each editor be a `tk.Frame` that runs either in
    its own window (standalone) or embedded in the suite.
  - `apply_cog_theme` / `apply_toon_theme` are the two themes. Because `ttk`
    styling is global per interpreter, the active tool re-applies its theme
    whenever it becomes visible (`apply_theme`), so the tools never clobber each
    other's look.
- **Consistent behavior.** All four tools now share the same window/close
  handling and the same unsaved-changes guard. The suite prompts once on exit if
  any open tool has unsaved changes.

## What changed during the merge

- `cog_street_spawn_editor.py` had **no theme at all** and
  `cog_building_difficulty_editor.py` used a half-applied light theme — both now
  use the unified dark cog/brass theme, matching the boss editor.
- `toontask_editor.py` moved from a dark navy palette to the bright Toontown
  palette (sky blue + cream quest cards).
- Each editor changed from a `tk.Tk` window to an embeddable `tk.Frame`.
