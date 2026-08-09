"""Release notes: the recent ones ride in the manifest, the rest are archived.

The manifest carries ``changelogs`` -- the newest :data:`RECENT_LIMIT` releases,
newest first -- because it is fetched on every single launch and has to stay a
few KB.  The complete history back to the first build is a separate document
published beside the manifest, pinned by SHA-256 inside the signed manifest and
only fetched when a player asks to see everything.

Older manifests only have the single ``changelog`` string.  ``entries_from()``
turns either shape into the same list, so a launcher built today still shows
something sensible when pointed at an old release.
"""

import calendar
import json
import time

from .shared import manifest as manifest_mod

RECENT_LIMIT = manifest_mod.CHANGELOG_RECENT

_MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July',
           'August', 'September', 'October', 'November', 'December')


def parse_time(stamp):
    """``2026-07-29T18:04:11Z`` -> struct_time, or ``None``."""
    if not stamp:
        return None
    for pattern in ('%Y-%m-%dT%H:%M:%SZ', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            return time.strptime(stamp, pattern)
        except (ValueError, TypeError):
            continue
    return None


def pretty_date(stamp):
    parsed = parse_time(stamp)
    if not parsed:
        return ''
    return '%s %d, %d' % (_MONTHS[parsed.tm_mon - 1], parsed.tm_mday,
                          parsed.tm_year)


def heading(entry):
    date = pretty_date(entry.get('released'))
    version = entry.get('version') or '?'
    return '%s  --  %s' % (version, date) if date else str(version)


def normalise(entry):
    return {
        'version': str(entry.get('version') or '?'),
        'released': entry.get('released') or '',
        'changelog': (entry.get('changelog') or '').strip(),
    }


def sort_key(entry):
    """Newest first. Falls back to version text when a date is missing."""
    parsed = parse_time(entry.get('released'))
    stamp = calendar.timegm(parsed) if parsed else 0
    return (stamp, entry.get('version') or '')


def entries_from(body):
    """The release notes carried inside a manifest body, newest first."""
    listed = body.get('changelogs')
    if isinstance(listed, list) and listed:
        entries = [normalise(e) for e in listed if isinstance(e, dict)]
    else:
        # Pre-history manifest: one release, one string.
        entries = [normalise({'version': body.get('version'),
                              'released': body.get('released'),
                              'changelog': body.get('changelog')})]
    entries.sort(key=sort_key, reverse=True)
    return entries[:RECENT_LIMIT]


def parse_history(raw):
    """Parse the archive document into entries, newest first.

    Accepts either the document we publish (``{"releases": [...]}``) or a bare
    list, so hand-written archives work too.
    """
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode('utf-8')
    if isinstance(raw, str):
        raw = json.loads(raw)
    if isinstance(raw, dict):
        raw = raw.get('releases') or raw.get('changelogs') or []
    if not isinstance(raw, list):
        raise ValueError('the changelog archive is not a list of releases')
    entries = [normalise(e) for e in raw if isinstance(e, dict)]
    entries.sort(key=sort_key, reverse=True)
    return entries


def history_url(body, manifest_url):
    """Where the full archive lives.

    The publisher records an explicit URL once it knows one.  Before that -- and
    whenever the manifest is served from a mirror -- the archive is simply the
    sibling of the manifest that was actually fetched, which is how it is
    published: both files go into the same gist.
    """
    reference = body.get('history') or {}
    url = reference.get('url')
    if url:
        return url
    if not manifest_url:
        return None
    base, slash, _name = manifest_url.rpartition('/')
    if not slash:
        return None
    return base + '/' + manifest_mod.CHANGELOG_FILE


def has_history(body):
    """True when the manifest points at an archive worth offering to fetch."""
    reference = body.get('history') or {}
    return bool(reference.get('sha256'))
