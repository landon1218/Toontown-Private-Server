"""Who is allowed to make an account, and from which machine they may use it.

Two controls, both enforced here on the server because anything enforced in the
client is enforced on the player's own computer:

**The access key gates signup, once.**
    A key is spent when it creates an account.  From then on the player logs in
    with a username and password like anywhere else and never sees the key
    again -- but the account remembers which key made it, so revoking that key
    still shuts the account down.  That is the whole point of handing keys out
    one at a time: a key is a person, and revoking it removes that person
    without touching anybody else.

**The machine id pins the account to one computer.**
    The id of the machine an account was created on is stored with it, and a
    login presenting a different id is refused.  Accounts made before this
    existed have no id stored and are not pinned; see ``hwid-lock-legacy-accounts``
    if you want them adopted on next login.

Neither is a security boundary.  Both run against values the client chooses to
send, and the client is on the player's machine.  They stop an account being
handed around a Discord; they do not stop somebody who edits the client.  The
password check is the part that actually holds.

Configuration (server side only; ``build_client.py`` strips all of it):

    want-access-key-gate            #t    a key is required to create an account
    allow-account-creation          #t    the in-game signup screen works at all
    access-key-single-use           #t    one key creates exactly one account
    access-key-revoke-locks-account #t    revoking a key locks out its account
    want-hwid-lock                  #t    accounts are pinned to their machine
    hwid-lock-legacy-accounts       #f    also pin accounts that predate the lock
    allow-legacy-playtoken-login    #f    accept passwordless LOGIN_TOKEN logins
    access-key-file                       defaults to tools/client_dist/access_keys.json
    access-key-claims-file                defaults to data/key_claims.json
"""

import os
import sys

from direct.directnotify import DirectNotifyGlobal
from panda3d.core import ConfigVariableBool, ConfigVariableString

from otp.login import HardwareId

notify = DirectNotifyGlobal.directNotify.newCategory('AccessKeyGate')

# Pre-JSON clients appended their key to the login token behind this separator.
# Still split off so one of those never turns its key into part of a username.
DELIMITER = '\x1f'

DEFAULT_KEY_FILE = os.path.join('tools', 'client_dist', 'access_keys.json')
DEFAULT_CLAIMS_FILE = os.path.join('data', 'key_claims.json')

# Return codes the login screen understands. 12 and 129 are spoken for -- the
# client renders them as "Bad password" and "User name not found" and throws the
# server's message away -- so everything else here uses a code the client does
# not recognise, which is the path that shows ``respString`` verbatim.
REJECT_CODE = 60
BAD_PASSWORD_CODE = 12
NO_SUCH_USER_CODE = 129


def _import_accesskeys():
    """Load the shared key module that the publisher also uses.

    Imported lazily and by path so this file has no import-time dependency on
    the tools tree: a server checkout without ``tools/`` still starts, it just
    cannot validate keys -- and therefore refuses to create accounts, rather
    than creating them ungated.
    """
    try:
        from tools.client_dist import accesskeys
        return accesskeys
    except ImportError:
        pass
    root = os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from tools.client_dist import accesskeys
        return accesskeys
    except ImportError as exc:
        notify.warning('cannot import tools.client_dist.accesskeys (%s) -- '
                       'access keys cannot be checked' % exc)
        return None


def split_token(login_token):
    """``(token, trailing_key_or_None)`` for pre-JSON clients."""
    if login_token and DELIMITER in login_token:
        token, _sep, key = login_token.rpartition(DELIMITER)
        return token, (key.strip() or None)
    return login_token, None


class Verdict:
    """Outcome of a gate check, plus whatever the caller needs to store."""

    def __init__(self, ok, reason='', code=REJECT_CODE, value=None):
        self.ok = ok
        self.reason = reason
        self.code = code
        self.value = value

    def __bool__(self):
        return self.ok


