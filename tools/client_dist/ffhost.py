"""Client for fuckingfast.net's upload/download API (stdlib only).

The service publishes a small REST surface at https://fuckingfast.net/developers:

*  ``PUT https://w.fuckingfast.net/{name}``                 anonymous upload
*  ``PUT https://w.fuckingfast.net/{parentId}/{name}``       upload into a folder
   (with ``Authorization: Bearer <account id>``)
*  ``GET https://fuckingfast.net/api/account``              account info
*  ``GET https://fuckingfast.net/api/locations``            storage locations
*  ``GET https://fuckingfast.net/api/fs[/{id}]``            file manager

Turning a landing page into fetchable bytes is undocumented and lives in
:mod:`fflink`; see that module for the flow and why the launcher has to do it at
download time rather than trusting a URL baked in at publish time.

Three things about this service were learned the hard way:

*  **A Bearer token alone does not claim an upload.** The two documented upload
   forms are not interchangeable. ``PUT /{name}`` stores the file anonymously
   *even when an Authorization header is sent* -- the account's root directory
   stays empty and the file gets a short expiry. Only ``PUT /{parentId}/{name}``
   puts it in the account, so :func:`upload` resolves the account's root
   directory id and uses that form whenever an account id is available.
*  **Anonymous expiry is ~4 days, not 15.** The help page's "15 days, +3 per
   download, capped at 45, 15 downloads makes it permanent" describes accounts.
   An anonymous upload came back reporting 4 days. Even with an account, a
   private server with a handful of players will not reach 15 downloads, so
   payloads still expire -- ``verify`` finds them and ``republish`` replaces them.
*  **No overwrite.** Every upload is a new immutable link, so the manifest that
   points at them cannot live here. Host that few-KB JSON somewhere stable (see
   ``pointer`` in ``publish_update.py``).
"""

import http.client
import json
import os
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

if __package__ in (None, ''):
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))))
    from tools.client_dist import fflink
else:
    from . import fflink

DEFAULT_HOST = 'fuckingfast.net'
UPLOAD_HOST = 'w.fuckingfast.net'

# Mirrors from the service's own /proxy page, tried in order when the primary
# host is unreachable (some ISPs block the primary outright).
MIRRORS = ('fuckingfast.net', 'bzzhr.co', 'bzzhr.to', 'buzzheavier.com')

# Cloudflare sits in front of the site and rejects obviously-scripted agents.
# A stock browser UA is enough for the plain requests we make.
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

# Retention rules, from https://fuckingfast.net/pricing. Their /help page states
# different numbers (15 days, +3, cap 45, 15 downloads); the values below are the
# ones that match observed behaviour -- an expiring upload came back with exactly
# 8 days. Trust /pricing.
FREE_INITIAL_DAYS = 8
FREE_DAYS_PER_DOWNLOAD = 2
FREE_MAX_DAYS = 60
FREE_DOWNLOADS_FOR_PERMANENT = 30

# Free accounts appear to include a permanent-storage allowance of roughly
# 500 MB; uploads that fit inside it come back with no expiry field at all,
# and everything after it gets the 8-day treatment. Observed on a fresh account:
# core (3.4 MB) and resources (484.3 MB) were permanent, then runtime (72.5 MB,
# cumulative 560 MB) and the index both carried 8-day expiries. This is not
# documented as a number anywhere -- the pricing page only says "after reaching
# subscribed limits, files will be uploaded with expiry like Free accounts" --
# so treat it as an observation, not a contract.
FREE_PERMANENT_ALLOWANCE_BYTES = 500 * 1024 * 1024

_UPLOAD_BLOCK = 1024 * 1024


class FFHostError(Exception):
    """Any failure talking to the host."""


class ProgressReader:
    """File wrapper that reports upload progress.

    ``http.client`` streams a file-like body by calling ``read(blocksize)``, so
    counting bytes here is all it takes to drive a progress bar without buffering
    a 700 MB archive in memory.
    """

    def __init__(self, fh, total, callback=None, label=''):
        self._fh = fh
        self.total = total
        self.sent = 0
        self._callback = callback
        self._label = label
        self._last_report = 0.0

    def read(self, size=-1):
        chunk = self._fh.read(size)
        if chunk:
            self.sent += len(chunk)
            now = time.time()
            # Throttle to ~10 Hz; a callback per 8 KB block would dominate the
            # cost of the upload itself.
            if self._callback and (now - self._last_report > 0.1 or
                                   self.sent >= self.total):
                self._last_report = now
                self._callback(self._label, self.sent, self.total)
        return chunk

    def __len__(self):
        return self.total


