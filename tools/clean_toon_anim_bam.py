#!/usr/bin/env python3
"""
Clean a Blender/blend2bam-exported Toontown Actor animation BAM.

blend2bam can export full matrix animation channels for every joint.  For the
old Toontown toon Actor rigs, those extra position/scale channels can badly
stretch the shirt/shorts geometry when the animation is loaded on the torso.

This helper converts the BAM to EGG, removes translation/scale animation
channels, then converts it back to BAM.  Rotation channels are left alone.

Usage:
    py tools\clean_toon_anim_bam.py input_anim.bam output_anim.bam

Requirements:
    bam2egg and egg2bam must be on PATH, or live in your Panda3D bin folder
    that is already on PATH.
"""

from __future__ import print_function

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

BAD_CHANNELS = set(('i', 'j', 'k', 'x', 'y', 'z'))
CHANNEL_RE = re.compile(r'^(\s*)<S\$Anim>\s+([A-Za-z])\b')


def _find_tool(name):
    path = shutil.which(name)
    if path:
        return path
    exe = name + '.exe'
    path = shutil.which(exe)
    if path:
        return path
    return name


def _run(cmd):
    print(' '.join('"%s"' % c if ' ' in c else c for c in cmd))
    subprocess.check_call(cmd)


def strip_bad_channels(src_egg, dst_egg, keep_root_translation=False):
    with open(src_egg, 'r') as f:
        lines = f.readlines()

    output = []
    skip = False
    depth = 0
    table_stack = []
    pending_table = None

    for line in lines:
        stripped = line.strip()

        # Track the rough Table nesting so --keep-root-translation can preserve
        # root x/y/z if needed.  The default for Toontown torso clips is to strip
        # them too, because the battle code moves the toon with intervals.
        m_table = re.match(r'<Table>\s+([^\s{]+|"[^"]+")', stripped)
        if m_table:
            pending_table = m_table.group(1).strip('"')

        if not skip:
            m_channel = CHANNEL_RE.match(line)
            if m_channel:
                channel = m_channel.group(2)
                if channel in BAD_CHANNELS:
                    current_table = table_stack[-1] if table_stack else None
                    if keep_root_translation and current_table == 'root' and channel in ('x', 'y', 'z'):
                        pass
                    else:
                        skip = True
                        depth = line.count('{') - line.count('}')
                        if depth <= 0:
                            skip = False
                        continue

            output.append(line)

            # Maintain a lightweight table stack after writing the line.  This is
            # intentionally simple because EGG is regular enough for this file.
            if m_table:
                table_stack.append(pending_table)
                pending_table = None
            closes = line.count('}')
            opens = line.count('{')
            # If this line closes a table, pop at most the surplus braces.  This
            # stack is only used for root detection, so exact non-table braces are
            # not critical for normal cleanup.
            surplus_closes = max(0, closes - opens)
            for _ in range(surplus_closes):
                if table_stack:
                    table_stack.pop()
            continue

        depth += line.count('{') - line.count('}')
        if depth <= 0:
            skip = False

    with open(dst_egg, 'w') as f:
        f.writelines(output)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Clean a Toontown animation BAM exported by blend2bam.')
    parser.add_argument('input_bam')
    parser.add_argument('output_bam')
    parser.add_argument('--keep-root-translation', action='store_true',
                        help='Keep root x/y/z channels. Default strips all x/y/z channels.')
    args = parser.parse_args(argv)

    input_bam = os.path.abspath(args.input_bam)
    output_bam = os.path.abspath(args.output_bam)
    if not os.path.exists(input_bam):
        parser.error('Input BAM does not exist: %s' % input_bam)

    out_dir = os.path.dirname(output_bam)
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir)

    bam2egg = _find_tool('bam2egg')
    egg2bam = _find_tool('egg2bam')

    temp_dir = tempfile.mkdtemp(prefix='toon_anim_clean_')
    try:
        raw_egg = os.path.join(temp_dir, 'raw.egg')
        clean_egg = os.path.join(temp_dir, 'clean.egg')
        _run([bam2egg, input_bam, raw_egg])
        strip_bad_channels(raw_egg, clean_egg, keep_root_translation=args.keep_root_translation)
        _run([egg2bam, '-o', output_bam, clean_egg])
        print('\nCleaned animation written to: %s' % output_bam)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == '__main__':
    main()
