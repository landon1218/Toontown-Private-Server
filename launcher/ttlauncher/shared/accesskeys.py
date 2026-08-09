"""Issue, revoke, and check the access keys that gate the launcher.

The launcher never carries the key list.  Each published manifest embeds a
salted SHA-256 of every *live* key, and because the manifest is Ed25519-signed a
player cannot add their own key by editing the JSON.  Revoking is therefore just
"republish without that hash" -- no new launcher build, no server change.

Be clear-eyed about what this buys: it stops casual sharing of the download, and
it lets you cut off one person without cutting off everybody.  It is not a
security boundary.  Anyone willing to edit the launcher, or to run the bundled
``ppython -m toontown.launcher.QuickStartLauncher`` directly, walks straight
past it.  The only gate that genuinely holds is server-side -- which is why
:func:`normalize` is also used to hand the key to the game process as
``TT_ACCESS_KEY``, so the login path can start enforcing it later with no change
to anything already in players' hands.
"""

import hashlib
import json
import os
import secrets
import time

# Crockford-style base32: no I, L, O, or U, so a key read off a Discord message
# cannot be mistyped in the ways people actually mistype.
_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
_GROUPS = 3
_GROUP_LEN = 5
_PREFIX = 'TT'

# Characters players type when they meant something else.
_FOLD = {'I': '1', 'L': '1', 'O': '0', 'U': 'V'}


def generate_key():
    """A fresh key like ``TT-4KD9M-P2XQ7-WR3NF`` (75 bits of entropy)."""
    groups = [
        ''.join(secrets.choice(_ALPHABET) for _ in range(_GROUP_LEN))
        for _ in range(_GROUPS)
    ]
    return '-'.join([_PREFIX] + groups)


def normalize(key):
    """Canonical form for hashing and comparison.

    Uppercases, drops separators and whitespace, folds lookalike characters, and
    strips the cosmetic ``TT`` prefix.  ``tt 4kd9m p2xq7 wr3nf`` and
    ``TT-4KD9M-P2XQ7-WR3NF`` normalize identically.
    """
    if not key:
        return ''
    cleaned = ''.join(
        ch for ch in str(key).upper() if ch.isalnum()
    )
    if cleaned.startswith(_PREFIX):
        cleaned = cleaned[len(_PREFIX):]
    return ''.join(_FOLD.get(ch, ch) for ch in cleaned)


def looks_like_key(key):
    """Cheap client-side shape check, so the UI can reject typos before I/O."""
    norm = normalize(key)
    return len(norm) == _GROUPS * _GROUP_LEN and all(
        ch in _ALPHABET for ch in norm)


def hash_key(key, salt):
    """Salted digest of one key. ``salt`` is a hex string from the manifest."""
    return hashlib.sha256(
        bytes.fromhex(salt) + normalize(key).encode('ascii')).hexdigest()


def new_salt():
    """A fresh per-release salt, so hashes cannot be correlated across releases."""
    return secrets.token_hex(16)


def build_access_block(keys, salt=None, enabled=True):
    """The ``access`` block for a manifest, from an iterable of plaintext keys.

    ``enabled`` is explicit rather than inferred from whether ``keys`` is empty.
    Those two states must not be conflated: revoking the last outstanding key
    leaves an empty list, and if that meant "ungated" then revoking everybody
    would let *everybody* in -- the exact opposite of the intent.
    """
    salt = salt or new_salt()
    return {
        'enabled': bool(enabled),
        'salt': salt,
        'keys': sorted({hash_key(key, salt) for key in keys}),
    }


def gate_active(access_block):
    """True if this release requires a key.

    A missing block means no gate was declared (``--no-access-gate``).  A block
    with ``enabled: false`` is an explicitly disabled gate.  Anything else gates,
    including a block whose key list is empty.
    """
    if not access_block:
        return False
    return bool(access_block.get('enabled', True))


def check_key(key, access_block):
    """True if ``key`` is live according to a (already signature-verified) block.

    An empty key list on an active gate denies everyone, which is what revoking
    every key should mean.
    """
    if not gate_active(access_block):
        return True
    salt = access_block.get('salt')
    if not salt:
        return False
    return hash_key(key, salt) in set(access_block['keys'])


