"""The update engine: fetch, verify, download, apply, launch.

No UI in here on purpose -- :mod:`ttlauncher.ui` drives this from a worker
thread, and ``tools/test_client_updater.py`` drives it headlessly against
``file://`` payloads.

The order of operations matters and is deliberate:

1.  Fetch the manifest and **verify its Ed25519 signature before reading any
    other field**.  Download URLs come out of this document, so an unsigned
    manifest is somebody else choosing what code to run on a player's machine.
2.  Only if the installed version differs, fetch the file index and work out the
    minimum that needs downloading.
3.  Download to a staging area, verify each archive's SHA-256, then apply.

``check_access`` below is no longer part of that sequence.  Downloading is open
now; the access key gates *account creation*, inside the game, where the server
can see it.  The method stays because manifests published by an older
``publish_update`` still carry the hash block, and a launcher that can still
read one is a launcher that can be pointed at an old release without blowing
up.

Downloads resume.  A first install is over a gigabyte from a free file host, and
without resume a dropped connection at 90% means starting again.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import changelog as changelog_mod
from .shared import accesskeys
from .shared import fflink
from .shared import manifest as manifest_mod

USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

_BLOCK = 512 * 1024
STAGING_DIR = '.ttupdate'
INSTALLED_FILE = 'installed.json'
SETTINGS_FILE = 'launcher_settings.json'


class UpdateError(Exception):
    """Anything that stops the update, with a message fit to show a player."""


class AccessDenied(UpdateError):
    """The access key is missing, malformed, or has been revoked."""


class Plan:
    """What needs to happen to reach the published version."""

    def __init__(self):
        self.up_to_date = False
        self.version = None
        self.payloads = []      # archives to download, in order
        self.needed = {}        # path -> {sha256, size}
        self.deletions = []
        self.reason = ''

    @property
    def download_bytes(self):
        return sum(p.get('size', 0) for p in self.payloads)

    def __repr__(self):
        return '<Plan %s %s payloads=%d needed=%d>' % (
            self.version, 'current' if self.up_to_date else 'update',
            len(self.payloads), len(self.needed))


def _request(url, extra_headers=None):
    headers = {'User-Agent': USER_AGENT, 'Accept': '*/*'}
    if extra_headers:
        headers.update(extra_headers)
    return urllib.request.Request(url, headers=headers)


def http_get(url, timeout=45, retries=3):
    """GET a small document, with retries. Returns bytes."""
    last = None
    for attempt in range(retries):
        if attempt:
            time.sleep(1.5 * attempt)
        try:
            with urllib.request.urlopen(_request(url), timeout=timeout) as resp:
                return resp.read()
        except (urllib.error.HTTPError, urllib.error.URLError, OSError) as exc:
            last = exc
    raise UpdateError('could not fetch %s (%s)' % (url, last))


def _local_path_from_url(url):
    """``file:///C:/x/y.zip`` -> a real path, so tests can use local payloads."""
    parsed = urllib.parse.urlparse(url)
    path = urllib.parse.unquote(parsed.path)
    if os.name == 'nt' and path.startswith('/') and len(path) > 2 and \
            path[2] == ':':
        path = path[1:]
    return path


