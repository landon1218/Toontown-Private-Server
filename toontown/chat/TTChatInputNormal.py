from direct.gui.DirectGui import *
from panda3d.core import *
from otp.chat import ChatInputNormal
from otp.otpbase import OTPLocalizer
from otp.otpbase import OTPGlobals
from toontown.toonbase import KeybindManager

class TTChatInputNormal(ChatInputNormal.ChatInputNormal):

    def __init__(self, chatMgr):
        ChatInputNormal.ChatInputNormal.__init__(self, chatMgr)
        gui = loader.loadModel('phase_3.5/models/gui/chat_input_gui')
        self.chatFrame = DirectFrame(parent=aspect2dp, image=gui.find('**/Chat_Bx_FNL'), relief=None, pos=(-1.083, 0, 0.804), state=DGG.NORMAL, sortOrder=DGG.FOREGROUND_SORT_INDEX)
        self.chatFrame.hide()
        self.chatButton = DirectButton(parent=self.chatFrame, image=(gui.find('**/ChtBx_ChtBtn_UP'), gui.find('**/ChtBx_ChtBtn_DN'), gui.find('**/ChtBx_ChtBtn_RLVR')), pos=(0.182, 0, -0.088), relief=None, text=('', OTPLocalizer.ChatInputNormalSayIt, OTPLocalizer.ChatInputNormalSayIt), text_scale=0.06, text_fg=Vec4(1, 1, 1, 1), text_shadow=Vec4(0, 0, 0, 1), text_pos=(0, -0.09), textMayChange=0, command=self.chatButtonPressed)
        self.cancelButton = DirectButton(parent=self.chatFrame, image=(gui.find('**/CloseBtn_UP'), gui.find('**/CloseBtn_DN'), gui.find('**/CloseBtn_Rllvr')), pos=(-0.151, 0, -0.088), relief=None, text=('', OTPLocalizer.ChatInputNormalCancel, OTPLocalizer.ChatInputNormalCancel), text_scale=0.06, text_fg=Vec4(1, 1, 1, 1), text_shadow=Vec4(0, 0, 0, 1), text_pos=(0, -0.09), textMayChange=0, command=self.cancelButtonPressed)
        self.whisperLabel = DirectLabel(parent=self.chatFrame, pos=(0.02, 0, 0.23), relief=DGG.FLAT, frameColor=(1, 1, 0.5, 1), frameSize=(-0.23,
         0.23,
         -0.07,
         0.05), text=OTPLocalizer.ChatInputNormalWhisper, text_scale=0.04, text_fg=Vec4(0, 0, 0, 1), text_wordwrap=9.5, textMayChange=1)
        self.whisperLabel.hide()
        self.chatEntry = DirectEntry(parent=self.chatFrame, relief=None, scale=0.05, pos=(-0.2, 0, 0.11), entryFont=OTPGlobals.getInterfaceFont(), width=8.6, numLines=3, cursorKeys=0, backgroundFocus=0, command=self.sendChat)
        self.chatEntry.bind(DGG.OVERFLOW, self.chatOverflow)
        self.chatEntry.bind(DGG.TYPE, self.typeCallback)
        self._chatTypingSuspended = 0
        return

    def delete(self):
        self._endActiveTyping()
        self.chatEntry.destroy()
        self.chatButton.destroy()
        self.cancelButton.destroy()
        ChatInputNormal.ChatInputNormal.delete(self)
        loader.unloadModel('phase_3.5/models/gui/chat_input_gui')

    def importExecNamespace(self):
        ChatInputNormal.ChatInputNormal.importExecNamespace(self)
        exec('from toontown.toonbase.ToonBaseGlobal import *', globals(), self.ExecNamespace)



    def _setChatKeySuppression(self, suppress):
        # Some Panda3D/DirectGUI builds used by Open Toontown do not expose a
        # suppressKeys option on DirectEntry.  Chat/keybind separation is handled
        # by filtering hidden starter text plus temporarily suspending gameplay
        # controls while the visible chat entry has focus.
        return

    def _filterBackgroundStarterKey(self):
        try:
            if not self.chatFrame.isHidden():
                return False
        except Exception:
            return False
        try:
            text = self.chatEntry.get(plain=True)
        except TypeError:
            text = self.chatEntry.get()
        except Exception:
            text = ''
        if not text:
            return False

        # DirectEntry can batch multiple printable keys into the hidden entry in
        # the same frame.  Checking only the last character lets W+S style
        # movement chords sneak through and open chat.  Instead, remove every
        # gameplay-bound starter character from the hidden entry.  Chat opens
        # only if at least one unbound printable key remains.
        unboundChars = []
        for char in text:
            try:
                usableStarter = char.isprintable() and char not in ('\n', '\r', '\t')
            except Exception:
                usableStarter = False
            if usableStarter and not KeybindManager.isBoundTextStarter(char):
                unboundChars.append(char)

        if not unboundChars:
            self.chatEntry.set('')
            return True

        # Keep the real starter key, but do not carry movement spam into the
        # message if a bound key and an unbound chat key arrive together.
        cleanedText = ''.join(unboundChars)
        if cleanedText != text or len(cleanedText) > 1:
            self.chatEntry.set(cleanedText[-1])
        return False

    def _beginActiveTyping(self):
        self._setChatKeySuppression(1)
        if self._chatTypingSuspended:
            return
        self._chatTypingSuspended = 1
        try:
            KeybindManager.suspendGameplayForChat()
        except Exception:
            pass

    def _endActiveTyping(self):
        self._setChatKeySuppression(0)
        if not self._chatTypingSuspended:
            return
        self._chatTypingSuspended = 0
        try:
            KeybindManager.resumeGameplayAfterChat()
        except Exception:
            pass


    def activateByData(self, whisperAvatarId = None, toPlayer = 0):
        self.toPlayer = toPlayer
        self.whisperAvatarId = whisperAvatarId
        self.whisperAvatarName = None
        if self.whisperAvatarId:
            self.whisperAvatarName = base.talkAssistant.findName(self.whisperAvatarId, self.toPlayer)
            self.chatFrame.setPos(self.whisperPos)
            self.whisperLabel['text'] = OTPLocalizer.ChatInputWhisperLabel % self.whisperAvatarName
            self.whisperLabel.show()
        else:
            self.chatFrame.setPos(self.normalPos)
            self.whisperLabel.hide()
        self.chatEntry['focus'] = 1
        self.chatFrame.show()
        self._beginActiveTyping()
        if self.wantHistory:
            self.accept('arrow_up-up', self.getPrevHistory)
            self.accept('arrow_down-up', self.getNextHistory)
        return True

    def deactivate(self):
        self._endActiveTyping()
        ChatInputNormal.ChatInputNormal.deactivate(self)

    def _getChatText(self, fallbackText = None):
        try:
            text = self.chatEntry.get(plain=True)
        except TypeError:
            text = self.chatEntry.get()
        except Exception:
            text = fallbackText
        if text is None:
            text = fallbackText or ''
        return text.strip()

    def _closeChatInput(self):
        self._endActiveTyping()
        try:
            self.deactivate()
        except Exception:
            self.chatEntry['focus'] = 0
            self.chatEntry.set('')
            self.chatFrame.hide()
            try:
                if self.wantHistory:
                    self.ignore('arrow_up-up')
                    self.ignore('arrow_down-up')
            except Exception:
                pass
        try:
            localAvatar.chatMgr.fsm.request('mainMenu')
        except Exception:
            pass

    def sendChat(self, text, overflow = False):
        # The stock OTP ChatInputNormal submit path can refuse to send when
        # account/chat permission flags do not match the old production rules.
        # This private-server build wants open typed chat for everyone, so send
        # through the same unrestricted talkAssistant path used by the whitelist
        # input, then close the input box normally.
        chatText = self._getChatText(text)
        if not chatText:
            self._closeChatInput()
            return
        if self.whisperAvatarId:
            if self.toPlayer:
                base.talkAssistant.sendAccountTalk(chatText, self.whisperAvatarId)
            else:
                base.talkAssistant.sendWhisperTalk(chatText, self.whisperAvatarId)
        else:
            base.talkAssistant.sendOpenTalk(chatText)
        if self.wantHistory:
            try:
                self.addToHistory(chatText)
            except Exception:
                pass
        self._closeChatInput()

    def chatButtonPressed(self):
        self.sendChat(self.chatEntry.get())

    def cancelButtonPressed(self):
        self._closeChatInput()

    def typeCallback(self, extraArgs):
        if self._filterBackgroundStarterKey():
            return
        try:
            if self.chatFrame.isHidden() and not self._getChatText(''):
                return
        except Exception:
            pass
        if localAvatar.chatMgr.chatInputWhiteList.isActive():
            return
        else:
            messenger.send('enterNormalChat')

    def checkForOverRide(self):
        return False
        if localAvatar.chatMgr.chatInputWhiteList.isActive():
            return True
        return False