def _headers(account_id=None, extra=None):
    headers = {
        'User-Agent': USER_AGENT,
        'Accept': '*/*',
    }
    if account_id:
        headers['Authorization'] = 'Bearer %s' % account_id
    if extra:
        headers.update(extra)
    return headers


def _api_get(path, account_id=None, host=DEFAULT_HOST, timeout=30):
    url = 'https://%s%s' % (host, path)
    request = urllib.request.Request(url, headers=_headers(account_id))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as exc:
        raise FFHostError('GET %s failed: HTTP %s %s'
                          % (url, exc.code, exc.reason))
    except (urllib.error.URLError, ssl.SSLError, OSError) as exc:
        raise FFHostError('GET %s failed: %s' % (url, exc))
    try:
        return json.loads(raw)
    except ValueError:
        raise FFHostError('GET %s returned non-JSON: %s' % (url, raw[:200]))


ACCOUNT_ID_FILE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    'dist', 'ff_account_id.txt')


def resolve_account_id(explicit=None):
    """The account id to upload under: explicit, then env, then saved file.

    Every entry point must agree on this. It did not at first -- the file was
    read by the publisher and the .bat wrapper but not by this module's CLI, so
    ``python -m tools.client_dist.ffhost probe`` silently uploaded anonymously
    even with an id saved on disk.
    """
    for candidate in (explicit, os.environ.get('FF_ACCOUNT_ID')):
        if candidate and candidate.strip():
            return candidate.strip()
    try:
        with open(ACCOUNT_ID_FILE, 'r', encoding='utf-8') as fh:
            value = fh.read().strip()
        return value or None
    except OSError:
        return None


LOCATION_ID_FILE = os.path.join(
    os.path.dirname(ACCOUNT_ID_FILE), 'ff_location_id.txt')


def resolve_location_id(explicit=None):
    """Storage region for uploads: explicit, then env, then saved file.

    Accounts default to whatever region the service picks, which may be nowhere
    near you or your players -- payloads are uploaded once but downloaded by
    everyone, so region choice is felt on every install. ``GET /api/locations``
    lists the ids available to the account.
    """
    for candidate in (explicit, os.environ.get('FF_LOCATION_ID')):
        if candidate and candidate.strip():
            return candidate.strip()
    try:
        with open(LOCATION_ID_FILE, 'r', encoding='utf-8') as fh:
            value = fh.read().strip()
        return value or None
    except OSError:
        return None


def account_info(account_id, host=DEFAULT_HOST):
    """``GET /api/account``. Also the cheapest check that an account id works."""
    return _api_get('/api/account', account_id, host)


_ROOT_CACHE = {}


def root_directory_id(account_id, host=DEFAULT_HOST):
    """The account's root directory id, needed to upload into the account.

    This is the difference between an owned upload and an anonymous one.  Their
    docs list two upload forms -- ``PUT /{name}`` ("default location") and
    ``PUT /{parentId}/{name}`` ("into user directory") -- and sending a Bearer
    token to the first one does *not* claim the file: the upload still lands in
    the anonymous pool with a short expiry, and the account's root stays empty.
    """
    if account_id in _ROOT_CACHE:
        return _ROOT_CACHE[account_id]
    response = list_directory(None, account_id, host)
    data = response.get('data') if isinstance(response, dict) else None
    root_id = (data or {}).get('id')
    if not root_id:
        raise FFHostError(
            'could not find the account root directory in the /api/fs response: '
            '%s' % json.dumps(response)[:200])
    _ROOT_CACHE[account_id] = root_id
    return root_id


def locations(account_id=None, host=DEFAULT_HOST):
    """``GET /api/locations``."""
    return _api_get('/api/locations', account_id, host)


def list_directory(directory_id=None, account_id=None, host=DEFAULT_HOST):
    """``GET /api/fs[/{id}]``."""
    path = '/api/fs' if not directory_id else '/api/fs/%s' % directory_id
    return _api_get(path, account_id, host)


