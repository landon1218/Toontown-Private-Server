import json
import time
import os
import traceback
from datetime import datetime

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectGlobalUD import DistributedObjectGlobalUD
from direct.distributed.PyDatagram import PyDatagram
from direct.distributed.MsgTypes import (
    CLIENTAGENT_ADD_POST_REMOVE,
    CLIENTAGENT_CLEAR_POST_REMOVES,
    CLIENTAGENT_CLOSE_CHANNEL,
    CLIENTAGENT_EJECT,
    CLIENTAGENT_OPEN_CHANNEL,
    CLIENTAGENT_REMOVE_SESSION_OBJECT,
    CLIENTAGENT_SET_CLIENT_ID,
    STATESERVER_OBJECT_DELETE_RAM
)

from otp.otpbase import OTPGlobals
from otp.login import AccessKeyGateUD
from otp.login import HardwareId
from otp.login.LocalAccountDB import (
    createAccountRecord,
    loadAccounts,
    normalizeUsername,
    parseLoginToken,
    saveAccounts,
    validatePassword,
    validateUsername,
    verifyPassword
)

from toontown.makeatoon.NameGenerator import NameGenerator
from toontown.toon.ToonDNA import ToonDNA
from toontown.toonbase import TTLocalizer


class AccountDB:
    """
    AccountDB is the base class for all account database interface implementations.
    """

    def __init__(self, loginManager):
        self.loginManager = loginManager

    def lookup(self, playToken, callback):
        raise NotImplementedError('lookup')  # Must be overridden by subclass.

    def storeAccountId(self, databaseId, accountId, callback):
        raise NotImplementedError('storeAccountId')  # Must be overridden by subclass.


