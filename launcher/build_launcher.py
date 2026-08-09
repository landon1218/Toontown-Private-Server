"""Sync shared modules and freeze the launcher into a single exe.

    python launcher/build_launcher.py --sync
    python launcher/build_launcher.py --manifest-url https://.../manifest.json

``--sync`` alone copies the modules the launcher shares with
``tools/client_dist`` into ``ttlauncher/shared/``, refreshes the window art from
``resources/launcher/``, and stops.  Run that after editing any of them;
``tools/test_client_updater.py`` fails if the module copies drift, so the
duplication cannot rot silently.

A full run also bakes the signing public key and the manifest URL into
``config.py`` and then calls PyInstaller.  The key is compiled in rather than
read from a file next to the exe because it is the only thing deciding which
updates are trusted.

PyInstaller is not a project dependency; install it into the *system* Python
(not ppython) when you first need an exe::

    pip install pyinstaller

The exe is the only file you hand to a player.  Everything else -- the game, the
resources, the Panda3D runtime -- it downloads itself on first run.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SHARED_SOURCE = os.path.join(REPO, 'tools', 'client_dist')
SHARED_TARGET = os.path.join(HERE, 'ttlauncher', 'shared')
SHARED_MODULES = ('ed25519_pure.py', 'manifest.py', 'accesskeys.py',
                  'fflink.py')

# The window art. The master lives in resources/ with the rest of the art; the
# copy under ttlauncher/assets is what gets frozen into the exe, so the package
# still works when run straight from a checkout with no resources tree beside
# it. states/ is generated -- see tools/bake_launcher_skin.py.
ASSET_SOURCE = os.path.join(REPO, 'resources', 'launcher')
ASSET_TARGET = os.path.join(HERE, 'ttlauncher', 'assets')
ASSET_FILES = ('launcher.png',)
ASSET_DIRS = ('states',)

SHARED_INIT = '''"""Modules shared with tools/client_dist -- DO NOT EDIT HERE.