def _parse_upload_response(status, raw_headers, body):
    """Pull the file id and metadata out of an upload response.

    A successful upload answers ``201`` with::

        {"code":201,"data":{"id":"4j6zmgv91g75","name":"...","size":51,
          "sha256":"...","md5":"...","expiry":"2026-08-03T02:38:15.746989Z",
          "locationId":"...","views":0,"downloads":0,"note":"",
          "createdAt":"2026-07-30T02:38:15.746989Z","isDirectory":false}}

    Note what the service gives us for free: its own ``sha256`` of the stored
    bytes (checked against ours by the caller, which catches a corrupted upload
    before players ever see it) and a real ``expiry`` -- far better than
    estimating one from their published retention rules.

    There is deliberately no "find any URL in the body" fallback.  An earlier
    version had one, and when the token flow was misunderstood it happily
    returned the landing page as though it were a direct download link, which
    would have put HTML where a zip was expected.  Failing loudly is better.
    """
    result = {
        'status': status,
        'headers': dict(raw_headers),
        'body': body[:4000],
        'page_url': None,
        'file_id': None,
        'server_sha256': None,
        'server_size': None,
        'expiry': None,
        'location_id': None,
        'parent_id': None,
    }

    try:
        payload = json.loads(body)
    except ValueError:
        return result
    if not isinstance(payload, dict):
        return result

    data = payload.get('data')
    if not isinstance(data, dict):
        data = payload

    file_id = data.get('id')
    if isinstance(file_id, (str, int)) and str(file_id).strip():
        result['file_id'] = str(file_id).strip()
        result['page_url'] = fflink.page_url_for(result['file_id'])

    for key, field in (('sha256', 'server_sha256'), ('expiry', 'expiry'),
                       ('locationId', 'location_id'), ('parentId', 'parent_id')):
        value = data.get(key)
        if isinstance(value, str) and value:
            result[field] = value
    if isinstance(data.get('size'), int):
        result['server_size'] = data['size']

    return result