class DeveloperAccountDB(AccountDB):

    def __init__(self, loginManager):
        AccountDB.__init__(self, loginManager)

        # Setup the accountToId dictionary.
        self.accountDbFilePath = config.GetString('accountdb-local-file', 'astron/databases/accounts.json')
        if os.path.exists(self.accountDbFilePath):
            self.accountToId = loadAccounts(self.accountDbFilePath)
        else:
            self.accountToId = {}
            saveAccounts(self.accountToId, self.accountDbFilePath)

    def __reloadAccounts(self):
        try:
            self.accountToId = loadAccounts(self.accountDbFilePath)
        except Exception as e:
            self.loginManager.notify.warning('Unable to reload local account database: %s' % e)

    def __getDefaultAccessLevel(self):
        # Defaults to NO_ACCESS, not SYSTEM_ADMIN: this is the level handed to
        # every account made through the in-game signup screen, and a missing
        # or misspelt config variable must not be the thing that makes a
        # stranger an administrator.
        accessLevel = config.GetString('default-access-level', 'NO_ACCESS')
        if accessLevel not in OTPGlobals.AccessLevelName2Int:
            self.loginManager.notify.warning(f'Access Level "{accessLevel}" isn\'t defined.  Reverting back to NO_ACCESS')
            accessLevel = 'NO_ACCESS'
        return accessLevel

    def __reject(self, callback, reason, code=AccessKeyGateUD.REJECT_CODE):
        callback({'success': False, 'returnCode': code, 'reason': reason})

    def __lookupLegacyToken(self, playToken, hwid, callback):
        """The passwordless ``LOGIN_TOKEN`` path used by the dev batch files.

        It no longer invents an account for an unknown token.  That behaviour is
        what made every other control here decorative: anyone could set the
        variable to a name nobody had taken and be handed a fresh account, or set
        it to somebody else's name and be handed theirs.
        """
        account = self.accountToId.get(playToken)
        if account is None:
            account = self.accountToId.get(normalizeUsername(playToken))

        verdict = self.loginManager.accessKeyGate.checkPlayToken(playToken, account)
        if not verdict.ok:
            self.__reject(callback, verdict.reason, verdict.code)
            return

        if isinstance(account, dict):
            # A real account being opened without its password. checkPlayToken
            # has already established that it is pinned to a machine, so the
            # machine id is the whole of the proof and it must match exactly.
            hardware = self.loginManager.accessKeyGate.checkHardware(
                playToken, account, hwid)
            if not hardware.ok:
                self.__reject(callback, hardware.reason, hardware.code)
                return
            self.__finishAccountLookup(normalizeUsername(playToken), account,
                                       callback)
            return

        accountId = account

        def handleAccount(dclass, fields):
            if dclass != self.loginManager.air.dclassesByName['AstronAccountUD']:
                result = {'success': False,
                          'reason': 'Your account object (%s) was not found in the database!' % dclass}
            else:
                result = {'success': True,
                          'accountId': accountId,
                          'databaseId': playToken,
                          'userName': playToken,
                          'accessLevel': fields.get('ACCESS_LEVEL', 'NO_ACCESS')}

            callback(result)

        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId,
                                                      accountId, handleAccount,
                                                      self.loginManager.air.dclassesByName['AstronAccountUD'],
                                                      ('ACCESS_LEVEL',))

    def lookup(self, loginToken, callback):
        self.__reloadAccounts()
        credentials = parseLoginToken(loginToken)
        hwid = credentials.get('hwid', '')

        legacyToken = credentials.get('legacyToken')
        if legacyToken is not None:
            self.__lookupLegacyToken(legacyToken, hwid, callback)
            return

        if credentials.get('create'):
            self.__createAccount(credentials, callback)
            return

        self.__lookupPassword(credentials, hwid, callback)

    def __lookupPassword(self, credentials, hwid, callback):
        username = credentials.get('username', '').strip()
        password = credentials.get('password', '')
        if not username:
            self.__reject(callback, 'Please enter a username.',
                          AccessKeyGateUD.NO_SUCH_USER_CODE)
            return

        accountKey = normalizeUsername(username)
        account = self.accountToId.get(accountKey)
        if not isinstance(account, dict):
            # An integer here is one of the old passwordless accounts. Saying
            # "not found" would send its owner round in circles trying
            # passwords, so name the actual problem.
            if isinstance(account, int):
                self.__reject(callback,
                              'That account has no password set. Ask the server '
                              'owner to set one for you.')
                return
            self.__reject(callback, 'User name not found.',
                          AccessKeyGateUD.NO_SUCH_USER_CODE)
            return

        if not account.get('algorithm'):
            # A passwordless entry that has been widened into a record -- the
            # dev logins. Telling its owner "bad password" would have them
            # guessing at one that does not exist.
            self.__reject(callback,
                          'That account has no password set. Ask the server '
                          'owner to set one for you.')
            return

        if not verifyPassword(password, account):
            self.__reject(callback, 'Bad password.',
                          AccessKeyGateUD.BAD_PASSWORD_CODE)
            return

        gate = self.loginManager.accessKeyGate
        verdict = gate.checkAccountKey(accountKey, account)
        if not verdict.ok:
            self.__reject(callback, verdict.reason, verdict.code)
            return

        hardware = gate.checkHardware(accountKey, account, hwid)
        if not hardware.ok:
            self.__reject(callback, hardware.reason, hardware.code)
            return
        if hardware.value:
            # An unpinned account being adopted by the machine it just logged in
            # from (hwid-lock-legacy-accounts). Written before the login is
            # allowed to proceed, so a crash mid-login cannot leave it unpinned
            # while the player believes it is locked.
            account['hwid'] = hardware.value
            self.__save('pin %s to machine %s' % (accountKey, hardware.value[:8]))

        self.__finishAccountLookup(accountKey, account, callback)

    def __createAccount(self, credentials, callback):
        """Make a new account from the in-game signup screen.

        This runs on the server because it is the only place that can see the
        real account list.  It used to run in the client, which meant a player's
        "account" was a row written into a JSON file on their own disk that this
        server never heard about -- signup appeared to succeed and then every
        login said the user name was not found.
        """
        gate = self.loginManager.accessKeyGate
        username = credentials.get('username', '').strip()
        password = credentials.get('password', '')

        minName = config.GetInt('account-min-name-length', 3)
        problem = validateUsername(username, minName) or \
            validatePassword(password, config.GetInt('account-min-password-length', 3))
        if problem:
            self.__reject(callback, problem)
            return

        accountKey = normalizeUsername(username)
        if accountKey in self.accountToId:
            self.__reject(callback, 'That user name is already taken. Please '
                                    'pick another.')
            return

        verdict = gate.checkSignup(credentials.get('accessKey', ''),
                                   self.accountToId)
        if not verdict.ok:
            self.loginManager.air.writeServerEvent('account-signup-rejected',
                                                   accountKey, verdict.reason)
            self.__reject(callback, verdict.reason)
            return

        hwid = HardwareId.normalize(credentials.get('hwid', ''))
        if gate.hwid_lock and not hwid:
            self.__reject(callback,
                          'This copy of the game is too old to create an '
                          'account. Update through the launcher and try again.')
            return

        accessLevel = self.__getDefaultAccessLevel()
        account = createAccountRecord(username, password, accessLevel,
                                      accountId=0, accessKey=verdict.value or '',
                                      hwid=hwid)
        self.accountToId[accountKey] = account
        if not self.__save('create account %s' % accountKey):
            del self.accountToId[accountKey]
            self.__reject(callback, 'The server could not save your new account. '
                                    'Please try again.')
            return

        gate.recordSignup(accountKey, verdict.value or '')
        self.loginManager.air.writeServerEvent('account-signup', accountKey,
                                               verdict.value or '', hwid)
        self.loginManager.notify.info(
            'created account %s (level %s, key %s, machine %s)'
            % (accountKey, accessLevel, verdict.value or 'none', hwid[:8] or 'none'))

        callback({'success': True,
                  'accountId': 0,
                  'databaseId': accountKey,
                  'userName': account['username'],
                  'accessLevel': accessLevel})

    def __finishAccountLookup(self, accountKey, account, callback):
        """Resolve the access level and hand the login operation its result."""
        accessLevel = account.get('accessLevel', self.__getDefaultAccessLevel())
        if accessLevel not in OTPGlobals.AccessLevelName2Int:
            self.loginManager.notify.warning(f'Access Level "{accessLevel}" isn\'t defined for account "{accountKey}".  Reverting back to NO_ACCESS')
            accessLevel = 'NO_ACCESS'

        accountId = int(account.get('accountId', 0) or 0)
        displayName = account.get('username', accountKey)
        if not accountId:
            callback({'success': True,
                      'accountId': 0,
                      'databaseId': accountKey,
                      'userName': displayName,
                      'accessLevel': accessLevel})
            return

        def handleAccount(dclass, fields):
            if dclass != self.loginManager.air.dclassesByName['AstronAccountUD']:
                result = {'success': False,
                          'reason': 'Your account object (%s) was not found in the database!' % dclass}
            else:
                # The accounts file wins over the value cached on the Astron
                # object. The other way round, demoting somebody with the admin
                # tool would appear to work and then quietly do nothing, because
                # __handleSetAccount writes the level straight back afterwards.
                result = {'success': True,
                          'accountId': accountId,
                          'databaseId': accountKey,
                          'userName': displayName,
                          'accessLevel': accessLevel}

            callback(result)

        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId,
                                                      accountId, handleAccount,
                                                      self.loginManager.air.dclassesByName['AstronAccountUD'],
                                                      ('ACCESS_LEVEL',))

    def __save(self, what):
        try:
            saveAccounts(self.accountToId, self.accountDbFilePath)
            return True
        except OSError as e:
            self.loginManager.notify.warning('could not %s: %s' % (what, e))
            return False

    def storeAccountId(self, databaseId, accountId, callback):
        if databaseId in self.accountToId:
            account = self.accountToId[databaseId]
            if isinstance(account, dict) and not int(account.get('accountId', 0) or 0):
                account['accountId'] = accountId
                saveAccounts(self.accountToId, self.accountDbFilePath)
                callback(True)
                return

            self.loginManager.notify.warning(f"Attempted to store user {databaseId} with account {accountId} even though it already exists!")
            callback(False)
            return

        if databaseId not in self.accountToId:
            self.accountToId[databaseId] = accountId
            saveAccounts(self.accountToId, self.accountDbFilePath)
            callback(True)
        else:
            self.loginManager.notify.warning(f"Attempted to store user {databaseId} with account {accountId} even though it already exists!")
            callback(False)

class GameOperation:

    def __init__(self, loginManager, sender):
        self.loginManager = loginManager
        self.sender = sender
        self.callback = None

    def setCallback(self, callback):
        self.callback = callback

    def _handleDone(self):
        # Deletes the sender from either sender2loginOperation or account2operation
        # depending on the type of operation we are running.
        if self.__class__.__name__ == 'LoginOperation':
            del self.loginManager.sender2loginOperation[self.sender]
        else:
            del self.loginManager.account2operation[self.sender]

    def _handleCloseConnection(self, reason=''):
        # Closes either the sender connection or the sender account
        # depending on the type of operation we are running, and then
        # finishes off this operation.
        if self.__class__.__name__ == 'LoginOperation':
            self.loginManager.closeConnection(self.sender, reason=reason)
        else:
            self.loginManager.closeConnection(self.sender, reason=reason, isAccount=True)

        self._handleDone()


