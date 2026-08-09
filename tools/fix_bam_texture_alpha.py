"""Fix bam texture headers that drop PNG alpha on Panda3D 1.11.

ROOT CAUSE (found 2026-07-07): the original Toontown bams store their texture
format as RGB, because in 2003 the alpha lived in separate .rgb matte files.
Panda3D 1.10 ignored that stored format and loaded whatever channels the image
file actually has, so edited RGBA PNGs worked.  The Panda3D 1.11 dev build
honors the stored format and strips the alpha channel at load time - so every
FX card (blah words, dynamite spark, soda droplets...) draws as an opaque
square no matter what the code does.

THE FIX: for every .bam under resources/ whose textures load with only 3
components while their PNG on disk has a real alpha channel (or a separate
alpha file is referenced), upgrade the stored format to RGBA and rewrite the
bam.  Originals are backed up to backups/bam_alpha_fix/ first.

Run with the game's own python so the written bams match your runtime:
  B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\fix_bam_texture_alpha.py
or double-click run_fix_bam_alpha.bat

It scans first (no changes), shows what it found, and asks for YES before
touching anything.  Pass --apply to skip the prompt, --dry-run to never write.
An optional path argument limits the scan, e.g.:
  ppython tools\\fix_bam_texture_alpha.py resources/phase_5
"""

import os
import sys
import shutil

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
os.chdir(REPO_ROOT)

from panda3d.core import *

loadPrcFileData('bam-alpha-fix', '''
window-type none
audio-library-name null
model-path resources
default-model-extension .bam
model-cache-dir
bam-texture-mode relative
notify-level-loader error
notify-level-gobj error
''')

try:
    from direct.showbase.Loader import Loader
    loader = Loader(None)
except Exception:
    from direct.showbase.ShowBase import ShowBase
    base = ShowBase(windowType='none')
    loader = base.loader

BACKUP_ROOT = os.path.join(REPO_ROOT, 'backups', 'bam_alpha_fix')
report_lines = []


def log(msg):
    print(msg)
    report_lines.append(str(msg))


def png_has_alpha(fullpath):
    try:
        hdr = PNMImageHeader()
        if not hdr.readHeader(Filename(fullpath)):
            return False
        return hdr.getNumChannels() in (2, 4)
    except Exception:
        return False


def scan_bam(rel_bam):
    """Load one bam; return (model, [(texture, new_format), ...]) or (None, [])."""
    try:
        abs_bam = os.path.join(REPO_ROOT, rel_bam)
        model = loader.loadModel(Filename.fromOsSpecific(abs_bam), noCache=True)
    except Exception as exc:
        log('  LOAD FAILED %s : %r' % (rel_bam, exc))
        return None, []
    if model is None or model.isEmpty():
        return None, []
    fixes = []
    for tex in model.findAllTextures():
        if tex.getNumComponents() != 3:
            continue
        fullpath = tex.getFullpath()
        needs = False
        fp = str(fullpath).lower()
        if fp.endswith('.png') and png_has_alpha(fullpath):
            needs = True
        alpha_fp = tex.getAlphaFullpath()
        if not alpha_fp.empty():
            needs = True
        if needs:
            if tex.getFormat() == Texture.FSrgb:
                new_format = Texture.FSrgbAlpha
            else:
                new_format = Texture.FRgba
            fixes.append((tex, new_format))
    return model, fixes


def collect_bams(root):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in filenames:
            if name.lower().endswith('.bam'):
                out.append(os.path.relpath(os.path.join(dirpath, name), REPO_ROOT))
    out.sort()
    return out


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    apply_now = '--apply' in sys.argv
    dry_run = '--dry-run' in sys.argv
    scan_root = os.path.join(REPO_ROOT, args[0]) if args else os.path.join(REPO_ROOT, 'resources')

    bams = collect_bams(scan_root)
    log('Panda version: %s' % PandaSystem.getVersionString())
    log('Scanning %d bam files under %s ...' % (len(bams), scan_root))

    flagged = []  # (rel_bam, [texture names])
    for idx, rel_bam in enumerate(bams):
        model, fixes = scan_bam(rel_bam)
        if fixes:
            flagged.append((rel_bam, [t.getName() for t, _ in fixes]))
        if model is not None:
            model.removeNode()
        if idx % 50 == 49:
            ModelPool.releaseAllModels()
            TexturePool.releaseAllTextures()
            print('  ...%d/%d scanned, %d flagged so far' % (idx + 1, len(bams), len(flagged)))

    ModelPool.releaseAllModels()
    TexturePool.releaseAllTextures()

    log('')
    log('=== %d bam(s) need their texture header upgraded to RGBA ===' % len(flagged))
    for rel_bam, texnames in flagged:
        log('  %s  (%s)' % (rel_bam, ', '.join(sorted(set(texnames)))))

    if not flagged:
        log('Nothing to fix.')
        write_report()
        return

    if dry_run:
        log('Dry run: no files written.')
        write_report()
        return

    if not apply_now:
        answer = input('\nType YES to rewrite these %d bam(s) (backups will be made): '
                       % len(flagged)).strip()
        if answer != 'YES':
            log('Aborted, nothing written.')
            write_report()
            return

    # Apply pass: reload each flagged bam fresh, patch, back up, rewrite.
    log('')
    fixed = 0
    for rel_bam, _ in flagged:
        model, fixes = scan_bam(rel_bam)
        if model is None or not fixes:
            log('  SKIP (no longer flagged?) %s' % rel_bam)
            continue
        for tex, new_format in fixes:
            tex.setFormat(new_format)
        backup_path = os.path.join(BACKUP_ROOT, rel_bam)
        os.makedirs(os.path.dirname(backup_path), exist_ok=True)
        if not os.path.exists(backup_path):
            shutil.copy2(os.path.join(REPO_ROOT, rel_bam), backup_path)
        ok = model.writeBamFile(Filename.fromOsSpecific(os.path.join(REPO_ROOT, rel_bam)))
        model.removeNode()
        if ok:
            fixed += 1
            log('  FIXED %s' % rel_bam)
        else:
            log('  WRITE FAILED %s (backup kept at %s)' % (rel_bam, backup_path))
        ModelPool.releaseAllModels()
        TexturePool.releaseAllTextures()

    # Verify pass: reload every fixed bam and confirm 4 components.
    log('')
    log('=== verify ===')
    bad = 0
    for rel_bam, _ in flagged:
        model, fixes = scan_bam(rel_bam)
        if fixes:
            bad += 1
            log('  STILL BROKEN: %s' % rel_bam)
        if model is not None:
            model.removeNode()
    ModelPool.releaseAllModels()
    TexturePool.releaseAllTextures()

    log('')
    log('Done: %d fixed, %d still flagged.' % (fixed, bad))
    log('Backups: %s' % BACKUP_ROOT)
    log('Now start the game - the FX should have real transparency.')
    write_report()


def write_report():
    path = os.path.join(REPO_ROOT, 'tools', 'fix_bam_alpha_report.txt')
    with open(path, 'w') as f:
        f.write('\n'.join(report_lines) + '\n')
    print('Report saved: %s' % path)


if __name__ == '__main__':
    main()