These are copies, written by ``launcher/build_launcher.py --sync``.  Edit the
originals in ``tools/client_dist/`` and re-run the sync; the test suite compares
the two and fails if they differ.
"""
'''


def sync_shared(verbose=True):
    """Copy the shared modules into the launcher package."""
    os.makedirs(SHARED_TARGET, exist_ok=True)
    init_path = os.path.join(SHARED_TARGET, '__init__.py')
    with open(init_path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(SHARED_INIT)
    copied = []
    for name in SHARED_MODULES:
        src = os.path.join(SHARED_SOURCE, name)
        if not os.path.isfile(src):
            raise SystemExit('missing shared module: %s' % src)
        shutil.copyfile(src, os.path.join(SHARED_TARGET, name))
        copied.append(name)
        if verbose:
            print('  synced %s' % name)
    return copied


def sync_assets(verbose=True):
    """Copy the window art into the launcher package."""
    os.makedirs(ASSET_TARGET, exist_ok=True)
    copied = []
    for name in ASSET_FILES:
        src = os.path.join(ASSET_SOURCE, name)
        if not os.path.isfile(src):
            raise SystemExit('missing launcher art: %s' % src)
        shutil.copyfile(src, os.path.join(ASSET_TARGET, name))
        copied.append(name)
    for folder in ASSET_DIRS:
        src = os.path.join(ASSET_SOURCE, folder)
        dst = os.path.join(ASSET_TARGET, folder)
        if not os.path.isdir(src):
            # The button states are generated art. Without them the launcher
            # still runs -- it falls back to stippled overlays -- so this is a
            # warning, not a failure.
            print('  NOTE: no %s/ art; run tools/bake_launcher_skin.py' % folder)
            continue
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src, dst)
        copied.append(folder + '/')
    if verbose:
        for name in copied:
            print('  synced art %s' % name)
    return copied


def shared_drift():
    """Return the shared modules whose copy differs from the original."""
    drifted = []
    for name in SHARED_MODULES:
        src = os.path.join(SHARED_SOURCE, name)
        dst = os.path.join(SHARED_TARGET, name)
        if not os.path.isfile(dst):
            drifted.append(name)
            continue
        with open(src, 'rb') as a, open(dst, 'rb') as b:
            if a.read() != b.read():
                drifted.append(name)
    return drifted


def bake_config(public_key_b64, manifest_urls, build_stamp):
    """Rewrite the constants at the top of ``ttlauncher/config.py``."""
    path = os.path.join(HERE, 'ttlauncher', 'config.py')
    with open(path, 'r', encoding='utf-8') as fh:
        source = fh.read()

    def replace(pattern, replacement, text, label):
        new_text, count = re.subn(pattern, replacement, text, count=1,
                                  flags=re.MULTILINE)
        if count != 1:
            raise SystemExit('could not bake %s into config.py' % label)
        return new_text

    if public_key_b64:
        source = replace(r"^PUBLIC_KEY_B64 = .*$",
                         "PUBLIC_KEY_B64 = %r" % public_key_b64,
                         source, 'PUBLIC_KEY_B64')
    if manifest_urls:
        source = replace(r"^MANIFEST_URLS = .*$",
                         "MANIFEST_URLS = %r" % list(manifest_urls),
                         source, 'MANIFEST_URLS')
    source = replace(r"^BUILD_STAMP = .*$",
                     "BUILD_STAMP = %r" % build_stamp, source, 'BUILD_STAMP')

    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(source)
    return path


def read_public_key(repo):
    path = os.path.join(repo, 'dist', 'launcher_pubkey.txt')
    if not os.path.isfile(path):
        return None
    with open(path, 'r', encoding='utf-8') as fh:
        return fh.read().strip()


def freeze(name, icon=None, onefile=True, console=False):
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        raise SystemExit(
            'PyInstaller is not installed for %s.\n'
            'Install it with:  pip install pyinstaller' % sys.executable)

    entry = os.path.join(HERE, 'launcher_main.py')
    with open(entry, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write('"""Frozen entry point, generated by build_launcher.py."""\n')
        fh.write('import sys\n')
        fh.write('from ttlauncher.__main__ import main\n')
        fh.write('if __name__ == "__main__":\n')
        fh.write('    sys.exit(main())\n')

    command = [
        sys.executable, '-m', 'PyInstaller',
        '--noconfirm', '--clean',
        '--name', name,
        '--distpath', os.path.join(REPO, 'dist', 'launcher'),
        '--workpath', os.path.join(REPO, 'dist', 'launcher_build'),
        '--specpath', os.path.join(REPO, 'dist', 'launcher_build'),
        '--paths', HERE,
        # The window is a painted image; without it the launcher falls back to
        # flat rectangles, which is a working window but not the one we drew.
        #
        # Nothing else gets bundled on purpose. The game code, the resources and
        # the Panda3D runtime all arrive from the manifest into client/, and are
        # run by the bundled ppython 3.9 -- not by this exe's frozen 3.13. Adding
        # toontown/ here would ship a second, stale copy that never gets used.
        '--add-data', '%s%sttlauncher/assets' % (ASSET_TARGET, os.pathsep),
    ]
    command.append('--onefile' if onefile else '--onedir')
    command.append('--console' if console else '--windowed')
    if icon and os.path.isfile(icon):
        command += ['--icon', icon]
    command.append(entry)

    print('Running PyInstaller...')
    result = subprocess.run(command, cwd=HERE)
    if result.returncode != 0:
        raise SystemExit('PyInstaller failed with code %d' % result.returncode)

    # No Panda3D bootstrap here, deliberately. The interpreter and the engine
    # ship as the manifest's 'runtime' bucket (python/, panda3d/, direct/, bin/,
    # pandac/, panda_etc/, models/) and the updater installs them into client/
    # like any other file. If they are ever absent, Updater.launch refuses to
    # start and points the player at Repair -- which re-downloads that bucket.
    # A player never installs Panda3D by hand.
    return os.path.join(REPO, 'dist', 'launcher', name + '.exe')


def main(argv=None):
    parser = argparse.ArgumentParser(description='Build the Toontown launcher.')
    parser.add_argument('--sync', action='store_true',
                        help='only sync shared modules, then stop')
    parser.add_argument('--manifest-url', action='append', default=None,
                        help='stable URL of the signed manifest (repeatable)')
    parser.add_argument('--public-key', default=None,
                        help='base64 signing public key (default: from dist/)')
    parser.add_argument('--name', default='ToontownLauncher')
    parser.add_argument('--icon', default=os.path.join(
        REPO, 'resources', 'phase_3', 'models', 'gui', 'toontown.ico'))
    parser.add_argument('--onedir', action='store_true',
                        help='build a folder instead of a single exe')
    parser.add_argument('--console', action='store_true',
                        help='keep a console window (for debugging)')
    parser.add_argument('--stamp', default=None)
    args = parser.parse_args(argv)

    print('Syncing shared modules...')
    sync_shared()
    sync_assets()
    if args.sync:
        return 0

    public_key = args.public_key or read_public_key(REPO)
    if not public_key:
        raise SystemExit(
            'No signing public key found.\n'
            'Run:  python -m tools.client_dist.publish_update init\n'
            'or pass --public-key <base64>.')
    if not args.manifest_url:
        raise SystemExit(
            'No --manifest-url given. The launcher needs one permanent URL to '
            'poll for updates.\nPublish the manifest first, e.g.\n'
            '  python -m tools.client_dist.publish_update pointer --gist')

    import time
    stamp = args.stamp or time.strftime('%Y.%m.%d', time.gmtime())
    print('Baking configuration...')
    print('  public key   : %s...' % public_key[:16])
    for url in args.manifest_url:
        print('  manifest url : %s' % url)
    bake_config(public_key, args.manifest_url, stamp)

    exe = freeze(args.name, args.icon, not args.onedir, args.console)
    print('')
    print('Launcher built: %s' % exe)
    print('')
    print('This single file is what you distribute. On first run it creates a')
    print('"client" folder beside itself and downloads the game into it.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
