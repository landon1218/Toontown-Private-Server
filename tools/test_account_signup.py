"""Offline tests for signup keys, passwords and the machine lock.

    ppython tools/test_account_signup.py

Drives ``DeveloperAccountDB`` directly against a temporary accounts file and a
temporary key store, with a stand-in for the AI repository.  No Astron, no
UberDOG, no client -- which is the point: every rule these tests cover is one
whose failure mode is "a player cannot log in", and finding that out from a
player is expensive.

Must run under ppython: the gate reads Panda config variables.
"""

import builtins
import json
import os
import shutil
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from panda3d.core import loadPrcFileData

from direct.showbase import DConfig
builtins.config = DConfig

# AstronLoginManagerUD imports NameGenerator at module scope, and that builds a
# TextNode with the interface font the moment the class body runs -- which needs
# a loader, which needs a graphics pipe. Nothing under test touches name
# generation, so stand it in rather than starting a window to run a login test.
import types
_fake = types.ModuleType('toontown.makeatoon.NameGenerator')
_fake.NameGenerator = type('NameGenerator', (), {'nameDictionary': {}})
sys.modules.setdefault('toontown.makeatoon.NameGenerator', _fake)

from tools.client_dist import accesskeys
from otp.login import AccessKeyGateUD, HardwareId
from otp.login.LocalAccountDB import (
    buildCreateAccountToken,
    buildLoginToken,
    buildPlayToken,
    loadAccounts,
    parseLoginToken,
    saveAccounts,
    upsertAccount
)

FAILURES = []
CHECKS = [0]

THIS_MACHINE = 'a' * 32
OTHER_MACHINE = 'b' * 32


def check(condition, label):
    CHECKS[0] += 1
    if condition:
        print('  ok   %s' % label)
    else:
        print('  FAIL %s' % label)
        FAILURES.append(label)


class FakeDbInterface:
    """Stands in for the Astron database.

    Answers immediately rather than over the wire, which is what lets a whole
    LoginOperation -- lookup, account object creation, id write-back -- run in
    a test.  ``created`` keeps every object it was asked to make so the field
    set can be checked against the dclass.
    """

    def __init__(self, air):
        self.air = air
        self.objects = {}
        self.created = []

    def queryObject(self, dbId, doId, callback, dclass=None, fields=None):
        callback(self.air.dclassesByName['AstronAccountUD'],
                 self.objects.get(doId, {}))

    def createObject(self, dbId, dclass, fields, callback):
        doId = self.air.nextDoId
        self.air.nextDoId += 1
        self.objects[doId] = dict(fields)
        self.created.append((dclass, dict(fields)))
        callback(doId)

    def updateObject(self, dbId, doId, dclass, fields, oldFields=None,
                     callback=None):
        self.objects.setdefault(doId, {}).update(fields)
        if callback:
            callback(None)


class FakeAir:
    def __init__(self):
        self.dbId = 1
        self.ourChannel = 1000000
        self.dclassesByName = {'AstronAccountUD': 'AstronAccountUD'}
        self.dbInterface = FakeDbInterface(self)
        self.events = []
        self.datagrams = []
        self.clientStates = []
        self.nextDoId = 100000100

    def writeServerEvent(self, *args):
        self.events.append(args)

    def send(self, datagram):
        self.datagrams.append(datagram)

    def setClientState(self, sender, state):
        self.clientStates.append((sender, state))


class FakeNotify:
    def __init__(self):
        self.lines = []

    def info(self, message):
        self.lines.append(('info', message))

    def warning(self, message):
        self.lines.append(('warning', message))

    def debug(self, message):
        self.lines.append(('debug', message))


class FakeLoginManager:
    """Enough of AstronLoginManagerUD to run a real LoginOperation.

    ``ejects`` is the interesting one: an eject is what the player sees as
    "There has been an unexpected problem logging you in", and it is reached by
    a completely different route to an ordinary rejection -- so a test that only
    drives the accounts database never sees it coming.
    """

    def __init__(self, gate):
        self.air = FakeAir()
        self.notify = FakeNotify()
        self.accessKeyGate = gate
        self.accountDb = None
        self.sender2loginOperation = {}
        self.account2operation = {}
        self.responses = []
        self.ejects = []

    def GetAccountConnectionChannel(self, accountId):
        return accountId + (1 << 32)

    def sendUpdateToChannel(self, channel, message, args):
        self.responses.append((channel, message, args))

    def sendUpdateToAccountId(self, accountId, message, args):
        self.responses.append((accountId, message, args))

    def closeConnection(self, connectionId, reason='', forOperations=False,
                        isAccount=False):
        self.ejects.append(reason or 'no reason given')