def upload(path, name=None, account_id=None, parent_id=None, location_id=None,
           note=None, progress=None, timeout=None, retries=2):
    """``PUT`` a file and return the parsed upload result.

    ``parent_id`` requires ``account_id`` (that is the authenticated
    "upload into my folder" form).  Returns the dict from
    :func:`_parse_upload_response`, whose ``page_url`` is what
    :func:`resolve_direct_url` consumes.
    """
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FFHostError('no such file: %s' % path)
    size = os.path.getsize(path)
    name = name or os.path.basename(path)
    if len(name) > 500:
        raise FFHostError('file name exceeds the service limit of 500 chars')
    if parent_id and not account_id:
        raise FFHostError('parent_id requires account_id (Bearer token)')

    # An account id with no explicit destination means "upload into my account",
    # which requires the /{parentId}/{name} form. Without this the Bearer token
    # is accepted but ignored and the file is stored anonymously.
    if account_id and not parent_id:
        parent_id = root_directory_id(account_id)

    quoted = urllib.parse.quote(name, safe='')
    target = '/%s/%s' % (parent_id, quoted) if parent_id else '/%s' % quoted
    query = {}
    if location_id:
        query['locationId'] = location_id
    if note:
        import base64
        query['note'] = base64.b64encode(
            note.encode('utf-8')[:500]).decode('ascii')
    if query:
        target = '%s?%s' % (target, urllib.parse.urlencode(query))

    # No overall socket timeout by default: a multi-hundred-MB upload on a home
    # connection legitimately runs for hours, and a timeout here would kill it
    # mid-stream with nothing to resume from.
    last_error = None
    for attempt in range(retries + 1):
        if attempt:
            delay = 5 * (2 ** (attempt - 1))
            time.sleep(delay)
        connection = None
        try:
            connection = http.client.HTTPSConnection(
                UPLOAD_HOST, timeout=timeout, blocksize=_UPLOAD_BLOCK)
            with open(path, 'rb') as fh:
                body = ProgressReader(fh, size, progress, name)
                connection.request('PUT', target, body=body, headers=_headers(
                    account_id, {'Content-Length': str(size),
                                 'Content-Type': 'application/octet-stream'}))
                response = connection.getresponse()
                raw = response.read().decode('utf-8', 'replace')
                status = response.status
                headers = response.getheaders()
            if status >= 400:
                raise FFHostError('upload of %s failed: HTTP %s %s -- %s'
                                  % (name, status, response.reason, raw[:300]))
            parsed = _parse_upload_response(status, headers, raw)
            parsed['size'] = size
            parsed['name'] = name
            parsed['uploaded'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            if not parsed['file_id']:
                raise FFHostError(
                    'upload of %s returned HTTP %s but no file id could be '
                    'found in the response. Run `python -m '
                    'tools.client_dist.ffhost probe` and check whether the '
                    'response shape changed. Body: %s'
                    % (name, status, raw[:300]))
            if parsed['server_size'] is not None and \
                    parsed['server_size'] != size:
                raise FFHostError(
                    'upload of %s stored %d bytes but the file is %d bytes -- '
                    'the upload was truncated, not retrying blindly'
                    % (name, parsed['server_size'], size))
            return parsed
        except FFHostError as exc:
            last_error = exc
        except (http.client.HTTPException, ssl.SSLError, OSError) as exc:
            last_error = FFHostError('upload of %s failed: %s' % (name, exc))
        finally:
            if connection is not None:
                connection.close()
    raise last_error


def resolve_direct_url(page_url, timeout=45, mirrors=True):
    """Landing page URL -> a signed, immediately-fetchable download URL.

    Thin wrapper over :func:`fflink.resolve`.  The result expires and is minted
    per request, so it must be fetched now rather than stored -- see the module
    docstring in :mod:`fflink` for the flow and why the manifest keeps the
    landing page instead.
    """
    if not page_url:
        raise FFHostError('no landing page URL to resolve')
    try:
        return fflink.resolve(page_url, timeout=timeout, mirrors=mirrors)
    except fflink.LinkError as exc:
        raise FFHostError(str(exc))


def check_url(url, timeout=45):
    """Liveness probe for a published payload (landing page or direct URL).

    ``publish_update.py verify`` uses this to catch links the service has
    already expired, which for a low-traffic private server is the failure you
    will actually hit.
    """
    return fflink.probe(url, timeout=timeout)


def estimated_expiry(uploaded_iso, downloads=0):
    """When a free-account file dies, per the service's published rules.

    Returns ``(iso_timestamp, days)``.  This is an estimate computed locally --
    the service exposes no expiry field, so treat it as a reminder to re-publish
    rather than as fact.
    """
    days = min(FREE_INITIAL_DAYS + FREE_DAYS_PER_DOWNLOAD * max(0, downloads),
               FREE_MAX_DAYS)
    try:
        stamp = time.strptime(uploaded_iso, '%Y-%m-%dT%H:%M:%SZ')
        epoch = time.mktime(stamp) - time.timezone
    except (ValueError, TypeError):
        epoch = time.time()
    return (time.strftime('%Y-%m-%dT%H:%M:%SZ',
                          time.gmtime(epoch + days * 86400)), days)


def keepalive(url, times=1, head_only=False, timeout=120, progress=None):
    """Download ``url`` ``times`` times to push its expiry date out.

    Each completed download buys 3 more days (to a 45-day ceiling), and 15
    downloads inside 45 days makes the file permanent.  ``head_only`` issues a
    one-byte ranged request instead of pulling the whole file: far cheaper, but
    whether the service counts a partial request as a download is *not*
    documented and has not been verified here -- so it is off by default.

    Each pass re-resolves the landing page, because the signed URL is per
    request; reusing one signature for fifteen downloads would not work.
    """
    results = []
    for attempt in range(times):
        if head_only:
            results.append(check_url(url, timeout=timeout))
            continue
        try:
            transferred = 0
            response, _resolved = fflink.open_stream(url, timeout=timeout)
            with response:
                while True:
                    block = response.read(_UPLOAD_BLOCK)
                    if not block:
                        break
                    transferred += len(block)
                    if progress:
                        progress('keepalive %d/%d' % (attempt + 1, times),
                                 transferred, None)
            results.append({'ok': True, 'status': 200, 'size': transferred,
                            'reason': ''})
        except fflink.LinkError as exc:
            results.append({'ok': False, 'status': None, 'size': None,
                            'reason': str(exc)})
        except (urllib.error.HTTPError, urllib.error.URLError,
                ssl.SSLError, OSError) as exc:
            results.append({'ok': False, 'status': None, 'size': None,
                            'reason': str(exc)})
    return results


def _human(size):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return '%.1f %s' % (size, unit)
        size /= 1024.0


def _cli_progress(label, sent, total):
    if total:
        pct = 100.0 * sent / total
        print('\r  %-28s %5.1f%%  %s / %s' % (label[:28], pct, _human(sent),
                                              _human(total)), end='', flush=True)
    else:
        print('\r  %-28s %s' % (label[:28], _human(sent)), end='', flush=True)


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(
        description='Talk to fuckingfast.net (upload, resolve, verify, keepalive).')
    parser.add_argument('--account-id', default=None,
                        help='account id for the Bearer token. Defaults to '
                             '$FF_ACCOUNT_ID, then dist/ff_account_id.txt')
    sub = parser.add_subparsers(dest='command', required=True)

    up = sub.add_parser('upload', help='upload one file and resolve its link')
    up.add_argument('path')
    up.add_argument('--name')
    up.add_argument('--parent-id')
    up.add_argument('--location-id')
    up.add_argument('--note')
    up.add_argument('--no-resolve', action='store_true')

    probe = sub.add_parser(
        'probe', help='upload a tiny throwaway file and dump the raw response')
    probe.add_argument('--keep', action='store_true',
                       help='do not delete the local temp file afterwards')
    probe.add_argument('--location-id', default=None,
                       help='storage region (default: dist/ff_location_id.txt)')

    res = sub.add_parser('resolve', help='landing page URL -> direct URL')
    res.add_argument('page_url')

    chk = sub.add_parser('check', help='is a direct URL still alive?')
    chk.add_argument('url')

    alive = sub.add_parser('keepalive', help='download a payload to extend expiry')
    alive.add_argument('url')
    alive.add_argument('--times', type=int, default=1)
    alive.add_argument('--head-only', action='store_true')

    sub.add_parser('account', help='show account info')
    sub.add_parser('locations', help='list storage locations')

    args = parser.parse_args(argv)
    args.account_id = resolve_account_id(args.account_id)
    if getattr(args, 'location_id', None) is not None or             args.command in ('upload', 'probe'):
        args.location_id = resolve_location_id(getattr(args, 'location_id', None))
    if args.command in ('upload', 'probe'):
        if args.account_id:
            print('Uploading under account %s...%s (owned upload, longer expiry)'
                  % (args.account_id[:3], args.account_id[-2:]))
        else:
            print('No account id found -- uploading ANONYMOUSLY (short expiry).')
            print('Save your id to dist/ff_account_id.txt to change that.')
        print()

    if args.command == 'account':
        if not args.account_id:
            parser.error('account requires --account-id or FF_ACCOUNT_ID')
        print(json.dumps(account_info(args.account_id), indent=2))
        return 0

    if args.command == 'locations':
        print(json.dumps(locations(args.account_id), indent=2))
        return 0

    if args.command == 'resolve':
        print(resolve_direct_url(args.page_url))
        return 0

    if args.command == 'check':
        result = check_url(args.url)
        print(json.dumps(result, indent=2))
        return 0 if result['ok'] else 1

    if args.command == 'keepalive':
        results = keepalive(args.url, times=args.times,
                            head_only=args.head_only, progress=_cli_progress)
        print()
        print(json.dumps(results, indent=2))
        return 0 if all(r['ok'] for r in results) else 1

    if args.command == 'probe':
        import tempfile
        handle, temp_path = tempfile.mkstemp(prefix='ttprobe_', suffix='.txt')
        with os.fdopen(handle, 'w') as fh:
            fh.write('Toontown launcher upload probe %s\n' % time.time())
        try:
            print('Uploading %s (%d bytes)...' % (temp_path,
                                                  os.path.getsize(temp_path)))
            result = upload(temp_path, account_id=args.account_id,
                            location_id=args.location_id,
                            progress=_cli_progress)
            print()
            print('--- raw response ---')
            print('status : %s' % result['status'])
            print('headers: %s' % json.dumps(result['headers'], indent=2))
            print('body   : %s' % result['body'])
            print('--- parsed ---')
            print('page_url  : %s   <- this is what goes in the manifest'
                  % result['page_url'])
            print('file_id   : %s' % result['file_id'])
            print('host sha  : %s' % (result.get('server_sha256') or '(none)'))
            print('expiry    : %s' % (result.get('expiry') or '(not reported)'))
            if result.get('expiry'):
                if args.account_id:
                    print('            ^ should be ~15 days for an owned upload.')
                    print('              Still ~4 days means the file did not')
                    print('              land in your account.')
                else:
                    print('            ^ anonymous uploads expire in ~4 days, not')
                    print('              the 15 the help page advertises. Save')
                    print('              your account id to fix this.')
            if result['page_url']:
                try:
                    signed = resolve_direct_url(result['page_url'])
                    print('resolved  : %s...' % signed[:88])
                    print('            ^ expires and is per-request; the')
                    print('              launcher re-resolves at download time')
                except FFHostError as exc:
                    print('resolved  : FAILED -- %s' % exc)
        finally:
            if not args.keep:
                try:
                    os.unlink(temp_path)
                except OSError:
                    pass
        return 0

    # upload
    result = upload(args.path, name=args.name, account_id=args.account_id,
                    parent_id=args.parent_id, location_id=args.location_id,
                    note=args.note, progress=_cli_progress)
    print()
    print('page_url: %s' % result['page_url'])
    if not args.no_resolve and result['page_url']:
        print('direct  : %s' % resolve_direct_url(result['page_url']))
    expiry, days = estimated_expiry(result['uploaded'])
    print('expires : ~%s (%d days, free account, before any downloads)'
          % (expiry, days))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
