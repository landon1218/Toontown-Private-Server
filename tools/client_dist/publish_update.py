"""Diff, pack, upload, and sign a client update.

    python -m tools.client_dist.publish_update init
    python -m tools.client_dist.publish_update keygen --label "Brother"
    python -m tools.client_dist.publish_update publish --version 1.0.1 \
        --game-server 26.96.33.168:7198 --changelog "Magic Lamp fixes"

Why the payload is split into buckets
-------------------------------------
A full client is ~1.1 GB: 759 MB of ``resources``, 311 MB of Panda3D runtime,
and a few tens of MB of actual game code.  Re-uploading all of that because two
``.py`` files changed would make publishing an afternoon's work, so the tree is
partitioned:

*  ``runtime``   -- Panda3D. Changes almost never.
*  ``resources`` -- phase files and models. Changes when you export art.
*  ``core``      -- ``toontown/``, ``otp/``, ``etc/``, registries. Changes daily.

Each bucket is zipped and keyed by a hash of its own file index.  If that hash
matches the last published release, the previous upload is reused verbatim and
nothing is sent.  A typical code-only release therefore uploads one small
``core`` zip plus one even smaller patch.

Why the manifest is two files
-----------------------------
The signed manifest players fetch on every launch stays a few KB: version,
changelog, access-key hashes, payload URLs.  The full per-file hash index (tens
of thousands of entries) is a separate document, uploaded like any other payload
and pinned by SHA-256 inside the signed manifest.  The launcher only fetches the
index when the version actually differs, so the common "already up to date" path
costs one small request.

What the manifest stores for each payload
-----------------------------------------
The **permanent landing page** (``https://fuckingfast.net/{id}``), never a
download URL.  The actual download URL lives on ``ts.fuckingfast.net`` behind a
signature that is minted per request and expires within the hour, so it cannot
be baked in at publish time -- the launcher resolves it at download time via
:mod:`fflink`.  An earlier version of this file did bake one in; it produced a
manifest whose links served an HTML page instead of a zip.

For payloads hosted anywhere ordinary (a gist, your own box), ``url`` is fetched
directly with no resolve step.  ``fflink.is_page_url`` decides which is which.

The expiry problem, stated plainly
----------------------------------
Their /help and /pricing pages disagree about retention. Observed behaviour
matches **/pricing**: free files start on 8 days, each download adds 2 (to a
60-day ceiling), and 30+ downloads inside 60 days makes a file permanent.

On top of that, a free account appears to include roughly **500 MB of permanent
storage**. Uploads that fit inside the allowance come back with no expiry field
at all; everything after it gets the 8-day treatment. On a first 1.0.0 publish
that meant ``core`` (3.4 MB) and ``resources`` (484 MB) were permanent, while
``runtime`` (72 MB, cumulative 560 MB) and the file index were not. The upshot is
convenient: the bucket that is expensive to re-upload is the one that survives.

So the routine chore is small. ``verify`` reports what is dead or expiring;
``keepalive --times 30`` on just the expiring payloads pushes them to permanent
for a couple of GB of self-downloads and **keeps their URLs**, which ``republish``
does not -- a republish mints new links and therefore needs the manifest pushed
again. Prefer keepalive; fall back to republish when something has actually died.

Anonymous uploads are worse still (~4 days), so always upload under an account:
set ``FF_ACCOUNT_ID`` or write it to ``dist/ff_account_id.txt``. Note that a
Bearer token alone is not enough -- see :mod:`ffhost` for why.
"""

import argparse
import json
import os
import shutil
import sys
import time
import zipfile

if __package__ in (None, ''):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))
    from tools.client_dist import accesskeys, build_client, ed25519_pure, ffhost
    from tools.client_dist import manifest as manifest_mod
else:
    from . import accesskeys, build_client, ed25519_pure, ffhost
    from . import manifest as manifest_mod

# Top-level paths belonging to each bucket. First match wins; anything
# unmatched falls into 'core'.
BUCKETS = (
    ('runtime', ('python/', 'bin/', 'panda3d/', 'direct/', 'pandac/',
                 'plugins/', 'panda_etc/', 'models/')),
    ('resources', ('resources/',)),
)
DEFAULT_BUCKET = 'core'

# How many previous versions get a direct patch. A player further behind than
# this falls back to fetching whole buckets, which the launcher already narrows
# to only the buckets holding files it actually needs.
DEFAULT_PATCH_HISTORY = 3


class PublishError(Exception):
    pass


def _changelog_entry(source):
    """One archive row, from a manifest body, a state record, or fresh input."""
    return {
        'version': str(source.get('version') or '?'),
        'released': source.get('released') or '',
        'changelog': (source.get('changelog') or '').strip(),
    }


def _changelog_sort_key(entry):
    """Oldest to newest. Undated entries sort first, which is where the ones
    recovered from an old release directory belong."""
    stamp = entry.get('released') or ''
    return (stamp, entry.get('version') or '')


# Characters that cannot appear in a Windows path component, plus the ones that
# would make a mess of a payload filename or a URL.
_BAD_VERSION_CHARS = set('<>:"/\\|?*\'`&;$' + ''.join(chr(c) for c in range(32)))


def clean_version(version):
    """Normalise a version string, refusing anything path-hostile.

    Trailing whitespace is the one that actually bit: an interactive prompt
    handed back ``"1.0.3 "``, Windows silently dropped the trailing space when
    creating ``dist/releases/1.0.3 /`` but kept it in the path we then tried to
    open, and the publish died *after* uploading five payloads. Stripping here
    fixes it for every caller -- the batch wrappers, the CLI and the tests --
    rather than in whichever one happened to introduce the space.
    """
    if version is None:
        return ''
    cleaned = str(version).strip()
    if not cleaned:
        return ''
    bad = sorted(set(cleaned) & _BAD_VERSION_CHARS)
    if bad:
        raise PublishError(
            'version %r contains characters that cannot be used in a file '
            'name or URL: %s' % (version, ' '.join(repr(c) for c in bad)))
    if cleaned != cleaned.rstrip('.'):
        # Windows also strips trailing dots from path components.
        raise PublishError('version %r cannot end with a dot' % version)
    return cleaned


def bucket_for(rel_path):
    for name, prefixes in BUCKETS:
        if rel_path.startswith(prefixes):
            return name
    return DEFAULT_BUCKET


def _human(size):
    size = float(size)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return '%.1f %s' % (size, unit)
        size /= 1024.0


_LAST_STEP = {}