def download(url, dest, expected_sha256=None, expected_size=None,
             progress=None, label='', timeout=120):
    """Download ``url`` to ``dest``, resuming a partial file if one exists.

    Verifies SHA-256 when given.  A mismatch deletes the file and raises, rather
    than leaving a corrupt archive to be extracted over a working install.
    """
    if url.startswith('file://'):
        source = _local_path_from_url(url)
        if not os.path.isfile(source):
            raise UpdateError('local payload is missing: %s' % source)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(source, dest)
    else:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        existing = os.path.getsize(dest) if os.path.exists(dest) else 0
        if expected_size and existing == expected_size:
            pass  # already fully here; fall through to hash verification
        else:
            if expected_size and existing > expected_size:
                # Longer than it should be: it is not a prefix of the payload.
                os.unlink(dest)
                existing = 0
            headers = {}
            mode = 'wb'
            if existing:
                headers['Range'] = 'bytes=%d-' % existing
            attempt = 0
            while True:
                attempt += 1
                try:
                    # A fuckingfast landing page has to be resolved into a
                    # signed URL, and that signature is minted per request and
                    # expires -- so every attempt, including every resume,
                    # re-resolves rather than reusing the previous one.
                    if fflink.is_page_url(url):
                        resp, _resolved = fflink.open_stream(
                            url, range_start=existing, timeout=timeout)
                    else:
                        resp = urllib.request.urlopen(_request(url, headers),
                                                      timeout=timeout)
                    with resp:
                        if existing and resp.status == 206:
                            mode = 'ab'
                        elif existing:
                            # Server ignored the Range header; start over.
                            existing = 0
                            mode = 'wb'
                        total = expected_size
                        if not total:
                            length = resp.headers.get('Content-Length')
                            total = (int(length) + existing) if length else None
                        done = existing
                        with open(dest, mode) as fh:
                            while True:
                                block = resp.read(_BLOCK)
                                if not block:
                                    break
                                fh.write(block)
                                done += len(block)
                                if progress:
                                    progress(label, done, total)
                    break
                except fflink.LinkError as exc:
                    # The link itself is gone or the flow changed. Retrying will
                    # not help, and the message already says what to do.
                    raise UpdateError(
                        'cannot download %s: %s' % (label or url, exc))
                except (urllib.error.HTTPError, urllib.error.URLError,
                        OSError) as exc:
                    if attempt >= 3:
                        raise UpdateError('download of %s failed: %s'
                                          % (label or url, exc))
                    time.sleep(2.0 * attempt)
                    existing = os.path.getsize(dest) if os.path.exists(dest) else 0
                    headers = {'Range': 'bytes=%d-' % existing} if existing else {}
                    mode = 'ab' if existing else 'wb'

    if expected_sha256:
        actual = manifest_mod.sha256_file(dest)
        if actual != expected_sha256:
            try:
                os.unlink(dest)
            except OSError:
                pass
            raise UpdateError(
                'downloaded file %s is corrupt (expected %s, got %s). It has '
                'been deleted; try again.'
                % (label or os.path.basename(dest), expected_sha256[:12],
                   actual[:12]))
    return dest