class KeyStore:
    """The publisher's plaintext key list (``tools/client_dist/access_keys.json``).

    Plaintext is kept deliberately: it is the only way to re-emit a key to the
    player who lost it, and to rebuild the hash block under a new salt on every
    publish.  Keep the file out of the client bundle -- ``build_client.py``
    excludes the whole ``tools/`` tree, so that happens by default.
    """

    def __init__(self, path):
        self.path = path
        self.entries = []
        if os.path.exists(path):
            self.load()

    def load(self):
        with open(self.path, 'r') as fh:
            data = json.load(fh)
        self.entries = data.get('keys', [])
        return self

    def save(self):
        directory = os.path.dirname(os.path.abspath(self.path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w') as fh:
            json.dump({'keys': self.entries}, fh, indent=2, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, self.path)
        return self

    def issue(self, label=None, note=''):
        """Mint a key.

        With a ``label`` this is idempotent -- re-issuing for the same person
        returns their existing live key rather than a second one.  Without a
        label every call mints a fresh key, which is the right behaviour when
        handing out a batch to strangers: the key itself is the identity, and
        who holds it only becomes known when they claim it.
        """
        if label:
            existing = self.find(label=label, live_only=True)
            if existing:
                return existing[0]
        entry = {
            'key': generate_key(),
            'label': label or '',
            'note': note,
            'issued': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'revoked': None,
        }
        self.entries.append(entry)
        return entry

    def issue_many(self, count, note=''):
        """Mint ``count`` unlabelled keys and return them."""
        return [self.issue(None, note) for _ in range(max(1, count))]

    def revoke(self, key_or_label):
        """Revoke by key or by label. Returns the entries that changed."""
        target = normalize(key_or_label)
        changed = []
        stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        for entry in self.entries:
            if entry.get('revoked'):
                continue
            if normalize(entry['key']) == target or \
                    entry.get('label', '').lower() == str(key_or_label).lower():
                entry['revoked'] = stamp
                changed.append(entry)
        return changed

    def find(self, label=None, key=None, live_only=False):
        results = []
        for entry in self.entries:
            if live_only and entry.get('revoked'):
                continue
            if label is not None and \
                    entry.get('label', '').lower() != label.lower():
                continue
            if key is not None and normalize(entry['key']) != normalize(key):
                continue
            results.append(entry)
        return results

    def live_keys(self):
        return [e['key'] for e in self.entries if not e.get('revoked')]


class ClaimLog:
    """Which username has been seen using which key.

    Written by whatever reporting channel is enabled (see the launcher's
    ``report_claim``); read by the key tool so a key can be traced back to a
    person before revoking it.  Missing file simply means nothing has claimed a
    key yet, which is also the state before any reporting channel exists.

    Keyed by :func:`normalize`d key so formatting differences never split one
    key into two records.
    """

    def __init__(self, path):
        self.path = path
        self.claims = {}
        # account name -> normalized key. This is what makes revocation bite:
        # once an account has been seen using a key it is bound to that key, so
        # revoking the key locks the account out instead of merely stopping new
        # installs.
        self.bindings = {}
        if os.path.exists(path):
            self.load()

    def load(self):
        try:
            with open(self.path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            self.claims = data.get('claims', {})
            self.bindings = data.get('bindings', {})
        except (OSError, ValueError):
            self.claims = {}
            self.bindings = {}
        return self

    def save(self):
        directory = os.path.dirname(os.path.abspath(self.path))
        if directory:
            os.makedirs(directory, exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump({'claims': self.claims, 'bindings': self.bindings},
                      fh, indent=2, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, self.path)
        return self

    def bind(self, username, key):
        """Tie ``username`` to ``key`` permanently (first claim wins)."""
        norm = normalize(key)
        if not username or not norm:
            return None
        self.bindings.setdefault(str(username).lower(), norm)
        return self.bindings[str(username).lower()]

    def binding_for(self, username):
        """The normalized key this account is bound to, or None."""
        return self.bindings.get(str(username or '').lower())

    def accounts_for(self, key):
        """Every account bound to ``key``."""
        norm = normalize(key)
        return sorted(user for user, bound in self.bindings.items()
                      if bound == norm)

    def record(self, key, username):
        """Note that ``username`` used ``key``. Keeps every name seen."""
        norm = normalize(key)
        if not norm or not username:
            return None
        stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        entry = self.claims.setdefault(
            norm, {'usernames': [], 'first_seen': stamp, 'count': 0})
        if username not in entry['usernames']:
            entry['usernames'].append(username)
        entry['last_seen'] = stamp
        entry['count'] = entry.get('count', 0) + 1
        return entry

    def for_key(self, key):
        return self.claims.get(normalize(key))

    def usernames_for(self, key):
        entry = self.for_key(key)
        return list(entry.get('usernames') or []) if entry else []