class LoginOperation(GameOperation):

    def __init__(self, loginManager, sender):
        GameOperation.__init__(self, loginManager, sender)
        self.playToken = ''
        self.accessKey = None
        self.databaseId = 0
        self.userName = ''
        self.accountId = 0
        self.account = None

    def start(self, loginToken):
        # Pre-JSON clients appended their launcher key to the end of the token.
        # Strip it before the accounts database sees it, or it would become part
        # of the account name. Keys gate signup now, so the value itself is no
        # longer consulted here.
        loginToken, self.accessKey = AccessKeyGateUD.split_token(loginToken)
        self.playToken = loginToken
        try:
            self.loginManager.accountDb.lookup(loginToken, self.__handleLookup)
        except Exception:
            # A lookup that raises never runs its callback, so this operation
            # would stay registered against the connection forever -- and every
            # later attempt on it would trip the "already logging in" guard,
            # which to the player looks like the server refusing them for no
            # reason. Answer, tidy up, and leave the traceback where it can be
            # found.
            self.loginManager.notify.warning(
                'login lookup failed:\n%s' % traceback.format_exc())
            self.__sendLoginResponse(
                AccessKeyGateUD.REJECT_CODE,
                'The server hit an error while logging you in. Please try '
                'again, and tell the server owner if it keeps happening.')
            self._handleDone()

    def __sendLoginResponse(self, returnCode, respString=''):
        responseData = {
            'returnCode': returnCode,
            'respString': respString,
            'accountNumber': self.sender,
            'createFriendsWithChat': 'YES',
            'chatCodeCreationRule': 'YES',
            'access': 'FULL',
            'WhiteListResponse': 'YES',
            'lastLoggedInStr': '',
            'accountDays': 100000,
            'serverTime': int(time.time()),
            'toonAccountType': 'NO_PARENT_ACCOUNT',
            'userName': self.userName
        }
        responseBlob = json.dumps(responseData)
        self.loginManager.sendUpdateToChannel(self.sender, 'loginResponse', [responseBlob])

    def __handleLookup(self, result):
        # This is a callback function that will be called by the lookup function
        # of the AstronLoginManager's account DB interface. It processes the
        # lookup function's result & determines which operation should run next.
        if not result.get('success'):
            # The play token was rejected!
            self.loginManager.air.writeServerEvent('play-token-rejected', self.sender, self.playToken)
            self.__sendLoginResponse(result.get('returnCode', 12),
                                     result.get('reason', 'The accounts database rejected your login.'))
            self._handleDone()
            return

        # Grab the databaseId, accessLevel, and the accountId from the result.
        self.databaseId = result.get('databaseId', 0)
        self.userName = result.get('userName', str(self.databaseId))
        self.accessLevel = result.get('accessLevel', 0)

        accountId = result.get('accountId', 0)
        if accountId:
            # There is an account ID, so let's retrieve the associated account.
            self.accountId = accountId
            self.__handleRetrieveAccount()
        else:
            # There is no account ID, so let's create a new account.
            self.__handleCreateAccount()

    def __handleRetrieveAccount(self):
        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, self.accountId,
                                                      self.__handleAccountRetrieved)

    def __handleAccountRetrieved(self, dclass, fields):
        # Checks if the queried object is valid and if it is, calls
        # the __handleSetAccount function. Otherwise, the connection is closed.
        if dclass != self.loginManager.air.dclassesByName['AstronAccountUD']:
            # This is not an account object! Close the connection.
            self._handleCloseConnection('Your account object (%s) was not found in the database!' % dclass)
            return

        # We can now call the __handleSetAccount function.
        self.account = fields
        self.__handleSetAccount()

    def __handleCreateAccount(self):
        self.account = {'ACCOUNT_AV_SET': [0] * 6,
                        'ESTATE_ID': 0,
                        'ACCOUNT_AV_SET_DEL': [],
                        'CREATED': time.ctime(),
                        'LAST_LOGIN': time.ctime(),
                        'ACCOUNT_ID': str(self.userName),
                        'ACCESS_LEVEL': self.accessLevel}

        self.loginManager.air.dbInterface.createObject(self.loginManager.air.dbId,
                                                       self.loginManager.air.dclassesByName['AstronAccountUD'],
                                                       self.account, self.__handleAccountCreated)

    def __handleAccountCreated(self, accountId):
        # This function handles successful & unsuccessful account creations.
        if not accountId:
            # If we don't have an accountId, then that means the database was unable
            # to create an account object for us, for whatever reason. Close the connection.
            self.loginManager.notify.warning('Database failed to create an account object!')
            self._handleCloseConnection('Your account object could not be created in the game database.')
            return

        # Otherwise, the account object was created successfully!
        self.loginManager.air.writeServerEvent('account-created', accountId)

        # We can now call the __storeAccountId function.
        self.accountId = accountId
        self.__storeAccountId()

    def __storeAccountId(self):
        self.loginManager.accountDb.storeAccountId(self.databaseId, self.accountId, self.__handleAccountIdStored)

    def __handleAccountIdStored(self, success=True):
        if not success:
            # The account bridge was unable to store the account ID,
            # for whatever reason. Close the connection.
            self._handleCloseConnection('The account server could not save your account database ID!')
            return

        # We are all set with account creation now! It's time to call the __handleSetAccount function.
        self.__handleSetAccount()

    def __handleSetAccount(self):
        # if somebody's already logged into this account, disconnect them
        datagram = PyDatagram()
        datagram.addServerHeader(self.loginManager.GetAccountConnectionChannel(self.accountId),
                                 self.loginManager.air.ourChannel, CLIENTAGENT_EJECT)
        datagram.addUint16(100)
        datagram.addString('This account has been logged in elsewhere.')
        self.loginManager.air.send(datagram)

        # add connection to account channel
        datagram = PyDatagram()
        datagram.addServerHeader(self.sender, self.loginManager.air.ourChannel, CLIENTAGENT_OPEN_CHANNEL)
        datagram.addChannel(self.loginManager.GetAccountConnectionChannel(self.accountId))
        self.loginManager.air.send(datagram)

        # set sender channel to represent account affiliation
        datagram = PyDatagram()
        datagram.addServerHeader(self.sender, self.loginManager.air.ourChannel, CLIENTAGENT_SET_CLIENT_ID)
        datagram.addChannel(self.accountId << 32)  # accountId is in high 32 bits, 0 in low (no avatar).
        self.loginManager.air.send(datagram)

        # set client state to established, thus un-sandboxing the sender
        self.loginManager.air.setClientState(self.sender, 2)

         # Update the last login timestamp.
        self.loginManager.air.dbInterface.updateObject(self.loginManager.air.dbId, self.accountId,
                                                       self.loginManager.air.dclassesByName['AstronAccountUD'],
                                                       {'LAST_LOGIN': time.ctime(),
                                                        'ACCOUNT_ID': str(self.userName),
                                                        'ACCESS_LEVEL': self.accessLevel})

        responseData = {
            'returnCode': 0,
            'respString': '',
            'accountNumber': self.accountId,
            'createFriendsWithChat': 'YES',
            'chatCodeCreationRule': 'YES',
            'access': 'FULL',
            'WhiteListResponse': 'YES',
            'lastLoggedInStr': self.getLastLoggedInStr(),
            'accountDays': self.getAccountDays(),
            'serverTime': int(time.time()),
            'toonAccountType': 'NO_PARENT_ACCOUNT',
            'accountId': self.accountId,
            'userName': self.userName
        }
        responseBlob = json.dumps(responseData)
        self.loginManager.sendUpdateToChannel(self.sender, 'loginResponse', [responseBlob])
        self._handleDone()

    def getLastLoggedInStr(self):
        lastLoggedInStr = ''
        if hasattr(self.loginManager.air, 'toontownTimeManager') and self.loginManager.air.toontownTimeManager:
            lastLoggedInStr = datetime.strftime(self.loginManager.air.toontownTimeManager.getCurServerDateTime(),
                                                self.loginManager.air.toontownTimeManager.formatStr)

        return lastLoggedInStr

    def getAccountCreationDate(self):
        accountCreationDate = self.account.get('CREATED', '')
        try:
            accountCreationDate = datetime.fromtimestamp(time.mktime(time.strptime(accountCreationDate)))
        except ValueError:
            accountCreationDate = ''

        return accountCreationDate

    def getAccountDays(self):
        accountCreationDate = self.getAccountCreationDate()
        accountDays = -1
        if accountCreationDate:
            now = datetime.fromtimestamp(time.mktime(time.strptime(time.ctime())))
            accountDays = abs((now - accountCreationDate).days)

        return accountDays


