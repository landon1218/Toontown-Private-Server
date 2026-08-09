#!/usr/bin/env python3
"""Scan Toontown phase folders and build a Toon animation manifest.

The manifest is used by the Blender addon, but this script is also useful on its
own when you want to see which split Toon model/animation BAMs exist.
"""

from __future__ import annotations

import argparse
import json
import os
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from typing import Dict, Iterable, List, Optional, Tuple

TOON_FILE_RE = re.compile(
    r"tt_a_chr_(?P<body>dg[slm]|[chmrfpbs])_(?P<bottom>shorts|skirt|heads)_(?P<part>head|torso|legs)_(?P<name>.+?)\.(?P<ext>bam|egg|egg\.pz)$",
    re.IGNORECASE,
)
MODEL_LODS = {"1000", "500", "250"}
PARTS = ("legs", "torso", "head")


@dataclass
class ToonAsset:
    phase: str
    body: str
    bottom: str
    part: str
    name: str
    kind: str
    path: str
    abs_path: str
    ext: str


def _norm(path: str) -> str:
    return path.replace(os.sep, "/")


def _phase_path(resource_root: str, path: str) -> Optional[Tuple[str, str]]:
    rel = os.path.relpath(path, resource_root)
    bits = rel.replace("\\", "/").split("/")
    for i, bit in enumerate(bits):
        if bit.startswith("phase_"):
            return bit, "/".join(bits[i:])
    return None


def iter_toon_assets(resource_root: str) -> Iterable[ToonAsset]:
    resource_root = os.path.abspath(resource_root)
    for root, dirs, files in os.walk(resource_root):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
        for filename in files:
            m = TOON_FILE_RE.match(filename)
            if not m:
                continue
            full = os.path.join(root, filename)
            name = m.group("name")
            phase_info = _phase_path(resource_root, full)
            if phase_info:
                phase, panda_path = phase_info
            elif name not in MODEL_LODS:
                rel = _norm(os.path.relpath(full, resource_root))
                phase = rel.split("/", 1)[0] if "/" in rel else "custom"
                panda_path = rel
            else:
                continue
            yield ToonAsset(
                phase=phase,
                body=m.group("body").lower(),
                bottom=m.group("bottom").lower(),
                part=m.group("part").lower(),
                name=name,
                kind="model" if name in MODEL_LODS else "animation",
                path=panda_path,
                abs_path=full,
                ext=m.group("ext").lower(),
            )


def scan(resource_root: str) -> Dict[str, object]:
    assets = sorted(
        iter_toon_assets(resource_root),
        key=lambda a: (a.phase, a.body, a.bottom, a.name, a.part, a.ext, a.path),
    )
    groups = defaultdict(lambda: {"parts": {}, "phase": None, "body": None, "bottom": None, "name": None, "kind": None})
    for asset in assets:
        key = (asset.phase, asset.body, asset.bottom, asset.name, asset.kind)
        group = groups[key]
        group.update({"phase": asset.phase, "body": asset.body, "bottom": asset.bottom, "name": asset.name, "kind": asset.kind})
        group["parts"][asset.part] = asset.path

    return {
        "version": 1,
        "resource_root": os.path.abspath(resource_root),
        "assets": [asdict(asset) for asset in assets],
        "groups": list(groups.values()),
    }


def write_json(path: str, data: object) -> None:
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")


def make_custom_registry(manifest: Dict[str, object], anim_names: List[str], out: str) -> Dict[str, object]:
    names = set(anim_names)
    animations = []
    for group in manifest.get("groups", []):
        if group.get("kind") != "animation" or group.get("name") not in names:
            continue
        parts = {part: path.rsplit(".", 1)[0] for part, path in sorted(group.get("parts", {}).items())}
        animations.append({
            "name": group["name"],
            "phase": group["phase"],
            "body": group["body"],
            "bottom": group["bottom"],
            "parts": parts,
        })
    registry = {"version": 1, "animations": animations}
    write_json(out, registry)
    return registry


def print_summary(manifest: Dict[str, object]) -> None:
    assets = manifest.get("assets", [])
    groups = manifest.get("groups", [])
    print("Scanned %s Toon BAM/EGG files." % len(assets))
    print("Found %s grouped model/animation sets." % len(groups))
    by_phase = defaultdict(int)
    by_kind = defaultdict(int)
    for asset in assets:
        by_phase[asset["phase"]] += 1
        by_kind[asset["kind"]] += 1
    for phase in sorted(by_phase):
        print("  %s: %s files" % (phase, by_phase[phase]))
    for kind in sorted(by_kind):
        print("  %s: %s files" % (kind, by_kind[kind]))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")

    p_scan = sub.add_parser("scan", help="Scan a resources folder and write a manifest")
    p_scan.add_argument("resource_root", help="Folder containing phase_* folders")
    p_scan.add_argument("--out", default="toon_anim_manifest.json", help="Output manifest path")

    p_custom = sub.add_parser("custom-registry", help="Write custom_toon_anims.json entries for named animations")
    p_custom.add_argument("resource_root", help="Folder containing phase_* folders")
    p_custom.add_argument("--anim", action="append", required=True, help="Animation name to include; repeat for several")
    p_custom.add_argument("--out", default="custom_toon_anims.json", help="Output registry path")

    args = parser.parse_args(argv)
    if args.command == "scan":
        manifest = scan(args.resource_root)
        write_json(args.out, manifest)
        print_summary(manifest)
        print("Wrote %s" % args.out)
        return 0
    if args.command == "custom-registry":
        manifest = scan(args.resource_root)
        registry = make_custom_registry(manifest, args.anim, args.out)
        print("Wrote %s custom animation entries to %s" % (len(registry["animations"]), args.out))
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
