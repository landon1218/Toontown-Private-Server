from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from texture_tools import find_texture_for_bam, load_config


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='Find likely texture for a Toontown/Panda3D BAM model.')
    ap.add_argument('--bam', required=True)
    ap.add_argument('--config', default=str(HERE / 'config.json'))
    ap.add_argument('--resource-root', default=None)
    args = ap.parse_args(argv)

    cfg = load_config(args.config)
    root = args.resource_root or cfg.get('resource_root')
    maps_dirs = cfg.get('default_maps_dirs', ['phase_5/maps', 'phase_4/maps', 'phase_3.5/maps', 'phase_3/maps'])
    best, candidates = find_texture_for_bam(args.bam, root, maps_dirs, cfg.get('known_texture_aliases', {}))
    print(json.dumps({'best': best, 'candidates': candidates}, indent=2))
    return 0 if best else 2


if __name__ == '__main__':
    raise SystemExit(main())