class AvatarOperation(GameOperation):

    def __init__(self, loginManager, sender):
        GameOperation.__init__(self, loginManager, sender)
        self.account = None
        self.avList = []

    def start(self):
        self.__handleRetrieveAccount()

    def __handleRetrieveAccount(self):
        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, self.sender,
                                                      self.__handleAccountRetrieved)

    def __handleAccountRetrieved(self, dclass, fields):
        if dclass != self.loginManager.air.dclassesByName['AstronAccountUD']:
            # This is not an account object! Close the connection:
            self._handleCloseConnection('Your account object (%s) was not found in the database!' % dclass)
            return

        # Set the account & avList:
        self.account = fields
        self.avList = self.account['ACCOUNT_AV_SET']

        # Sanitize the avList, just in case it is too long/short:
        self.avList = self.avList[:6]
        self.avList += [0] * (6 - len(self.avList))

        # We're done; run the callback, if any:
        if self.callback is not None:
            self.callback()


class GetAvatarsOperation(AvatarOperation):

    def __init__(self, loginManager, sender):
        AvatarOperation.__init__(self, loginManager, sender)
        self.setCallback(self._handleQueryAvatars)
        self.pendingAvatars = None
        self.avatarFields = None
        self.badAvatarIds = set()
        self._avatarListSent = False

    def _sanitizeAvList(self, avList):
        clean = []
        for avId in list(avList or [])[:6]:
            try:
                avId = int(avId)
            except Exception:
                avId = 0
            clean.append(avId if avId > 0 else 0)
        clean += [0] * (6 - len(clean))
        return clean

    def _firstFieldValue(self, fields, fieldName, default=None):
        value = fields.get(fieldName, default)
        if isinstance(value, (list, tuple)) and value:
            return value[0]
        return value

    def _handleQueryAvatars(self):
        # Existing dev databases can contain stale avatar ids after lots of local
        # testing.  The old code closed the whole client connection if one slot
        # was bad, which made the client vanish right after login before toon
        # select appeared.  Be defensive here: skip bad slots and still return a
        # usable avatar list.
        self.avList = self._sanitizeAvList(self.avList)
        avatarIds = [avId for avId in self.avList if avId]
        self.pendingAvatars = set(avatarIds)
        self.avatarFields = {}
        self.badAvatarIds = set()

        if not self.pendingAvatars:
            self.__handleSendAvatars()
            return

        for avId in avatarIds:

            def response(dclass, fields, avId=avId):
                try:
                    expectedDclass = self.loginManager.air.dclassesByName['DistributedToonUD']
                    if dclass != expectedDclass:
                        self.loginManager.notify.warning(
                            'Skipping invalid avatar %s on account %s: dclass=%s expected=%s' %
                            (avId, self.sender, dclass, expectedDclass.getName()))
                        self.badAvatarIds.add(avId)
                    elif not fields:
                        self.loginManager.notify.warning(
                            'Skipping invalid avatar %s on account %s: empty fields' % (avId, self.sender))
                        self.badAvatarIds.add(avId)
                    else:
                        self.avatarFields[avId] = fields
                except Exception as e:
                    self.loginManager.notify.warning(
                        'Skipping invalid avatar %s on account %s: %s' % (avId, self.sender, e))
                    self.badAvatarIds.add(avId)
                finally:
                    self.pendingAvatars.discard(avId)
                    if not self.pendingAvatars:
                        self.__handleSendAvatars()

            try:
                self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, avId, response)
            except Exception as e:
                self.loginManager.notify.warning(
                    'Unable to query avatar %s on account %s: %s' % (avId, self.sender, e))
                self.pendingAvatars.discard(avId)
                self.badAvatarIds.add(avId)

        if not self.pendingAvatars:
            self.__handleSendAvatars()

    def __handleSendAvatars(self):
        if self._avatarListSent:
            return
        self._avatarListSent = True

        potentialAvatars = []
        cleanAvList = list(self.avList)
        accountChanged = False

        for avId in list(self.avList):
            if not avId:
                continue

            fields = self.avatarFields.get(avId)
            if not fields:
                if avId in cleanAvList:
                    cleanAvList[cleanAvList.index(avId)] = 0
                    accountChanged = True
                continue

            try:
                index = cleanAvList.index(avId)
                wishNameState = self._firstFieldValue(fields, 'WishNameState', '') or ''
                name = self._firstFieldValue(fields, 'setName', '') or ''
                avDNA = self._firstFieldValue(fields, 'setDNAString', None)

                if avDNA is None:
                    raise KeyError('setDNAString')

                nameState = 0
                if wishNameState == 'OPEN':
                    nameState = 1
                elif wishNameState == 'PENDING':
                    nameState = 2
                elif wishNameState == 'APPROVED':
                    nameState = 3
                    name = self._firstFieldValue(fields, 'WishName', name) or name
                elif wishNameState == 'REJECTED':
                    nameState = 4
                elif wishNameState == 'LOCKED':
                    nameState = 0

                potentialAvatars.append([avId, name, avDNA, index, nameState])
            except Exception as e:
                self.loginManager.notify.warning(
                    'Skipping malformed avatar %s on account %s while building toon list: %s' %
                    (avId, self.sender, e))
                if avId in cleanAvList:
                    cleanAvList[cleanAvList.index(avId)] = 0
                    accountChanged = True

        if accountChanged:
            try:
                self.loginManager.air.dbInterface.updateObject(
                    self.loginManager.air.dbId,
                    self.sender,
                    self.loginManager.air.dclassesByName['AstronAccountUD'],
                    {'ACCOUNT_AV_SET': cleanAvList})
            except Exception as e:
                self.loginManager.notify.warning(
                    'Unable to clean stale avatar slots for account %s: %s' % (self.sender, e))

        self.loginManager.sendUpdateToAccountId(self.sender, 'avatarListResponse', [potentialAvatars])
        self._handleDone()