class AccessKeyGate:
    def __init__(self):
        self.enabled = ConfigVariableBool('want-access-key-gate', True).value
        self.allow_signup = ConfigVariableBool('allow-account-creation', True).value
        self.single_use = ConfigVariableBool('access-key-single-use', True).value
        self.revoke_locks = ConfigVariableBool(
            'access-key-revoke-locks-account', True).value
        self.hwid_lock = ConfigVariableBool('want-hwid-lock', True).value
        self.hwid_lock_legacy = ConfigVariableBool(
            'hwid-lock-legacy-accounts', False).value
        self.allow_play_token = ConfigVariableBool(
            'allow-legacy-playtoken-login', False).value
        self.key_file = ConfigVariableString(
            'access-key-file', DEFAULT_KEY_FILE).value
        self.claims_file = ConfigVariableString(
            'access-key-claims-file', DEFAULT_CLAIMS_FILE).value
        self._accesskeys = _import_accesskeys()
        self._key_mtime = None
        self._live = set()
        self._known = set()
        if self._accesskeys:
            self._load_keys()
        notify.info('signup gate: key required=%s, single use=%s, '
                    'hwid lock=%s, play tokens=%s'
                    % (self.enabled, self.single_use, self.hwid_lock,
                       self.allow_play_token))

    # ---- key list -------------------------------------------------------
    def _load_keys(self, force=False):
        """Re-read the key file when it changes, so revoking takes effect
        without restarting the UberDOG."""
        if not self._accesskeys:
            return
        try:
            mtime = os.path.getmtime(self.key_file)
        except OSError:
            if force or self._key_mtime is not None:
                notify.warning('access key file missing: %s' % self.key_file)
            self._key_mtime = None
            self._live, self._known = set(), set()
            return
        if not force and mtime == self._key_mtime:
            return
        self._key_mtime = mtime
        store = self._accesskeys.KeyStore(self.key_file)
        normalize = self._accesskeys.normalize
        self._live = {normalize(k) for k in store.live_keys()}
        self._known = {normalize(e['key']) for e in store.entries}
        notify.info('loaded %d live access key(s)' % len(self._live))

    def normalizeKey(self, key):
        if not key:
            return ''
        if not self._accesskeys:
            return str(key).strip().upper()
        return self._accesskeys.normalize(key)

    def _claims(self):
        return self._accesskeys.ClaimLog(self.claims_file)

    # ---- signup ---------------------------------------------------------
    def checkSignup(self, accessKey, accounts):
        """May a new account be created with ``accessKey``?

        ``accounts`` is the whole account map, which is what makes single use
        authoritative: the accounts file is the thing that survives, so "has
        this key already been spent" is answered by looking for an account
        holding it rather than by a side log that could drift.

        On success ``verdict.value`` is the normalized key to store.
        """
        if not self.allow_signup:
            return Verdict(False, 'New accounts are closed on this server right '
                                  'now. Ask the server owner for one.')
        if not self.enabled:
            return Verdict(True, value='')

        if not self._accesskeys:
            # Fail closed. An ungated signup screen on a server that meant to
            # gate it is worse than a signup screen that is temporarily broken.
            notify.warning('refusing signup: the key list cannot be read')
            return Verdict(False, 'The server cannot check access keys right '
                                  'now. Try again later.')

        self._load_keys()
        presented = self.normalizeKey(accessKey)
        if not presented:
            return Verdict(False, 'An access key is required to make an '
                                  'account. Ask the server owner for one.')
        if presented not in self._known:
            return Verdict(False, 'That access key is not recognised. Check for '
                                  'typos -- keys look like TT-4KD9M-P2XQ7-WR3NF.')
        if presented not in self._live:
            return Verdict(False, 'That access key has been revoked.')

        if self.single_use:
            from otp.login.LocalAccountDB import accountsUsingKey
            existing = accountsUsingKey(accounts, presented)
            if existing:
                return Verdict(False, 'That access key has already been used to '
                                      'make an account. Each key is good for '
                                      'one account.')
        return Verdict(True, value=presented)

    # ---- login ----------------------------------------------------------
    def checkAccountKey(self, username, account):
        """Is the key this account was made with still live?"""
        if not self.revoke_locks or not self._accesskeys:
            return Verdict(True)
        stored = account.get('accessKey', '')
        if not stored:
            # Predates the gate, or was made by hand with the admin tool.
            return Verdict(True)
        self._load_keys()
        if stored not in self._live:
            notify.info('refusing %s: signup key is revoked' % username)
            return Verdict(False, 'This account has been suspended. Contact the '
                                  'server owner if you think that is a mistake.')
        return Verdict(True)

    def checkHardware(self, username, account, hwid):
        """Is this login coming from the machine the account is pinned to?

        On success ``verdict.value`` is the id to adopt, or ``None`` to leave the
        record alone -- so a caller that has never stored one can pin it here
        without this method needing to write to the database itself.
        """
        if not self.hwid_lock:
            return Verdict(True)

        stored = HardwareId.normalize(account.get('hwid', ''))
        presented = HardwareId.normalize(hwid)

        if not stored:
            if self.hwid_lock_legacy and presented:
                return Verdict(True, value=presented)
            return Verdict(True)

        if not presented:
            # An account is pinned but the client sent nothing to compare
            # against: an old build, or one with the machine id stripped out.
            notify.info('refusing %s: pinned account sent no machine id'
                        % username)
            return Verdict(False, 'This account is locked to one computer, and '
                                  'this copy of the game is too old to prove '
                                  'which one. Update through the launcher.')

        if presented != stored:
            # Both ids in full, because this line is how the account gets
            # unlocked: paste the presented one into
            # "manage_accounts.py pin <name> --hwid <id>" when the player really
            # has moved machines.
            notify.warning('refusing %s: machine id %s does not match the '
                           'pinned %s' % (username, presented, stored))
            return Verdict(False, 'This account can only be used on the computer '
                                  'it was created on. Contact the server owner '
                                  'if you have changed computers.')
        return Verdict(True)

    def checkPlayToken(self, name, account):
        """Passwordless ``LOGIN_TOKEN`` logins, for the development batch files.

        Off by default.  Even when on, it never creates an account and never
        accepts one that is not pinned to a machine -- otherwise knowing the
        string ``dev`` would be a login, and every other control here would be
        beside the point.
        """
        if not self.allow_play_token:
            return Verdict(False, 'Please log in with your account name and '
                                  'password.', NO_SUCH_USER_CODE)
        if account is None:
            return Verdict(False, 'No account by that name. Use Create Account '
                                  'to make one.', NO_SUCH_USER_CODE)
        if self.hwid_lock and not HardwareId.normalize(
                account.get('hwid', '') if isinstance(account, dict) else ''):
            notify.warning(
                'refusing play-token login for %s: passwordless logins are only '
                'accepted for an account pinned to a machine. Run '
                '"tools/manage_accounts.py pin %s" on the machine that should '
                'own it.' % (name, name))
            return Verdict(False, 'That account cannot be used this way. Log in '
                                  'with your account name and password.')
        return Verdict(True)

    # ---- bookkeeping ----------------------------------------------------
    def recordSignup(self, username, accessKey):
        """Note in the claim log which account spent which key. Never fatal.

        The account record is authoritative; this file exists so
        ``manage_keys.bat keys`` can print a name next to a key before you
        revoke it.
        """
        if not self._accesskeys or not accessKey or not username:
            return
        try:
            claims = self._claims()
            claims.record(accessKey, username)
            claims.bind(username, accessKey)
            claims.save()
        except (OSError, ValueError) as exc:
            notify.warning('could not record access key claim: %s' % exc)