class Harness:
    """A throwaway accounts file, key store and gate."""

    def __init__(self, **settings):
        self.tmp = tempfile.mkdtemp(prefix='ttaccounts-')
        self.accounts_path = os.path.join(self.tmp, 'accounts.json')
        self.keys_path = os.path.join(self.tmp, 'access_keys.json')
        self.claims_path = os.path.join(self.tmp, 'key_claims.json')
        saveAccounts({}, self.accounts_path)

        self.store = accesskeys.KeyStore(self.keys_path)
        self.key = self.store.issue()['key']
        self.spare = self.store.issue()['key']
        self.dead = self.store.issue()['key']
        self.store.revoke(self.dead)
        self.store.save()

        defaults = {
            'want-access-key-gate': '#t',
            'allow-account-creation': '#t',
            'access-key-single-use': '#t',
            'access-key-revoke-locks-account': '#t',
            'want-hwid-lock': '#t',
            'hwid-lock-legacy-accounts': '#f',
            'allow-legacy-playtoken-login': '#f',
            'default-access-level': 'NO_ACCESS',
            'account-min-name-length': '3',
            'account-min-password-length': '3',
        }
        defaults.update(settings)
        lines = ['%s %s' % (name, value) for name, value in defaults.items()]
        lines.append('accountdb-local-file %s'
                     % self.accounts_path.replace('\\', '/'))
        lines.append('access-key-file %s' % self.keys_path.replace('\\', '/'))
        lines.append('access-key-claims-file %s'
                     % self.claims_path.replace('\\', '/'))
        self.page = loadPrcFileData('test-account-signup', '\n'.join(lines))

        self.gate = AccessKeyGateUD.AccessKeyGate()
        self.loginManager = FakeLoginManager(self.gate)
        from otp.login.AstronLoginManagerUD import DeveloperAccountDB
        self.db = DeveloperAccountDB(self.loginManager)
        self.loginManager.accountDb = self.db

    def lookup(self, token):
        """Run one login and return the result dict."""
        captured = {}
        self.db.lookup(token, captured.update)
        return captured

    def requestLogin(self, token, sender=1000000000):
        """Go in through runLoginOperation, the way requestLogin really does.

        This is where the guards live, and they are reachable only from here --
        driving LoginOperation directly walks straight past them.
        """
        import types
        from otp.login.AstronLoginManagerUD import AstronLoginManagerUD
        self.loginManager.air.getMsgSender = lambda: sender
        # Bind the real refusal path onto the stand-in rather than reimplementing
        # it -- the wording and the response shape are the things under test.
        self.loginManager.rejectLogin = types.MethodType(
            AstronLoginManagerUD.rejectLogin, self.loginManager)
        AstronLoginManagerUD.runLoginOperation(self.loginManager, token)
        for _channel, message, args in self.loginManager.responses:
            if message == 'loginResponse':
                return json.loads(args[0])
        return None

    def login(self, token, sender=1000000000):
        """Run a whole LoginOperation, exactly as requestLogin does.

        Returns the parsed loginResponse, or None if the connection was ejected
        instead of answered.
        """
        from otp.login.AstronLoginManagerUD import LoginOperation
        operation = LoginOperation(self.loginManager, sender)
        self.loginManager.sender2loginOperation[sender] = operation
        operation.start(token)
        for channel, message, args in self.loginManager.responses:
            if message == 'loginResponse':
                return json.loads(args[0])
        return None

    def accounts(self):
        return loadAccounts(self.accounts_path)

    def revoke(self, key):
        store = accesskeys.KeyStore(self.keys_path)
        store.revoke(key)
        store.save()
        # The gate reloads on mtime; a test can revoke and re-check inside the
        # same second, which on a filesystem with one-second timestamps would
        # look unchanged.
        self.gate._load_keys(force=True)

    def close(self):
        from panda3d.core import unloadPrcFile
        try:
            unloadPrcFile(self.page)
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)