class CreateAvatarOperation(GameOperation):

    def __init__(self, loginManager, sender):
        GameOperation.__init__(self, loginManager, sender)
        self.avPosition = None
        self.avDNA = None

    def start(self, avDNA, avPosition):
        # First, perform some basic sanity checking.
        if avPosition >= 6:
            # This index is invalid! Close the connection.
            self._handleCloseConnection('Invalid index specified!')
            return

        # Check if this DNA is valid:
        dna = ToonDNA()
        valid = dna.isValidNetString(avDNA)
        if not valid:
            # This DNA is invalid! Close the connection.
            self._handleCloseConnection('Invalid DNA specified!')
            return

        # Store these values. Force newly-created toons onto the supported
        # large-body/long-leg model set before anything is written to the DB.
        dna.makeFromNetString(avDNA)
        # Girl Toon animations are not implemented, so the server refuses to
        # persist newly-created female Toons even if a modified client sends one.
        dna.gender = 'm'
        dna.forceLongBodyAndLegs()
        self.avPosition = avPosition
        self.avDNA = dna.makeNetString()

        # Now we can query their account.
        self.__handleRetrieveAccount()

    def __handleRetrieveAccount(self):
        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, self.sender,
                                                      self.__handleAccountRetrieved)

    def __handleAccountRetrieved(self, dclass, fields):
        if dclass != self.loginManager.air.dclassesByName['AstronAccountUD']:
            # This is not an account object! Close the connection.
            self._handleCloseConnection('Your account object (%s) was not found in the database!' % dclass)
            return

        # Now we will get our avList.
        self.account = fields
        self.avList = self.account['ACCOUNT_AV_SET']

        # We will now sanitize the avList.
        self.avList = self.avList[:6]
        self.avList += [0] * (6 - len(self.avList))

        # Check if the index is open:
        if self.avList[self.avPosition]:
            # This index is not open! Close the connection.
            self._handleCloseConnection('This avatar slot is already taken by another avatar!')
            return

        # All set, now let's create the avatar!
        self.__handleCreateAvatar()

    def __handleCreateAvatar(self):
        dna = ToonDNA()
        dna.makeFromNetString(self.avDNA)
        colorString = TTLocalizer.NumToColor[dna.headColor]
        animalType = TTLocalizer.AnimalToSpecies[dna.getAnimal()]
        name = ' '.join((colorString, animalType))
        toonFields = {'setName': (name,),
                      'WishNameState': ('OPEN',),
                      'WishName': ('',),
                      'setDNAString': (self.avDNA,),
                      'setDISLid': (self.sender,)}

        self.loginManager.air.dbInterface.createObject(self.loginManager.air.dbId,
                                                       self.loginManager.air.dclassesByName['DistributedToonUD'],
                                                       toonFields, self.__handleToonCreated)

    def __handleToonCreated(self, avId):
        if not avId:
            # The database was unable to create a new avatar object! Close the connection.
            self._handleCloseConnection('Database failed to create the new avatar object!')
            return

        # We can now store the avatar.
        self.avId = avId
        self.__handleStoreAvatar()

    def __handleStoreAvatar(self):
        self.avList[self.avPosition] = self.avId
        self.loginManager.air.dbInterface.updateObject(self.loginManager.air.dbId, self.sender,
                                                       self.loginManager.air.dclassesByName['AstronAccountUD'],
                                                       {'ACCOUNT_AV_SET': self.avList},
                                                       {'ACCOUNT_AV_SET': self.account['ACCOUNT_AV_SET']},
                                                       self.__handleAvatarStored)

    def __handleAvatarStored(self, fields):
        if fields:
            # The new avatar was not associated with the account! Close the connection.
            self._handleCloseConnection('Database failed to associate the new avatar to your account!')
            return

        # Otherwise, we're done!
        self.loginManager.air.writeServerEvent('avatar-created', self.avId, self.sender, self.avPosition)
        self.loginManager.sendUpdateToAccountId(self.sender, 'createAvatarResponse', [self.avId])
        self._handleDone()


