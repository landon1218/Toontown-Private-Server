import json
import time
from datetime import datetime
from panda3d.core import *
from direct.gui.DirectGui import *
from panda3d.core import *
from direct.fsm import StateData
from otp.otpgui import OTPDialog
from direct.fsm import ClassicFSM
from direct.fsm import State
from direct.directnotify import DirectNotifyGlobal
from otp.otpbase import OTPLocalizer
from . import GuiScreen
from otp.otpbase import OTPGlobals
from otp.uberdog.AccountDetailRecord import AccountDetailRecord
from direct.distributed.MsgTypes import *
from .FeatureSlideshow import FeatureSlideshow

class CreateAccountScreen(StateData.StateData, GuiScreen.GuiScreen):
    notify = DirectNotifyGlobal.directNotify.newCategory('CreateAccountScreen')
    ActiveEntryColor = Vec4(1.0, 0.98, 0.82, 1)
    InactiveEntryColor = Vec4(1.0, 0.94, 0.68, 1)
    labelFg = (0.33, 0.16, 0.03, 1)
    labelFgActive = (0.0, 0.36, 0.7, 1)

    def __init__(self, cr, doneEvent):
        StateData.StateData.__init__(self, doneEvent)
        GuiScreen.GuiScreen.__init__(self)
        self.cr = cr
        self.loginInterface = self.cr.loginInterface
        self.fsm = ClassicFSM.ClassicFSM('CreateAccountScreen', [State.State('off', self.enterOff, self.exitOff, ['create']), State.State('create', self.enterCreate, self.exitCreate, ['waitForLoginResponse', 'create']), State.State('waitForLoginResponse', self.enterWaitForLoginResponse, self.exitWaitForLoginResponse, ['create'])], 'off', 'off')
        self.fsm.enterInitialState()

    def load(self):
        self.notify.debug('load')
        textScale = 0.065
        entryScale = 0.062
        entryWidth = 9.6
        self.loginGui = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
        questCard = self.loginGui.find('**/questCard')
        self.frame = DirectFrame(parent=aspect2d, relief=None, sortOrder=20)
        self.frame.setBin('fixed', 80)
        self.frame.setDepthTest(False)
        self.frame.setDepthWrite(False)
        self.slideshow = FeatureSlideshow()
        self.frame.hide()
        self.frame.setPos(0, 0, -0.2)
        self.panel = DirectFrame(parent=self.frame, relief=None,
                                 image=questCard,
                                 image_scale=(0.92, 1, 0.82),
                                 pos=(0, 0, 0))
        self.panel.setBin('fixed', 81)
        # Four rows now that signup takes an access key, so the pitch is tighter
        # than the three-row layout it replaces: label at z, entry at z - 0.10,
        # next row 0.21 below. Everything still sits inside the card art, whose
        # half-height is the 0.82 image_scale above.
        self.nameLabel = DirectLabel(parent=self.panel, relief=None, pos=(-0.35, 0, 0.40), text=OTPLocalizer.CreateAccountScreenUserName, text_scale=textScale, text_align=TextNode.ALeft, text_fg=self.labelFg, text_shadow=(1, 1, 1, 0.55), text_shadowOffset=(0.035, 0.035))
        self.nameLabel.setBin('fixed', 82)
        self.nameEntry = DirectEntry(parent=self.panel, relief=DGG.SUNKEN, borderWidth=(0.045, 0.045), scale=entryScale, pos=(-0.35, 0.0, 0.30), width=entryWidth, numLines=1, focus=0, cursorKeys=1, frameColor=self.InactiveEntryColor, text_fg=(0.08, 0.05, 0.02, 1))
        self.nameEntry.setBin('fixed', 82)
        self.nameEntry.label = self.nameLabel
        self.passwordLabel = DirectLabel(parent=self.panel, relief=None, pos=(-0.35, 0, 0.19), text=OTPLocalizer.CreateAccountScreenPassword, text_scale=textScale, text_align=TextNode.ALeft, text_fg=self.labelFg, text_shadow=(1, 1, 1, 0.55), text_shadowOffset=(0.035, 0.035))
        self.passwordLabel.setBin('fixed', 82)
        self.passwordEntry = DirectEntry(parent=self.panel, relief=DGG.SUNKEN, borderWidth=(0.045, 0.045), scale=entryScale, pos=(-0.35, 0.0, 0.09), width=entryWidth, numLines=1, focus=0, cursorKeys=1, obscured=1, frameColor=self.InactiveEntryColor, text_fg=(0.08, 0.05, 0.02, 1))
        self.passwordEntry.setBin('fixed', 82)
        self.passwordEntry.label = self.passwordLabel
        self.passwordConfirmLabel = DirectLabel(parent=self.panel, relief=None, pos=(-0.35, 0, -0.02), text=OTPLocalizer.CreateAccountScreenConfirmPassword, text_scale=textScale, text_align=TextNode.ALeft, text_fg=self.labelFg, text_shadow=(1, 1, 1, 0.55), text_shadowOffset=(0.035, 0.035))
        self.passwordConfirmLabel.setBin('fixed', 82)
        self.passwordConfirmEntry = DirectEntry(parent=self.panel, relief=DGG.SUNKEN, borderWidth=(0.045, 0.045), scale=entryScale, pos=(-0.35, 0.0, -0.12), width=entryWidth, numLines=1, focus=0, cursorKeys=1, obscured=1, frameColor=self.InactiveEntryColor, text_fg=(0.08, 0.05, 0.02, 1))
        self.passwordConfirmEntry.setBin('fixed', 82)
        self.passwordConfirmEntry.label = self.passwordConfirmLabel
        self.accessKeyLabel = DirectLabel(parent=self.panel, relief=None, pos=(-0.35, 0, -0.23), text=OTPLocalizer.CreateAccountScreenAccessKey, text_scale=textScale, text_align=TextNode.ALeft, text_fg=self.labelFg, text_shadow=(1, 1, 1, 0.55), text_shadowOffset=(0.035, 0.035))
        self.accessKeyLabel.setBin('fixed', 82)
        # Not obscured: the player is copying it off a Discord message and
        # needs to see what they pasted. It is a one-time invite, not a secret
        # they keep -- after signup the account is theirs by password.
        #
        # overflow=1 is load-bearing. DirectEntry turns `width` into
        # PGEntry.setMaxWidth, and without overflow the entry silently stops
        # accepting keystrokes once the text reaches that width -- it does not
        # scroll, it just ignores you. A key is 20 characters against a box that
        # fits about 19, so the last character of every key was unenterable.
        # With overflow the text scrolls instead and any length can be typed.
        self.accessKeyEntry = DirectEntry(parent=self.panel, relief=DGG.SUNKEN, borderWidth=(0.045, 0.045), scale=entryScale, pos=(-0.35, 0.0, -0.33), width=entryWidth, numLines=1, overflow=1, focus=0, cursorKeys=1, frameColor=self.InactiveEntryColor, text_fg=(0.08, 0.05, 0.02, 1))
        self.accessKeyEntry.setBin('fixed', 82)
        self.accessKeyEntry.label = self.accessKeyLabel
        self.submitButton = self.__makeButton(self.panel, OTPLocalizer.CreateAccountScreenSubmit, (-0.17, 0, -0.52), 0.2, self.__handleSubmit)
        self.cancelButton = self.__makeButton(self.panel, OTPLocalizer.CreateAccountScreenCancel, (0.22, 0, -0.52), 0.19, self.__handleCancel, frameColor=(0.96, 0.56, 0.32, 1))
        self.dialogDoneEvent = 'createAccountDialogAck'
        dialogClass = OTPGlobals.getGlobalDialogClass()
        self.dialog = dialogClass(dialogName='createAccountDialog', doneEvent=self.dialogDoneEvent, message='', style=OTPDialog.Acknowledge, sortOrder=DGG.NO_FADE_SORT_INDEX + 100)
        self.dialog.hide()
        return

    def __makeButton(self, parent, text, pos, halfWidth, command, textScale=0.052,
                     frameColor=(1.0, 0.72, 0.18, 1)):
        button = DirectButton(parent=parent, relief=DGG.RAISED, borderWidth=(0.014, 0.014),
                              frameSize=(-halfWidth, halfWidth, -0.055, 0.055),
                              frameColor=frameColor, pos=pos, text=text,
                              text_scale=textScale, text_pos=(0, -0.018),
                              text_fg=(0.24, 0.12, 0.03, 1),
                              text_shadow=(1, 1, 1, 0.55),
                              text_shadowOffset=(0.035, 0.035),
                              command=command)
        button.setBin('fixed', 82)
        return button

    def unload(self):
        self.notify.debug('unload')
        self.dialog.cleanup()
        del self.dialog
        self.slideshow.destroy()
        del self.slideshow
        self.frame.destroy()
        self.loginGui.removeNode()
        del self.loginGui
        del self.fsm
        del self.loginInterface
        del self.cr

    def enter(self):
        self.__firstTime = 1
        self.frame.show()
        self.slideshow.show()
        self.fsm.request('create')

    def exit(self):
        self.ignore(self.dialogDoneEvent)
        self.fsm.requestFinalState()
        self.slideshow.hide()
        self.frame.hide()

    def enterOff(self):
        pass

    def exitOff(self):
        pass

    def enterCreate(self):
        self.password = ''
        self.passwordEntry.set('')
        self.passwordConfirmEntry.set('')
        if self.__firstTime:
            self.userName = ''
            self.accessKey = ''
            self.nameEntry.set(self.userName)
            self.accessKeyEntry.set(self.accessKey)
        self.__firstTime = 0
        # The key survives a retry on purpose: it is 15 characters copied from
        # somewhere else, and making someone paste it again because their
        # passwords did not match is the kind of thing that loses a player.
        self.focusList = [self.nameEntry, self.passwordEntry,
                          self.passwordConfirmEntry, self.accessKeyEntry]
        self.startFocusMgmt(overrides={}, globalFocusHandler=self.__handleFocusChange)

    def exitCreate(self):
        self.stopFocusMgmt()

    def __handleFocusChange(self, focusItem):
        for item in self.focusList:
            item.label.component('text0').setFg(self.labelFg)
            item['frameColor'] = self.InactiveEntryColor

        if focusItem is not None:
            focusItem.label.component('text0').setFg(self.labelFgActive)
            focusItem['frameColor'] = self.ActiveEntryColor
        return

    def __handleSubmit(self):
        self.removeFocus()
        self.userName = self.nameEntry.get()
        self.password = self.passwordEntry.get()
        self.accessKey = self.accessKeyEntry.get().strip()
        passwordConfirm = self.passwordConfirmEntry.get()
        minNameLength = self.__getAccountServerConstant('minNameLength', 'account-min-name-length', 3)
        minPwdLength = self.__getAccountServerConstant('minPwLength', 'account-min-password-length', 3)
        if self.userName == '':
            self.dialog.setMessage(OTPLocalizer.CreateAccountScreenNoAccountName)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handleUsernameAck)
        elif len(self.userName) < minNameLength:
            self.dialog.setMessage(OTPLocalizer.CreateAccountScreenAccountNameTooShort % minNameLength)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handleUsernameAck)
        elif len(self.password) < minPwdLength:
            self.dialog.setMessage(OTPLocalizer.CreateAccountScreenPasswordTooShort % minPwdLength)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handlePasswordAck)
        elif self.password != passwordConfirm:
            self.dialog.setMessage(OTPLocalizer.CreateAccountScreenPasswordMismatch)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handlePasswordAck)
        else:
            self.fsm.request('waitForLoginResponse')

    def __getAccountServerConstant(self, name, configName, default):
        constants = getattr(self.cr, 'accountServerConstants', None)
        if constants is not None:
            try:
                value = constants.getInt(name)
                if value:
                    return value
            except Exception:
                pass
        return ConfigVariableInt(configName, default).value

    def __handleCancel(self):
        messenger.send(self.doneEvent, [{'mode': 'cancel'}])

    def __handleUsernameAck(self):
        self.dialog.hide()
        self.fsm.request('create')
        self.setFocus(self.nameEntry)

    def __handlePasswordAck(self):
        self.dialog.hide()
        self.fsm.request('create')
        self.setFocus(self.passwordEntry)

    def enterWaitForLoginResponse(self):
        self.cr.handler = self.handleWaitForLoginResponse
        self.cr.userName = self.userName
        self.cr.password = self.password
        data = {'accessKey': self.accessKey}
        referrer = launcher.getReferrerCode()
        if referrer is not None:
            data['referrer'] = referrer
        error = self.loginInterface.createAccount(self.userName, self.password, data)
        if error:
            self.notify.info(error)
            self.dialog.setMessage(error)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handleBadAccountAck)
        else:
            self.loginInterface.sendLoginMsg()
            self.waitForDatabaseTimeout(requestName='CreateAccountWaitForLoginResponse')
        return

    def exitWaitForLoginResponse(self):
        self.cleanupWaitingForDatabase()
        self.cr.handler = None
        return

    def handleWaitForLoginResponse(self, msgType, di):
        if __astron__:
            if msgType == CLIENT_HELLO_RESP:
                self.handleHelloResp()
            else:
                self.cr.handleMessageType(msgType, di)
        elif msgType == CLIENT_LOGIN_2_RESP:
            self.handleLoginResponseMsg2(di)
        elif msgType == CLIENT_LOGIN_RESP:
            self.handleLoginResponseMsg(di)
        else:
            self.cr.handleMessageType(msgType, di)

    def handleHelloResp(self):
        if not getattr(self.cr, 'astronHelloComplete', False):
            self.cr.startHeartbeat()
        self.cr.astronHelloComplete = True
        self.cr.astronLoginManager.handleRequestLogin()

    def handleLoginToontownResponse(self, responseBlob):
        responseData = json.loads(responseBlob)
        now = time.time()
        returnCode = responseData.get('returnCode')
        respString = responseData.get('respString')
        self.notify.info('Login response return code: %s' % returnCode)

        if returnCode != 0:
            self.__handleLoginFailure(returnCode, respString)
            return

        self.accountNumber = responseData.get('accountNumber')
        self.cr.DISLIdFromLogin = self.accountNumber
        accountDetailRecord = AccountDetailRecord()
        self.cr.accountDetailRecord = accountDetailRecord

        createFriendsWithChat = responseData.get('createFriendsWithChat')
        accountDetailRecord.openChatEnabled = True
        accountDetailRecord.createFriendsWithChat = createFriendsWithChat == 'YES'
        self.cr.secretChatAllowed = createFriendsWithChat == 'YES' or createFriendsWithChat == 'CODE'
        self.chatCodeCreationRule = responseData.get('chatCodeCreationRule')
        accountDetailRecord.chatCodeCreation = self.chatCodeCreationRule == 'YES'
        self.cr.chatChatCodeCreationRule = self.chatCodeCreationRule
        self.cr.secretChatNeedsParentPassword = self.chatCodeCreationRule == 'PARENT'

        serverTime = responseData.get('serverTime')
        self.cr.serverTimeUponLogin = serverTime
        self.cr.clientTimeUponLogin = now
        self.cr.globalClockRealTimeUponLogin = globalClock.getRealTime()
        if hasattr(self.cr, 'toontownTimeManager'):
            self.cr.toontownTimeManager.updateLoginTimes(serverTime, now, self.cr.globalClockRealTimeUponLogin)
        serverDelta = serverTime - now
        self.cr.setServerDelta(serverDelta)
        self.notify.setServerDelta(serverDelta, 28800)

        access = responseData.get('access')
        self.isPaid = access == 'FULL'
        accountDetailRecord.piratesAccess = OTPGlobals.AccessFull if self.isPaid else OTPGlobals.AccessUnknown
        self.cr.parentPasswordSet = self.isPaid
        self.cr.setIsPaid(self.isPaid)
        if self.isPaid:
            launcher.setPaidUserLoggedIn()

        WhiteListResponse = responseData.get('WhiteListResponse')
        accountDetailRecord.WLChatEnabled = WhiteListResponse == 'YES'
        self.cr.whiteListChatEnabled = 1 if WhiteListResponse == 'YES' else 0
        self.lastLoggedInStr = responseData.get('lastLoggedInStr')
        self.cr.lastLoggedIn = datetime.now()
        if hasattr(self.cr, 'toontownTimeManager'):
            self.cr.lastLoggedIn = self.cr.toontownTimeManager.convertStrToToontownTime(self.lastLoggedInStr)

        accountDaysFromServer = responseData.get('accountDays')
        if accountDaysFromServer is not None:
            self.cr.accountDays = accountDaysFromServer if accountDaysFromServer >= 0 else 100000
        else:
            self.cr.accountDays = 100000

        toonAccountType = responseData.get('toonAccountType')
        if toonAccountType == 'WITH_PARENT_ACCOUNT':
            self.cr.withParentAccount = True
        elif toonAccountType == 'NO_PARENT_ACCOUNT':
            self.cr.withParentAccount = False
        else:
            self.notify.error('unknown toon account type %s' % toonAccountType)

        self.userName = responseData.get('userName')
        self.cr.userName = self.userName
        accountDetailRecord.playerAccountId = self.accountNumber
        accountDetailRecord.playerName = self.userName
        accountDetailRecord.playerNameApproved = 1
        accountDetailRecord.maxAvatars = self.cr.avatarLimit
        self.__handleLoginSuccess()

    def __handleLoginFailure(self, returnCode, errorString=''):
        """Show why signup was refused, and stay on the form.

        Every refusal here is something the player can act on -- a taken name, a
        key that was already used, a password too short -- so none of them should
        drop them out of the screen. The server's own wording is used verbatim:
        it is the only side that knows which rule was hit.
        """
        self.notify.info('Account creation refused (%s): %s'
                         % (returnCode, errorString))
        if returnCode == 12 and not errorString:
            errorString = OTPLocalizer.LoginScreenBadPassword
        elif returnCode == 129 and not errorString:
            errorString = OTPLocalizer.LoginScreenUserNameNotFound
        self.dialog.setMessage(errorString or
                               OTPLocalizer.CreateAccountScreenCreationFailed)
        self.dialog.show()
        self.acceptOnce(self.dialogDoneEvent, self.__handleBadAccountAck)

    def handleLoginResponseMsg2(self, di):
        returnCode = di.getUint8()
        self.notify.info('Login response return code: ' + str(returnCode))
        if returnCode == 0:
            self.__handleLoginSuccess()
        else:
            errorString = di.getString()
            self.notify.warning(errorString)
            messenger.send(self.doneEvent, [{'mode': 'reject'}])

    def __handleLoginSuccess(self):
        self.notify.info('Logged in with username: %s' % self.userName)
        # The account exists now. Leaving the staged signup in place would make
        # the next login attempt ask the server to create it a second time.
        self.cr.pendingAccountCreation = None
        self.cr.logAccountInfo()
        launcher.setGoUserName(self.userName)
        launcher.setLastLogin(self.userName)
        launcher.setUserLoggedIn()
        messenger.send(self.doneEvent, [{'mode': 'success'}])

    def handleLoginResponseMsg(self, di):
        returnCode = di.getUint8()
        self.notify.info('Login response return code: ' + str(returnCode))
        if returnCode == 0:
            accountCode = di.getUint32()
            commentString = di.getString()
            sec = di.getUint32()
            usec = di.getUint32()
            self.__handleLoginSuccess()
        elif returnCode == 12:
            self.notify.info('Bad password')
            self.dialog.setMessage(OTPLocalizer.CreateAccountScreenUserNameTaken)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handleBadPasswordAck)
        elif returnCode == 14:
            self.notify.info('Bad word in user name')
            self.dialog.setMessage(OTPLocalizer.CreateAccountScreenInvalidUserName)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handleBadWordInUserName)
        elif returnCode == 129:
            self.notify.info('Username not found')
            self.dialog.setMessage(OTPLocalizer.CreateAccountScreenUserNameNotFound)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handleBadAccountAck)
        else:
            accountCode = di.getUint32()
            errorString = di.getString()
            self.notify.warning(errorString)
            messenger.send(self.doneEvent, [{'mode': 'reject'}])

    def __handleConnectionErrorAck(self):
        self.dialog.hide()
        messenger.send(self.doneEvent, [{'mode': 'failure'}])

    def __handleBadPasswordAck(self):
        self.dialog.hide()
        self.fsm.request('create')

    def __handleBadAccountAck(self):
        self.dialog.hide()
        self.fsm.request('create')

    def __handleBadWordInUserName(self):
        self.userName = ''
        self.nameEntry.set('')
        self.dialog.hide()
        self.fsm.request('create')
