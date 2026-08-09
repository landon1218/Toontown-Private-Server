from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectGlobal import DistributedObjectGlobal
from otp.login import HardwareId
from otp.login.LocalAccountDB import (
    buildCreateAccountToken,
    buildLoginToken,
    buildPlayToken
)


class AstronLoginManager(DistributedObjectGlobal):
    notify = DirectNotifyGlobal.directNotify.newCategory('AstronLoginManager')

    def __init__(self, cr):
        DistributedObjectGlobal.__init__(self, cr)
        self._callback = None

    def handleRequestLogin(self):
        """Send whichever of the three login forms this attempt calls for.

        All three go out through ``requestLogin(string)``, which is why signup
        does not need a ``.dc`` field of its own -- see
        ``LocalAccountDB.buildCreateAccountToken``.

        The machine id goes with every one of them.  The server stores the id
        an account was created on and refuses it from anywhere else, so a login
        that omits it looks to the server exactly like a login from the wrong
        computer.
        """
        hwid = self.__hardwareId()
        pending = getattr(self.cr, 'pendingAccountCreation', None)
        if pending:
            loginToken = buildCreateAccountToken(pending['username'],
                                                 pending['password'],
                                                 pending.get('accessKey', ''),
                                                 hwid)
        elif self.cr.playToken and self.cr.userName in ('', '*', None):
            # LoginScreen.enter signals a play-token login by putting '*' in the
            # name field and the token in the password field. Reading that as a
            # username and password -- which is what happened before -- sends
            # the server a login for an account called '*', and it answers "user
            # name not found" no matter what the token was.
            loginToken = buildPlayToken(self.cr.playToken, hwid)
        elif self.cr.userName and self.cr.password:
            loginToken = buildLoginToken(self.cr.userName, self.cr.password, hwid)
        else:
            loginToken = buildPlayToken(self.cr.playToken or 'dev', hwid)
        self.sendRequestLogin(loginToken)

    def __hardwareId(self):
        try:
            return HardwareId.getHardwareId()
        except Exception as e:  # noqa: BLE001 - never block a login over this
            self.notify.warning('could not read the machine id: %s' % e)
            return ''

    def sendRequestLogin(self, loginToken):
        self.sendUpdate('requestLogin', [loginToken])

    def loginResponse(self, responseBlob):
        if getattr(self.cr, 'createAccountScreen', None):
            self.cr.createAccountScreen.handleLoginToontownResponse(responseBlob)
        elif getattr(self.cr, 'loginScreen', None):
            self.cr.loginScreen.handleLoginToontownResponse(responseBlob)
        else:
            self.notify.warning('Received loginResponse with no active login screen.')

    def sendRequestAvatarList(self):
        self.sendUpdate('requestAvatarList')

    def avatarListResponse(self, avatarList):
        self.cr.handleAvatarListResponse(avatarList)

    def sendCreateAvatar(self, avDNA, avName, avPosition):
        # avName isn't used. Sad!
        self.sendUpdate('createAvatar', [avDNA.makeNetString(), avPosition])

    def createAvatarResponse(self, avId):
        messenger.send('nameShopCreateAvatarDone', [avId])

    def sendSetNamePattern(self, avId, p1, f1, p2, f2, p3, f3, p4, f4, callback):
        self._callback = callback
        self.sendUpdate('setNamePattern', [avId, p1, f1, p2, f2, p3, f3, p4, f4])

    def namePatternAnswer(self, avId, status):
        self._callback(avId, status)

    def sendSetNameTyped(self, avId, name, callback):
        self._callback = callback
        self.sendUpdate('setNameTyped', [avId, name])

    def nameTypedResponse(self, avId, status):
        self._callback(avId, status)

    def sendAcknowledgeAvatarName(self, avId, callback):
        self._callback = callback
        self.sendUpdate('acknowledgeAvatarName', [avId])

    def acknowledgeAvatarNameResponse(self):
        self._callback()

    def sendRequestRemoveAvatar(self, avId):
        self.sendUpdate('requestRemoveAvatar', [avId])

    def sendRequestPlayAvatar(self, avId):
        self.sendUpdate('requestPlayAvatar', [avId])