class SetNamePatternOperation(AvatarOperation):

    def __init__(self, loginManager, sender):
        AvatarOperation.__init__(self, loginManager, sender)
        self.setCallback(self.__handleRetrieveAvatar)
        self.avId = None
        self.pattern = None

    def start(self, avId, pattern):
        self.avId = avId
        self.pattern = pattern
        AvatarOperation.start(self)

    def __handleRetrieveAvatar(self):
        # Retrieves the avatar from the database.
        if self.avId and self.avId not in self.avList:
            # The avatar exists, but it's not an avatar that is
            # associated with this account. Close the connection.
            self._handleCloseConnection('Tried to name an avatar not in the account!')
            return

        # Query the database for the avatar. self.__handleAvatarRetrieved is
        # our callback which will be called upon queryObject's completion.
        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, self.avId,
                                                      self.__handleAvatarRetrieved)

    def __handleAvatarRetrieved(self, dclass, fields):
        if dclass != self.loginManager.air.dclassesByName['DistributedToonUD']:
            # This dclass is not a valid avatar! Close the connection.
            self._handleCloseConnection('One of the account\'s avatars is invalid!')
            return

        if fields['WishNameState'][0] != 'OPEN':
            # This avatar's wish name state is not set
            # to a nameable state. Close the connection.
            self._handleCloseConnection('Avatar is not in a nameable state!')
            return

        # Otherwise, we can set the name:
        self.__handleSetName()

    def __handleSetName(self):
        parts = []
        for p, f in self.pattern:
            part = self.loginManager.nameGenerator.nameDictionary.get(p, ('', ''))[1]
            if f:
                part = part[:1].upper() + part[1:]
            else:
                part = part.lower()

            parts.append(part)

        parts[2] += parts.pop(3)
        while '' in parts:
            parts.remove('')

        name = ' '.join(parts)

        self.loginManager.air.dbInterface.updateObject(self.loginManager.air.dbId, self.avId,
                                                       self.loginManager.air.dclassesByName['DistributedToonUD'],
                                                       {'WishNameState': ('LOCKED',),
                                                        'WishName': ('',),
                                                        'setName': (name,)})

        self.loginManager.sendUpdateToAccountId(self.sender, 'namePatternAnswer', [self.avId, 1])
        self._handleDone()


class SetNameTypedOperation(AvatarOperation):

    def __init__(self, loginManager, sender):
        AvatarOperation.__init__(self, loginManager, sender)
        self.setCallback(self.__handleRetrieveAvatar)
        self.avId = None
        self.name = None

    def start(self, avId, name):
        self.avId = avId
        self.name = name
        if self.avId:
            AvatarOperation.start(self)
            return

        self.__handleJudgeName()

    def __handleRetrieveAvatar(self):
        # Retrieves the avatar from the database.
        if self.avId and self.avId not in self.avList:
            # The avatar exists, but it's not an avatar that is
            # associated with this account. Close the connection.
            self._handleCloseConnection('Tried to name an avatar not in the account!')
            return

        # Query the database for the avatar. self.__handleAvatarRetrieved is
        # our callback which will be called upon queryObject's completion.
        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, self.avId,
                                                      self.__handleAvatarRetrieved)

    def __handleAvatarRetrieved(self, dclass, fields):
        if dclass != self.loginManager.air.dclassesByName['DistributedToonUD']:
            # This dclass is not a valid avatar! Close the connection.
            self._handleCloseConnection('One of the account\'s avatars is invalid!')
            return

        if fields['WishNameState'][0] != 'OPEN':
            # This avatar's wish name state is not set
            # to a nameable state. Close the connection.
            self._handleCloseConnection('Avatar is not in a nameable state!')
            return

        # Now we can move on to the judging!
        self.__handleJudgeName()

    def __handleJudgeName(self):
        status = 2
        if self.avId:
            self.loginManager.air.dbInterface.updateObject(self.loginManager.air.dbId, self.avId,
                                                           self.loginManager.air.dclassesByName['DistributedToonUD'],
                                                           {'WishNameState': ('LOCKED',),
                                                            'WishName': ('',),
                                                            'setName': (self.name,)})

        self.loginManager.sendUpdateToAccountId(self.sender, 'nameTypedResponse', [self.avId, status])
        self._handleDone()


class AcknowledgeNameOperation(AvatarOperation):

    def __init__(self, loginManager, sender):
        AvatarOperation.__init__(self, loginManager, sender)
        self.setCallback(self.__handleGetTargetAvatar)
        self.avId = None

    def start(self, avId):
        self.avId = avId
        AvatarOperation.start(self)

    def __handleGetTargetAvatar(self):
        # Make sure that the target avatar is part of the account:
        if self.avId not in self.avList:
            # The sender tried to acknowledge name on an avatar not on the account!
            # Close the connection.
            self._handleCloseConnection('Tried to acknowledge name on an avatar not in the account!')
            return

        # We can now query the database for the avatar. self.__handleAvatarRetrieved is the
        # callback which will be called upon the completion of queryObject.
        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, self.avId,
                                                      self.__handleAvatarRetrieved)

    def __handleAvatarRetrieved(self, dclass, fields):
        if dclass != self.loginManager.air.dclassesByName['DistributedToonUD']:
            return

        wishNameState = fields['WishNameState'][0]
        wishName = fields['WishName'][0]
        name = fields['setName'][0]
        if wishNameState == 'APPROVED':
            wishNameState = 'LOCKED'
            name = wishName
            wishName = ''
        elif wishNameState == 'REJECTED':
            wishNameState = 'OPEN'
            wishName = ''
        else:
            return

        self.loginManager.air.dbInterface.updateObject(self.loginManager.air.dbId, self.avId,
                                                       self.loginManager.air.dclassesByName['DistributedToonUD'],
                                                       {'WishNameState': (wishNameState,),
                                                        'WishName': (wishName,),
                                                        'setName': (name,)},
                                                       {'WishNameState': fields['WishNameState'],
                                                        'WishName': fields['WishName'],
                                                        'setName': fields['setName']})

        self.loginManager.sendUpdateToAccountId(self.sender, 'acknowledgeAvatarNameResponse', [])
        self._handleDone()


class RemoveAvatarOperation(GetAvatarsOperation):

    def __init__(self, loginManager, sender):
        GetAvatarsOperation.__init__(self, loginManager, sender)
        self.setCallback(self.__handleRemoveAvatar)
        self.avId = None

    def start(self, avId):
        self.avId = avId
        GetAvatarsOperation.start(self)

    def __handleRemoveAvatar(self):
        # Make sure that the target avatar is part of the account:
        if self.avId not in self.avList:
            # The sender tried to remove an avatar not on the account! Close the connection.
            self._handleCloseConnection('Tried to remove an avatar not on the account!')
            return

        index = self.avList.index(self.avId)
        self.avList[index] = 0
        avatarsRemoved = list(self.account.get('ACCOUNT_AV_SET_DEL', []))
        avatarsRemoved.append([self.avId, int(time.time())])
        estateId = self.account.get('ESTATE_ID', 0)
        if estateId != 0:
            self.loginManager.air.dbInterface.updateObject(self.loginManager.air.dbId, estateId,
                                                           self.loginManager.air.dclassesByName['DistributedEstateAI'],
                                                           {'setSlot%sToonId' % index: [0],
                                                            'setSlot%sItems' % index: [[]]})

        self.loginManager.air.dbInterface.updateObject(self.loginManager.air.dbId, self.sender,
                                                       self.loginManager.air.dclassesByName['AstronAccountUD'],
                                                       {'ACCOUNT_AV_SET': self.avList,
                                                        'ACCOUNT_AV_SET_DEL': avatarsRemoved},
                                                       {'ACCOUNT_AV_SET': self.account['ACCOUNT_AV_SET'],
                                                        'ACCOUNT_AV_SET_DEL': self.account['ACCOUNT_AV_SET_DEL']},
                                                       self.__handleAvatarRemoved)

    def __handleAvatarRemoved(self, fields):
        if fields:
            # The avatar was unable to be removed from the account! Close the account.
            self._handleCloseConnection('Database failed to mark the avatar as removed!')
            return

        self._handleQueryAvatars()


