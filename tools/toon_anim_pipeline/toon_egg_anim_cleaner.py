#!/usr/bin/env python3
"""Conservative EGG animation cleaner for Blender -> Toontown round trips.

This does not try to be a full EGG parser.  It removes the channels that most
commonly break old Toontown split Toon animation files when a Blender exporter
adds extra scale/shear data.  Keep backups of your exported EGGs; the script
writes a new file unless --in-place is used.
"""

from __future__ import annotations

import argparse
import os
import re
from typing import Iterable, List, Optional, Tuple

DROP_BLOCK_PATTERNS = (
    re.compile(r"<S\$Anim>\s+(?:s|scale|sx|sy|sz)\b", re.IGNORECASE),
    re.compile(r"<S\$Anim>\s+(?:i|j|k|shear|shxy|shxz|shyz)\b", re.IGNORECASE),
)
DROP_SCALAR_PATTERNS = (
    re.compile(r"<Scalar>\s+(?:s|scale|sx|sy|sz|i|j|k|shear|shxy|shxz|shyz)\b", re.IGNORECASE),
)
ORDER_RE = re.compile(r"(<Scalar>\s+order\s*\{)([^}]*)\}", re.IGNORECASE)


def _brace_delta(line: str) -> int:
    # EGG has no Python-style comments worth parsing here; this simple count is
    # enough for the channel blocks written by common exporters.
    return line.count("{") - line.count("}")


def _should_drop_block(line: str, drop_scale: bool, drop_shear: bool) -> bool:
    if not (drop_scale or drop_shear):
        return False
    lowered = line.lower()
    if not drop_scale and any(token in lowered for token in (" scale", " sx", " sy", " sz", " s ")):
        return False
    if not drop_shear and any(token in lowered for token in (" shear", " shxy", " shxz", " shyz", " i", " j", " k")):
        return False
    return any(pattern.search(line) for pattern in DROP_BLOCK_PATTERNS)


def _should_drop_scalar(line: str, drop_scale: bool, drop_shear: bool) -> bool:
    if not (drop_scale or drop_shear):
        return False
    return any(pattern.search(line) for pattern in DROP_SCALAR_PATTERNS)


def _clean_order(line: str, drop_scale: bool, drop_shear: bool) -> str:
    def repl(match: re.Match) -> str:
        order = match.group(2).strip()
        remove = set()
        if drop_scale:
            remove.update("s")
        if drop_shear:
            remove.update("ijk")
        cleaned = "".join(ch for ch in order if ch.lower() not in remove)
        if not cleaned:
            cleaned = "hprxyz"
        return "%s %s }" % (match.group(1), cleaned)
    return ORDER_RE.sub(repl, line)


def clean_egg_text(text: str, drop_scale: bool = True, drop_shear: bool = True) -> Tuple[str, int]:
    lines = text.splitlines(True)
    out: List[str] = []
    skipped = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        if _should_drop_scalar(line, drop_scale, drop_shear):
            skipped += 1
            i += 1
            continue
        if _should_drop_block(line, drop_scale, drop_shear):
            depth = _brace_delta(line)
            skipped += 1
            i += 1
            while i < len(lines) and depth > 0:
                depth += _brace_delta(lines[i])
                skipped += 1
                i += 1
            continue
        out.append(_clean_order(line, drop_scale, drop_shear))
        i += 1
    return "".join(out), skipped


def clean_file(src: str, dst: str, drop_scale: bool = True, drop_shear: bool = True) -> int:
    with open(src, "r", encoding="utf-8", errors="ignore") as handle:
        text = handle.read()
    cleaned, skipped = clean_egg_text(text, drop_scale=drop_scale, drop_shear=drop_shear)
    folder = os.path.dirname(os.path.abspath(dst))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(dst, "w", encoding="utf-8") as handle:
        handle.write(cleaned)
    return skipped


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("src")
    parser.add_argument("dst", nargs="?", help="Output EGG. Omit with --in-place.")
    parser.add_argument("--in-place", action="store_true")
    parser.add_argument("--keep-scale", action="store_true", help="Do not remove scale animation channels")
    parser.add_argument("--keep-shear", action="store_true", help="Do not remove shear animation channels")
    args = parser.parse_args(argv)

    dst = args.src if args.in_place else args.dst
    if not dst:
        parser.error("dst is required unless --in-place is used")
    skipped = clean_file(args.src, dst, drop_scale=not args.keep_scale, drop_shear=not args.keep_shear)
    print("Cleaned %s -> %s; removed %s scale/shear channel lines/blocks" % (args.src, dst, skipped))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