def test_tokens():
    print('\ntoken encoding')
    parsed = parseLoginToken(buildLoginToken('bob', 'hunter2', THIS_MACHINE))
    check(parsed.get('username') == 'bob' and parsed.get('password') == 'hunter2',
          'a login token round-trips')
    check(parsed.get('hwid') == THIS_MACHINE, 'a login token carries the machine id')
    check(not parsed.get('create'), 'a login token is not a signup')

    parsed = parseLoginToken(
        buildCreateAccountToken('bob', 'hunter2', 'TT-AAAAA-BBBBB-CCCCC',
                                THIS_MACHINE))
    check(parsed.get('create') is True, 'a signup token says so')
    check(parsed.get('accessKey') == 'TT-AAAAA-BBBBB-CCCCC',
          'a signup token carries the key')

    parsed = parseLoginToken(buildPlayToken('dev', THIS_MACHINE))
    check(parsed.get('legacyToken') == 'dev', 'a play token round-trips')
    check(parsed.get('hwid') == THIS_MACHINE, 'a play token carries the machine id')

    parsed = parseLoginToken('dev')
    check(parsed.get('legacyToken') == 'dev',
          'a bare string is still read as a play token')

    # The separator the pre-JSON clients used must never end up inside a name.
    token, key = AccessKeyGateUD.split_token('dev\x1fTT-AAAAA-BBBBB-CCCCC')
    check(token == 'dev' and key == 'TT-AAAAA-BBBBB-CCCCC',
          'an old trailing key is split back off')


class FakeCr:
    """Just the four attributes the client's token builder reads."""

    def __init__(self, userName='', password='', playToken=None, pending=None):
        self.userName = userName
        self.password = password
        self.playToken = playToken
        self.pendingAccountCreation = pending


def _tokenFor(cr):
    """Run AstronLoginManager.handleRequestLogin and capture what it sent."""
    from otp.login.AstronLoginManager import AstronLoginManager
    manager = AstronLoginManager.__new__(AstronLoginManager)
    manager.cr = cr
    sent = []
    manager.sendRequestLogin = sent.append
    manager.handleRequestLogin()
    return parseLoginToken(sent[0])


def test_which_token_the_client_sends():
    print('\nwhich token the client sends')
    parsed = _tokenFor(FakeCr(userName='bob', password='hunter2'))
    check(parsed.get('username') == 'bob' and not parsed.get('create'),
          'a typed name and password send a login token')
    check(len(parsed.get('hwid') or '') == 32,
          'and it carries a real machine id')

    parsed = _tokenFor(FakeCr(pending={'username': 'bob', 'password': 'hunter2',
                                       'accessKey': 'TT-A'}))
    check(parsed.get('create') and parsed.get('accessKey') == 'TT-A',
          'a staged signup sends a create token')

    # LoginScreen.enter puts '*' in the name field for a play-token login. Read
    # as a username, that asks the server for an account called '*'.
    parsed = _tokenFor(FakeCr(userName='*', password='dev', playToken='dev'))
    check(parsed.get('legacyToken') == 'dev',
          'LOGIN_TOKEN sends a play token, not a login for an account named "*"')

    parsed = _tokenFor(FakeCr(userName='', password='', playToken='dev'))
    check(parsed.get('legacyToken') == 'dev',
          'so does a play token with nothing typed')


def test_signup():
    print('\nsignup')
    h = Harness()
    try:
        result = h.lookup(buildCreateAccountToken('Bob', 'hunter2', h.key,
                                                  THIS_MACHINE))
        check(result.get('success'), 'a live key creates an account')
        record = h.accounts().get('bob')
        check(isinstance(record, dict), 'the account is written to the file')
        check(record.get('hwid') == THIS_MACHINE,
              'the creating machine is recorded')
        check(record.get('accessKey') == accesskeys.normalize(h.key),
              'the key that made it is recorded')
        check(record.get('accessLevel') == 'NO_ACCESS',
              'a new account gets default-access-level, not admin')
        check(record.get('username') == 'Bob',
              'the name is kept as typed for display')
        check(result.get('accountId') == 0,
              'the Astron object is left for the login operation to make')

        result = h.lookup(buildCreateAccountToken('Carol', 'hunter2', h.key,
                                                  OTHER_MACHINE))
        check(not result.get('success'), 'the same key cannot make a second account')
        check('already been used' in result.get('reason', ''),
              'and says why')

        result = h.lookup(buildCreateAccountToken('bob', 'hunter2', h.spare,
                                                  THIS_MACHINE))
        check(not result.get('success'), 'a taken name is refused')

        result = h.lookup(buildCreateAccountToken('Dave', 'hunter2',
                                                  'TT-ZZZZZ-ZZZZZ-ZZZZZ',
                                                  THIS_MACHINE))
        check(not result.get('success'), 'an unknown key is refused')

        result = h.lookup(buildCreateAccountToken('Dave', 'hunter2', h.dead,
                                                  THIS_MACHINE))
        check(not result.get('success'), 'a revoked key is refused')

        result = h.lookup(buildCreateAccountToken('Dave', 'hunter2', '',
                                                  THIS_MACHINE))
        check(not result.get('success'), 'no key at all is refused')

        result = h.lookup(buildCreateAccountToken('Da ve!', 'hunter2', h.spare,
                                                  THIS_MACHINE))
        check(not result.get('success'), 'a name with spaces and symbols is refused')

        result = h.lookup(buildCreateAccountToken('Dave', 'x', h.spare,
                                                  THIS_MACHINE))
        check(not result.get('success'), 'a too-short password is refused')

        result = h.lookup(buildCreateAccountToken('Dave', 'hunter2', h.spare, ''))
        check(not result.get('success'),
              'a client that sends no machine id cannot create an account')

        check(accesskeys.normalize(h.spare) not in
              [a.get('accessKey') for a in h.accounts().values()
               if isinstance(a, dict)],
              'none of the refused attempts spent the spare key')
    finally:
        h.close()


