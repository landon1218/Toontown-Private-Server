import time

from direct.gui.DirectGui import (
    DGG, DirectButton, DirectFrame, DirectLabel, DirectScrolledList)
from direct.showbase import DirectObject
from otp.chat import TalkGlobals
from toontown.toonbase import TTLocalizer
from panda3d.core import TextNode, Vec4


class ChatHistoryPanel(DirectObject.DirectObject):
    """A read-only view over TalkAssistant's existing in-memory history."""

    FILTER_ALL = 'all'
    FILTER_WHISPERS = 'whispers'
    FILTER_GROUP = 'group'
    FILTER_SYSTEM = 'system'

    FILTER_TYPES = {
        FILTER_WHISPERS: (
            TalkGlobals.TALK_WHISPER,
            TalkGlobals.TALK_ACCOUNT,
        ),
        FILTER_GROUP: (
            TalkGlobals.TALK_GUILD,
            TalkGlobals.TALK_PARTY,
            TalkGlobals.TALK_PVP,
            TalkGlobals.INFO_GUILD,
        ),
        FILTER_SYSTEM: (
            TalkGlobals.UPDATE_GUILD,
            TalkGlobals.UPDATE_FRIEND,
            TalkGlobals.UPDATE_PARTY,
            TalkGlobals.UPDATE_PVP,
            TalkGlobals.INFO_SYSTEM,
            TalkGlobals.INFO_GAME,
            TalkGlobals.INFO_AVATAR_UNAVAILABLE,
            TalkGlobals.INFO_OPEN,
            TalkGlobals.INFO_DEV,
        ),
    }

    def __init__(self):
        DirectObject.DirectObject.__init__(self)
        self.filter = self.FILTER_ALL
        self.rows = []
        self.scrollList = None
        self.gui = loader.loadModel('phase_3.5/models/gui/friendslist_gui')
        buttons = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        closeImages = (
            buttons.find('**/CloseBtn_UP'),
            buttons.find('**/CloseBtn_DN'),
            buttons.find('**/CloseBtn_Rllvr'))

        self.frame = DirectFrame(
            parent=aspect2dp, relief=DGG.FLAT,
            frameColor=(0.08, 0.17, 0.29, 0.97),
            frameSize=(-0.82, 0.82, -0.66, 0.66),
            pos=(0, 0, 0.08), sortOrder=DGG.FOREGROUND_SORT_INDEX)
        DirectLabel(
            parent=self.frame, relief=None, text=TTLocalizer.ChatHistoryTitle,
            text_scale=0.075, text_fg=(1, 1, 1, 1),
            pos=(0, 0, 0.56))
        self.closeButton = DirectButton(
            parent=self.frame, relief=None, image=closeImages,
            pos=(0.73, 0, 0.56), scale=0.85, command=self.hide)
        buttons.removeNode()

        self.filterButtons = {}
        filterInfo = (
            (self.FILTER_ALL, TTLocalizer.ChatHistoryAll),
            (self.FILTER_WHISPERS, TTLocalizer.ChatHistoryWhispers),
            (self.FILTER_GROUP, TTLocalizer.ChatHistoryGroup),
            (self.FILTER_SYSTEM, TTLocalizer.ChatHistorySystem),
        )
        for index, filterInfoItem in enumerate(filterInfo):
            filterId, label = filterInfoItem
            button = DirectButton(
                parent=self.frame, relief=DGG.FLAT,
                frameColor=(0.22, 0.39, 0.58, 1),
                frameSize=(-0.18, 0.18, -0.05, 0.05),
                text=label, text_scale=0.042,
                text_fg=(1, 1, 1, 1), textMayChange=0,
                pos=(-0.57 + index * 0.38, 0, 0.44),
                command=self.setFilter, extraArgs=[filterId])
            self.filterButtons[filterId] = button

        self.emptyLabel = DirectLabel(
            parent=self.frame, relief=None,
            text=TTLocalizer.ChatHistoryEmpty,
            text_scale=0.052, text_fg=(0.78, 0.84, 0.91, 1),
            pos=(0, 0, 0.0))
        self.frame.hide()
        self.__updateFilterButtons()

    def destroy(self):
        self.hide()
        self.__destroyScrollList()
        self.closeButton.destroy()
        for button in self.filterButtons.values():
            button.destroy()
        self.filterButtons = {}
        self.emptyLabel.destroy()
        self.frame.destroy()
        self.gui.removeNode()
        DirectObject.DirectObject.ignoreAll(self)

    def isVisible(self):
        return not self.frame.isHidden()

    def toggle(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()

    def show(self):
        self.frame.show()
        self.accept('escape', self.hide)
        self.accept('NewOpenMessage', self.__handleNewMessage)
        self.__rebuild()

    def hide(self):
        self.ignore('escape')
        self.ignore('NewOpenMessage')
        self.frame.hide()

    def setFilter(self, filterId):
        if filterId not in (
                self.FILTER_ALL, self.FILTER_WHISPERS,
                self.FILTER_GROUP, self.FILTER_SYSTEM):
            return
        self.filter = filterId
        self.__updateFilterButtons()
        self.__rebuild()

    def __updateFilterButtons(self):
        for filterId, button in self.filterButtons.items():
            if filterId == self.filter:
                button['frameColor'] = (0.96, 0.67, 0.18, 1)
                button['text_fg'] = (0.08, 0.12, 0.2, 1)
            else:
                button['frameColor'] = (0.22, 0.39, 0.58, 1)
                button['text_fg'] = (1, 1, 1, 1)

    def __handleNewMessage(self, message):
        if self.__matchesFilter(message):
            self.__rebuild()

    def __matchesFilter(self, message):
        if self.filter == self.FILTER_ALL:
            return True
        return message.getTalkType() in self.FILTER_TYPES.get(self.filter, ())

    def __getMessages(self):
        assistant = getattr(base, 'talkAssistant', None)
        if assistant is None:
            return []
        messages = assistant.getAllHistory()[-200:]
        return [message for message in messages if self.__matchesFilter(message)]

    def __formatTime(self, message):
        assistant = getattr(base, 'talkAssistant', None)
        if assistant is None:
            return '--:--'
        try:
            timestamp = assistant.zeroTimeDay + message.getTimeStamp()
            return time.strftime('%H:%M', time.localtime(timestamp))
        except Exception:
            return '--:--'

    def __formatMessage(self, message):
        talkType = message.getTalkType()
        body = message.getBody() or ''
        senderName = (
            message.getSenderAvatarName() or
            message.getSenderAccountName() or
            TTLocalizer.ChatHistorySystem)
        prefix = senderName
        if talkType in self.FILTER_TYPES[self.FILTER_SYSTEM]:
            prefix = TTLocalizer.ChatHistorySystem
        elif talkType in self.FILTER_TYPES[self.FILTER_WHISPERS]:
            localId = getattr(getattr(base, 'localAvatar', None), 'doId', 0)
            if message.getSenderAvatarId() == localId:
                receiver = (
                    message.getReceiverAvatarName() or
                    message.getReceiverAccountName() or
                    TTLocalizer.ChatHistoryWhisper)
                prefix = TTLocalizer.ChatHistoryTo % receiver
            else:
                prefix = TTLocalizer.ChatHistoryFrom % senderName
        elif talkType in self.FILTER_TYPES[self.FILTER_GROUP]:
            prefix = TTLocalizer.ChatHistoryGroupPrefix % senderName
        return '[%s] %s: %s' % (self.__formatTime(message), prefix, body)

    def __destroyScrollList(self):
        if self.scrollList is not None:
            self.scrollList.destroy()
            self.scrollList = None
        self.rows = []

    def __rebuild(self):
        if not self.isVisible():
            return
        messages = self.__getMessages()
        self.__destroyScrollList()
        if not messages:
            self.emptyLabel.show()
            return
        self.emptyLabel.hide()
        for message in messages:
            row = DirectFrame(
                relief=None, frameSize=(-0.68, 0.68, -0.07, 0.07),
                text=self.__formatMessage(message),
                text_scale=0.034, text_fg=(0.08, 0.12, 0.2, 1),
                text_align=TextNode.ALeft, text_wordwrap=38,
                text_pos=(-0.66, 0.045), textMayChange=0)
            self.rows.append(row)

        arrowImages = (
            self.gui.find('**/FndsLst_ScrollUp'),
            self.gui.find('**/FndsLst_ScrollDN'),
            self.gui.find('**/FndsLst_ScrollUp_Rllvr'),
            self.gui.find('**/FndsLst_ScrollUp'))
        self.scrollList = DirectScrolledList(
            parent=self.frame, relief=None,
            incButton_image=arrowImages, incButton_relief=None,
            incButton_scale=(1.1, 1.1, -1.1),
            incButton_pos=(0, 0, -0.57),
            incButton_image3_color=Vec4(1, 1, 1, 0.25),
            decButton_image=arrowImages, decButton_relief=None,
            decButton_scale=(1.1, 1.1, 1.1),
            decButton_pos=(0, 0, 0.37),
            decButton_image3_color=Vec4(1, 1, 1, 0.25),
            itemFrame_pos=(-0.69, 0, 0.31),
            itemFrame_relief=DGG.FLAT,
            itemFrame_frameColor=(0.88, 0.93, 0.98, 1),
            itemFrame_frameSize=(0, 1.38, -0.78, 0.02),
            itemFrame_borderWidth=(0.008, 0.008),
            numItemsVisible=5, forceHeight=0.145, items=self.rows)
        self.scrollList.scrollTo(max(0, len(self.rows) - 1))