class LoadAvatarOperation(AvatarOperation):

    def __init__(self, loginManager, sender):
        AvatarOperation.__init__(self, loginManager, sender)
        self.setCallback(self.__handleGetTargetAvatar)
        self.avId = None

    def start(self, avId):
        self.avId = avId
        AvatarOperation.start(self)

    def __handleGetTargetAvatar(self):
        if self.avId not in self.avList:
            return

        self.loginManager.air.dbInterface.queryObject(self.loginManager.air.dbId, self.avId,
                                                      self.__handleAvatarRetrieved)

    def __handleAvatarRetrieved(self, dclass, fields):
        if dclass != self.loginManager.air.dclassesByName['DistributedToonUD']:
            return

        self.avatar = fields
        self.__handleSetAvatar()

    def __handleSetAvatar(self):
        # Get the client channel.
        channel = self.loginManager.GetAccountConnectionChannel(self.sender)

         # We will first assign a POST_REMOVE that will unload the
         # avatar in the event of them disconnecting while we are working.
        cleanupDatagram = PyDatagram()
        cleanupDatagram.addServerHeader(self.avId, channel, STATESERVER_OBJECT_DELETE_RAM)
        cleanupDatagram.addUint32(self.avId)
        datagram = PyDatagram()
        datagram.addServerHeader(channel, self.loginManager.air.ourChannel, CLIENTAGENT_ADD_POST_REMOVE)
        datagram.addUint16(cleanupDatagram.getLength())
        datagram.appendData(cleanupDatagram.getMessage())
        self.loginManager.air.send(datagram)

        # Get the avatar's "true" access (that is, the integer value that corresponds to the assigned string value).
        accessLevel = self.account.get('ACCESS_LEVEL', 'NO_ACCESS')
        accessLevel = OTPGlobals.AccessLevelName2Int.get(accessLevel, 0)

        # Pass the account name down to the AI so account-based features
        # (like the staff whistle medallion) can be applied on the toon.
        accountName = str(self.account.get('ACCOUNT_ID', ''))

        self.loginManager.air.sendActivate(self.avId, 0, 0, self.loginManager.air.dclassesByName['DistributedToonUD'],
                                           {'setAccessLevel': (accessLevel,),
                                            'setDISLname': (accountName,)})

        datagram = PyDatagram()
        datagram.addServerHeader(channel, self.loginManager.air.ourChannel, CLIENTAGENT_OPEN_CHANNEL)
        datagram.addChannel(self.loginManager.GetPuppetConnectionChannel(self.avId))
        self.loginManager.air.send(datagram)

        self.loginManager.air.clientAddSessionObject(channel, self.avId)

        datagram = PyDatagram()
        datagram.addServerHeader(channel, self.loginManager.air.ourChannel, CLIENTAGENT_SET_CLIENT_ID)
        datagram.addChannel(self.sender << 32 | self.avId)  # accountId in high 32 bits, avatar in low.
        self.loginManager.air.send(datagram)

        self.loginManager.air.setOwner(self.avId, channel)

        self._handleDone()


class UnloadAvatarOperation(GameOperation):

    def __init__(self, loginManager, sender):
        GameOperation.__init__(self, loginManager, sender)
        self.avId = None

    def start(self, avId):
        self.avId = avId
        self.__handleUnloadAvatar()

    def __handleUnloadAvatar(self):
        channel = self.loginManager.GetAccountConnectionChannel(self.sender)

        datagram = PyDatagram()
        datagram.addServerHeader(channel, self.loginManager.air.ourChannel, CLIENTAGENT_CLEAR_POST_REMOVES)
        self.loginManager.air.send(datagram)

        datagram = PyDatagram()
        datagram.addServerHeader(channel, self.loginManager.air.ourChannel, CLIENTAGENT_CLOSE_CHANNEL)
        datagram.addChannel(self.loginManager.GetPuppetConnectionChannel(self.avId))
        self.loginManager.air.send(datagram)

        datagram = PyDatagram()
        datagram.addServerHeader(channel, self.loginManager.air.ourChannel, CLIENTAGENT_SET_CLIENT_ID)
        datagram.addChannel(self.sender << 32)  # accountId in high 32 bits, no avatar in low.
        self.loginManager.air.send(datagram)

        datagram = PyDatagram()
        datagram.addServerHeader(channel, self.loginManager.air.ourChannel, CLIENTAGENT_REMOVE_SESSION_OBJECT)
        datagram.addUint32(self.avId)
        self.loginManager.air.send(datagram)

        datagram = PyDatagram()
        datagram.addServerHeader(self.avId, channel, STATESERVER_OBJECT_DELETE_RAM)
        datagram.addUint32(self.avId)
        self.loginManager.air.send(datagram)

        self._handleDone()