def _progress(label, sent, total):
    """Carriage-return progress on a terminal, milestones in a redirected log.

    Redirected to a file, ``\\r`` does not overwrite -- it appends. A 462 MB
    upload would otherwise bury every line that matters under thousands of
    progress fragments.
    """
    if sys.stdout.isatty():
        if total:
            print('\r    %-30s %5.1f%%  %s / %s'
                  % (label[:30], 100.0 * sent / total, _human(sent),
                     _human(total)), end='', flush=True)
        else:
            print('\r    %-30s %s' % (label[:30], _human(sent)), end='',
                  flush=True)
        return
    step = int((100.0 * sent / total) // 10) if total else int(sent // (64 << 20))
    if _LAST_STEP.get(label) != step:
        _LAST_STEP[label] = step
        if total:
            print('    %-30s %5.1f%%  %s / %s'
                  % (label[:30], 100.0 * sent / total, _human(sent),
                     _human(total)), flush=True)
        else:
            print('    %-30s %s' % (label[:30], _human(sent)), flush=True)


class Transcript:
    """Duplicate stdout to a log file so a closed console loses nothing.

    A full publish runs for as long as your upstream needs -- possibly hours.
    If the window dies partway there is otherwise no record of which payloads
    made it up, which is exactly the position a lost console leaves you in.
    """

    def __init__(self, path):
        self.path = path
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self._fh = open(path, 'a', encoding='utf-8')
        self._stdout = sys.stdout

    def write(self, text):
        self._stdout.write(text)
        # Turn \r progress into newlines so the log stays readable.
        self._fh.write(text.replace('\r', '\n') if '\r' in text else text)

    def flush(self):
        self._stdout.flush()
        self._fh.flush()

    def isatty(self):
        return self._stdout.isatty()

    def close(self):
        try:
            self._fh.close()
        except OSError:
            pass


class Publisher:
    def __init__(self, root, dist_dir=None):
        self.root = os.path.abspath(root)
        self.dist = os.path.abspath(dist_dir or os.path.join(self.root, 'dist'))
        self.client_dir = os.path.join(self.dist, 'client')
        self.payload_dir = os.path.join(self.dist, 'payloads')
        self.release_dir = os.path.join(self.dist, 'releases')
        self.state_path = os.path.join(self.dist, 'state.json')
        self.seed_path = os.path.join(self.dist, 'signing_key.txt')
        self.pubkey_path = os.path.join(self.dist, 'launcher_pubkey.txt')
        self.keys_path = os.path.join(
            self.root, 'tools', 'client_dist', 'access_keys.json')
        self.ff_account_path = os.path.join(self.dist, 'ff_account_id.txt')
        # Written by the UberDOG's access key gate at login (see
        # otp/login/AccessKeyGateUD.py); read here so a key can be traced to a
        # player before revoking it. Lives under the server data folder because
        # it is runtime state, not build output.
        self.claims_path = os.path.join(self.root, 'data', 'key_claims.json')
        self.state = self._load_state()

    def ff_account_id(self):
        """The fuckingfast account id to upload under, or None for anonymous.

        Read from ``FF_ACCOUNT_ID`` or, failing that, ``dist/ff_account_id.txt``
        so it does not have to be re-set in every shell.

        This matters more than it looks: an anonymous upload came back with a
        4-day expiry, not the 15 days their help page advertises for free
        accounts. At 4 days, payloads die faster than you would plausibly
        republish them.
        """
        try:
            with open(self.ff_account_path, 'r', encoding='utf-8') as fh:
                saved = fh.read().strip() or None
        except OSError:
            saved = None
        # ffhost owns the precedence rules so every entry point agrees.
        return ffhost.resolve_account_id(saved)

    # ---- state -----------------------------------------------------------
    def _load_state(self):
        if os.path.exists(self.state_path):
            with open(self.state_path, 'r', encoding='utf-8') as fh:
                return json.load(fh)
        return {'version': None, 'index': {}, 'buckets': {}, 'releases': [],
                'pointer': {}}

    def save_state(self):
        os.makedirs(self.dist, exist_ok=True)
        tmp = self.state_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(self.state, fh, indent=2, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, self.state_path)

    # ---- keys ------------------------------------------------------------
    def init_keys(self, force=False):
        os.makedirs(self.dist, exist_ok=True)
        if os.path.exists(self.seed_path) and not force:
            raise PublishError(
                'a signing key already exists at %s. Generating a new one '
                'invalidates every launcher already in players\' hands -- pass '
                '--force only if that is what you want.' % self.seed_path)
        ed25519_pure.selftest()
        seed = ed25519_pure.generate_seed()
        public = ed25519_pure.publickey(seed)
        manifest_mod.save_seed(self.seed_path, seed)
        manifest_mod.save_public_key(self.pubkey_path, public)
        return seed, public

    def seed(self):
        if not os.path.exists(self.seed_path):
            raise PublishError(
                'no signing key at %s -- run `publish_update.py init` first'
                % self.seed_path)
        return manifest_mod.load_seed(self.seed_path)

    def keystore(self):
        return accesskeys.KeyStore(self.keys_path)

    def unpushed_keys(self):
        """Live keys that are not yet in the published manifest.

        A key is only real once its hash is inside the signed manifest players
        download; until then the launcher rejects it as "not valid for this
        server", which looks exactly like a revoked key from the player's side.

        Returns the list of such keys, or ``None`` if nothing is published yet.
        """
        manifest_path = os.path.join(self.dist, 'manifest.json')
        if not os.path.exists(manifest_path):
            return None
        try:
            with open(manifest_path, 'r', encoding='utf-8') as fh:
                published = json.load(fh)
        except (OSError, ValueError):
            return None
        access = published.get('access') or {}
        if not accesskeys.gate_active(access):
            return []
        return [key for key in self.keystore().live_keys()
                if not accesskeys.check_key(key, access)]

    # ---- packing ---------------------------------------------------------
    def _zip(self, name, paths, base_dir):
        """Zip ``paths`` (relative to ``base_dir``) into the payload dir."""
        os.makedirs(self.payload_dir, exist_ok=True)
        out = os.path.join(self.payload_dir, name)
        tmp = out + '.tmp'
        total = len(paths)
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED,
                             allowZip64=True, compresslevel=6) as zf:
            for i, rel in enumerate(paths, 1):
                zf.write(os.path.join(base_dir, rel.replace('/', os.sep)), rel)
                if i % 200 == 0 or i == total:
                    print('\r    packing %-24s %d/%d' % (name[:24], i, total),
                          end='', flush=True)
        os.replace(tmp, out)
        print()
        return out

    def _index_hash(self, index, paths):
        """Content hash of a subset of the index -- the bucket's identity."""
        subset = {p: index[p]['sha256'] for p in sorted(paths)}
        return manifest_mod.sha256_bytes(manifest_mod.canonical(subset))

    def _upload_payload(self, path, kind, bucket, note, dry_run):
        size = os.path.getsize(path)
        digest = manifest_mod.sha256_file(path)
        record = {
            'kind': kind,
            'bucket': bucket,
            'name': os.path.basename(path),
            'sha256': digest,
            'size': size,
            'uploaded': manifest_mod.utcnow(),
            'url': None,
            'page_url': None,
        }
        if dry_run:
            # file:// keeps the manifest usable for local end-to-end testing.
            record['url'] = 'file:///' + path.replace(os.sep, '/')
            record['page_url'] = record['url']
            record['resolver'] = 'direct'
            record['dry_run'] = True
            print('    (dry run) %s  %s' % (record['name'], _human(size)))
            return record

        print('    uploading %s (%s)' % (record['name'], _human(size)))
        result = ffhost.upload(path, name=record['name'], note=note,
                               account_id=self.ff_account_id(),
                               location_id=ffhost.resolve_location_id(),
                               progress=_progress)
        print()

        # The URL stored in the manifest is the PERMANENT landing page, not a
        # download URL. The real download URL lives on ts.fuckingfast.net with a
        # per-request signature that expires, so it cannot be baked in -- the
        # launcher resolves it at download time via fflink.
        record['page_url'] = result['page_url']
        record['url'] = result['page_url']
        record['file_id'] = result.get('file_id')
        record['resolver'] = 'fuckingfast'
        record['location_id'] = result.get('location_id')

        # The service hashes what it stored. Comparing it to ours catches a
        # corrupted upload now, rather than as a failed hash check on a
        # player's machine after a long download.
        server_hash = result.get('server_sha256')
        if server_hash and server_hash.lower() != digest.lower():
            raise PublishError(
                'upload of %s was corrupted: we sent sha256 %s but the host '
                'stored %s. Re-run publish.'
                % (record['name'], digest[:16], server_hash[:16]))
        record['server_sha256_verified'] = bool(server_hash)

        # Expiry handling, in order of how much we actually know:
        #
        #   * the service reported a date  -> use it verbatim
        #   * no date, upload is owned     -> record "none reported". Owned
        #     uploads come back with no expiry field at all, where anonymous
        #     ones carry one a few days out. That is better, but absence of a
        #     field is not a promise of permanence, so do not invent a date --
        #     `verify` remains the way to find out.
        #   * no date, anonymous           -> fall back to the published rules
        owned = bool(result.get('parent_id') or self.ff_account_id())
        if result.get('expiry'):
            record['expires'] = result['expiry']
            record['expiry_source'] = 'server'
        elif owned:
            record['expires'] = None
            record['expiry_source'] = 'none-reported'
        else:
            expiry, days = ffhost.estimated_expiry(record['uploaded'])
            record['expires'] = expiry
            record['expiry_days'] = days
            record['expiry_source'] = 'estimated'

        print('      page    : %s' % record['page_url'])
        print('      sha256  : %s' % ('verified against host'
                                      if server_hash else 'host did not report one'))
        if record['expiry_source'] == 'none-reported':
            print('      expires : no expiry reported (owned upload)')
        else:
            print('      expires : %s (%s)' % (record['expires'],
                                               record.get('expiry_source')))
        return record

    # ---- publish ---------------------------------------------------------
    def publish(self, version, changelog='', game_server=None,
                server_version=None, patch_history=DEFAULT_PATCH_HISTORY,
                dry_run=False, skip_build=False, strip_server_code=False,
                skip_runtime=False, access_gate=False, launcher_payload=None):
        # strip_server_code defaults False on purpose -- see the CLI help.
        version = clean_version(version)
        if not version:
            raise PublishError('a --version is required')
        changelog = (changelog or '').strip()
        if version == self.state.get('version'):
            raise PublishError(
                'version %s is already the published version; bump --version'
                % version)

        seed = self.seed()
        ed25519_pure.selftest()

        if not skip_build:
            build_client.build(
                self.root, self.client_dir, version, game_server,
                server_version, strip_server_code, None, skip_runtime)
        elif not os.path.isdir(self.client_dir):
            raise PublishError(
                '--skip-build was given but there is no staged client at %s'
                % self.client_dir)

        print('')
        print('Indexing staged client...')
        index = manifest_mod.index_tree(self.client_dir)
        for path, meta in index.items():
            meta['bucket'] = bucket_for(path)
        total_bytes = sum(m['size'] for m in index.values())
        print('  %d files, %s' % (len(index), _human(total_bytes)))

        previous = self.state.get('index') or {}
        changed, deleted = manifest_mod.diff_index(previous, index)
        if previous:
            print('  since %s: %d changed/added, %d deleted'
                  % (self.state.get('version'), len(changed), len(deleted)))

        by_bucket = {}
        for path, meta in index.items():
            by_bucket.setdefault(meta['bucket'], []).append(path)

        # ---- base payloads, reusing unchanged buckets --------------------
        print('')
        print('Base payloads:')
        base_payloads = []
        old_buckets = self.state.get('buckets') or {}
        new_buckets = {}
        for bucket in sorted(by_bucket):
            paths = sorted(by_bucket[bucket])
            digest = self._index_hash(index, paths)
            prior = old_buckets.get(bucket)
            prior_payload = (prior or {}).get('payload') or {}
            # A dry run records file:// URLs. Those must never be carried into a
            # real manifest -- a rehearsal would otherwise leave players with a
            # manifest pointing at paths on this machine.
            stale_dry_run = prior_payload.get('dry_run') and not dry_run
            if prior and prior.get('index_hash') == digest and \
                    prior_payload.get('url') and not stale_dry_run:
                payload = dict(prior_payload)
                payload['reused'] = True
                print('  %-10s unchanged -- reusing existing upload (%s)'
                      % (bucket, _human(payload['size'])))
            else:
                name = 'ttclient-%s-%s-%s.zip' % (version, bucket, digest[:8])
                archive = self._zip(name, paths, self.client_dir)
                payload = self._upload_payload(
                    archive, 'base', bucket,
                    'Toontown client %s (%s)' % (version, bucket), dry_run)
            payload['files'] = len(paths)
            payload['bucket'] = bucket
            base_payloads.append(payload)
            new_buckets[bucket] = {'index_hash': digest, 'payload': payload}

        # ---- patch payloads ---------------------------------------------
        print('')
        patches = []
        history = [r for r in (self.state.get('releases') or [])][-patch_history:]
        if changed and history:
            print('Patch payloads:')
            for release in reversed(history):
                from_version = release.get('version')
                from_index = release.get('index') or {}
                if not from_index or from_version == version:
                    continue
                patch_changed, patch_deleted = manifest_mod.diff_index(
                    from_index, index)
                if not patch_changed and not patch_deleted:
                    continue
                patch_bytes = sum(index[p]['size'] for p in patch_changed)
                # A patch that is most of a full install is not worth uploading.
                if patch_bytes > 0.6 * total_bytes:
                    print('  %s -> %s would be %s of a %s install; skipping '
                          '(players on it will fetch buckets instead)'
                          % (from_version, version, _human(patch_bytes),
                             _human(total_bytes)))
                    continue
                name = 'ttpatch-%s-to-%s.zip' % (from_version, version)
                archive = self._zip(name, patch_changed, self.client_dir)
                payload = self._upload_payload(
                    archive, 'patch', None,
                    'Toontown patch %s -> %s' % (from_version, version), dry_run)
                payload['from'] = from_version
                payload['files'] = len(patch_changed)
                payload['deletions'] = patch_deleted
                patches.append(payload)
        elif not history:
            print('Patch payloads: none (this is the first release)')
        else:
            print('Patch payloads: none (no files changed)')

        # ---- index document ---------------------------------------------
        print('')
        print('Index document:')
        index_doc = {
            'schema': manifest_mod.SCHEMA,
            'version': version,
            'files': index,
            'deletions': deleted,
        }
        os.makedirs(self.payload_dir, exist_ok=True)
        index_path = os.path.join(self.payload_dir,
                                  'ttindex-%s.json' % version)
        with open(index_path, 'w', encoding='utf-8') as fh:
            json.dump(index_doc, fh, separators=(',', ':'), sort_keys=True)
        index_payload = self._upload_payload(
            index_path, 'index', None,
            'Toontown client %s file index' % version, dry_run)

        # ---- access keys -------------------------------------------------
        # The download is open. Keys gate account creation instead, in the game,
        # where the server checks them -- so gating the download as well would
        # only mean handing the key out twice for one account, and a player who
        # loses it could not even reinstall.
        #
        # --access-gate puts the hash block back for a closed test where the
        # files themselves should not circulate.
        store = self.keystore()
        if access_gate:
            live = store.live_keys()
            access = accesskeys.build_access_block(live)
            print('')
            print('Access gate: DOWNLOAD LOCKED to %d live key(s)' % len(live))
            if not live:
                print('  WARNING: no keys issued, so nobody can patch or launch.')
                print('  Run `publish_update.py keygen` first, or drop')
                print('  --access-gate to publish an open download.')
        else:
            access = {}
            print('')
            print('Access gate: download is open; keys gate signup in-game.')

        # ---- release notes -----------------------------------------------
        released = manifest_mod.utcnow()
        history = self.record_changelog(version, changelog, released)
        history_path, history_hash = self.write_changelog_archive(history)
        print('')
        print('Release notes: %d in the archive, newest %d in the manifest'
              % (len(history), min(len(history), manifest_mod.CHANGELOG_RECENT)))
        print('  archive : %s' % history_path)

        # ---- manifest ----------------------------------------------------
        launch = {
            'module': 'toontown.launcher.QuickStartLauncher',
            'python': 'python/ppython.exe',
        }
        if game_server:
            launch['game_server'] = game_server
        body = {
            'schema': manifest_mod.SCHEMA,
            'version': version,
            'server_version': server_version or self._current_server_version(),
            'released': released,
            'changelog': changelog or '',
            # The newest few go in the manifest; the whole history is a sibling
            # document, hash-pinned here so the launcher can trust it.
            'changelogs': history[:manifest_mod.CHANGELOG_RECENT],
            'history': self.changelog_reference(history, history_hash),
            'min_launcher': manifest_mod.LAUNCHER_PROTOCOL,
            'launch': launch,
            # Carry the same bookkeeping as any other payload. Without the
            # expiry fields, `verify` and `keepalive` treated the index as
            # permanent and skipped it -- and an expired index is fatal: the
            # launcher cannot diff an install without it, so every player's
            # update breaks while the payloads themselves are still fine.
            'index': {
                'url': index_payload['url'],
                'page_url': index_payload.get('page_url'),
                'sha256': index_payload['sha256'],
                'size': index_payload['size'],
                'name': index_payload.get('name'),
                'kind': 'index',
                'resolver': index_payload.get('resolver'),
                'file_id': index_payload.get('file_id'),
                'expires': index_payload.get('expires'),
                'expiry_source': index_payload.get('expiry_source'),
            },
            'base': base_payloads,
            'patches': patches,
            'access': access,
            'stats': {
                'files': len(index),
                'bytes': total_bytes,
                'changed': len(changed),
                'deleted': len(deleted),
            },
        }
        if launcher_payload:
            body['launcher'] = launcher_payload

        signed = manifest_mod.sign_manifest(body, seed)
        release_path = os.path.join(self.release_dir, version)
        os.makedirs(release_path, exist_ok=True)
        manifest_path = os.path.join(release_path, 'manifest.json')
        with open(manifest_path, 'w', encoding='utf-8') as fh:
            json.dump(signed, fh, indent=2, sort_keys=True)
            fh.write('\n')
        current_path = os.path.join(self.dist, 'manifest.json')
        shutil.copyfile(manifest_path, current_path)

        # Verify what we just wrote with the public key a launcher would use.
        public = ed25519_pure.publickey(seed)
        manifest_mod.verify_manifest(json.loads(open(manifest_path).read()), public)

        # ---- record ------------------------------------------------------
        releases = self.state.get('releases') or []
        releases.append({
            'version': version,
            'released': body['released'],
            'index': index,
        })
        self.state.update({
            'version': version,
            'index': index,
            'buckets': new_buckets,
            'releases': releases[-(patch_history + 1):],
        })
        self.save_state()

        print('')
        print('=' * 68)
        print('Published %s' % version)
        print('  manifest : %s' % manifest_path)
        print('  size     : %d files, %s' % (len(index), _human(total_bytes)))
        print('  payloads : %d base (%d reused), %d patch'
              % (len(base_payloads),
                 sum(1 for p in base_payloads if p.get('reused')), len(patches)))
        if not dry_run:
            soonest = [p.get('expires') for p in base_payloads + patches
                       if p.get('expires')]
            if soonest:
                print('  expires  : ~%s unless downloaded %d+ times'
                      % (min(soonest), ffhost.FREE_DOWNLOADS_FOR_PERMANENT))
        print('')
        print('Next: push the manifest to its permanent home, e.g.')
        print('  python -m tools.client_dist.publish_update pointer --gist')
        print('=' * 68)
        return signed

    # ---- release notes ---------------------------------------------------
    # Kept in publisher state rather than derived at publish time, because the
    # point of the archive is that it reaches back to the first build -- further
    # back than `releases`, which is trimmed to what patching needs.
    def changelog_history(self):
        """Every release note, newest first, seeding from disk on first use."""
        recorded = self.state.get('changelog_history')
        if recorded is None:
            recorded = self._seed_changelog_history()
            self.state['changelog_history'] = recorded
        return list(recorded)

    def _seed_changelog_history(self):
        """Recover the history from manifests already written to dist/releases.

        Only runs once, on the first publish after this feature landed: without
        it the archive would start at "today" and every release before it would
        vanish from the launcher.
        """
        found = {}
        if os.path.isdir(self.release_dir):
            for name in sorted(os.listdir(self.release_dir)):
                path = os.path.join(self.release_dir, name, 'manifest.json')
                if not os.path.isfile(path):
                    continue
                try:
                    with open(path, 'r', encoding='utf-8') as fh:
                        old = json.load(fh)
                except (OSError, ValueError):
                    continue
                # An old manifest may already carry a list, if it was published
                # by a newer publisher than the directory suggests.
                for entry in (old.get('changelogs') or []):
                    if isinstance(entry, dict) and entry.get('version'):
                        found.setdefault(str(entry['version']),
                                         _changelog_entry(entry))
                if old.get('version'):
                    found.setdefault(str(old['version']), _changelog_entry(old))
        for release in (self.state.get('releases') or []):
            if release.get('version'):
                found.setdefault(str(release['version']),
                                 _changelog_entry(release))
        entries = sorted(found.values(), key=_changelog_sort_key, reverse=True)
        if entries:
            print('  recovered %d earlier release note(s) from dist/releases'
                  % len(entries))
        return entries

    def record_changelog(self, version, changelog, released):
        """Add (or correct) this version's notes and return the whole history."""
        history = [e for e in self.changelog_history()
                   if str(e.get('version')) != str(version)]
        history.append(_changelog_entry({'version': version,
                                         'released': released,
                                         'changelog': changelog}))
        history.sort(key=_changelog_sort_key, reverse=True)
        self.state['changelog_history'] = history
        return history

    def write_changelog_archive(self, history):
        """Write ``dist/changelog.json``. Returns ``(path, sha256)``."""
        document = {
            'schema': manifest_mod.SCHEMA,
            'generated': manifest_mod.utcnow(),
            'releases': history,
        }
        raw = json.dumps(document, indent=2, sort_keys=True).encode('utf-8')
        path = os.path.join(self.dist, manifest_mod.CHANGELOG_FILE)
        os.makedirs(self.dist, exist_ok=True)
        with open(path, 'wb') as fh:
            fh.write(raw)
        return path, manifest_mod.sha256_bytes(raw)

    def changelog_reference(self, history, digest):
        """The ``history`` block that goes in the signed manifest.

        ``url`` is only set once ``pointer`` has told us where the archive ends
        up.  Until then it is omitted on purpose: the launcher falls back to the
        manifest's sibling, which is exactly where both files are published, so
        a first release works with no URL at all.
        """
        reference = {'sha256': digest, 'entries': len(history),
                     'name': manifest_mod.CHANGELOG_FILE}
        url = (self.state.get('pointer') or {}).get('changelog_url')
        if url:
            reference['url'] = url
        return reference

    def _current_server_version(self):
        """Read server-version out of the dev Configrc so both sides agree."""
        path = os.path.join(self.root, 'etc', 'Configrc.prc')
        try:
            with open(path, 'r', encoding='utf-8', errors='replace') as fh:
                for line in fh:
                    parts = line.split()
                    if len(parts) >= 2 and parts[0] == 'server-version':
                        return parts[1]
        except OSError:
            pass
        return None

    # ---- republish (expired links) --------------------------------------
    def republish(self, dry_run=False):
        """Re-upload dead payloads and re-sign the manifest. No rebuild.

        This is the routine maintenance command: free-account files expire, and
        when they do the fix is new URLs for the same bytes, not a new version.
        """
        manifest_path = os.path.join(self.dist, 'manifest.json')
        if not os.path.exists(manifest_path):
            raise PublishError('no published manifest at %s' % manifest_path)
        with open(manifest_path, 'r', encoding='utf-8') as fh:
            signed = json.load(fh)
        body = {k: v for k, v in signed.items() if k != 'signature'}

        replaced = 0
        groups = [('base', body.get('base') or []),
                  ('patches', body.get('patches') or [])]
        singles = [('index', body.get('index'))]

        def refresh(record, name):
            nonlocal replaced
            url = record.get('url')
            if url and not url.startswith('file://'):
                status = ffhost.check_url(url)
                if status['ok']:
                    print('  %-40s alive' % name[:40])
                    return record
                print('  %-40s DEAD (%s)' % (name[:40], status['reason']))
            local = os.path.join(self.payload_dir, record.get('name') or '')
            if not os.path.isfile(local):
                raise PublishError(
                    'payload %s is dead and the local copy is gone (%s). '
                    'Re-run `publish` with a new --version to rebuild it.'
                    % (name, local))
            fresh = self._upload_payload(
                local, record.get('kind', 'base'), record.get('bucket'),
                'Toontown %s re-upload' % name, dry_run)
            for field in ('url', 'page_url', 'uploaded', 'expires',
                          'expiry_days', 'file_id'):
                if field in fresh:
                    record[field] = fresh[field]
            record.pop('reused', None)
            replaced += 1
            return record

        print('Checking published payloads...')
        for key, records in groups:
            for record in records:
                refresh(record, record.get('name') or key)
        for key, record in singles:
            if record:
                # The index document has no 'name'; derive it.
                record.setdefault('name', 'ttindex-%s.json' % body['version'])
                refresh(record, record['name'])

        # Rebuild the access gate from the current key store. Issuing or
        # revoking a key must not require a version bump and a re-upload -- the
        # keys live inside the signed manifest, so re-signing is all it takes.
        access_changed = False
        old_access = body.get('access') or {}
        if accesskeys.gate_active(old_access):
            live = self.keystore().live_keys()
            # Compare the key *set*, not the hashes: build_access_block picks a
            # fresh salt every call, so hashes always differ even when nothing
            # has changed.
            same = (len(old_access.get('keys') or []) == len(live) and
                    all(accesskeys.check_key(key, old_access) for key in live))
            if not same:
                body['access'] = accesskeys.build_access_block(live)
                access_changed = True
                print('')
                print('Access keys changed: %d live key(s) now in the manifest.'
                      % len(live))

        if not replaced and not access_changed:
            print('')
            print('All payloads alive and the key list is unchanged; '
                  'nothing to do.')
            return signed

        body['released'] = manifest_mod.utcnow()
        signed = manifest_mod.sign_manifest(body, self.seed())
        with open(manifest_path, 'w', encoding='utf-8') as fh:
            json.dump(signed, fh, indent=2, sort_keys=True)
            fh.write('\n')
        release_copy = os.path.join(self.release_dir, body['version'],
                                    'manifest.json')
        if os.path.isdir(os.path.dirname(release_copy)):
            shutil.copyfile(manifest_path, release_copy)
        # Keep the recorded bucket payloads in step so the next publish reuses
        # the fresh URLs rather than the dead ones.
        for payload in body.get('base') or []:
            bucket = payload.get('bucket')
            if bucket and bucket in (self.state.get('buckets') or {}):
                self.state['buckets'][bucket]['payload'] = payload
        self.save_state()
        print('')
        if replaced:
            print('Re-uploaded %d payload(s) and re-signed %s'
                  % (replaced, manifest_path))
        else:
            print('Re-signed %s with the updated key list.' % manifest_path)
        print('Now push the manifest again:  publish_update.py pointer --gist')
        return signed

    def verify(self):
        """Report liveness of every URL in the current manifest."""
        manifest_path = os.path.join(self.dist, 'manifest.json')
        if not os.path.exists(manifest_path):
            raise PublishError('no published manifest at %s' % manifest_path)
        with open(manifest_path, 'r', encoding='utf-8') as fh:
            signed = json.load(fh)
        public = manifest_mod.load_public_key(self.pubkey_path)
        body = manifest_mod.verify_manifest(signed, public)
        print('Manifest signature: OK (version %s)' % body['version'])

        records = list(body.get('base') or []) + list(body.get('patches') or [])
        if body.get('index'):
            records.append(dict(body['index'], name='index'))
        if body.get('launcher'):
            records.append(dict(body['launcher'], name='launcher'))
        dead = 0
        for record in records:
            url = record.get('url') or ''
            label = record.get('name') or record.get('bucket') or url[:40]
            if url.startswith('file://'):
                print('  %-38s (local dry-run payload)' % label[:38])
                continue
            status = ffhost.check_url(url)
            if status['ok']:
                print('  %-38s alive' % label[:38])
            else:
                dead += 1
                print('  %-38s DEAD -- %s' % (label[:38], status['reason']))
        print('')
        if dead:
            print('%d dead payload(s). Fix with:' % dead)
            print('  python -m tools.client_dist.publish_update republish')
        else:
            print('All payloads alive.')
        return dead

    def keepalive(self, times=None, only_expiring=True):
        """Download payloads to push their expiry out, or make them permanent.

        Free accounts include a permanent-storage allowance (~500 MB observed);
        uploads inside it have no expiry and need nothing done.  Anything past it
        starts on 8 days, gains 2 per download, and becomes permanent at 30+
        downloads in 60 days.  So ``--times 30`` on just the expiring payloads is
        a one-off way to make them stick, and it is far cheaper than it sounds
        because the biggest bucket is usually the permanent one.

        ``only_expiring`` keeps this from re-downloading the ~500 MB of payloads
        that already never expire, which would otherwise dominate the transfer
        for no benefit.
        """
        manifest_path = os.path.join(self.dist, 'manifest.json')
        with open(manifest_path, 'r', encoding='utf-8') as fh:
            body = json.load(fh)
        times = 0 if times == 0 else (times or 1)
        records = list(body.get('base') or []) + list(body.get('patches') or [])
        if body.get('index'):
            records.append(dict(body['index'], name='index'))

        targets, skipped = [], []
        for record in records:
            url = record.get('url') or ''
            if url.startswith('file://'):
                continue
            if only_expiring and not record.get('expires'):
                skipped.append(record)
            else:
                targets.append(record)

        if skipped:
            print('Skipping %d payload(s) with no expiry (%s):'
                  % (len(skipped), _human(sum(r.get('size', 0) for r in skipped))))
            for record in skipped:
                print('  %-38s no expiry, nothing to do'
                      % (record.get('name') or record.get('bucket') or '?')[:38])
            print('  Pass --all to refresh these anyway.')
            print('')
        if not targets:
            print('Nothing needs keeping alive.')
            return

        total = sum(r.get('size', 0) for r in targets) * times
        print('%d payload(s) x%d = %s of transfer'
              % (len(targets), times, _human(total)))
        if times == 0:
            print('')
            print('--times 0: plan only, nothing downloaded.')
            return
        print('')
        for record in targets:
            label = record.get('name') or record.get('bucket') or 'payload'
            print('  %s x%d (%s)' % (label, times, _human(record.get('size', 0))))
            results = ffhost.keepalive(record['url'], times=times,
                                      progress=_progress)
            print()
            failed = [r for r in results if not r['ok']]
            if failed:
                print('    %d/%d failed: %s' % (len(failed), len(results),
                                                failed[0]['reason']))
            else:
                print('    %d/%d downloads completed' % (len(results), len(results)))

    # ---- pointer ---------------------------------------------------------
    def pointer(self, gist=None, target_dir=None, show=False):
        """Put the signed manifest at the stable URL the launcher polls.

        fuckingfast cannot host this: every upload there is a new immutable link
        and files expire, but the launcher needs one URL that is valid forever.
        A GitHub gist is the cheapest permanent option and holds no game assets
        -- just hashes and links -- so it is not interesting to a takedown.
        """
        manifest_path = os.path.join(self.dist, 'manifest.json')
        if not os.path.exists(manifest_path):
            raise PublishError('no published manifest at %s' % manifest_path)

        # The release-note archive travels with the manifest, always: the
        # launcher looks for it as the manifest's sibling when the signed
        # manifest carries no explicit URL.
        archive_path = os.path.join(self.dist, manifest_mod.CHANGELOG_FILE)
        has_archive = os.path.isfile(archive_path)

        if target_dir:
            os.makedirs(target_dir, exist_ok=True)
            dst = os.path.join(target_dir, 'manifest.json')
            shutil.copyfile(manifest_path, dst)
            if has_archive:
                shutil.copyfile(archive_path,
                                os.path.join(target_dir,
                                             manifest_mod.CHANGELOG_FILE))
            print('Copied manifest%s to %s'
                  % (' and release notes' if has_archive else '', target_dir))
            print('Serve that directory over HTTPS and point the launcher at')
            print('  <your-host>/manifest.json')
            return dst

        if gist:
            import subprocess
            recorded = (self.state.get('pointer') or {}).get('gist_id')
            gist_id = None if gist == 'new' else (gist if gist is not True
                                                 else recorded)
            def run_gh(cmd, stdin=None):
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True,
                                            input=stdin)
                except FileNotFoundError:
                    raise PublishError(
                        'the GitHub CLI (gh) was not found on PATH; install it '
                        'or use --dir to publish the manifest yourself')
                if result.returncode != 0:
                    raise PublishError('gh failed: %s'
                                       % (result.stderr or '').strip())
                return (result.stdout or '') + (result.stderr or '')

            # Every file goes up in ONE request. `gh gist edit` can only carry
            # one file per call, and two calls back to back race each other:
            # each is a commit into the gist's git repo, and the second used to
            # land while the first was still being written, which GitHub
            # rejects with "409 Gist cannot be updated". A single PATCH is a
            # single commit, so there is nothing left to race.
            files = [manifest_path] + ([archive_path] if has_archive else [])

            if gist_id:
                print('Updating gist %s (%s)...'
                      % (gist_id, ', '.join(os.path.basename(p)
                                            for p in files)))
                payload = {'files': {}}
                for path in files:
                    with open(path, 'r', encoding='utf-8') as fh:
                        payload['files'][os.path.basename(path)] = \
                            {'content': fh.read()}
                output = run_gh(['gh', 'api', '-X', 'PATCH',
                                 '/gists/%s' % gist_id, '--input', '-'],
                                stdin=json.dumps(payload))
            else:
                print('Creating a new public gist...')
                output = run_gh(['gh', 'gist', 'create'] + files + ['--public',
                                '-d', 'Toontown client update manifest'])
            if not gist_id:
                for token in output.split():
                    if 'gist.github.com/' in token:
                        gist_id = token.rstrip('/').split('/')[-1]
                        break
                if not gist_id:
                    raise PublishError(
                        'could not determine the new gist id from gh output: %s'
                        % output.strip())
                self.state.setdefault('pointer', {})['gist_id'] = gist_id
                self.save_state()

            if has_archive:
                archive_url = self._gist_raw_url(gist_id,
                                                 manifest_mod.CHANGELOG_FILE)
                # Recorded so the *next* publish can name it outright. This one
                # is already signed, and the launcher finds it as the manifest's
                # sibling anyway -- which is what makes the first publish work.
                self.state.setdefault('pointer', {})['changelog_url'] = \
                    archive_url
                self.save_state()

            raw = self._gist_raw_url(gist_id)
            print('')
            print('Manifest URL (put this in the launcher config):')
            print('  %s' % raw)
            print('')
            print('Note: raw gist URLs are CDN-cached for a few minutes, so a')
            print('fresh publish can take that long to reach players.')
            return raw

        if show:
            recorded = (self.state.get('pointer') or {}).get('gist_id')
            if recorded:
                print(self._gist_raw_url(recorded))
                return self._gist_raw_url(recorded)
            print('No pointer recorded yet.')
            return None

        raise PublishError('choose --gist, --dir <path>, or --show')

    def _gist_raw_url(self, gist_id, filename='manifest.json'):
        import subprocess
        user = ''
        try:
            result = subprocess.run(['gh', 'api', 'user', '-q', '.login'],
                                    capture_output=True, text=True)
            user = (result.stdout or '').strip()
        except FileNotFoundError:
            pass
        if user:
            return ('https://gist.githubusercontent.com/%s/%s/raw/%s'
                    % (user, gist_id, filename))
        return ('https://gist.githubusercontent.com/%s/raw/%s'
                % (gist_id, filename))


