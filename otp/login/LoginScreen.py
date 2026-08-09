import json
import getpass
import os
import time
from datetime import datetime
from panda3d.core import *
from direct.distributed.MsgTypes import *
from direct.gui.DirectGui import *
from direct.fsm import StateData
from direct.fsm import ClassicFSM
from direct.fsm import State
from direct.directnotify import DirectNotifyGlobal
from otp.otpgui import OTPDialog
from otp.otpbase import OTPLocalizer
from otp.otpbase import OTPGlobals
from otp.uberdog.AccountDetailRecord import AccountDetailRecord, SubDetailRecord
from . import GuiScreen
from .FeatureSlideshow import FeatureSlideshow

class LoginScreen(StateData.StateData, GuiScreen.GuiScreen):
    AutoLoginName = ConfigVariableString('%s-auto-login%s' % (game.name, os.getenv('otp_client', '')), '').value
    AutoLoginPassword = ConfigVariableString('%s-auto-password%s' % (game.name, os.getenv('otp_client', '')), '').value
    notify = DirectNotifyGlobal.directNotify.newCategory('LoginScreen')
    ActiveEntryColor = Vec4(1.0, 0.98, 0.82, 1)
    InactiveEntryColor = Vec4(1.0, 0.94, 0.68, 1)
    labelFg = (0.33, 0.16, 0.03, 1)
    labelFgActive = (0.0, 0.36, 0.7, 1)

    def __init__(self, cr, doneEvent):
        self.notify.debug('__init__')
        StateData.StateData.__init__(self, doneEvent)
        GuiScreen.GuiScreen.__init__(self)
        self.cr = cr
        self.loginInterface = self.cr.loginInterface
        self.userName = ''
        self.password = ''
        self.submittedUserName = ''
        self.submittedPassword = ''
        self.rememberMe = 0
        self.rememberMeAppliesToAttempt = False
        self.fsm = ClassicFSM.ClassicFSM('LoginScreen', [State.State('off', self.enterOff, self.exitOff, ['login', 'waitForLoginResponse']),
         State.State('login', self.enterLogin, self.exitLogin, ['waitForLoginResponse', 'login', 'showLoginFailDialog']),
         State.State('showLoginFailDialog', self.enterShowLoginFailDialog, self.exitShowLoginFailDialog, ['login', 'showLoginFailDialog']),
         State.State('waitForLoginResponse', self.enterWaitForLoginResponse, self.exitWaitForLoginResponse, ['login', 'showLoginFailDialog', 'showConnectionProblemDialog']),
         State.State('showConnectionProblemDialog', self.enterShowConnectionProblemDialog, self.exitShowConnectionProblemDialog, ['login'])], 'off', 'off')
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
                                 image_scale=(0.9, 1, 0.72),
                                 pos=(0, 0, 0))
        self.panel.setBin('fixed', 81)
        self.nameLabel = DirectLabel(parent=self.panel, relief=None, pos=(-0.35, 0, 0.25),
                                     text=OTPLocalizer.LoginScreenUserName, text_scale=textScale,
                                     text_align=TextNode.ALeft, text_fg=self.labelFg,
                                     text_shadow=(1, 1, 1, 0.55), text_shadowOffset=(0.035, 0.035))
        self.nameLabel.setBin('fixed', 82)
        self.nameEntry = DirectEntry(parent=self.panel, relief=DGG.SUNKEN, borderWidth=(0.045, 0.045),
                                     scale=entryScale, pos=(-0.35, 0.0, 0.13), width=entryWidth,
                                     numLines=1, focus=0, cursorKeys=1,
                                     frameColor=(1.0, 0.96, 0.74, 1),
                                     text_fg=(0.08, 0.05, 0.02, 1))
        self.nameEntry.setBin('fixed', 82)
        self.nameEntry.label = self.nameLabel
        self.passwordLabel = DirectLabel(parent=self.panel, relief=None, pos=(-0.35, 0, -0.025),
                                         text=OTPLocalizer.LoginScreenPassword, text_scale=textScale,
                                         text_align=TextNode.ALeft, text_fg=self.labelFg,
                                         text_shadow=(1, 1, 1, 0.55), text_shadowOffset=(0.035, 0.035))
        self.passwordLabel.setBin('fixed', 82)
        self.passwordEntry = DirectEntry(parent=self.panel, relief=DGG.SUNKEN, borderWidth=(0.045, 0.045),
                                         scale=entryScale, pos=(-0.35, 0.0, -0.145), width=entryWidth,
                                         numLines=1, focus=0, cursorKeys=1, obscured=1,
                                         command=self.__handleLoginPassword,
                                         frameColor=(1.0, 0.96, 0.74, 1),
                                         text_fg=(0.08, 0.05, 0.02, 1))
        self.passwordEntry.setBin('fixed', 82)
        self.passwordEntry.label = self.passwordLabel
        self.rememberMeCheck = DirectCheckButton(parent=self.panel, relief=None, pos=(-0.315, 0, -0.265),
                                                 scale=0.07, text=OTPLocalizer.LoginScreenRememberMe,
                                                 text_align=TextNode.ALeft, text_scale=0.75,
                                                 text_pos=(0.37, -0.18), text_fg=self.labelFg,
                                                 text_shadow=(1, 1, 1, 0.55),
                                                 text_shadowOffset=(0.035, 0.035),
                                                 boxBorder=0.08, boxRelief=DGG.SUNKEN,
                                                 indicatorValue=0,
                                                 command=self.__handleRememberMeToggle)
        self.rememberMeCheck.setBin('fixed', 82)
        self.rememberMeCheck.component('indicator').setBin('fixed', 82)
        self.loginButton = self.__makeButton(self.panel, OTPLocalizer.LoginScreenLogin, (0, 0, -0.385),
                                             0.29, self.__handleLoginButton)
        self.createAccountButton = self.__makeButton(self.panel, OTPLocalizer.LoginScreenCreateAccount,
                                                     (-0.205, 0, -0.535), 0.255, self.__handleCreateAccount,
                                                     textScale=0.047)
        self.quitButton = self.__makeButton(self.panel, OTPLocalizer.LoginScreenQuit, (0.245, 0, -0.535),
                                            0.16, self.__handleQuit, textScale=0.047,
                                            frameColor=(0.96, 0.56, 0.32, 1))
        self.dialogDoneEvent = 'loginDialogAck'
        dialogClass = OTPGlobals.getGlobalDialogClass()
        self.dialog = dialogClass(dialogName='loginDialog', doneEvent=self.dialogDoneEvent, message='', style=OTPDialog.Acknowledge, sortOrder=DGG.NO_FADE_SORT_INDEX + 100)
        self.dialog.hide()
        buttonLineHeight = 0.112
        self.failDialog = DirectFrame(parent=aspect2dp, relief=DGG.RAISED, borderWidth=(0.01, 0.01), pos=(0, 0.1, 0), text='', text_scale=0.08, text_pos=(0.0, 0.3), text_wordwrap=15, sortOrder=DGG.NO_FADE_SORT_INDEX)
        linePos = -.05
        self.failTryAgainButton = DirectButton(parent=self.failDialog, relief=DGG.RAISED, borderWidth=(0.01, 0.01), pos=(0, 0, linePos), scale=0.9, text=OTPLocalizer.LoginScreenTryAgain, text_scale=0.06, text_pos=(0, -.02), command=self.__handleFailTryAgain)
        linePos -= buttonLineHeight
        self.failCreateAccountButton = DirectButton(parent=self.failDialog, relief=DGG.RAISED, borderWidth=(0.01, 0.01), pos=(0, 0, linePos), scale=0.9, text=OTPLocalizer.LoginScreenCreateAccount, text_scale=0.06, text_pos=(0, -.02), command=self.__handleFailCreateAccount)
        linePos -= buttonLineHeight
        self.failDialog.hide()
        self.connectionProblemDialogDoneEvent = 'loginConnectionProblemDlgAck'
        dialogClass = OTPGlobals.getGlobalDialogClass()
        self.connectionProblemDialog = dialogClass(dialogName='connectionProblemDialog', doneEvent=self.connectionProblemDialogDoneEvent, message='', style=OTPDialog.Acknowledge, sortOrder=DGG.NO_FADE_SORT_INDEX + 100)
        self.connectionProblemDialog.hide()
        return

    def __makeButton(self, parent, text, pos, halfWidth, command, textScale=0.055,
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
        self.nameEntry.destroy()
        self.passwordEntry.destroy()
        self.rememberMeCheck.destroy()
        self.failTryAgainButton.destroy()
        self.failCreateAccountButton.destroy()
        self.createAccountButton.destroy()
        self.loginButton.destroy()
        self.quitButton.destroy()
        self.dialog.cleanup()
        del self.dialog
        self.failDialog.destroy()
        del self.failDialog
        self.connectionProblemDialog.cleanup()
        del self.connectionProblemDialog
        self.slideshow.destroy()
        del self.slideshow
        self.frame.destroy()
        self.loginGui.removeNode()
        del self.loginGui
        del self.fsm
        del self.loginInterface
        del self.cr

    def enter(self):
        self.rememberMeAppliesToAttempt = False
        if self.cr.blue:
            self.userName = 'blue'
            self.password = self.cr.blue
            self.fsm.request('waitForLoginResponse')
        elif self.cr.playToken:
            self.userName = '*'
            self.password = self.cr.playToken
            self.fsm.request('waitForLoginResponse')
        elif hasattr(self.cr, 'DISLToken') and self.cr.DISLToken:
            self.userName = '*'
            self.password = self.cr.DISLToken
            self.fsm.request('waitForLoginResponse')
        elif self.AutoLoginName:
            self.userName = self.AutoLoginName
            self.password = self.AutoLoginPassword
            self.fsm.request('waitForLoginResponse')
        elif self.__tryConsoleLogin():
            pass
        else:
            self.fsm.request('login')

    def exit(self):
        self.frame.hide()
        self.ignore(self.dialogDoneEvent)
        self.fsm.requestFinalState()

    def enterOff(self):
        pass

    def exitOff(self):
        pass

    def enterLogin(self):
        self.cr.resetPeriodTimer(None)
        self.userName = ''
        self.password = ''
        self.rememberMeAppliesToAttempt = False
        if self.__tryConsoleLogin():
            return

        entryUserName = self.nameEntry.get()
        rememberedCredentials = self.__getRememberedCredentials()
        if rememberedCredentials:
            self.rememberMe = 1
            self.userName = rememberedCredentials.get('username', '')
            self.password = rememberedCredentials.get('password', '')
            if entryUserName and self.userName != entryUserName:
                self.userName = entryUserName
                self.password = ''
        else:
            self.rememberMe = 0
            self.userName = launcher.getLastLogin()
            if self.userName and entryUserName:
                if self.userName != entryUserName:
                    self.userName = ''
        self.frame.show()
        self.slideshow.show()
        self.nameEntry.enterText(self.userName)
        self.passwordEntry.enterText(self.password)
        self.__syncRememberMeCheck()
        self.focusList = [self.nameEntry, self.passwordEntry]
        focusIndex = 0
        if self.userName:
            focusIndex = 1
        self.startFocusMgmt(startFocus=focusIndex, globalFocusHandler=self.__handleFocusChange)
        return

    def __getRememberedCredentials(self):
        if not hasattr(launcher, 'getRememberedCredentials'):
            return None
        return launcher.getRememberedCredentials()

    def __syncRememberMeCheck(self):
        self.rememberMeCheck['indicatorValue'] = int(bool(self.rememberMe))
        self.rememberMeCheck.setIndicatorValue()

    def __handleRememberMeToggle(self, value):
        self.rememberMe = int(bool(value))
        if not self.rememberMe:
            self.__clearRememberedCredentials()

    def __clearRememberedCredentials(self):
        if hasattr(launcher, 'clearRememberedCredentials'):
            try:
                launcher.clearRememberedCredentials()
            except Exception as e:
                self.notify.warning('Unable to clear remembered credentials: %s' % e)

    def __updateRememberedCredentials(self, userName, password):
        if not self.rememberMeAppliesToAttempt:
            return
        try:
            if self.rememberMe:
                if hasattr(launcher, 'setRememberedCredentials'):
                    launcher.setRememberedCredentials(userName, password)
            else:
                self.__clearRememberedCredentials()
        except Exception as e:
            self.notify.warning('Unable to save remembered credentials: %s' % e)

    def __handleFocusChange(self, focusItem):
        for item in self.focusList:
            item.label.component('text0').setFg(self.labelFg)
            item['frameColor'] = self.InactiveEntryColor

        if focusItem is not None:
            focusItem.label.component('text0').setFg(self.labelFgActive)
            focusItem['frameColor'] = self.ActiveEntryColor
        return

    def __shouldUseConsoleLogin(self):
        if not __astron__:
            return False
        if not ConfigVariableBool('console-login', 0).value:
            return False
        if self.cr.blue or self.cr.playToken:
            return False
        if hasattr(self.cr, 'DISLToken') and self.cr.DISLToken:
            return False
        return True

    def __tryConsoleLogin(self):
        if not self.__shouldUseConsoleLogin():
            return False

        username = os.environ.get('TOONTOWN_USERNAME', self.AutoLoginName).strip()
        password = os.environ.get('TOONTOWN_PASSWORD', self.AutoLoginPassword)
        if not username:
            print('')
            print('Toontown account login')
            try:
                username = input('Username: ').strip()
            except EOFError:
                return False
        if not password:
            try:
                password = getpass.getpass('Password: ')
            except EOFError:
                return False

        if not username:
            return False

        self.userName = username
        self.password = password
        self.fsm.request('waitForLoginResponse')
        return True

    def exitLogin(self):
        self.slideshow.hide()
        self.stopFocusMgmt()

    def enterShowLoginFailDialog(self, msg):
        base.transitions.fadeScreen(0.5)
        self.failDialog['text'] = msg
        self.failDialog.show()

    def __handleFailTryAgain(self):
        self.fsm.request('login')

    def __handleFailCreateAccount(self):
        messenger.send(self.doneEvent, [{'mode': 'createAccount'}])

    def __handleFailNoNewAccountsAck(self):
        self.dialog.hide()
        self.fsm.request('showLoginFailDialog', [self.failDialog['text']])

    def exitShowLoginFailDialog(self):
        base.transitions.noTransitions()
        self.failDialog.hide()

    def __handleLoginPassword(self, password):
        if password != '':
            if self.nameEntry.get() != '':
                self.__handleLoginButton()

    def __handleLoginButton(self):
        self.removeFocus()
        self.userName = self.nameEntry.get()
        self.password = self.passwordEntry.get()
        self.rememberMe = int(bool(self.rememberMeCheck['indicatorValue']))
        self.rememberMeAppliesToAttempt = True
        if self.userName == '':
            self.dialog.setMessage(OTPLocalizer.LoginScreenLoginPrompt)
            self.dialog.show()
            self.acceptOnce(self.dialogDoneEvent, self.__handleEnterLoginAck)
        else:
            self.fsm.request('waitForLoginResponse')

    def __handleQuit(self):
        self.removeFocus()
        messenger.send(self.doneEvent, [{'mode': 'quit'}])

    def __handleCreateAccount(self):
        self.removeFocus()
        messenger.send(self.doneEvent, [{'mode': 'createAccount'}])

    def enterWaitForLoginResponse(self):
        self.cr.handler = self.handleWaitForLoginResponse
        self.cr.userName = self.userName
        self.cr.password = self.password
        self.submittedUserName = self.userName
        self.submittedPassword = self.password
        error = self.loginInterface.authorize(self.userName, self.password)
        if error:
            self.notify.info(error)
            freeTimeExpired = self.loginInterface.getErrorCode() == 10
            if freeTimeExpired:
                self.cr.logAccountInfo()
                messenger.send(self.doneEvent, [{'mode': 'freeTimeExpired'}])
            else:
                self.fsm.request('showLoginFailDialog', [error])
        else:
            self.loginInterface.sendLoginMsg()
            self.waitForDatabaseTimeout(requestName='WaitForLoginResponse')

    def exitWaitForLoginResponse(self):
        self.cleanupWaitingForDatabase()
        self.cr.handler = None
        return

    def enterShowConnectionProblemDialog(self, msg):
        self.connectionProblemDialog.setMessage(msg)
        self.connectionProblemDialog.show()
        self.acceptOnce(self.connectionProblemDialogDoneEvent, self.__handleConnectionProblemAck)

    def __handleConnectionProblemAck(self):
        self.connectionProblemDialog.hide()
        self.fsm.request('login')

    def exitShowConnectionProblemDialog(self):
        pass

    if not __astron__:
        def handleWaitForLoginResponse(self, msgType, di):
            if msgType == CLIENT_LOGIN_2_RESP:
                self.handleLoginResponseMsg2(di)
            elif msgType == CLIENT_LOGIN_RESP:
                self.handleLoginResponseMsg(di)
            elif msgType == CLIENT_LOGIN_3_RESP:
                self.handleLoginResponseMsg3(di)
            elif msgType == CLIENT_LOGIN_TOONTOWN_RESP:
                self.handleLoginToontownResponse(di)
            else:
                self.cr.handleMessageType(msgType, di)
    else:
        def handleWaitForLoginResponse(self, msgType, di):
            if msgType == CLIENT_HELLO_RESP:
                self.handleHelloResp()
            else:
                self.cr.handleMessageType(msgType, di)

        def handleHelloResp(self):
            self.cr.handleAstronHelloResp()
            self.cr.astronLoginManager.handleRequestLogin()

    def getExtendedErrorMsg(self, errorString):
        prefix = 'Bad DC Version Compare'
        if len(errorString) < len(prefix):
            return errorString
        if errorString[:len(prefix)] == prefix:
            return '%s%s' % (errorString, ', address=%s' % base.cr.getServerAddress())
        return errorString

    def handleLoginResponseMsg3(self, di):
        now = time.time()
        returnCode = di.getInt8()
        errorString = self.getExtendedErrorMsg(di.getString())
        self.notify.info('Login response return code %s' % returnCode)
        if returnCode != 0:
            self.notify.info('Login failed: %s' % errorString)
            messenger.send(self.doneEvent, [{'mode': 'reject'}])
            return
        accountDetailRecord = AccountDetailRecord()
        accountDetailRecord.openChatEnabled = di.getString() == 'YES'
        accountDetailRecord.createFriendsWithChat = di.getString() == 'YES'
        chatCodeCreation = di.getString()
        accountDetailRecord.chatCodeCreation = chatCodeCreation == 'YES'
        parentControlledChat = chatCodeCreation == 'PARENT'
        access = di.getString()
        if access == 'VELVET':
            access = OTPGlobals.AccessVelvetRope
        elif access == 'FULL':
            access = OTPGlobals.AccessFull
        else:
            self.notify.warning('Unknown access: %s' % access)
            access = OTPGlobals.AccessUnknown
        accountDetailRecord.piratesAccess = access
        accountDetailRecord.familyAccountId = di.getInt32()
        accountDetailRecord.playerAccountId = di.getInt32()
        accountDetailRecord.playerName = di.getString()
        accountDetailRecord.playerNameApproved = di.getInt8()
        accountDetailRecord.maxAvatars = di.getInt32()
        self.cr.openChatAllowed = accountDetailRecord.openChatEnabled
        self.cr.secretChatAllowed = accountDetailRecord.chatCodeCreation or parentControlledChat
        self.cr.setIsPaid(accountDetailRecord.piratesAccess)
        self.userName = accountDetailRecord.playerName
        self.cr.userName = accountDetailRecord.playerName
        accountDetailRecord.numSubs = di.getUint16()
        for i in range(accountDetailRecord.numSubs):
            subDetailRecord = SubDetailRecord()
            subDetailRecord.subId = di.getUint32()
            subDetailRecord.subOwnerId = di.getUint32()
            subDetailRecord.subName = di.getString()
            subDetailRecord.subActive = di.getString()
            access = di.getString()
            if access == 'VELVET':
                access = OTPGlobals.AccessVelvetRope
            elif access == 'FULL':
                access = OTPGlobals.AccessFull
            else:
                access = OTPGlobals.AccessUnknown
            subDetailRecord.subAccess = access
            subDetailRecord.subLevel = di.getUint8()
            subDetailRecord.subNumAvatars = di.getUint8()
            subDetailRecord.subNumConcur = di.getUint8()
            subDetailRecord.subFounder = di.getString() == 'YES'
            accountDetailRecord.subDetails[subDetailRecord.subId] = subDetailRecord

        accountDetailRecord.WLChatEnabled = di.getString() == 'YES'
        if accountDetailRecord.WLChatEnabled:
            self.cr.whiteListChatEnabled = 1
        else:
            self.cr.whiteListChatEnabled = 0
        self.notify.info('End of DISL token parse')
        if base.logPrivateInfo:
            self.notify.info('accountDetailRecord: %s' % accountDetailRecord)
        self.cr.accountDetailRecord = accountDetailRecord
        self.__handleLoginSuccess()

    def handleLoginResponseMsg2(self, di):
        self.notify.debug('handleLoginResponseMsg2')
        if base.logPrivateInfo:
            if self.notify.getDebug():
                dgram = di.getDatagram()
                dgram.dumpHex(ostream)
        now = time.time()
        returnCode = di.getUint8()
        errorString = self.getExtendedErrorMsg(di.getString())
        self.userName = di.getString()
        self.cr.userName = self.userName
        accountDetailRecord = AccountDetailRecord()
        self.cr.accountDetailRecord = accountDetailRecord
        canChat = di.getUint8()
        self.cr.secretChatAllowed = canChat
        if base.logPrivateInfo:
            self.notify.info('Chat from game server login: %s' % canChat)
        sec = di.getUint32()
        usec = di.getUint32()
        serverTime = sec + usec / 1000000.0
        self.cr.serverTimeUponLogin = serverTime
        self.cr.clientTimeUponLogin = now
        self.cr.globalClockRealTimeUponLogin = globalClock.getRealTime()
        if hasattr(self.cr, 'toontownTimeManager'):
            self.cr.toontownTimeManager.updateLoginTimes(serverTime, now, self.cr.globalClockRealTimeUponLogin)
        serverDelta = serverTime - now
        self.cr.setServerDelta(serverDelta)
        self.notify.setServerDelta(serverDelta, 28800)
        self.isPaid = di.getUint8()
        self.cr.setIsPaid(self.isPaid)
        if self.isPaid:
            launcher.setPaidUserLoggedIn()
        if base.logPrivateInfo:
            self.notify.info('Paid from game server login: %s' % self.isPaid)
        self.cr.resetPeriodTimer(None)
        if di.getRemainingSize() >= 4:
            minutesRemaining = di.getInt32()
            if base.logPrivateInfo:
                self.notify.info('Minutes remaining from server %s' % minutesRemaining)
            if base.logPrivateInfo:
                if minutesRemaining >= 0:
                    self.notify.info('Spawning period timer')
                    self.cr.resetPeriodTimer(minutesRemaining * 60)
                elif self.isPaid:
                    self.notify.warning('Negative minutes remaining for paid user (?)')
                else:
                    self.notify.warning('Not paid, but also negative minutes remaining (?)')
        elif base.logPrivateInfo:
            self.notify.info('Minutes remaining not returned from server; not spawning period timer')
        familyStr = di.getString()
        WhiteListResponse = di.getString()
        if WhiteListResponse == 'YES':
            self.cr.whiteListChatEnabled = 1
        else:
            self.cr.whiteListChatEnabled = 0
        if di.getRemainingSize() > 0:
            self.cr.accountDays = self.parseAccountDays(di.getInt32())
        else:
            self.cr.accountDays = 100000
        if di.getRemainingSize() > 0:
            self.lastLoggedInStr = di.getString()
            self.notify.info('last logged in = %s' % self.lastLoggedInStr)
        else:
            self.lastLoggedInStr = ''
        self.cr.lastLoggedIn = datetime.now()
        if hasattr(self.cr, 'toontownTimeManager'):
            self.cr.lastLoggedIn = self.cr.toontownTimeManager.convertStrToToontownTime(self.lastLoggedInStr)
        self.cr.withParentAccount = False
        self.notify.info('Login response return code %s' % returnCode)
        if returnCode == 0:
            self.__handleLoginSuccess()
        elif returnCode == -13:
            self.notify.info('Period Time Expired')
            self.fsm.request('showLoginFailDialog', [OTPLocalizer.LoginScreenPeriodTimeExpired])
        else:
            self.notify.info('Login failed: %s' % errorString)
            messenger.send(self.doneEvent, [{'mode': 'reject'}])
        return

    def handleLoginResponseMsg(self, di):
        self.notify.debug('handleLoginResponseMsg1')
        if base.logPrivateInfo:
            if self.notify.getDebug():
                dgram = di.getDatagram()
                dgram.dumpHex(ostream)
        now = time.time()
        accountDetailRecord = AccountDetailRecord()
        self.cr.accountDetailRecord = accountDetailRecord
        returnCode = di.getUint8()
        accountCode = di.getUint32()
        errorString = self.getExtendedErrorMsg(di.getString())
        sec = di.getUint32()
        usec = di.getUint32()
        serverTime = sec + usec / 1000000.0
        serverDelta = serverTime - now
        self.cr.serverTimeUponLogin = serverTime
        self.cr.clientTimeUponLogin = now
        self.cr.globalClockRealTimeUponLogin = globalClock.getRealTime()
        if hasattr(self.cr, 'toontownTimeManager'):
            self.cr.toontownTimeManager.updateLoginTimes(serverTime, now, self.cr.globalClockRealTimeUponLogin)
        self.cr.setServerDelta(serverDelta)
        self.notify.setServerDelta(serverDelta, 28800)
        if di.getRemainingSize() > 0:
            self.cr.accountDays = self.parseAccountDays(di.getInt32())
        else:
            self.cr.accountDays = 100000
        if di.getRemainingSize() > 0:
            WhiteListResponse = di.getString()
        else:
            WhiteListResponse = 'NO'
        if WhiteListResponse == 'YES':
            self.cr.whiteListChatEnabled = 1
        else:
            self.cr.whiteListChatEnabled = 0
        self.lastLoggedInStr = ConfigVariableString('last-logged-in', '').value
        self.cr.lastLoggedIn = datetime.now()
        if hasattr(self.cr, 'toontownTimeManager'):
            self.cr.lastLoggedIn = self.cr.toontownTimeManager.convertStrToToontownTime(self.lastLoggedInStr)
        self.cr.withParentAccount = ConfigVariableBool('dev-with-parent-account', 0).value
        self.notify.info('Login response return code %s' % returnCode)
        if returnCode == 0:
            self.__handleLoginSuccess()
        elif returnCode == 12:
            self.notify.info('Bad password')
            self.fsm.request('showLoginFailDialog', [OTPLocalizer.LoginScreenBadPassword])
        elif returnCode == 14:
            self.notify.info('Bad word in user name')
            self.fsm.request('showLoginFailDialog', [OTPLocalizer.LoginScreenInvalidUserName])
        elif returnCode == 129:
            self.notify.info('Username not found')
            self.fsm.request('showLoginFailDialog', [OTPLocalizer.LoginScreenUserNameNotFound])
        else:
            self.notify.info('Login failed: %s' % errorString)
            messenger.send(self.doneEvent, [{'mode': 'reject'}])

    def __handleLoginSuccess(self):
        self.cr.logAccountInfo()
        lastLoginName = self.userName
        if self.rememberMeAppliesToAttempt and self.submittedUserName:
            lastLoginName = self.submittedUserName
            self.__updateRememberedCredentials(self.submittedUserName, self.submittedPassword)
        launcher.setGoUserName(self.userName)
        launcher.setLastLogin(lastLoginName)
        launcher.setUserLoggedIn()
        if self.loginInterface.freeTimeExpires == -1:
            launcher.setPaidUserLoggedIn()
        if self.loginInterface.needToSetParentPassword():
            messenger.send(self.doneEvent, [{'mode': 'getChatPassword'}])
        else:
            messenger.send(self.doneEvent, [{'mode': 'success'}])

    def __handleEnterLoginAck(self):
        self.dialog.hide()
        self.fsm.request('login')

    def __handleNoNewAccountsAck(self):
        self.dialog.hide()
        self.fsm.request('login')

    def parseAccountDays(self, accountDays):
        result = 100000
        if accountDays >= 0:
            result = accountDays
        else:
            self.notify.warning('account days is negative %s' % accountDays)
        self.notify.debug('result=%s' % result)
        return result

    if not __astron__:
        def handleLoginToontownResponse(self, di):
            self.notify.debug("handleLoginToontownResponse")
            if 1:
                if base.logPrivateInfo:
                    dgram = di.getDatagram()
                    dgram.dumpHex(ostream)
            now = time.time()
            returnCode = di.getUint8()
            respString = di.getString()
            errorString = self.getExtendedErrorMsg(respString)
            self.accountNumber = di.getUint32()
            self.cr.DISLIdFromLogin = self.accountNumber
            self.accountName = di.getString()
            self.accountNameApproved = di.getUint8()
            accountDetailRecord = AccountDetailRecord()
            self.cr.accountDetailRecord = accountDetailRecord
            self.openChatEnabled = di.getString() == "YES"
            createFriendsWithChat = di.getString()
            canChat = createFriendsWithChat == "YES" or createFriendsWithChat == "CODE"
            self.cr.secretChatAllowed = canChat
            if base.logPrivateInfo:
                self.notify.info("CREATE_FRIENDS_WITH_CHAT from game server login: %s %s" % (createFriendsWithChat, canChat))
            self.chatCodeCreationRule = di.getString()
            self.cr.chatChatCodeCreationRule = self.chatCodeCreationRule
            if base.logPrivateInfo:
                self.notify.info("Chat code creation rule = %s" % self.chatCodeCreationRule)
            self.cr.secretChatNeedsParentPassword = self.chatCodeCreationRule == "PARENT"
            sec = di.getUint32()
            usec = di.getUint32()
            serverTime = sec + (usec/1000000.0)
            self.cr.serverTimeUponLogin = serverTime
            self.cr.clientTimeUponLogin = now
            self.cr.globalClockRealTimeUponLogin = globalClock.getRealTime()
            if hasattr(self.cr, "toontownTimeManager"):
                self.cr.toontownTimeManager.updateLoginTimes(serverTime, now, self.cr.globalClockRealTimeUponLogin)
            serverDelta = serverTime - now
            self.cr.setServerDelta(serverDelta)
            self.notify.setServerDelta(serverDelta, 28800)
            access = di.getString()
            self.isPaid = access == "FULL"
            self.cr.parentPasswordSet = self.isPaid
            self.cr.setIsPaid(self.isPaid)
            if self.isPaid:
                launcher.setPaidUserLoggedIn()
            if base.logPrivateInfo:
                self.notify.info("Paid from game server login: %s" % self.isPaid)
            WhiteListResponse = di.getString()
            if WhiteListResponse == "YES":
                self.cr.whiteListChatEnabled = 1
            else:
                self.cr.whiteListChatEnabled = 0
            self.lastLoggedInStr = di.getString()
            self.cr.lastLoggedIn = datetime.now()
            if hasattr(self.cr, "toontownTimeManager"):
                self.cr.lastLoggedIn = self.cr.toontownTimeManager.convertStrToToontownTime(self.lastLoggedInStr)
            if di.getRemainingSize() > 0:
                self.cr.accountDays = self.parseAccountDays(di.getInt32())
            else:
                self.cr.accountDays = 100000
            self.toonAccountType = di.getString()
            if self.toonAccountType == "WITH_PARENT_ACCOUNT":
                self.cr.withParentAccount = True
            elif self.toonAccountType == "NO_PARENT_ACCOUNT":
                self.cr.withParentAccount = False
            else:
                self.notify.error("unknown toon account type %s" % self.toonAccountType)
            if base.logPrivateInfo:
                self.notify.info("toonAccountType=%s" % self.toonAccountType)
            self.userName = di.getString()
            self.cr.userName = self.userName
            self.notify.info("Login response return code %s" % returnCode)
            if returnCode == 0:
                self.__handleLoginSuccess()
            elif returnCode == -13:
                self.notify.info("Period Time Expired")
                self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenPeriodTimeExpired])
            elif returnCode == 12:
                self.notify.info("Bad password")
                self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenBadPassword])
            elif returnCode == 129:
                self.notify.info("Username not found")
                self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenUserNameNotFound])
            else:
                self.notify.info("Login failed: %s" % errorString)
                messenger.send(self.doneEvent, [{'mode': 'reject'}])
    else:
        def handleLoginToontownResponse(self, responseBlob):
            self.notify.debug("handleLoginToontownResponse")
            responseData = json.loads(responseBlob)
            now = time.time()
            returnCode = responseData.get('returnCode')
            respString = responseData.get('respString', '')
            errorString = self.getExtendedErrorMsg(respString or '')
            self.notify.info("Login response return code %s" % returnCode)
            if returnCode != 0:
                # The server's own wording wins whenever it sent any. The fixed
                # strings below are worse than useless when the real reason was
                # something else: a suspended account or a machine lock arrived
                # as code 12 and got shown as "Bad password", which sent people
                # off resetting a password that was never wrong.
                if errorString:
                    self.notify.info("Login failed: %s" % errorString)
                    self.fsm.request("showLoginFailDialog", [errorString])
                elif returnCode == -13:
                    self.notify.info("Period Time Expired")
                    self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenPeriodTimeExpired])
                elif returnCode == 12:
                    self.notify.info("Bad password")
                    self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenBadPassword])
                elif returnCode == 129:
                    self.notify.info("Username not found")
                    self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenUserNameNotFound])
                else:
                    self.notify.info("Login failed with no message")
                    self.fsm.request("showLoginFailDialog", ['Login failed. Please try again.'])
                return
            self.accountNumber = responseData.get('accountNumber')
            self.cr.DISLIdFromLogin = self.accountNumber
            accountDetailRecord = AccountDetailRecord()
            self.cr.accountDetailRecord = accountDetailRecord
            createFriendsWithChat = responseData.get('createFriendsWithChat')
            accountDetailRecord.openChatEnabled = True
            accountDetailRecord.createFriendsWithChat = createFriendsWithChat == "YES"
            canChat = createFriendsWithChat == "YES" or createFriendsWithChat == "CODE"
            self.cr.secretChatAllowed = canChat
            if base.logPrivateInfo:
                self.notify.info("CREATE_FRIENDS_WITH_CHAT from game server login: %s %s" % (createFriendsWithChat, canChat))
            self.chatCodeCreationRule = responseData.get('chatCodeCreationRule')
            accountDetailRecord.chatCodeCreation = self.chatCodeCreationRule == "YES"
            self.cr.chatChatCodeCreationRule = self.chatCodeCreationRule
            if base.logPrivateInfo:
                self.notify.info("Chat code creation rule = %s" % self.chatCodeCreationRule)
            self.cr.secretChatNeedsParentPassword = self.chatCodeCreationRule == "PARENT"
            serverTime = responseData.get('serverTime')
            self.cr.serverTimeUponLogin = serverTime
            self.cr.clientTimeUponLogin = now
            self.cr.globalClockRealTimeUponLogin = globalClock.getRealTime()
            if hasattr(self.cr, "toontownTimeManager"):
                self.cr.toontownTimeManager.updateLoginTimes(serverTime, now, self.cr.globalClockRealTimeUponLogin)
            serverDelta = serverTime - now
            self.cr.setServerDelta(serverDelta)
            self.notify.setServerDelta(serverDelta, 28800)
            access = responseData.get('access')
            self.isPaid = access == "FULL"
            accountDetailRecord.piratesAccess = OTPGlobals.AccessFull if self.isPaid else OTPGlobals.AccessUnknown
            self.cr.parentPasswordSet = self.isPaid
            self.cr.setIsPaid(self.isPaid)
            if self.isPaid:
                launcher.setPaidUserLoggedIn()
            if base.logPrivateInfo:
                self.notify.info("Paid from game server login: %s" % self.isPaid)
            WhiteListResponse = responseData.get('WhiteListResponse')
            accountDetailRecord.WLChatEnabled = WhiteListResponse == "YES"
            if WhiteListResponse == "YES":
                self.cr.whiteListChatEnabled = 1
            else:
                self.cr.whiteListChatEnabled = 0
            self.lastLoggedInStr = responseData.get('lastLoggedInStr')
            self.cr.lastLoggedIn = datetime.now()
            if hasattr(self.cr, "toontownTimeManager"):
                self.cr.lastLoggedIn = self.cr.toontownTimeManager.convertStrToToontownTime(self.lastLoggedInStr)
            accountDaysFromServer = responseData.get('accountDays')
            if accountDaysFromServer is not None:
                self.cr.accountDays = self.parseAccountDays(accountDaysFromServer)
            else:
                self.cr.accountDays = 100000
            self.toonAccountType = responseData.get('toonAccountType')
            if self.toonAccountType == "WITH_PARENT_ACCOUNT":
                self.cr.withParentAccount = True
            elif self.toonAccountType == "NO_PARENT_ACCOUNT":
                self.cr.withParentAccount = False
            else:
                self.notify.error("unknown toon account type %s" % self.toonAccountType)
            if base.logPrivateInfo:
                self.notify.info("toonAccountType=%s" % self.toonAccountType)
            self.userName = responseData.get('userName')
            self.cr.userName = self.userName
            accountDetailRecord.playerAccountId = self.accountNumber
            accountDetailRecord.playerName = self.userName
            accountDetailRecord.playerNameApproved = 1
            accountDetailRecord.maxAvatars = self.cr.avatarLimit
            self.notify.info("Login response return code %s" % returnCode)
            if returnCode == 0:
                self.__handleLoginSuccess()
            elif returnCode == -13:
                self.notify.info("Period Time Expired")
                self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenPeriodTimeExpired])
            elif returnCode == 12:
                self.notify.info("Bad password")
                self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenBadPassword])
            elif returnCode == 129:
                self.notify.info("Username not found")
                self.fsm.request("showLoginFailDialog", [OTPLocalizer.LoginScreenUserNameNotFound])
            else:
                self.notify.info("Login failed: %s" % errorString)
                messenger.send(self.doneEvent, [{'mode': 'reject'}])