def test_full_login_operation():
    print('\nthe whole login operation, end to end')
    h = Harness()
    try:
        response = h.login(buildCreateAccountToken('Bob', 'hunter2', h.key,
                                                   THIS_MACHINE))
        check(not h.loginManager.ejects,
              'signing up does not eject the connection (%s)'
              % (h.loginManager.ejects[:1] or 'clean'))
        check(response is not None, 'the client gets a loginResponse at all')
        check(response and response.get('returnCode') == 0,
              'and it is a success')

        created = h.loginManager.air.dbInterface.created
        check(len(created) == 1, 'exactly one Astron account object was made')
        if created:
            fields = created[0][1]
            check(fields.get('ACCESS_LEVEL') == 'NO_ACCESS',
                  'the account object carries the right access level')
            check(fields.get('ACCOUNT_ID') == 'Bob',
                  'and the account name')

        stored = h.accounts().get('bob') or {}
        check(int(stored.get('accountId', 0) or 0) != 0,
              'the new doId is written back into the accounts file')
        check(response and response.get('accountId') == stored.get('accountId'),
              'and matches the one the client was told')

        # Second login on the same account: it now has a doId, so it takes the
        # retrieve path instead of the create path.
        h.loginManager.responses = []
        response = h.login(buildLoginToken('bob', 'hunter2', THIS_MACHINE),
                           sender=1000000001)
        check(not h.loginManager.ejects, 'logging back in does not eject either')
        check(response and response.get('returnCode') == 0,
              'and the second login succeeds')
        check(len(h.loginManager.air.dbInterface.created) == 1,
              'without making a second account object')

        # A refusal must come back as a login response, not an eject: an eject
        # is the "unexpected problem, contact customer support" dialog, which
        # tells the player nothing they can act on.
        h.loginManager.responses = []
        response = h.login(buildLoginToken('bob', 'wrong', THIS_MACHINE),
                           sender=1000000002)
        check(not h.loginManager.ejects, 'a bad password does not eject')
        check(response and response.get('returnCode') ==
              AccessKeyGateUD.BAD_PASSWORD_CODE,
              'it comes back as a normal rejection')

        h.loginManager.responses = []
        response = h.login(buildCreateAccountToken('Carol', 'hunter2', h.key,
                                                   THIS_MACHINE),
                           sender=1000000003)
        check(not h.loginManager.ejects, 'a spent key does not eject')
        check(response and response.get('returnCode') != 0,
              'it comes back as a normal rejection too')
    finally:
        h.close()