# ---- CLI ----------------------------------------------------------------
def main(argv=None):
    parser = argparse.ArgumentParser(
        description='Build, sign and publish Toontown client updates.')
    parser.add_argument('--root', default=os.getcwd(),
                        help='repository root (default: cwd)')
    parser.add_argument('--dist', default=None,
                        help='output/state directory (default: <root>/dist)')
    sub = parser.add_subparsers(dest='command', required=True)

    sub.add_parser('init', help='generate the manifest signing key').add_argument(
        '--force', action='store_true',
        help='overwrite an existing key (invalidates shipped launchers)')

    pub = sub.add_parser('publish', help='build, pack, upload, sign')
    pub.add_argument('--version', required=True)
    pub.add_argument('--changelog', default='')
    pub.add_argument('--game-server', default=None,
                     help='host:port players connect to')
    pub.add_argument('--server-version', default=None,
                     help="must match astron's ClientAgent version")
    pub.add_argument('--patch-history', type=int, default=DEFAULT_PATCH_HISTORY)
    pub.add_argument('--dry-run', action='store_true',
                     help='pack locally, do not upload (uses file:// URLs)')
    pub.add_argument('--skip-build', action='store_true',
                     help='reuse the existing dist/client staging tree')
    pub.add_argument('--strip-server-code', action='store_true',
                     help='try to remove AI/UberDOG/bot modules. OFF by default: '
                          'client modules import AI ones at module level (see '
                          'SellbotBossGlobals, PetBrain, GolfHoleBase), so the '
                          'restore cascade drags most of the server back in '
                          'anyway. The build fails rather than ship a client '
                          'that cannot start.')
    pub.add_argument('--skip-runtime', action='store_true',
                     help='do not bundle Panda3D (testing only)')
    pub.add_argument('--access-gate', action='store_true',
                     help='also lock the DOWNLOAD to a live access key. Keys '
                          'gate account creation in-game either way; use this '
                          'only for a closed test where the files themselves '
                          'should not circulate.')

    keygen = sub.add_parser('keygen', help='issue one or more access keys')
    keygen.add_argument('--label', default=None,
                        help="optional name. With one, re-running returns the "
                             "same key instead of a duplicate")
    keygen.add_argument('--count', type=int, default=1,
                        help='how many unlabelled keys to mint')
    keygen.add_argument('--note', default='')

    revoke = sub.add_parser('revoke', help='revoke an access key')
    revoke.add_argument('key_or_label')

    keylist = sub.add_parser('keys', help='list issued access keys')
    keylist.add_argument('--all', action='store_true',
                         help='include revoked keys')
    sub.add_parser('verify', help='check that published links still work')
    sub.add_parser('republish', help='re-upload dead payloads, re-sign')

    alive = sub.add_parser(
        'keepalive',
        help='download expiring payloads to delay expiry (30x makes permanent)')
    alive.add_argument('--times', type=int, default=1)
    alive.add_argument('--all', action='store_true',
                       help='include payloads that have no expiry (usually waste)')

    point = sub.add_parser('pointer', help='publish the manifest to a stable URL')
    point.add_argument('--gist', nargs='?', const=True, default=None,
                       help='create/update a GitHub gist (needs gh)')
    point.add_argument('--dir', dest='target_dir', default=None,
                       help='copy the manifest into a directory you serve')
    point.add_argument('--show', action='store_true', help='print the current URL')

    args = parser.parse_args(argv)
    publisher = Publisher(args.root, args.dist)

    # Long-running, network-bound commands get a transcript. A publish can run
    # for hours and the console may not survive it.
    transcript = None
    if args.command in ('publish', 'republish', 'keepalive', 'verify'):
        log_path = os.path.join(args.root, 'logs', 'client_dist',
                                '%s.log' % args.command)
        try:
            transcript = Transcript(log_path)
            sys.stdout = transcript
            print('')
            print('=== %s %s ==='
                  % (args.command, time.strftime('%Y-%m-%d %H:%M:%S')))
            print('(this output is also being written to %s)' % log_path)
        except OSError:
            transcript = None

    try:
        if args.command == 'init':
            seed, public = publisher.init_keys(args.force)
            import base64
            print('Signing key written to %s' % publisher.seed_path)
            print('Public key  written to %s' % publisher.pubkey_path)
            print('')
            print('Public key (embed this in the launcher):')
            print('  %s' % base64.b64encode(public).decode('ascii'))
            print('')
            print('Keep signing_key.txt private and never copy it into the')
            print('client tree. Losing it means every shipped launcher stops')
            print('accepting updates, so back it up somewhere safe.')
            return 0

        if args.command == 'keygen':
            store = publisher.keystore()
            if args.label:
                entries = [store.issue(args.label, args.note)]
            else:
                entries = store.issue_many(args.count, args.note)
            store.save()
            for entry in entries:
                if entry['label']:
                    print('%-22s  %s' % (entry['key'], entry['label']))
                else:
                    print(entry['key'])
            print('')
            print('%d key(s) issued and live now -- the server re-reads this '
                  'file' % len(entries))
            print('whenever it changes, so there is nothing to push.')
            print('Hand one to each player; they type it into Access Key on the')
            print('game\'s Create Account screen.')
            return 0

        if args.command == 'revoke':
            store = publisher.keystore()
            changed = store.revoke(args.key_or_label)
            store.save()
            if not changed:
                print('No live key matched %r' % args.key_or_label)
                return 1
            for entry in changed:
                print('Revoked %s (%s)' % (entry['key'], entry['label']))
            print('')
            print('Live immediately. The account created with this key is now')
            print('locked out, and the key cannot create another one.')
            return 0

        if args.command == 'keys':
            store = publisher.keystore()
            if not store.entries:
                print('No keys issued yet.')
                return 0
            claims = accesskeys.ClaimLog(publisher.claims_path)
            show_revoked = getattr(args, 'all', False)

            rows = [e for e in store.entries
                    if show_revoked or not e.get('revoked')]
            if not rows:
                print('No live keys. Use --all to include revoked ones.')
                return 0

            print('  %-22s %-9s %-20s %s'
                  % ('KEY', 'STATUS', 'CLAIMED BY', 'ISSUED'))
            print('  %s' % ('-' * 66))
            claimed = 0
            for entry in rows:
                status = 'revoked' if entry.get('revoked') else 'live'
                names = claims.usernames_for(entry['key'])
                if names:
                    claimed += 1
                who = ', '.join(names) if names else \
                    (entry.get('label') or '-- unclaimed --')
                print('  %-22s %-9s %-20s %s'
                      % (entry['key'], status, who[:20],
                         (entry.get('issued') or '')[:10]))
            print('')
            print('  %d key(s) shown, %d claimed.' % (len(rows), claimed))

            # Keys are read straight off this file by the running server, so
            # they are live the moment they are minted. The only case that still
            # needs a push is a release published with --access-gate, where the
            # key list is also baked into the signed manifest to lock the
            # download -- pending is [] for a normal open release.
            pending = publisher.unpushed_keys()
            if pending:
                print('')
                print('  ** this release also locks the DOWNLOAD by key, and '
                      '%d key(s)' % len(pending))
                print('     are not in the published manifest yet **')
                for key in pending[:6]:
                    print('       %s' % key)
                if len(pending) > 6:
                    print('       ... and %d more' % (len(pending) - 6))
                print('  Those players cannot download until you push:')
                print('       manage_keys.bat push')
            if not claims.claims:
                print('')
                print('  Nothing claimed yet. A key fills in here when somebody')
                print('  spends it on the Create Account screen; from then on')
                print('  that account owns it, and revoking the key locks the')
                print('  account out.')
            return 0

        if args.command == 'publish':
            publisher.publish(
                args.version, args.changelog, args.game_server,
                args.server_version, args.patch_history, args.dry_run,
                args.skip_build, args.strip_server_code,
                args.skip_runtime, args.access_gate)
            return 0

        if args.command == 'verify':
            return 1 if publisher.verify() else 0

        if args.command == 'republish':
            publisher.republish()
            return 0

        if args.command == 'keepalive':
            publisher.keepalive(args.times, only_expiring=not args.all)
            return 0

        if args.command == 'pointer':
            publisher.pointer(args.gist, args.target_dir, args.show)
            return 0

    except (PublishError, manifest_mod.ManifestError, ffhost.FFHostError,
            build_client.BuildError) as exc:
        print('')
        print('ERROR: %s' % exc)
        # Only echo when stdout is the transcript: otherwise the console gets
        # the same failure printed twice and it reads as two failures.
        if transcript is not None:
            print('ERROR: %s' % exc, file=sys.__stderr__)
        return 1
    finally:
        if transcript is not None:
            sys.stdout = transcript._stdout
            transcript.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
