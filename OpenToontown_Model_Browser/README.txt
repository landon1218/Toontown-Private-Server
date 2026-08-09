# OpenToontown Model Browser - Fixed

This version fixes the "No graphics pipe is available!" issue.

The previous version accidentally set `PANDA_PRC_PATH` to your resources folder. That could prevent Panda3D from loading its normal `Config.prc`, which contains display settings like `load-display pandagl`.

## How to run

Double-click:

```text
Run_Model_Browser.bat
```

## Default paths

Resources folder:

```text
B:\open-toontown-develop\resources
```

pview:

```text
B:\Panda3D-1.11.0-x64\bin\pview.exe
```

## Important

Do not put your `resources` folder into `PANDA_PRC_PATH`.

This tool launches pview with:

- working directory = `B:\open-toontown-develop\resources`
- model path argument = relative phase path, for example `phase_4/models/gui/example.bam`

That lets BAM texture references like `phase_4/maps/example.png` resolve without breaking Panda's normal graphics config.