def test_login_guards_answer_instead_of_kicking():
    print('\nthe guards in runLoginOperation')
    h = Harness()
    try:
        # A connection that already holds an account channel. This is any client
        # that logged itself in on connect -- start_game.bat does exactly that
        # with LOGIN_TOKEN -- and then opened Create Account.
        loggedIn = (100000123 << 32) | 7
        response = h.requestLogin(
            buildCreateAccountToken('Bob', 'hunter2', h.key, THIS_MACHINE),
            sender=loggedIn)
        check(not h.loginManager.ejects,
              'an already-logged-in client is NOT ejected')
        check(response is not None,
              'it gets a loginResponse it can actually display')
        check(response and response.get('returnCode') != 0,
              'and the response is a refusal')
        check(response and 'already logged in' in (response.get('respString') or ''),
              'that says what is wrong')
        check(not h.accounts(), 'and no account was created')

        # A wedged operation must not be able to answer with an eject either.
        h.loginManager.responses = []
        h.loginManager.sender2loginOperation[1000000000] = object()
        response = h.requestLogin(
            buildCreateAccountToken('Bob', 'hunter2', h.key, THIS_MACHINE),
            sender=1000000000)
        check(not h.loginManager.ejects,
              'a second concurrent login is not ejected either')
        check(response and response.get('returnCode') != 0,
              'it is refused with a response')
        del h.loginManager.sender2loginOperation[1000000000]

        # A lookup that blows up must answer and clean up after itself, or the
        # connection is wedged into the guard above for good.
        h.loginManager.responses = []
        broken = h.db.lookup

        def explode(token, callback):
            raise RuntimeError('boom')

        h.db.lookup = explode
        try:
            response = h.requestLogin(
                buildLoginToken('bob', 'hunter2', THIS_MACHINE),
                sender=1000000005)
        finally:
            h.db.lookup = broken
        check(response and response.get('returnCode') != 0,
              'a crashing lookup still answers the client')
        check(1000000005 not in h.loginManager.sender2loginOperation,
              'and does not leave the operation wedged against the connection')
    finally:
        h.close()


def test_login():
    print('\nlogin')
    h = Harness()
    try:
        h.lookup(buildCreateAccountToken('bob', 'hunter2', h.key, THIS_MACHINE))

        result = h.lookup(buildLoginToken('bob', 'hunter2', THIS_MACHINE))
        check(result.get('success'), 'the right password on the right machine works')
        check(result.get('accessLevel') == 'NO_ACCESS',
              'the access level comes back from the account record')

        result = h.lookup(buildLoginToken('BOB', 'hunter2', THIS_MACHINE))
        check(result.get('success'), 'the name is not case sensitive')

        result = h.lookup(buildLoginToken('bob', 'wrong', THIS_MACHINE))
        check(not result.get('success'), 'the wrong password is refused')
        check(result.get('returnCode') == AccessKeyGateUD.BAD_PASSWORD_CODE,
              'and only that answers with the bad-password code')

        result = h.lookup(buildLoginToken('bob', 'hunter2', OTHER_MACHINE))
        check(not result.get('success'), 'the right password elsewhere is refused')
        check(result.get('returnCode') != AccessKeyGateUD.BAD_PASSWORD_CODE,
              'a machine mismatch does NOT come back as bad password')
        check('computer' in result.get('reason', ''),
              'and the message says it is about the computer')

        result = h.lookup(buildLoginToken('bob', 'hunter2', ''))
        check(not result.get('success'),
              'a pinned account cannot be opened by a client sending no id')

        result = h.lookup(buildLoginToken('nobody', 'hunter2', THIS_MACHINE))
        check(result.get('returnCode') == AccessKeyGateUD.NO_SUCH_USER_CODE,
              'an unknown name answers with the no-such-user code')

        h.revoke(h.key)
        result = h.lookup(buildLoginToken('bob', 'hunter2', THIS_MACHINE))
        check(not result.get('success'),
              'revoking the signup key locks the account out')
        check(result.get('returnCode') != AccessKeyGateUD.BAD_PASSWORD_CODE,
              'and not as a bad password either')
    finally:
        h.close()


def test_existing_accounts():
    print('\naccounts made before any of this existed')
    h = Harness()
    try:
        upsertAccount('landonthebest', 'hunter2', 'SYSTEM_ADMIN',
                      h.accounts_path)
        result = h.lookup(buildLoginToken('landonthebest', 'hunter2',
                                          THIS_MACHINE))
        check(result.get('success'), 'an account with no key and no pin still works')
        check(result.get('accessLevel') == 'SYSTEM_ADMIN',
              'and keeps its access level')

        result = h.lookup(buildLoginToken('landonthebest', 'hunter2',
                                          OTHER_MACHINE))
        check(result.get('success'),
              'an unpinned account works from any machine')
        check(not h.accounts()['landonthebest'].get('hwid'),
              'and is not pinned behind the owner\'s back')

        accounts = h.accounts()
        accounts['dev'] = 100000000
        saveAccounts(accounts, h.accounts_path)
        result = h.lookup(buildLoginToken('dev', 'anything', THIS_MACHINE))
        check(not result.get('success'), 'a passwordless entry rejects a password')
        check('no password set' in result.get('reason', ''),
              'and says so instead of "bad password"')
    finally:
        h.close()


