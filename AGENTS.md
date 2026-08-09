# Toontown Project Instructions

This repository contains both the Toontown game client and AI/server source.

## Required workflow

- Always inspect both client and AI/server code when relevant.
- Trace distributed-object communication through the DC files.
- Reuse existing systems before adding new systems.
- Preserve the Python version supported by this source.
- Do not introduce Python 3-only syntax into Python 2 code.
- Do not invent distributed fields, quest IDs, zone IDs, or message names.
- Do not modify generated files when editable source files exist.
- Make small, targeted edits.
- Do not change unrelated gameplay behavior.
- Do not delete files.
- Do not commit or push changes automatically.
- List every changed file after completing a task.
- Explain why each changed file was necessary.
- Run an appropriate syntax check after editing when possible.

## Investigation rules

Before fixing a bug:

1. Read the traceback or reproduce the code path.
2. Locate the earliest incorrect state.
3. Inspect both the sender and receiver.
4. Check object generation, disable, delete, and cleanup paths.
5. Present the likely cause before making broad changes.