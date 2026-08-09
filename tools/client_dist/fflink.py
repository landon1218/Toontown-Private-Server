"""Resolve a fuckingfast.net landing page into a fetchable download stream.

Shared by the publisher and the launcher, standard library only.

What the service actually does (established empirically -- none of this is in
their developer docs)::

    1.  GET https://fuckingfast.net/{id}
            The landing page carries the download control as
            hx-get="/{id}/download?t=<base64(expiry_ms)>.<hmac>"
            The token's timestamp is about an hour in the future.

    2.  GET https://fuckingfast.net/{id}/download?t=<token>   (hx-request: true)
            Answers 204 with  HX-Redirect: https://ts.fuckingfast.net/d/{id}?v=<sig>
            The v= signature is minted per request -- two calls a second apart
            return different values.

    3.  GET the ts.fuckingfast.net URL
            Serves the bytes, with Accept-Ranges: bytes, so downloads resume.

Two consequences drive the whole design:

*   **The signed step-3 URL cannot be stored.** It is per-request and short
    lived, so the manifest records the permanent ``https://fuckingfast.net/{id}``
    landing page instead and the launcher runs this resolve at download time.
*   **Browser-ish request headers are mandatory, TLS impersonation is not.**
    Requesting the landing page with only a User-Agent gets a flat 403; adding
    the ordinary Accept / Accept-Language / Sec-Fetch-* set that any browser
    sends makes it 200 from plain ``urllib``. That is worth knowing because the
    third-party scrapers for this site all reach for ``curl_cffi`` to fake a
    Chrome TLS fingerprint, which would have meant a compiled dependency inside
    the launcher. It is not needed.

Because step 1 parses HTML, this is the part most likely to break if they
redesign their front end. It is deliberately the *only* part that does, and
:func:`resolve` raises a message that says exactly what to re-check.
"""

import re
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
              '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')

PRIMARY_HOST = 'fuckingfast.net'
# From the service's own /proxy page, for ISPs that block the primary.
MIRRORS = ('fuckingfast.net', 'bzzhr.co', 'bzzhr.to', 'buzzheavier.com')
DOWNLOAD_HOSTS = ('ts.fuckingfast.net', 'ts.bzzhr.co', 'ts.buzzheavier.com')

_TOKEN_RE = re.compile(r'hx-get="(/[^"]*?/download\?t=[^"]+)"')

# Sent on every request. Omitting these is what produces a 403.
_COMMON = {
    'User-Agent': USER_AGENT,
    'Accept-Language': 'en-US,en;q=0.9',
    # 'identity' keeps urllib from having to inflate anything itself.
    'Accept-Encoding': 'identity',
    'sec-ch-ua': '"Chromium";v="126", "Not:A-Brand";v="24"',
    'sec-ch-ua-mobile': '?0',
    'sec-ch-ua-platform': '"Windows"',
}

_NAVIGATE = {
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,'
              'image/avif,image/webp,*/*;q=0.8',
    'Upgrade-Insecure-Requests': '1',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
}