def test_legacy_adoption():
    print('\nhwid-lock-legacy-accounts')
    h = Harness(**{'hwid-lock-legacy-accounts': '#t'})
    try:
        upsertAccount('old', 'hunter2', 'NO_ACCESS', h.accounts_path)
        result = h.lookup(buildLoginToken('old', 'hunter2', THIS_MACHINE))
        check(result.get('success'), 'the first login is allowed')
        check(h.accounts()['old'].get('hwid') == THIS_MACHINE,
              'and pins the account to that machine')
        result = h.lookup(buildLoginToken('old', 'hunter2', OTHER_MACHINE))
        check(not result.get('success'), 'a second machine is then refused')
    finally:
        h.close()


def test_play_tokens():
    print('\npasswordless play tokens')
    h = Harness()
    try:
        accounts = h.accounts()
        accounts['dev'] = 100000000
        saveAccounts(accounts, h.accounts_path)
        result = h.lookup(buildPlayToken('dev', THIS_MACHINE))
        check(not result.get('success'),
              'they are refused outright while the config is off')
    finally:
        h.close()

    h = Harness(**{'allow-legacy-playtoken-login': '#t'})
    try:
        result = h.lookup(buildPlayToken('whoever', THIS_MACHINE))
        check(not result.get('success'),
              'an unknown name is refused instead of creating an account')
        check(not h.accounts(), 'and nothing is written to the accounts file')

        accounts = h.accounts()
        accounts['dev'] = 100000000
        saveAccounts(accounts, h.accounts_path)
        result = h.lookup(buildPlayToken('dev', THIS_MACHINE))
        check(not result.get('success'),
              'an account with no machine pinned is refused')

        accounts = h.accounts()
        accounts['dev'] = {'username': 'dev', 'accountId': 100000000,
                           'accessLevel': 'SYSTEM_ADMIN', 'hwid': THIS_MACHINE}
        saveAccounts(accounts, h.accounts_path)
        result = h.lookup(buildPlayToken('dev', THIS_MACHINE))
        check(result.get('success'), 'a pinned dev account works from its machine')
        check(result.get('accessLevel') == 'SYSTEM_ADMIN',
              'and is admin because the account is, not because of the token')

        result = h.lookup(buildPlayToken('dev', OTHER_MACHINE))
        check(not result.get('success'),
              'the same token from another machine is refused')
        check(not h.lookup(buildPlayToken('dev', '')).get('success'),
              'and so is one with no machine id at all')
    finally:
        h.close()


def test_signup_closed():
    print('\nallow-account-creation #f')
    h = Harness(**{'allow-account-creation': '#f'})
    try:
        result = h.lookup(buildCreateAccountToken('bob', 'hunter2', h.key,
                                                  THIS_MACHINE))
        check(not result.get('success'), 'signup is refused')
        check(not h.accounts(), 'and nothing is written')
    finally:
        h.close()


def test_keyless_signup():
    print('\nwant-access-key-gate #f')
    h = Harness(**{'want-access-key-gate': '#f'})
    try:
        result = h.lookup(buildCreateAccountToken('bob', 'hunter2', '',
                                                  THIS_MACHINE))
        check(result.get('success'), 'anyone can sign up with no key')
        check(not h.accounts()['bob'].get('accessKey'),
              'and the account is tied to no key, so no revoke can lock it')
        check(h.accounts()['bob'].get('hwid') == THIS_MACHINE,
              'the machine lock still applies')
    finally:
        h.close()


def test_hwid_lock_off():
    print('\nwant-hwid-lock #f')
    h = Harness(**{'want-hwid-lock': '#f'})
    try:
        result = h.lookup(buildCreateAccountToken('bob', 'hunter2', h.key, ''))
        check(result.get('success'),
              'a client with no machine id can still sign up')
        result = h.lookup(buildLoginToken('bob', 'hunter2', OTHER_MACHINE))
        check(result.get('success'), 'and log in from anywhere')
    finally:
        h.close()


def main():
    print('Account signup, keys and machine lock')
    test_tokens()
    test_which_token_the_client_sends()
    test_signup()
    test_full_login_operation()
    test_login_guards_answer_instead_of_kicking()
    test_login()
    test_existing_accounts()
    test_legacy_adoption()
    test_play_tokens()
    test_signup_closed()
    test_keyless_signup()
    test_hwid_lock_off()

    print('')
    if FAILURES:
        print('%d of %d checks FAILED:' % (len(FAILURES), CHECKS[0]))
        for label in FAILURES:
            print('  - %s' % label)
        return 1
    print('all %d checks passed.' % CHECKS[0])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
