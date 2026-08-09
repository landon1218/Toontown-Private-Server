"""The local accounts file, and the token the client logs in with.

``astron/databases/accounts.json`` maps a normalized username to a record:

    "landonthebest": {
        "username":   "landonthebest",   # as typed, for display
        "accountId":  100000014,         # Astron doId, 0 until first login
        "accessLevel": "SYSTEM_ADMIN",
        "algorithm": "pbkdf2_sha256", "iterations": ..., "salt": ..., "hash": ...,
        "accessKey":  "EGNQENCG1F2JB0R", # normalized signup key, "" if none
        "hwid":       "a1b2...",         # machine it was created on, "" if none
        "created":    "2026-07-30T17:49:51Z"
    }

Two older shapes still appear and must keep working: a bare integer (the
pre-password ``LOGIN_TOKEN`` accounts, ``"dev": 100000000``) and a record with no
``accessKey``/``hwid`` (everything made before the signup gate existed).  A
missing field means "not enrolled", never "empty and therefore wrong" -- the gate
reads them that way so nobody's existing account locks itself.

**This module is shared with the client**, which is why it imports nothing but
the standard library and why it holds no policy: it can say whether a password
matches, not whether the account may log in.  That decision belongs to
``AccessKeyGateUD`` and runs on the server only.
"""

import base64
import hashlib
import hmac
import json
import os
import re
import time


DEFAULT_ACCOUNT_DB_FILE = os.path.join('astron', 'databases', 'accounts.json')
PASSWORD_ALGORITHM = 'pbkdf2_sha256'
PASSWORD_ITERATIONS = 120000

TOKEN_TYPE = 'local-account'

# Letters, digits, underscore and hyphen. Deliberately narrow: the name becomes
# a JSON object key, a log line, and part of a filename in a few server paths,
# and none of those want spaces or control characters in them.
USERNAME_RE = re.compile(r'^[A-Za-z0-9_-]+$')
USERNAME_MIN = 3
USERNAME_MAX = 20


def normalizeUsername(username):
    return username.strip().lower()


def utcstamp():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


def validateUsername(username, minLength=USERNAME_MIN):
    """``None`` if the name is usable, otherwise why it is not.

    Returned strings are shown to the player as-is, so they say what to do
    rather than what went wrong.
    """
    name = (username or '').strip()
    if not name:
        return 'Please enter an account name.'
    if len(name) < minLength:
        return 'Your account name must be at least %d characters long.' % minLength
    if len(name) > USERNAME_MAX:
        return 'Your account name can be at most %d characters long.' % USERNAME_MAX
    if not USERNAME_RE.match(name):
        return ('Account names can only use letters, numbers, hyphens and '
                'underscores.')
    return None


def validatePassword(password, minLength=3):
    if not password:
        return 'Please enter a password.'
    if len(password) < minLength:
        return 'Your password must be at least %d characters long.' % minLength
    return None


def loadAccounts(path=DEFAULT_ACCOUNT_DB_FILE):
    if not os.path.exists(path):
        return {}

    with open(path, 'r') as file:
        data = json.load(file)

    if not isinstance(data, dict):
        raise ValueError('Account database must contain a JSON object.')

    return data


def saveAccounts(accounts, path=DEFAULT_ACCOUNT_DB_FILE):
    directory = os.path.dirname(path)
    if directory and not os.path.exists(directory):
        os.makedirs(directory)

    tempPath = '%s.tmp' % path
    with open(tempPath, 'w') as file:
        json.dump(accounts, file, indent=2, sort_keys=True)
        file.write('\n')

    os.replace(tempPath, path)


def makePasswordHash(password, iterations=PASSWORD_ITERATIONS):
    salt = os.urandom(16)
    passwordBytes = password.encode('utf-8')
    digest = hashlib.pbkdf2_hmac('sha256', passwordBytes, salt, iterations)
    return {
        'algorithm': PASSWORD_ALGORITHM,
        'iterations': iterations,
        'salt': base64.b64encode(salt).decode('ascii'),
        'hash': base64.b64encode(digest).decode('ascii')
    }


