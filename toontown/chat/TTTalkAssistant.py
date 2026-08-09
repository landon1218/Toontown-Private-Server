import string
import sys
from direct.showbase import DirectObject
from otp.otpbase import OTPLocalizer
from toontown.toonbase import TTLocalizer
from direct.directnotify import DirectNotifyGlobal
from otp.otpbase import OTPGlobals
from otp.speedchat import SCDecoders
from panda3d.core import *
from panda3d.otp import CFSpeech, CFTimeout, CFThought
from otp.chat.ChatGlobals import *
from otp.chat.TalkGlobals import *
from otp.speedchat import SpeedChatGlobals
from otp.chat.TalkMessage import TalkMessage
from otp.chat.TalkAssistant import TalkAssistant
from toontown.speedchat import TTSCDecoders
import time

class TTTalkAssistant(TalkAssistant):
    notify = DirectNotifyGlobal.directNotify.newCategory('TTTalkAssistant')

    def __init__(self):
        TalkAssistant.__init__(self)

    def clearHistory(self):
        TalkAssistant.clearHistory(self)



    def _normalizeOutgoingText(self, message):
        if message is None:
            return ''
        try:
            message = str(message)
        except Exception:
            message = ''
        return message.strip()

    def _getLocalAccountData(self):
        accountId = getattr(localAvatar, 'DISLid', None)
        accountName = getattr(localAvatar, 'DISLname', None)
        if accountId is None:
            accountId = getattr(getattr(base.cr, 'accountDetailRecord', None), 'playerAccountId', None)
        if accountName is None:
            accountName = getattr(getattr(base.cr, 'accountDetailRecord', None), 'playerName', None)
        return (accountId, accountName)

    def _markOwnOpenTalkForEchoSuppression(self, message):
        self._lastOwnOpenTalkMessage = message
        self._lastOwnOpenTalkTime = globalClock.getRealTime()

    def shouldSuppressOwnOpenTalkEcho(self, fromAvId, message, ownerAvId = None):
        localId = getattr(localAvatar, 'doId', None)
        if fromAvId != localId and ownerAvId != localId:
            return False
        lastMessage = getattr(self, '_lastOwnOpenTalkMessage', None)
        if lastMessage != message:
            return False
        now = globalClock.getRealTime()
        lastTime = getattr(self, '_lastOwnOpenTalkTime', 0.0)
        if now - lastTime > 3.0:
            return False
        self._lastOwnOpenTalkMessage = None
        self._lastOwnOpenTalkTime = 0.0
        return True

    def sendOpenTalk(self, message):
        error = None
        message = self._normalizeOutgoingText(message)
        if not message:
            return error

        magicWordManager = getattr(base.cr, 'magicWordManager', None)
        wantMagicWords = getattr(base.cr, 'wantMagicWords', False)
        if magicWordManager and wantMagicWords and message[0] == magicWordManager.chatPrefix:
            messenger.send('magicWord', [message])
            self.receiveDeveloperMessage(message)
            return error

        chatFlags = CFSpeech | CFTimeout
        if self.isThought(message):
            chatFlags = CFThought

        # Normal typed chat in this source was reaching the old OTP sendUpdate
        # path but never guaranteed a local display/history update. SpeedChat
        # uses a b_set* path that displays locally first; do the same here so
        # normal open chat always feels responsive on private servers.
        self._markOwnOpenTalkForEchoSuppression(message)
        try:
            localAvatar.displayTalk(message)
        except Exception:
            localAvatar.setChatAbsolute(message, chatFlags)

        accountId, accountName = self._getLocalAccountData()
        self.receiveOpenTalk(localAvatar.doId, localAvatar.getName(), accountId, accountName, message)

        localAvatar.sendUpdate('setTalk', [0, 0, '', message, [], 0])
        messenger.send('chatUpdate', [message, chatFlags])
        return error

    def sendPlayerWhisperToonTaskSpeedChat(self, taskId, toNpcId, toonProgress, msgIndex, receiverId):
        error = None
        base.cr.speedchatRelay.sendSpeedchatToonTask(receiverId, taskId, toNpcId, toonProgress, msgIndex)
        message = TTSCDecoders.decodeTTSCToontaskMsg(taskId, toNpcId, toonProgress, msgIndex)
        if self.logWhispers:
            receiverName = self.findName(receiverId, 1)
            newMessage = TalkMessage(self.countMessage(), self.stampTime(), message, localAvatar.doId, localAvatar.getName(), localAvatar.DISLid, localAvatar.DISLname, None, None, receiverId, receiverName, TALK_ACCOUNT, None)
            self.historyComplete.append(newMessage)
            self.addToHistoryDoId(newMessage, localAvatar.doId)
            self.addToHistoryDISLId(newMessage, base.cr.accountDetailRecord.playerAccountId)
            messenger.send('NewOpenMessage', [newMessage])
        return error

    def sendToonTaskSpeedChat(self, taskId, toNpcId, toonProgress, msgIndex):
        error = None
        messenger.send(SCChatEvent)
        messenger.send('chatUpdateSCToontask', [taskId,
         toNpcId,
         toonProgress,
         msgIndex])
        return error
