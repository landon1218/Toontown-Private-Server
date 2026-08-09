"""The update manifest: the one document the launcher trusts.

Shape (schema 1)::

    {
      "schema": 1,
      "version": "1.0.48",              # client build the launcher should end up on
      "server_version": "sv1.0.47.38",  # must match astron's ClientAgent version
      "released": "2026-07-29T18:04:11Z",
      "changelog": "...",               # this release's notes
      "changelogs": [                   # the newest CHANGELOG_RECENT releases,
        {"version": "1.0.48",           # newest first -- the launcher's news pane
         "released": "2026-07-29T18:04:11Z", "changelog": "..."}, ...],
      "history": {"sha256": "...",      # the *complete* archive, see below
                  "entries": 137, "url": "..."},
      "min_launcher": 1,                # refuse to patch with an older launcher
      "launch": {"module": "toontown.launcher.QuickStartLauncher",
                 "python": "python/ppython.exe",
                 "game_server": "1.2.3.4:7198"},
      "base":   [{payload}, ...],       # full install, one payload per bucket
      "patches": [{"from": "1.0.47", payload}, ...],
      "index":  {"url": "...", "sha256": "...", "size": 123},
      "access": {"salt": "hex", "keys": ["sha256(salt+key)", ...]},
      "signature": "base64"             # Ed25519 over the canonical form sans signature
    }

The per-file hash index is a *separate* document, fetched from ``index.url`` and
checked against ``index.sha256``::

    {"schema": 1, "version": "1.0.48",
     "files": {"relative/path": {"sha256": "...", "size": 123,
                                 "bucket": "core"}, ...},
     "deletions": ["path/removed/since/last/build"]}

It is split out because a full client is tens of thousands of files, and the
launcher polls the manifest on every start but only needs the index when the
version has actually moved.  Pinning its SHA-256 inside the signed manifest
means the index inherits the manifest's trust without needing a signature of
its own.

Release notes are split the same way and for the same reason.  ``changelogs``
holds the newest :data:`CHANGELOG_RECENT` releases, because that is what the news
pane shows and the manifest is fetched on every launch.  Every release ever
published lives in ``changelog.json``, written beside the manifest and pushed to
the same gist, and pinned by ``history.sha256`` so the launcher can trust it
without a signature of its own.  ``history.url`` is optional: when it is absent
the archive is the manifest's sibling, which is where publishing puts it.

A ``payload`` is a downloadable zip::

    {"kind": "base"|"patch", "url": "<direct download url>",
     "page_url": "<fuckingfast landing page>", "sha256": "...",
     "size": 123, "expires": "2026-08-13T...", "files": 42}

Two rules the rest of the system leans on:

*  ``files`` is authoritative and complete.  It lets the launcher verify or
   repair an install without downloading anything, and lets it skip files a base
   bundle would otherwise rewrite.
*  Everything a client acts on lives inside the signed body.  The access-key
   hashes are in here rather than in the launcher binary precisely so that
   revoking a key is a republish, not a re-release of the launcher.
"""

import base64
import hashlib
import json
import os
import time

from . import ed25519_pure

SCHEMA = 1
LAUNCHER_PROTOCOL = 1

# How many releases' notes ride inside the manifest itself. Shared so the
# publisher's cut and the launcher's "show only the latest N" agree.
CHANGELOG_RECENT = 20
CHANGELOG_FILE = 'changelog.json'

# Read in 1 MiB blocks: large enough that hashing 759 MB of phase files is
# I/O-bound rather than call-bound, small enough to stay off the large-object
# heap on a player's machine.
_CHUNK = 1024 * 1024


class ManifestError(Exception):
    """Raised for a malformed, unsigned, or wrongly signed manifest."""