class AstronLoginManagerUD(DistributedObjectGlobalUD):
    notify = DirectNotifyGlobal.directNotify.newCategory('AstronLoginManagerUD')

    def __init__(self, air):
        DistributedObjectGlobalUD.__init__(self, air)
        self.nameGenerator = None
        self.accountDb = None
        self.accessKeyGate = None
        self.sender2loginOperation = {}
        self.account2operation = {}

    def announceGenerate(self):
        DistributedObjectGlobalUD.announceGenerate(self)

        # This is for processing name patterns.
        self.nameGenerator = NameGenerator()

        # Signup keys and machine locks. Built once here so the key file is read
        # (and its live/revoked sets cached) before the first login arrives; it
        # re-reads itself whenever the file's mtime changes, so revoking a key
        # takes effect without restarting the UberDOG.
        self.accessKeyGate = AccessKeyGateUD.AccessKeyGate()

        # Instantiate the account database backend.
        # TODO: In the future, add more database interfaces & make this configurable.
        self.accountDb = DeveloperAccountDB(self)

    def closeConnection(self, connectionId, reason='', forOperations=False, isAccount=False):
        if forOperations:
            if isAccount:
                # Closes the account for duplicate operations.
                operation = self.account2operation.get(connectionId)
                if not operation:
                    self.notify.warning('Tried to close account %s for duplicate operations, but none exist!' % connectionId)
                    return
            else:
                # Closes the connection for duplicate operations.
                operation = self.sender2loginOperation.get(connectionId)
                if not operation:
                    self.notify.warning('Tried to close connection %s for duplicate operations, but none exist!' % connectionId)
                    return

        # Sends CLIENTAGENT_EJECT to the given connectionId with the given reason.
        datagram = PyDatagram()
        if isAccount:
            # Closes the account's connection.
            datagram.addServerHeader(self.GetAccountConnectionChannel(connectionId), self.air.ourChannel, CLIENTAGENT_EJECT)
        else:
            datagram.addServerHeader(connectionId, self.air.ourChannel, CLIENTAGENT_EJECT)
        # uint16, not uint32. CLIENTAGENT_EJECT is (uint16 code, string reason),
        # so writing four bytes here made Astron read the code correctly out of
        # the low half and then take the high half -- zero -- as the *length* of
        # the reason string. Every eject this method ever sent arrived with an
        # empty reason, which is why they showed up in the event log as bare
        # "reason_code: 122" with nothing to say what had happened.
        datagram.addUint16(122)
        if forOperations and not reason:
            datagram.addString('An operation is already running: %s' % operation.__class__.__name__)
        else:
            datagram.addString(reason if reason else 'No reason specified.')
        self.air.send(datagram)

    def rejectLogin(self, sender, reason, code=AccessKeyGateUD.REJECT_CODE):
        """Answer a login the operation never got far enough to answer itself.

        Deliberately a normal ``loginResponse`` and not an eject.  An eject
        tears the connection down and the client can only render it as "There
        has been an unexpected problem logging you in. Please contact customer
        support" -- which tells the player nothing and is indistinguishable from
        the server having fallen over.  A response keeps them on the screen with
        the actual reason.
        """
        self.notify.warning('refusing login from %s: %s' % (sender, reason))
        responseData = {
            'returnCode': code,
            'respString': reason,
            'accountNumber': 0,
            'createFriendsWithChat': 'YES',
            'chatCodeCreationRule': 'YES',
            'access': 'FULL',
            'WhiteListResponse': 'YES',
            'lastLoggedInStr': '',
            'accountDays': 100000,
            'serverTime': int(time.time()),
            'toonAccountType': 'NO_PARENT_ACCOUNT',
            'userName': ''
        }
        self.sendUpdateToChannel(sender, 'loginResponse', [json.dumps(responseData)])

    def runLoginOperation(self, playToken):
        # Runs a login operation on the sender. First, get the sender:
        sender = self.air.getMsgSender()

        # Is the sender already logged in?
        if sender >> 32:
            # Reached by opening Create Account on a client that logged itself
            # in on connect -- which is what win32/start_game.bat does with
            # LOGIN_TOKEN. The connection is already bound to an account
            # channel, and a second login on it cannot work.
            self.rejectLogin(
                sender,
                'This client is already logged in, so it cannot make a new '
                'account. Close the game, remove the LOGIN_TOKEN line from '
                'the batch file you started it with, and run it again.')
            return

        # Is the sender already logging in?
        if sender in list(self.sender2loginOperation.keys()):
            self.rejectLogin(sender, 'A login is already in progress on this '
                                     'connection. Please wait a moment and try '
                                     'again.')
            return

        # Run the login operation:
        newLoginOperation = LoginOperation(self, sender)
        self.sender2loginOperation[sender] = newLoginOperation
        newLoginOperation.start(playToken)

    def runGameOperation(self, operationType, *args):
        # Runs a game operation on the sender. First, get the sender:
        sender = self.air.getAccountIdFromSender()
        if not sender:
            # Sender doesn't exist; not logged in.
            self.closeConnection(sender, reason='Client is not logged in.', isAccount=True)
            return

        if sender in self.account2operation:
            # Sender is already currently running a game operation.
            self.closeConnection(sender, forOperations=True, isAccount=True)
            return

        # Run the game operation:
        newOperation = operationType(self, sender)
        self.account2operation[sender] = newOperation
        newOperation.start(*args)

    def requestLogin(self, playToken):
        # Someone wants to log in to the game; run a LoginOperation:
        self.runLoginOperation(playToken)

    def requestAvatarList(self):
        # Someone wants their avatar list; run a GetAvatarsOperation:
        self.runGameOperation(GetAvatarsOperation)

    def createAvatar(self, avDNA, avPosition):
        # Someone wants to create a new avatar; run a CreateAvatarOperation:
        self.runGameOperation(CreateAvatarOperation, avDNA, avPosition)

    def setNamePattern(self, avId, p1, f1, p2, f2, p3, f3, p4, f4):
        # Someone wants to use a pattern name; run a SetNamePatternOperation:
        self.runGameOperation(SetNamePatternOperation, avId, [(p1, f1), (p2, f2),
                                                              (p3, f3), (p4, f4)])

    def setNameTyped(self, avId, name):
        # Someone has typed a name; run a SetNameTypedOperation:
        self.runGameOperation(SetNameTypedOperation, avId, name)

    def acknowledgeAvatarName(self, avId):
        # Someone has acknowledged their name; run an AcknowledgeNameOperation:
        self.runGameOperation(AcknowledgeNameOperation, avId)

    def requestRemoveAvatar(self, avId):
        # Someone is requesting to have an avatar removed; run a RemoveAvatarOperation:
        self.runGameOperation(RemoveAvatarOperation, avId)

    def requestPlayAvatar(self, avId):
        # Someone is requesting to play on an avatar.
        # First, let's get the sender's avId & accId:
        currentAvId = self.air.getAvatarIdFromSender()
        accId = self.air.getAccountIdFromSender()
        if currentAvId and avId:
            # An avatar has already been chosen!
            self.closeConnection(accountId, reason='An avatar is already chosen!', isAccount=True)
            return
        elif not currentAvId and not avId:
            # I don't think we need to do anything extra here
            return

        if avId:
            # If the avId is not a NoneType, that means the client wants
            # to load an avatar; run a LoadAvatarOperation.
            self.runGameOperation(LoadAvatarOperation, avId)
        else:
            # Otherwise, the client wants to unload the avatar; run an UnloadAvatarOperation.
            self.runGameOperation(UnloadAvatarOperation, currentAvId)
