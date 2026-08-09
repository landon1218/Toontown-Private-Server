"""Launcher configuration.

``PUBLIC_KEY_B64`` and ``MANIFEST_URLS`` are rewritten in place by
``build_launcher.py`` when it freezes the exe, so a built launcher carries them
as constants rather than reading them from a file a player could swap.

An optional ``launcher.json`` beside the executable may add *extra* manifest
URLs and move the install directory -- useful for a mirror or a second install --
but it deliberately cannot change the public key.  The key is the one thing that
decides which updates are trusted, so it stays inside the binary.
"""

import json
import os
import sys

APP_NAME = 'Toontown'

# --- rewritten by build_launcher.py ---------------------------------------
# Base64 Ed25519 public key matching dist/signing_key.txt.
PUBLIC_KEY_B64 = 'a9zcUKP8QLLzKn28l+0puk10FnxCKGKdViXyY16Duzs='
# Stable URLs for the signed manifest, tried in order.
MANIFEST_URLS = ['https://gist.githubusercontent.com/metalgalacticunicorn/6d3ffd1713fc8297f85197dafd187971/raw/manifest.json']
BUILD_STAMP = '2026.07.31'
# -------------------------------------------------------------------------

# Where the game itself gets installed, relative to the launcher.
INSTALL_SUBDIR = 'client'

OVERRIDE_FILE = 'launcher.json'


def app_dir():
    """The directory the launcher lives in (exe dir when frozen)."""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Config:
    def __init__(self, public_key_b64, manifest_urls, install_dir, build_stamp):
        self.public_key_b64 = public_key_b64
        self.manifest_urls = manifest_urls
        self.install_dir = install_dir
        self.build_stamp = build_stamp

    @property
    def public_key(self):
        import base64
        if not self.public_key_b64:
            raise RuntimeError(
                'This launcher was built without a signing public key, so it '
                'cannot verify updates. Rebuild it with build_launcher.py.')
        return base64.b64decode(self.public_key_b64)


def load():
    base = app_dir()
    urls = list(MANIFEST_URLS)
    install_dir = os.path.join(base, INSTALL_SUBDIR)

    override_path = os.path.join(base, OVERRIDE_FILE)
    if os.path.isfile(override_path):
        try:
            with open(override_path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = {}
        # Override URLs go FIRST, not last. fetch_manifest() returns the first
        # URL that yields a validly signed manifest, so appending would mean a
        # stale-but-still-signed manifest at the baked-in URL keeps winning --
        # and an abandoned gist does not disappear on its own. Putting the
        # override ahead is what makes "edit the config to move the download
        # link" actually redirect, while the baked URL stays as a fallback for
        # when the override is unreachable.
        overrides = [url for url in (data.get('manifest_urls') or [])
                     if isinstance(url, str) and url.strip()]
        urls = overrides + [url for url in urls if url not in overrides]
        if data.get('install_dir'):
            candidate = data['install_dir']
            install_dir = candidate if os.path.isabs(candidate) \
                else os.path.join(base, candidate)

    return Config(PUBLIC_KEY_B64, urls, install_dir, BUILD_STAMP)