def canonical(body):
    """Deterministic bytes for signing: sorted keys, no incidental whitespace."""
    return json.dumps(
        body, sort_keys=True, separators=(',', ':'), ensure_ascii=True
    ).encode('utf-8')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for block in iter(lambda: fh.read(_CHUNK), b''):
            h.update(block)
    return h.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def utcnow():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def index_tree(root, progress=None):
    """Hash every file under ``root``.

    Returns ``{posix_relative_path: {"sha256": hex, "size": int}}``.  Paths are
    stored with forward slashes so a manifest built on Windows stays comparable
    to one built anywhere else.
    """
    root = os.path.abspath(root)
    index = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, root).replace(os.sep, '/')
            try:
                index[rel] = {
                    'sha256': sha256_file(full),
                    'size': os.path.getsize(full),
                }
            except OSError as exc:
                raise ManifestError('cannot index %s: %s' % (rel, exc))
            if progress is not None:
                progress(rel, len(index))
    return index


def diff_index(old, new):
    """(changed_paths, deleted_paths) between two file indexes.

    ``changed`` covers both added and modified files -- the launcher treats them
    identically, since in both cases the fix is "fetch this path".
    """
    changed = sorted(
        path for path, meta in new.items()
        if old.get(path, {}).get('sha256') != meta['sha256']
    )
    deleted = sorted(set(old) - set(new))
    return changed, deleted


def sign_manifest(body, seed):
    """Return ``body`` plus a ``signature`` over its canonical form."""
    body = {k: v for k, v in body.items() if k != 'signature'}
    sig = ed25519_pure.sign(canonical(body), seed)
    signed = dict(body)
    signed['signature'] = base64.b64encode(sig).decode('ascii')
    return signed


def verify_manifest(manifest, public_key):
    """Verify and return the manifest body. Raises :class:`ManifestError`.

    The launcher must call this before acting on *any* field, including the
    download URLs -- an unsigned manifest is an attacker telling us what code to
    run on a player's machine.
    """
    if not isinstance(manifest, dict):
        raise ManifestError('manifest is not a JSON object')
    if 'signature' not in manifest:
        raise ManifestError('manifest is not signed')
    try:
        sig = base64.b64decode(manifest['signature'], validate=True)
    except Exception:
        raise ManifestError('signature is not valid base64')

    body = {k: v for k, v in manifest.items() if k != 'signature'}
    if not ed25519_pure.verify(sig, canonical(body), public_key):
        raise ManifestError(
            'signature does not match the launcher\'s public key -- refusing '
            'to install. Either the manifest was tampered with in transit, or '
            'it was signed with a different key than this launcher trusts.')

    schema = body.get('schema')
    if schema != SCHEMA:
        raise ManifestError(
            'unsupported manifest schema %r (this launcher speaks %d)'
            % (schema, SCHEMA))
    if body.get('min_launcher', 0) > LAUNCHER_PROTOCOL:
        raise ManifestError(
            'this update needs a newer launcher (needs protocol %s, have %d)'
            % (body.get('min_launcher'), LAUNCHER_PROTOCOL))
    if 'version' not in body:
        raise ManifestError("manifest is missing required field 'version'")
    # The per-file hash index is a separate, hash-pinned document (see the
    # module docstring). Very small manifests may carry it inline instead.
    if 'index' not in body and 'files' not in body:
        raise ManifestError(
            "manifest has neither an 'index' reference nor inline 'files'")
    if 'index' in body and not (body['index'] or {}).get('sha256'):
        raise ManifestError(
            "the manifest's index reference has no sha256 to pin it to")
    return body


def load_public_key(path):
    with open(path, 'r') as fh:
        return base64.b64decode(fh.read().strip(), validate=True)


def save_public_key(path, public_key):
    with open(path, 'w') as fh:
        fh.write(base64.b64encode(public_key).decode('ascii') + '\n')


def load_seed(path):
    """Load the signing seed. This file is the crown jewels -- never ship it."""
    with open(path, 'r') as fh:
        seed = base64.b64decode(fh.read().strip(), validate=True)
    if len(seed) != ed25519_pure.SEED_SIZE:
        raise ManifestError('signing key at %s is not a %d-byte seed'
                            % (path, ed25519_pure.SEED_SIZE))
    return seed


def save_seed(path, seed):
    with open(path, 'w') as fh:
        fh.write(base64.b64encode(seed).decode('ascii') + '\n')
    try:
        os.chmod(path, 0o600)
    except OSError:
        # Windows ACLs do not map onto chmod; the warning in publish_update
        # covers keeping this file out of the distributed tree.
        pass