class LinkError(Exception):
    """The landing page could not be turned into a download URL."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep 30x/204 responses intact so their headers stay readable."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def headers(kind='navigate', referer=None, extra=None):
    result = dict(_COMMON)
    if kind == 'navigate':
        result.update(_NAVIGATE)
    elif kind == 'htmx':
        result.update({'Accept': '*/*', 'hx-request': 'true',
                       'hx-target': 'contents',
                       'Sec-Fetch-Dest': 'empty', 'Sec-Fetch-Mode': 'cors',
                       'Sec-Fetch-Site': 'same-origin'})
    elif kind == 'download':
        result.update({'Accept': '*/*', 'Sec-Fetch-Dest': 'document',
                       'Sec-Fetch-Mode': 'navigate',
                       'Sec-Fetch-Site': 'cross-site'})
    if referer:
        result['Referer'] = referer
        if 'hx-request' in result:
            result['hx-current-url'] = referer
    if extra:
        result.update(extra)
    return result


def is_page_url(url):
    """True if ``url`` is a fuckingfast landing page needing resolution."""
    if not url:
        return False
    host = urllib.parse.urlparse(url).netloc.lower()
    return any(host == m or host.endswith('.' + m) for m in MIRRORS) and \
        not any(host.startswith(prefix.split('.')[0] + '.')
                for prefix in DOWNLOAD_HOSTS if host == prefix)


def page_url_for(file_id, host=PRIMARY_HOST):
    return 'https://%s/%s' % (host, file_id)


def file_id_from(url):
    path = urllib.parse.urlparse(url).path.strip('/')
    return path.split('/')[0].split('#')[0] if path else ''


def resolve(page_url, timeout=45, mirrors=True):
    """Landing page URL -> a signed, immediately-fetchable download URL.

    The result is short lived and per-request: fetch it now, do not store it.
    """
    file_id = file_id_from(page_url)
    if not file_id:
        raise LinkError('no file id in %r' % page_url)

    origin = urllib.parse.urlparse(page_url).netloc or PRIMARY_HOST
    hosts = [origin] + ([h for h in MIRRORS if h != origin] if mirrors else [])

    problems = []
    for host in hosts:
        landing = page_url_for(file_id, host)
        try:
            token_path = _fetch_token(landing, timeout)
            return _fetch_signed(host, token_path, landing, timeout)
        except LinkError as exc:
            problems.append('%s: %s' % (host, exc))
        except (urllib.error.HTTPError, urllib.error.URLError, OSError) as exc:
            problems.append('%s: %s' % (host, exc))

    raise LinkError(
        'could not resolve a download URL for %s.\n'
        'Tried: %s\n'
        'The site\'s download flow may have changed. Re-check the landing page '
        'for its hx-get="/{id}/download?t=..." control and update '
        'tools/client_dist/fflink.py (then re-sync the launcher with '
        'launcher/build_launcher.py --sync).' % (page_url, '; '.join(problems)))


def _fetch_token(landing_url, timeout):
    request = urllib.request.Request(landing_url, headers=headers('navigate'))
    with urllib.request.urlopen(request, timeout=timeout) as response:
        html = response.read().decode('utf-8', 'replace')
    match = _TOKEN_RE.search(html)
    if not match:
        if 'not found' in html.lower() or 'expired' in html.lower():
            raise LinkError(
                'the file is gone -- the host expires free uploads that are not '
                'downloaded often enough')
        raise LinkError('no download token found on the landing page')
    return match.group(1)


def _fetch_signed(host, token_path, landing_url, timeout):
    url = 'https://%s%s' % (host, token_path)
    request = urllib.request.Request(
        url, headers=headers('htmx', referer=landing_url))
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            signed = response.headers.get('HX-Redirect') or \
                response.headers.get('hx-redirect')
    except urllib.error.HTTPError as exc:
        signed = exc.headers.get('HX-Redirect') if exc.headers else None
        if not signed:
            raise LinkError('token request failed: HTTP %s' % exc.code)
    if not signed:
        raise LinkError('token request returned no HX-Redirect header')
    if signed.rstrip('/') == landing_url.rstrip('/'):
        # Pointing back at the landing page means the token was missing or
        # stale; treating that as a download URL is what silently produced an
        # HTML file instead of a zip before this was understood.
        raise LinkError('token was rejected (redirected back to the page)')
    return signed


def open_stream(url, range_start=0, timeout=120, resolve_timeout=45):
    """Open a readable response for ``url``, resolving a landing page first.

    Always re-resolves rather than reusing a signature, so a download resumed
    an hour after it stalled still gets a currently-valid URL.  Returns
    ``(response, resolved_url)``.
    """
    target = resolve(url, timeout=resolve_timeout) if is_page_url(url) else url
    extra = {'Range': 'bytes=%d-' % range_start} if range_start else None
    request = urllib.request.Request(
        target, headers=headers('download', referer='https://%s/' % PRIMARY_HOST,
                                extra=extra))
    return urllib.request.urlopen(request, timeout=timeout), target


def probe(url, timeout=45):
    """Liveness check. Returns ``{"ok", "status", "size", "reason"}``."""
    try:
        response, _resolved = open_stream(url, range_start=0, timeout=timeout)
        with response:
            size = response.headers.get('Content-Length')
            return {'ok': True, 'status': response.status,
                    'size': int(size) if size and size.isdigit() else None,
                    'reason': ''}
    except LinkError as exc:
        return {'ok': False, 'status': None, 'size': None, 'reason': str(exc)}
    except urllib.error.HTTPError as exc:
        return {'ok': False, 'status': exc.code, 'size': None,
                'reason': 'HTTP %s %s' % (exc.code, exc.reason)}
    except (urllib.error.URLError, OSError) as exc:
        return {'ok': False, 'status': None, 'size': None, 'reason': str(exc)}