class Updater:
    def __init__(self, install_dir, manifest_urls, public_key, log=None):
        self.install_dir = os.path.abspath(install_dir)
        self.manifest_urls = list(manifest_urls)
        self.public_key = public_key
        self.log = log or (lambda message: None)
        self.staging = os.path.join(self.install_dir, STAGING_DIR)
        # Which URL the manifest actually came from. The changelog archive is
        # published as its sibling, so a launcher pointed at a mirror reads that
        # mirror's archive rather than the baked-in one.
        self.manifest_source = None

    # ---- local state ----------------------------------------------------
    @property
    def installed_path(self):
        return os.path.join(self.install_dir, INSTALLED_FILE)

    @property
    def settings_path(self):
        return os.path.join(self.install_dir, SETTINGS_FILE)

    def load_installed(self):
        try:
            with open(self.installed_path, 'r', encoding='utf-8') as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {'version': None, 'files': {}}

    def save_installed(self, state):
        os.makedirs(self.install_dir, exist_ok=True)
        tmp = self.installed_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(state, fh, separators=(',', ':'), sort_keys=True)
        os.replace(tmp, self.installed_path)

    def load_settings(self):
        try:
            with open(self.settings_path, 'r', encoding='utf-8') as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return {}

    def save_settings(self, settings):
        os.makedirs(self.install_dir, exist_ok=True)
        tmp = self.settings_path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(settings, fh, indent=2, sort_keys=True)
        os.replace(tmp, self.settings_path)

    # ---- manifest -------------------------------------------------------
    def fetch_manifest(self):
        """Fetch and verify the manifest, trying each configured URL."""
        errors = []
        for url in self.manifest_urls:
            try:
                raw = http_get(url)
            except UpdateError as exc:
                errors.append(str(exc))
                continue
            try:
                document = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeDecodeError) as exc:
                errors.append('%s returned something that is not JSON (%s)'
                              % (url, exc))
                continue
            # Signature first: nothing below this line trusts the document.
            body = manifest_mod.verify_manifest(document, self.public_key)
            self.manifest_source = url
            self.log('Manifest %s verified (from %s)' % (body['version'], url))
            return body
        raise UpdateError(
            'could not reach the update server.\n\n%s' % '\n'.join(errors))

    def fetch_changelog_history(self, body):
        """Every release note ever published, newest first.

        The archive is untrusted bytes off the internet like anything else, so
        it is checked against the SHA-256 the signed manifest pins it to before
        a single line of it is shown.
        """
        reference = body.get('history') or {}
        expected = reference.get('sha256')
        url = changelog_mod.history_url(body, self.manifest_source)
        if not url:
            raise UpdateError('this server does not publish a release archive.')
        if url.startswith('file://'):
            path = _local_path_from_url(url)
            if not os.path.isfile(path):
                raise UpdateError('the release archive is missing: %s' % path)
            with open(path, 'rb') as fh:
                raw = fh.read()
        elif fflink.is_page_url(url):
            response, _resolved = fflink.open_stream(url, timeout=60)
            with response:
                raw = response.read()
        else:
            raw = http_get(url, timeout=60)
        if expected and manifest_mod.sha256_bytes(raw) != expected:
            raise UpdateError(
                'the release archive does not match the hash in the signed '
                'manifest -- refusing to show it.')
        try:
            return changelog_mod.parse_history(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise UpdateError('the release archive is unreadable (%s)' % exc)

    def check_access(self, body, key):
        access = body.get('access') or {}
        if not accesskeys.gate_active(access):
            return True
        if not key:
            raise AccessDenied('This client needs an access key.')
        if not accesskeys.check_key(key, access):
            raise AccessDenied(
                'That access key is not valid for this server. If it used to '
                'work, it may have been revoked.')
        return True

    def fetch_index(self, body):
        reference = body.get('index') or {}
        url = reference.get('url')
        if not url:
            raise UpdateError('the manifest has no file index')
        if url.startswith('file://'):
            with open(_local_path_from_url(url), 'rb') as fh:
                raw = fh.read()
        elif fflink.is_page_url(url):
            response, _resolved = fflink.open_stream(url, timeout=90)
            with response:
                raw = response.read()
        else:
            raw = http_get(url, timeout=90)
        digest = manifest_mod.sha256_bytes(raw)
        if reference.get('sha256') and digest != reference['sha256']:
            raise UpdateError(
                'the file index does not match the hash in the signed '
                'manifest -- refusing to use it.')
        return json.loads(raw.decode('utf-8'))

    # ---- planning -------------------------------------------------------
    def plan(self, body, index=None, repair=False):
        """Work out the smallest set of archives that gets us to ``body``."""
        plan = Plan()
        plan.version = body['version']
        installed = self.load_installed()

        if installed.get('version') == body['version'] and not repair:
            plan.up_to_date = True
            plan.reason = 'already on %s' % body['version']
            return plan

        if index is None:
            index = self.fetch_index(body)
        files = index.get('files') or {}
        plan.deletions = index.get('deletions') or []

        # Compare against what is actually on disk. Trusting installed.json
        # alone would miss a half-applied update or a file a player deleted.
        known = installed.get('files') or {}
        for path, meta in files.items():
            full = os.path.join(self.install_dir, path.replace('/', os.sep))
            if repair:
                current = manifest_mod.sha256_file(full) \
                    if os.path.isfile(full) else None
            else:
                if not os.path.isfile(full):
                    current = None
                elif known.get(path) == meta['sha256'] and \
                        os.path.getsize(full) == meta['size']:
                    current = meta['sha256']
                else:
                    current = manifest_mod.sha256_file(full)
            if current != meta['sha256']:
                plan.needed[path] = meta

        if not plan.needed and not plan.deletions:
            plan.up_to_date = True
            plan.reason = 'all files already match %s' % body['version']
            return plan

        # A patch straight from the installed version is the cheapest route.
        for patch in body.get('patches') or []:
            if patch.get('from') and patch['from'] == installed.get('version') \
                    and not repair:
                plan.payloads = [patch]
                plan.reason = 'patch %s -> %s' % (patch['from'], body['version'])
                return plan

        # Otherwise fetch only the base buckets that actually hold something we
        # need. A player several versions behind, with only code changes, gets
        # the small 'core' bucket rather than the whole gigabyte.
        wanted_buckets = set()
        for path in plan.needed:
            wanted_buckets.add(files[path].get('bucket') or 'core')
        payloads = [p for p in (body.get('base') or [])
                    if p.get('bucket') in wanted_buckets]
        if not payloads:
            payloads = list(body.get('base') or [])
        plan.payloads = payloads
        plan.reason = 'full download of %s' % ', '.join(
            sorted(p.get('bucket') or '?' for p in payloads))
        return plan

    # ---- applying -------------------------------------------------------
    def apply(self, plan, progress=None, status=None):
        """Download and install ``plan``. Returns the new installed state."""
        if plan.up_to_date:
            return self.load_installed()

        def announce(message):
            self.log(message)
            if status:
                status(message)

        os.makedirs(self.staging, exist_ok=True)
        archives = []
        for payload in plan.payloads:
            name = payload.get('name') or os.path.basename(
                urllib.parse.urlparse(payload['url']).path) or 'payload.zip'
            dest = os.path.join(self.staging, name)
            announce('Downloading %s (%s)' % (name, _human(payload.get('size', 0))))
            download(payload['url'], dest, payload.get('sha256'),
                     payload.get('size'), progress, name)
            archives.append((payload, dest))

        wanted = set(plan.needed)
        installed = self.load_installed()
        files_state = dict(installed.get('files') or {})
        extracted = 0

        for payload, archive in archives:
            announce('Installing %s' % os.path.basename(archive))
            try:
                zf = zipfile.ZipFile(archive)
            except zipfile.BadZipFile as exc:
                raise UpdateError('%s is not a valid archive (%s)'
                                  % (os.path.basename(archive), exc))
            with zf:
                members = [m for m in zf.namelist() if not m.endswith('/')]
                # Only write what we actually need: re-extracting 15,000
                # unchanged resource files would take minutes for nothing.
                targets = [m for m in members if m in wanted] or \
                    ([] if wanted else members)
                total = len(targets)
                for i, member in enumerate(targets, 1):
                    self._extract_one(zf, member)
                    meta = plan.needed.get(member)
                    if meta:
                        files_state[member] = meta['sha256']
                    extracted += 1
                    if progress and (i % 25 == 0 or i == total):
                        progress('Installing %s' % os.path.basename(archive),
                                 i, total)

        for path in plan.deletions:
            full = os.path.join(self.install_dir, path.replace('/', os.sep))
            if os.path.isfile(full):
                try:
                    os.unlink(full)
                except OSError:
                    pass
            files_state.pop(path, None)

        missing = [p for p in plan.needed if not os.path.isfile(
            os.path.join(self.install_dir, p.replace('/', os.sep)))]
        if missing:
            raise UpdateError(
                'the update finished but %d file(s) are still missing (for '
                'example %s). The download may be incomplete -- try again, or '
                'use Repair.' % (len(missing), missing[0]))

        state = {'version': plan.version, 'files': files_state,
                 'updated': manifest_mod.utcnow()}
        self.save_installed(state)
        announce('Installed %d file(s); now on %s' % (extracted, plan.version))
        self._clean_staging()
        return state

    def _extract_one(self, zf, member):
        """Extract one member, writing beside the target then replacing it.

        A partial write must never leave a truncated .bam or .pyc in place, and
        on Windows the destination can be locked, so the temp file is left for
        the next run rather than being lost.
        """
        target = os.path.join(self.install_dir, member.replace('/', os.sep))
        # Refuse paths that would escape the install directory.
        resolved = os.path.abspath(target)
        if not resolved.startswith(self.install_dir + os.sep) and \
                resolved != self.install_dir:
            raise UpdateError('archive contains an unsafe path: %s' % member)
        parent = os.path.dirname(resolved)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = resolved + '.ttnew'
        with zf.open(member) as src, open(tmp, 'wb') as dst:
            shutil.copyfileobj(src, dst, _BLOCK)
        try:
            os.replace(tmp, resolved)
        except OSError as exc:
            raise UpdateError(
                'could not replace %s (%s). Close the game and try again.'
                % (member, exc))

    def _clean_staging(self):
        shutil.rmtree(self.staging, ignore_errors=True)

    # ---- launching ------------------------------------------------------
    def launch(self, body, extra_env=None):
        """Start the game and return the Popen handle.

        Deliberately passes no identity of any kind.  It used to set
        ``LOGIN_TOKEN`` to whatever name was typed in the launcher, which
        QuickLauncher turns into a play token -- and a play token skips the
        login screen and logs in with no password at all.  The game asks for
        credentials itself now, so there is nothing to hand it.
        """
        launch = body.get('launch') or {}
        python_rel = launch.get('python') or 'python/ppython.exe'
        module = launch.get('module') or 'toontown.launcher.QuickStartLauncher'
        python = os.path.join(self.install_dir, python_rel.replace('/', os.sep))
        if not os.path.isfile(python):
            raise UpdateError(
                'the bundled Python is missing at %s -- use Repair to '
                'reinstall.' % python_rel)

        env = dict(os.environ)
        if launch.get('game_server'):
            env['GAME_SERVER'] = launch['game_server']
        # An inherited LOGIN_TOKEN would do the same job as setting one here.
        env.pop('LOGIN_TOKEN', None)
        env.pop('TT_ACCESS_KEY', None)
        if extra_env:
            env.update(extra_env)

        self.log('Launching %s with %s' % (module, python_rel))
        return subprocess.Popen([python, '-m', module], cwd=self.install_dir,
                                env=env)


def _human(size):
    size = float(size or 0)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return '%.1f %s' % (size, unit)
        size /= 1024.0
