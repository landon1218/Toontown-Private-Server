"""Offline end-to-end test for the client launcher and update publisher.

    ppython tools/test_client_updater.py
    python  tools/test_client_updater.py

Runs the whole publish/patch/install cycle against ``file://`` payloads in a
temporary directory: no network, no fuckingfast account, no Panda3D.  What it
actually proves:

*  the Ed25519 implementation matches RFC 8032, and a tampered manifest is
   rejected rather than installed;
*  a fresh install pulls every file, and the *second* release pulls only a
   patch -- the property that makes updates small enough to be worth having;
*  a player several versions behind fetches only the buckets holding files they
   need, not the whole 1.1 GB;
*  Repair notices a corrupted file on disk and re-fetches it;
*  a revoked access key stops working, and a zip that tries to write outside
   the install directory is refused;
*  the launcher's copies of the shared modules have not drifted from the
   originals in ``tools/client_dist``.
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)
LAUNCHER = os.path.join(REPO, 'launcher')
if LAUNCHER not in sys.path:
    sys.path.insert(0, LAUNCHER)

from tools.client_dist import accesskeys, ed25519_pure, publish_update
from tools.client_dist import manifest as manifest_mod
from ttlauncher import updater as updater_mod

FAILURES = []
PASSED = []


def check(condition, label):
    if condition:
        PASSED.append(label)
        print('  ok   %s' % label)
    else:
        FAILURES.append(label)
        print('  FAIL %s' % label)
    return condition


def section(title):
    print('')
    print('== %s' % title)


def _load_build_launcher():
    spec = importlib.util.spec_from_file_location(
        'build_launcher', os.path.join(LAUNCHER, 'build_launcher.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)


# ---------------------------------------------------------------- crypto
def test_signing():
    section('signing')
    check(ed25519_pure.selftest(), 'ed25519 passes the RFC 8032 vectors')

    seed = ed25519_pure.generate_seed()
    public = ed25519_pure.publickey(seed)
    body = {'schema': 1, 'version': '1.0.0', 'files': {}, 'note': 'hello'}
    signed = manifest_mod.sign_manifest(body, seed)
    verified = manifest_mod.verify_manifest(signed, public)
    check(verified['version'] == '1.0.0', 'a signed manifest verifies')

    tampered = dict(signed)
    tampered['version'] = '9.9.9'
    try:
        manifest_mod.verify_manifest(tampered, public)
        check(False, 'a tampered manifest is rejected')
    except manifest_mod.ManifestError:
        check(True, 'a tampered manifest is rejected')

    other = ed25519_pure.publickey(ed25519_pure.generate_seed())
    try:
        manifest_mod.verify_manifest(signed, other)
        check(False, 'a manifest signed by another key is rejected')
    except manifest_mod.ManifestError:
        check(True, 'a manifest signed by another key is rejected')

    unsigned = {k: v for k, v in signed.items() if k != 'signature'}
    try:
        manifest_mod.verify_manifest(unsigned, public)
        check(False, 'an unsigned manifest is rejected')
    except manifest_mod.ManifestError:
        check(True, 'an unsigned manifest is rejected')

    # Canonical form must not depend on key order, or signatures break.
    a = manifest_mod.canonical({'b': 1, 'a': [1, 2]})
    b = manifest_mod.canonical({'a': [1, 2], 'b': 1})
    check(a == b, 'canonical json is order-independent')


# ------------------------------------------------------------ access keys
def test_access_keys():
    section('access keys')
    key = accesskeys.generate_key()
    check(accesskeys.looks_like_key(key), 'a generated key passes the shape check')
    check(not accesskeys.looks_like_key('nonsense'), 'junk fails the shape check')

    spaced = key.lower().replace('-', ' ')
    check(accesskeys.normalize(spaced) == accesskeys.normalize(key),
          'keys normalize across case and separators')
    folded = accesskeys.normalize('TT-O1I0L-' + 'A' * 5 + '-' + 'B' * 5)
    check('O' not in folded and 'I' not in folded and 'L' not in folded,
          'lookalike characters fold to digits')

    block = accesskeys.build_access_block([key])
    check(accesskeys.check_key(key, block), 'a live key is accepted')
    check(not accesskeys.check_key(accesskeys.generate_key(), block),
          'an unknown key is rejected')
    check(accesskeys.check_key('anything', {}),
          'an empty access block means the release is ungated')
    check(key not in json.dumps(block),
          'the manifest carries only hashes, never the key itself')

    tmp = tempfile.mkdtemp(prefix='ttkeys_')
    try:
        store = accesskeys.KeyStore(os.path.join(tmp, 'access_keys.json'))
        first = store.issue('Brother')
        again = store.issue('Brother')
        check(first['key'] == again['key'],
              'issuing twice for one label reuses the live key')
        store.save()
        reloaded = accesskeys.KeyStore(os.path.join(tmp, 'access_keys.json'))
        check(reloaded.live_keys() == [first['key']], 'the key store round-trips')
        reloaded.revoke('Brother')
        check(reloaded.live_keys() == [], 'revoking removes a key from the live set')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ----------------------------------------------------------------- shared
def test_shared_modules():
    section('shared module sync')
    build_launcher = _load_build_launcher()
    drift = build_launcher.shared_drift()
    check(not drift,
          'launcher/ttlauncher/shared matches tools/client_dist%s'
          % ('' if not drift else ' (drifted: %s -- run build_launcher.py '
                                 '--sync)' % ', '.join(drift)))


# ---------------------------------------------------------------- buckets
def test_buckets():
    section('bucket assignment')
    cases = {
        'python/ppython.exe': 'runtime',
        'panda3d/core.pyd': 'runtime',
        'direct/showbase/ShowBase.py': 'runtime',
        'resources/phase_3/models/gui/toontown.ico': 'resources',
        'toontown/battle/MovieMagic.py': 'core',
        'etc/Configrc.prc': 'core',
        'custom_toon_anims.json': 'core',
    }
    ok = True
    for path, expected in cases.items():
        actual = publish_update.bucket_for(path)
        if actual != expected:
            ok = False
            print('       %s -> %s (expected %s)' % (path, actual, expected))
    check(ok, 'files land in the right payload bucket')


# ------------------------------------------------------------ end-to-end
class Harness:
    """A fake repo + staged client + empty install directory."""

    def __init__(self):
        self.tmp = tempfile.mkdtemp(prefix='ttdist_')
        self.repo = os.path.join(self.tmp, 'repo')
        self.install = os.path.join(self.tmp, 'install')
        self.client = os.path.join(self.repo, 'dist', 'client')
        os.makedirs(self.install, exist_ok=True)
        self.publisher = publish_update.Publisher(self.repo)
        self.publisher.init_keys()
        self.public_key = ed25519_pure.publickey(self.publisher.seed())
        store = self.publisher.keystore()
        self.key = store.issue('Tester')['key']
        store.save()

    def stage(self, files):
        for rel, text in files.items():
            write(os.path.join(self.client, rel.replace('/', os.sep)), text)

    def publish(self, version, changelog='', access_gate=False):
        # access_gate defaults off, matching the CLI: the download is open and
        # keys gate account creation in-game instead. The tests that pass True
        # are the ones covering --access-gate, the closed-test mode.
        return self.publisher.publish(
            version, changelog=changelog, game_server='127.0.0.1:7198',
            dry_run=True, skip_build=True, access_gate=access_gate)

    def manifest_url(self):
        path = os.path.join(self.repo, 'dist', 'manifest.json')
        return 'file:///' + path.replace(os.sep, '/')

    def updater(self):
        return updater_mod.Updater(self.install, [self.manifest_url()],
                                   self.public_key)

    def installed_text(self, rel):
        path = os.path.join(self.install, rel.replace('/', os.sep))
        with open(path, 'r', encoding='utf-8') as fh:
            return fh.read()

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def _quiet(function, *args, **kwargs):
    """Run something noisy with stdout suppressed."""
    import io
    import contextlib
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        result = function(*args, **kwargs)
    return result, buffer.getvalue()


def test_version_cleaning():
    section('version sanitising')
    clean = publish_update.clean_version
    check(clean('1.0.3 ') == '1.0.3',
          'a trailing space is stripped (this failed a real publish)')
    check(clean('  1.0.3  ') == '1.0.3', 'surrounding whitespace is stripped')
    check(clean('v2.0-beta') == 'v2.0-beta', 'ordinary versions pass through')
    check(clean(None) == '' and clean('   ') == '',
          'empty input yields an empty version')
    for bad in ('1.0/3', '1.0\\3', 'a"b', '1.0:3', '1.0\x001'):
        try:
            clean(bad)
            check(False, 'path-hostile version %r is refused' % bad)
            break
        except publish_update.PublishError:
            pass
    else:
        check(True, 'path-hostile versions are refused')
    try:
        clean('1.0.3.')
        check(False, 'a trailing dot is refused (Windows strips it)')
    except publish_update.PublishError:
        check(True, 'a trailing dot is refused (Windows strips it)')


def test_fflink():
    section('fuckingfast link resolution (offline)')
    from tools.client_dist import fflink

    check(fflink.is_page_url('https://fuckingfast.net/4j6zmgv91g75'),
          'a landing page URL is recognised as needing resolution')
    check(fflink.is_page_url('https://bzzhr.co/4j6zmgv91g75'),
          'mirror hosts are recognised too')
    check(not fflink.is_page_url(
        'https://ts.fuckingfast.net/d/4j6zmgv91g75?v=abc'),
        'an already-signed ts.* download URL is not re-resolved')
    check(not fflink.is_page_url(
        'https://gist.githubusercontent.com/x/y/raw/manifest.json'),
        'a plain host (gist, your own box) is fetched directly')
    check(not fflink.is_page_url('file:///C:/x/y.zip'),
          'a local file URL is not treated as a landing page')
    check(fflink.file_id_from('https://fuckingfast.net/4j6zmgv91g75')
          == '4j6zmgv91g75', 'the file id is extracted from a landing URL')
    check(fflink.page_url_for('abc123') == 'https://fuckingfast.net/abc123',
          'a landing URL is built from a file id')

    # The download control as it actually appears on the page, captured from a
    # real upload. If they restyle the page this is the thing that breaks.
    html = ('<div><a class="link-button" hx-get="/4j6zmgv91g75/download'
            '?t=MTc4NTM4Mjg0MTk5OQ.63KYea_HGVb3zhtq8aUP5KTPWIpGGE2M68jl_E_Blo8"'
            ' hx-target="contents">Download File 51B</a>'
            '<a hx-get="/4j6zmgv91g75/download?t=MTc4NTM4Mjg0MTk5OQ.63KYea'
            '&alt=true">Slow? Try mirror 2</a></div>')
    match = fflink._TOKEN_RE.search(html)
    check(match is not None, 'the token regex finds the hx-get download control')
    if match:
        check(match.group(1).startswith('/4j6zmgv91g75/download?t='),
              'the extracted token path is the primary download link')

    check(fflink._TOKEN_RE.search('<div>no download control here</div>') is None,
          'a page without the control yields no false match')

    # A resolve that lands back on the page itself must be rejected. Returning
    # it as a download URL is what silently produced HTML where a zip belonged.
    request_log = []

    class FakeResponse:
        status = 204
        headers = {'HX-Redirect': 'https://fuckingfast.net/4j6zmgv91g75'}

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class FakeOpener:
        def open(self, request, timeout=None):
            request_log.append(request.full_url)
            return FakeResponse()

    original_opener = fflink.urllib.request.build_opener
    try:
        fflink.urllib.request.build_opener = lambda *a: FakeOpener()
        try:
            fflink._fetch_signed('fuckingfast.net', '/4j6zmgv91g75/download?t=x',
                                 'https://fuckingfast.net/4j6zmgv91g75', 10)
            check(False, 'a redirect back to the landing page is rejected')
        except fflink.LinkError as exc:
            check('token was rejected' in str(exc),
                  'a redirect back to the landing page is rejected')
    finally:
        fflink.urllib.request.build_opener = original_opener


def _load_gate_module():
    """Load AccessKeyGateUD without Panda3D or direct.

    Only the two pure functions below are exercised here.  Everything else in
    that module reads Panda config variables and the accounts file, so it is
    tested by ``tools/test_account_signup.py``, which runs under ppython and
    drives the real thing.
    """
    import types
    source = open(os.path.join(REPO, 'otp', 'login', 'AccessKeyGateUD.py'),
                  encoding='utf-8').read()
    source = source.replace(
        'from direct.directnotify import DirectNotifyGlobal', '')
    source = source.replace(
        'from panda3d.core import ConfigVariableBool, ConfigVariableString', '')
    source = source.replace('from otp.login import HardwareId', '')
    source = source.replace(
        "notify = DirectNotifyGlobal.directNotify.newCategory('AccessKeyGate')",
        'class _Notify:\n'
        '    def warning(self, *a): pass\n'
        '    def info(self, *a): pass\n'
        'notify = _Notify()')
    module = types.ModuleType('AccessKeyGateUD')
    module.__file__ = os.path.join(REPO, 'otp', 'login', 'AccessKeyGateUD.py')
    exec(compile(source, 'AccessKeyGateUD.py', 'exec'), module.__dict__)
    return module


def test_access_key_gate():
    section('login token splitting')
    gate_mod = _load_gate_module()

    # Clients released before the JSON token appended their key behind \x1f.
    # One of those must never turn its key into part of an account name.
    token, key = gate_mod.split_token('bob\x1fTT-AAAAA-BBBBB-CCCCC')
    check(token == 'bob' and key == 'TT-AAAAA-BBBBB-CCCCC',
          'the access key is split off a legacy play token')
    check(gate_mod.split_token('bob') == ('bob', None),
          'a token with no key is passed through untouched')
    credentials = json.dumps({'type': 'local-account', 'username': 'a',
                              'password': 'p\x01q'})
    token, key = gate_mod.split_token(credentials + '\x1fTT-X')
    check(token == credentials and key == 'TT-X',
          'the username/password token form survives the split intact')


def test_config_override():
    section('launcher.json override')
    from ttlauncher import config as config_mod

    tmp = tempfile.mkdtemp(prefix='ttcfg_')
    original_app_dir = config_mod.app_dir
    original_urls = list(config_mod.MANIFEST_URLS)
    original_key = config_mod.PUBLIC_KEY_B64
    try:
        config_mod.app_dir = lambda: tmp
        config_mod.MANIFEST_URLS = ['https://baked.example/manifest.json']
        config_mod.PUBLIC_KEY_B64 = 'YmFrZWQta2V5LXBsYWNlaG9sZGVy'

        config = config_mod.load()
        check(config.manifest_urls == ['https://baked.example/manifest.json'],
              'with no override file the baked URL is used')

        write(os.path.join(tmp, 'launcher.json'), json.dumps({
            'manifest_urls': ['https://moved.example/manifest.json'],
            'install_dir': 'somewhere_else',
            # A hostile or careless override must not be able to redefine trust.
            'public_key_b64': 'YXR0YWNrZXIta2V5',
            'PUBLIC_KEY_B64': 'YXR0YWNrZXIta2V5',
        }))
        config = config_mod.load()
        check(config.manifest_urls[0] == 'https://moved.example/manifest.json',
              'an override URL is tried BEFORE the baked-in one')
        check('https://baked.example/manifest.json' in config.manifest_urls,
              'the baked-in URL is kept as a fallback')
        check(config.public_key_b64 == 'YmFrZWQta2V5LXBsYWNlaG9sZGVy',
              'launcher.json cannot replace the signing public key')
        check(config.install_dir == os.path.join(tmp, 'somewhere_else'),
              'a relative install_dir override resolves beside the launcher')

        write(os.path.join(tmp, 'launcher.json'), 'not json at all {{{')
        config = config_mod.load()
        check(config.manifest_urls == ['https://baked.example/manifest.json'],
              'a corrupt launcher.json falls back to the baked configuration')
    finally:
        config_mod.app_dir = original_app_dir
        config_mod.MANIFEST_URLS = original_urls
        config_mod.PUBLIC_KEY_B64 = original_key
        shutil.rmtree(tmp, ignore_errors=True)


def test_end_to_end():
    section('end-to-end install and patch')
    harness = Harness()
    try:
        harness.stage({
            'toontown/battle/MovieMagic.py': '# v1 magic\n',
            'toontown/toonbase/TTLocalizer.py': '# v1 localizer\n',
            'etc/Configrc.prc': 'server-version sv1.0.0\n',
            'resources/phase_3/gui.txt': 'art v1\n',
            'python/ppython.exe': 'fake interpreter v1\n',
        })
        _quiet(harness.publish, '1.0.0', 'First release.', access_gate=True)

        updater = harness.updater()
        body = updater.fetch_manifest()
        check(body['version'] == '1.0.0', 'launcher verifies the published manifest')
        check(updater.check_access(body, harness.key),
              'the issued access key is accepted')

        try:
            updater.check_access(body, accesskeys.generate_key())
            check(False, 'an unissued access key is refused')
        except updater_mod.AccessDenied:
            check(True, 'an unissued access key is refused')

        plan = updater.plan(body)
        check(not plan.up_to_date and len(plan.needed) == 5,
              'a fresh install needs every file (%d)' % len(plan.needed))
        _quiet(updater.apply, plan)
        check(harness.installed_text('toontown/battle/MovieMagic.py')
              == '# v1 magic\n', 'v1 files land on disk')
        check(updater.load_installed()['version'] == '1.0.0',
              'installed state records v1')

        plan = updater.plan(body)
        check(plan.up_to_date, 'a second check reports up to date')

        # --- second release: one code file changes ---------------------
        harness.stage({'toontown/battle/MovieMagic.py': '# v2 magic fixed\n'})
        _quiet(harness.publish, '1.0.1', 'Fixed Magic Lamp.')

        updater = harness.updater()
        body = updater.fetch_manifest()
        plan = updater.plan(body)
        check(len(plan.payloads) == 1 and plan.payloads[0].get('from') == '1.0.0',
              'an up-to-date player gets a patch, not a full download')
        check(len(plan.needed) == 1, 'the patch covers exactly the changed file')
        _quiet(updater.apply, plan)
        check(harness.installed_text('toontown/battle/MovieMagic.py')
              == '# v2 magic fixed\n', 'the patch applied')
        check(harness.installed_text('resources/phase_3/gui.txt') == 'art v1\n',
              'untouched resources were not re-downloaded')
        check(updater.load_installed()['version'] == '1.0.1',
              'installed state records v1.0.1')

        # --- a bucket is reused when nothing in it changed -------------
        with open(os.path.join(harness.repo, 'dist', 'manifest.json')) as fh:
            manifest = json.load(fh)
        reused = [p['bucket'] for p in manifest['base'] if p.get('reused')]
        check('resources' in reused and 'runtime' in reused,
              'unchanged buckets are reused instead of re-uploaded')

        # --- deletions -------------------------------------------------
        os.unlink(os.path.join(harness.client, 'toontown', 'toonbase',
                               'TTLocalizer.py'))
        _quiet(harness.publish, '1.0.2', 'Removed a module.')
        updater = harness.updater()
        body = updater.fetch_manifest()
        plan = updater.plan(body)
        _quiet(updater.apply, plan)
        check(not os.path.exists(os.path.join(
            harness.install, 'toontown', 'toonbase', 'TTLocalizer.py')),
            'a file deleted upstream is removed from the install')

        # --- repair after local corruption -----------------------------
        target = os.path.join(harness.install, 'toontown', 'battle',
                              'MovieMagic.py')
        write(target, '# corrupted locally\n')
        updater = harness.updater()
        body = updater.fetch_manifest()
        plan = updater.plan(body, repair=True)
        check(len(plan.needed) == 1, 'repair spots exactly the corrupted file')
        _quiet(updater.apply, plan)
        check(harness.installed_text('toontown/battle/MovieMagic.py')
              == '# v2 magic fixed\n', 'repair restores the correct contents')

        # --- a player far behind fetches only the buckets they need ----
        far = os.path.join(harness.tmp, 'install_old')
        shutil.copytree(harness.install, far)
        state_path = os.path.join(far, updater_mod.INSTALLED_FILE)
        with open(state_path) as fh:
            state = json.load(fh)
        state['version'] = '0.0.1-ancient'   # older than any patch
        with open(state_path, 'w') as fh:
            json.dump(state, fh)
        harness.stage({'toontown/battle/MovieMagic.py': '# v3\n'})
        _quiet(harness.publish, '1.0.3', 'Third.')
        old_updater = updater_mod.Updater(far, [harness.manifest_url()],
                                          harness.public_key)
        body = old_updater.fetch_manifest()
        plan = old_updater.plan(body)
        buckets = sorted(p.get('bucket') for p in plan.payloads)
        check(buckets == ['core'],
              'a far-behind player downloads only the changed bucket (got %s)'
              % buckets)

        # --- revocation, on a download-gated release --------------------
        store = harness.publisher.keystore()
        store.revoke('Tester')
        store.save()
        _quiet(harness.publish, '1.0.4', 'Revoked the tester.', access_gate=True)
        updater = harness.updater()
        body = updater.fetch_manifest()
        try:
            updater.check_access(body, harness.key)
            check(False, 'a revoked key stops working after a republish')
        except updater_mod.AccessDenied:
            check(True, 'a revoked key stops working after a republish')

        # An ordinary open release publishes no key list at all, so the
        # launcher lets anyone download -- the key is spent in-game instead.
        _quiet(harness.publish, '1.0.5', 'Open release.')
        body = harness.updater().fetch_manifest()
        check(not accesskeys.gate_active(body.get('access') or {}),
              'an ordinary release does not lock the download')
        check(harness.updater().check_access(body, ''),
              'and needs no key to install')
    finally:
        harness.cleanup()


def test_corrupt_and_unsafe_payloads():
    section('payload safety')
    tmp = tempfile.mkdtemp(prefix='ttsafe_')
    try:
        install = os.path.join(tmp, 'install')
        os.makedirs(install)
        updater = updater_mod.Updater(install, [], b'\x00' * 32)

        # A hash mismatch must delete the file rather than install it.
        source = os.path.join(tmp, 'payload.bin')
        write(source, 'real contents')
        dest = os.path.join(tmp, 'downloaded.bin')
        try:
            updater_mod.download('file:///' + source.replace(os.sep, '/'),
                                 dest, expected_sha256='0' * 64)
            check(False, 'a hash mismatch is rejected')
        except updater_mod.UpdateError:
            check(not os.path.exists(dest),
                  'a hash mismatch is rejected and the file deleted')

        # A zip trying to escape the install directory must be refused.
        archive = os.path.join(tmp, 'evil.zip')
        with zipfile.ZipFile(archive, 'w') as zf:
            zf.writestr('../../escaped.txt', 'pwned')
        with zipfile.ZipFile(archive) as zf:
            try:
                updater._extract_one(zf, '../../escaped.txt')
                check(False, 'a zip path escaping the install dir is refused')
            except updater_mod.UpdateError:
                check(True, 'a zip path escaping the install dir is refused')
        check(not os.path.exists(os.path.join(tmp, 'escaped.txt')),
              'nothing was written outside the install directory')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_changelog_history():
    section('release notes')
    from ttlauncher import changelog as changelog_mod

    harness = Harness()
    try:
        harness.stage({'toontown/x.py': 'v1\n'})
        _quiet(harness.publish, '1.0.0', changelog='First release.')
        harness.stage({'toontown/x.py': 'v2\n'})
        signed, _out = _quiet(harness.publish, '1.0.1',
                              changelog='Second release.')

        entries = changelog_mod.entries_from(signed)
        check([e['version'] for e in entries] == ['1.0.1', '1.0.0'],
              'the manifest carries both releases, newest first')
        check(entries[0]['changelog'] == 'Second release.',
              "the newest entry is this version's notes")
        check(len(signed['changelogs']) <= manifest_mod.CHANGELOG_RECENT,
              'the manifest never carries more than the recent cut')

        # Enough releases to push the oldest out of the manifest but not out of
        # the archive: the whole reason the archive exists.
        for number in range(2, manifest_mod.CHANGELOG_RECENT + 3):
            harness.stage({'toontown/x.py': 'v%d\n' % number})
            signed, _out = _quiet(harness.publish, '1.0.%d' % number,
                                  changelog='Release %d.' % number)
        listed = [e['version'] for e in signed['changelogs']]
        check(len(listed) == manifest_mod.CHANGELOG_RECENT,
              'the manifest is capped at %d releases'
              % manifest_mod.CHANGELOG_RECENT)
        check('1.0.0' not in listed, 'the first release has aged out of it')

        published = manifest_mod.CHANGELOG_RECENT + 3
        updater = harness.updater()
        body = updater.fetch_manifest()
        history = updater.fetch_changelog_history(body)
        check(len(history) == published,
              'the archive still has all %d releases' % published)
        check(history[-1]['version'] == '1.0.0' and
              history[-1]['changelog'] == 'First release.',
              'including the very first one, notes and all')
        check(updater.manifest_source and 'history' in body,
              'the archive is found beside the manifest, unnamed')

        # An install that predates the archive has to recover its history from
        # the release manifests on disk, or every note ever written disappears
        # from the launcher the day this feature ships.
        harness.publisher.state.pop('changelog_history', None)
        recovered = harness.publisher.changelog_history()
        check(len(recovered) == published,
              'a publisher with no recorded history rebuilds all %d from '
              'dist/releases (got %d)' % (published, len(recovered)))
        check(any(e['version'] == '1.0.0' and e['changelog'] == 'First release.'
                  for e in recovered),
              'the recovered history keeps the original wording')

        # Tampering with the archive must not reach the news pane: the manifest
        # signs its hash, and that is the only thing making it trustworthy.
        archive = os.path.join(harness.repo, 'dist',
                               manifest_mod.CHANGELOG_FILE)
        with open(archive, 'r', encoding='utf-8') as fh:
            document = json.load(fh)
        document['releases'][0]['changelog'] = 'Download this exe instead!'
        with open(archive, 'w', encoding='utf-8') as fh:
            json.dump(document, fh)
        try:
            updater.fetch_changelog_history(body)
            check(False, 'an edited archive is refused')
        except updater_mod.UpdateError:
            check(True, 'an edited archive is refused')
    finally:
        harness.cleanup()


def test_changelog_shapes():
    section('release-note parsing')
    from ttlauncher import changelog as changelog_mod

    old_style = {'version': '0.9', 'released': '2026-01-02T03:04:05Z',
                 'changelog': 'Only one, the old way.'}
    entries = changelog_mod.entries_from(old_style)
    check(len(entries) == 1 and entries[0]['version'] == '0.9',
          'a manifest predating the list still shows its one release')
    check(changelog_mod.heading(entries[0]).startswith('0.9') and
          'January 2, 2026' in changelog_mod.heading(entries[0]),
          'headings read as "version -- date"')
    check(changelog_mod.pretty_date('nonsense') == '',
          'an unparseable date degrades to no date, not a crash')
    check(changelog_mod.history_url(
        {}, 'https://example.test/x/raw/manifest.json')
        == 'https://example.test/x/raw/%s' % manifest_mod.CHANGELOG_FILE,
        'the archive is looked for beside the manifest that was fetched')
    check(changelog_mod.history_url({'history': {'url': 'https://a.test/c.json'}},
                                    'https://example.test/manifest.json')
          == 'https://a.test/c.json',
          'an explicit archive URL wins over the sibling guess')
    check(not changelog_mod.has_history({'history': {}}),
          'an archive with no hash to pin it is not offered')


def main():
    print('Client updater tests  (python %s)'
          % '.'.join(str(p) for p in sys.version_info[:3]))
    test_signing()
    test_access_keys()
    test_shared_modules()
    test_buckets()
    test_version_cleaning()
    test_fflink()
    test_access_key_gate()
    test_config_override()
    test_end_to_end()
    test_corrupt_and_unsafe_payloads()
    test_changelog_shapes()
    test_changelog_history()

    print('')
    print('=' * 62)
    if FAILURES:
        print('%d passed, %d FAILED' % (len(PASSED), len(FAILURES)))
        for label in FAILURES:
            print('  FAIL %s' % label)
        return 1
    print('%d checks passed.' % len(PASSED))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