def verifyPassword(password, account):
    if not isinstance(account, dict):
        return False

    if account.get('algorithm') != PASSWORD_ALGORITHM:
        return False

    try:
        iterations = int(account['iterations'])
        salt = base64.b64decode(account['salt'].encode('ascii'))
        expected = base64.b64decode(account['hash'].encode('ascii'))
    except (KeyError, TypeError, ValueError):
        return False

    digest = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, iterations)
    return hmac.compare_digest(digest, expected)


def buildLoginToken(username, password, hwid=''):
    return json.dumps({
        'type': TOKEN_TYPE,
        'username': username,
        'password': password,
        'hwid': hwid or ''
    }, separators=(',', ':'))


def buildCreateAccountToken(username, password, accessKey, hwid=''):
    """The signup form, sent through the same ``requestLogin`` field.

    Creation rides on the login message rather than a new one because
    ``requestLogin(string)`` already existed: adding a ``.dc`` field would change
    the file's hash and lock out every client already installed, for a message
    that is sent at most once per account.
    """
    return json.dumps({
        'type': TOKEN_TYPE,
        'create': True,
        'username': username,
        'password': password,
        'accessKey': accessKey or '',
        'hwid': hwid or ''
    }, separators=(',', ':'))


def buildPlayToken(playToken, hwid=''):
    """The old passwordless ``LOGIN_TOKEN`` form, carrying a machine id.

    Kept for the development batch files.  The machine id is what makes it safe
    to keep: a passwordless login is only accepted for an account that is already
    pinned to a machine, so knowing the token is not enough.
    """
    return json.dumps({
        'type': TOKEN_TYPE,
        'legacy': playToken,
        'hwid': hwid or ''
    }, separators=(',', ':'))


def parseLoginToken(token):
    """Decode whatever the client sent.

    A legacy result carries ``legacyToken``; anything else is a username and
    password, with ``create`` set when this is a signup.  Both may carry
    ``hwid``.  Unparseable input is treated as a bare play token, which is what
    every pre-JSON client sends.
    """
    try:
        data = json.loads(token)
    except (TypeError, ValueError):
        return {'legacyToken': token, 'hwid': ''}

    if not isinstance(data, dict) or data.get('type') != TOKEN_TYPE:
        return {'legacyToken': token, 'hwid': ''}

    hwid = str(data.get('hwid') or '')
    if data.get('legacy'):
        return {'legacyToken': data['legacy'], 'hwid': hwid}

    return {
        'username': data.get('username', ''),
        'password': data.get('password', ''),
        'create': bool(data.get('create')),
        'accessKey': str(data.get('accessKey') or ''),
        'hwid': hwid
    }


def createAccountRecord(username, password, accessLevel='NO_ACCESS', accountId=0,
                        accessKey='', hwid=''):
    record = {
        'username': username.strip(),
        'accountId': int(accountId or 0),
        'accessLevel': accessLevel,
        'created': utcstamp(),
        **makePasswordHash(password)
    }
    # Only written when there is something to write: an absent field is how the
    # gate recognises an account that predates the signup flow.
    if accessKey:
        record['accessKey'] = accessKey
    if hwid:
        record['hwid'] = hwid
    return record


def upsertAccount(username, password, accessLevel='SYSTEM_ADMIN',
                  path=DEFAULT_ACCOUNT_DB_FILE, accessKey='', hwid=''):
    accounts = loadAccounts(path)
    key = normalizeUsername(username)
    existing = accounts.get(key)
    accountId = 0
    if isinstance(existing, dict):
        accountId = existing.get('accountId', 0)
        # Re-running the admin tool to change a password must not silently
        # unpin the account from its machine or forget which key made it.
        accessKey = accessKey or existing.get('accessKey', '')
        hwid = hwid or existing.get('hwid', '')
    elif isinstance(existing, int):
        accountId = existing

    accounts[key] = createAccountRecord(username, password, accessLevel,
                                        accountId, accessKey, hwid)
    saveAccounts(accounts, path)
    return key, accounts[key]


def accountsUsingKey(accounts, normalizedKey):
    """Every account whose signup used ``normalizedKey`` (already normalized)."""
    if not normalizedKey:
        return []
    found = []
    for name, account in (accounts or {}).items():
        if isinstance(account, dict) and \
                account.get('accessKey', '') == normalizedKey:
            found.append(name)
    return sorted(found)
