import math
import sys
from panda3d.core import *
from . import ShtikerPage
from direct.gui.DirectGui import *
from panda3d.core import *
from toontown.quest import Quests
from toontown.toon import NPCToons
from toontown.hood import ZoneUtil
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import TTLocalizer
from toontown.quest import QuestBookPoster
from direct.directnotify import DirectNotifyGlobal

class QuestPage(ShtikerPage.ShtikerPage):
    notify = DirectNotifyGlobal.directNotify.newCategory('QuestPage')

    # The in-world hotkey preview needs to be easier to read than the same
    # posters laid out inside the Shticker Book.
    OnscreenQuestScale = 1.5

    # Pinned posters share the right-side HUD lane between the friends list and
    # the Shticker Book button.  They all use the same scale for a given count,
    # so adding a poster compacts the whole stack instead of making later tasks
    # look less important.  The root's low sort keeps the friends panel and book
    # buttons in front when they overlap this lane.
    MaxPinnedQuests = min(6, ToontownGlobals.MaxQuestCarryLimit)
    PinnedQuestScales = (0.66, 0.59, 0.52, 0.46, 0.41, 0.37)
    PinnedQuestRight = 1.28
    PinnedQuestTop = 0.67
    PinnedQuestGap = 0.01
    PinnedQuestLabelPos = (1.14, 0, 0.71)
    PinnedQuestSortOrder = DGG.BACKGROUND_SORT_INDEX - 10

    # The posters tile the two facing book pages, filled top to bottom down the
    # left page and then the right one, so the poster scale and row spacing are
    # both derived from however many rows the carry limit needs.  That keeps the
    # grid inside the same part of the book no matter what MaxQuestCarryLimit
    # is.  QuestPosterSize is the poster art at scale 1.0 (the questCard model
    # after QuestBookPoster's image_scale) and QuestPageArea is the envelope the
    # stock two-row layout filled.
    QuestColumns = 2
    QuestPosterSize = (0.8, 0.58)
    QuestPosterGap = 0.05
    QuestPosterMaxScale = 1.06
    QuestPageArea = (1.2148, -0.05)

    def __init__(self):
        ShtikerPage.ShtikerPage.__init__(self)
        self.quests = dict.fromkeys(list(range(ToontownGlobals.MaxQuestCarryLimit)))
        self.textRolloverColor = Vec4(1, 1, 0, 1)
        self.textDownColor = Vec4(0.5, 0.9, 1, 1)
        self.textDisabledColor = Vec4(0.4, 0.8, 0.4, 1)
        self.onscreen = 0
        self.pinnedQuestKeys = []
        self.pinnedQuestAllowed = 0
        self.lastQuestTime = globalClock.getRealTime()
        return

    def load(self):
        self.title = DirectLabel(parent=self, relief=None, text=TTLocalizer.QuestPageToonTasks, text_scale=0.12, textMayChange=0, pos=(0, 0, 0.6))
        rows = int(math.ceil(float(ToontownGlobals.MaxQuestCarryLimit) / self.QuestColumns))
        pageHeight, pageCenterZ = self.QuestPageArea
        posterWidth, posterHeight = self.QuestPosterSize
        scale = min(self.QuestPosterMaxScale, pageHeight / (rows * posterHeight * 1.02))
        rowSpacing = pageHeight / rows
        topZ = pageCenterZ + (rows - 1) / 2.0 * rowSpacing
        columnX = (posterWidth * scale + self.QuestPosterGap) / 2.0
        self.questFrames = []
        self.pinButtons = []
        buttonGui = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        buttonImages = (buttonGui.find('**/ChtBx_OKBtn_UP'),
         buttonGui.find('**/ChtBx_OKBtn_DN'),
         buttonGui.find('**/ChtBx_OKBtn_Rllvr'))
        for i in range(ToontownGlobals.MaxQuestCarryLimit):
            column, row = divmod(i, rows)
            frame = QuestBookPoster.QuestBookPoster(reverse=column > 0, mapIndex=i + 1)
            frame.reparentTo(self)
            frame.setPosHpr(columnX if column else -columnX, 0, topZ - row * rowSpacing, 0, 0, 0)
            frame.setScale(scale)
            self.questFrames.append(frame)
            pinButton = DirectButton(
                parent=frame.questFrame,
                relief=None,
                image=buttonImages,
                image_color=(0.62, 0.82, 1.0, 1.0),
                pos=(0.29, 0, 0.235),
                scale=0.34,
                text=TTLocalizer.QuestPagePin,
                text_font=ToontownGlobals.getSignFont(),
                text_fg=(1, 1, 1, 1),
                text_shadow=(0, 0, 0, 1),
                text_scale=0.1,
                text_pos=(0, -0.018),
                command=self.__pinQuest,
                extraArgs=[i])
            pinButton.hide()
            self.pinButtons.append(pinButton)

        self.pinnedQuestRoot = DirectFrame(
            parent=aspect2d,
            relief=None,
            sortOrder=self.PinnedQuestSortOrder)
        self.pinnedQuestRoot.hide()
        self.pinnedLabel = DirectLabel(
            parent=self.pinnedQuestRoot,
            relief=None,
            text=TTLocalizer.QuestPagePinnedLabel,
            text_font=ToontownGlobals.getSignFont(),
            text_fg=(1, 1, 1, 1),
            text_shadow=(0, 0, 0, 1),
            text_scale=0.035,
            textMayChange=1,
            pos=self.PinnedQuestLabelPos,
            sortOrder=1)
        self.pinnedQuests = []
        self.unpinButtons = []
        for i in range(self.MaxPinnedQuests):
            pinnedQuest = QuestBookPoster.QuestBookPoster(mapIndex=0)
            pinnedQuest.reparentTo(self.pinnedQuestRoot)
            pinnedQuest.mapIndex.hide()
            pinnedQuest.teleportButton.hide()
            pinnedQuest.hide()
            unpinButton = DirectButton(
                parent=pinnedQuest.questFrame,
                relief=None,
                image=buttonImages,
                image_color=(1.0, 0.55, 0.55, 1.0),
                pos=(0.3, 0, 0.235),
                scale=0.32,
                text=TTLocalizer.QuestPageUnpin,
                text_font=ToontownGlobals.getSignFont(),
                text_fg=(1, 1, 1, 1),
                text_shadow=(0, 0, 0, 1),
                text_scale=0.09,
                text_pos=(0, -0.018),
                command=self.__clearPinnedQuest,
                extraArgs=[None])
            unpinButton.hide()
            self.pinnedQuests.append(pinnedQuest)
            self.unpinButtons.append(unpinButton)

        buttonGui.removeNode()
        self.accept('questsChanged', self.updatePage)
        return

    def acceptOnscreenHooks(self):
        self.pinnedQuestAllowed = 1
        self.__updatePinnedQuests()
        self.accept(ToontownGlobals.QuestsHotkeyOn, self.showQuestsOnscreen)
        self.accept(ToontownGlobals.QuestsHotkeyOff, self.hideQuestsOnscreen)

    def ignoreOnscreenHooks(self):
        self.pinnedQuestAllowed = 0
        if hasattr(self, 'pinnedQuestRoot'):
            self.pinnedQuestRoot.hide()
        self.ignore(ToontownGlobals.QuestsHotkeyOn)
        self.ignore(ToontownGlobals.QuestsHotkeyOff)

    def unload(self):
        self.ignore('questsChanged')
        for unpinButton in self.unpinButtons:
            unpinButton.destroy()
        for pinnedQuest in self.pinnedQuests:
            pinnedQuest.destroy()
        self.pinnedLabel.destroy()
        self.pinnedQuestRoot.destroy()
        del self.unpinButtons
        del self.pinnedQuests
        del self.pinnedLabel
        del self.pinnedQuestRoot
        for button in self.pinButtons:
            button.destroy()
        del self.pinButtons
        del self.title
        del self.quests
        del self.questFrames
        loader.unloadModel('phase_3.5/models/gui/stickerbook_gui')
        ShtikerPage.ShtikerPage.unload(self)

    def clearQuestFrame(self, index):
        self.questFrames[index].clear()
        self.quests[index] = None
        return

    def fillQuestFrame(self, questDesc, index):
        self.questFrames[index].update(questDesc)
        self.quests[index] = questDesc

    def getLowestUnusedIndex(self):
        for i in range(ToontownGlobals.MaxQuestCarryLimit):
            if self.quests[i] == None:
                return i

        return -1

    def updatePage(self):
        self.notify.debug('updatePage()')
        newQuests = base.localAvatar.quests
        carryLimit = base.localAvatar.getQuestCarryLimit()
        for i in range(ToontownGlobals.MaxQuestCarryLimit):
            if i < carryLimit:
                self.questFrames[i].show()
            else:
                self.questFrames[i].hide()

        for index, questDesc in list(self.quests.items()):
            if questDesc is not None and list(questDesc) not in newQuests:
                self.clearQuestFrame(index)

        for questDesc in newQuests:
            newQuestDesc = tuple(questDesc)
            if newQuestDesc not in list(self.quests.values()):
                index = self.getLowestUnusedIndex()
                self.fillQuestFrame(newQuestDesc, index)

        self.__prunePinnedQuests()
        pinnedQuestKeys = set(self.pinnedQuestKeys)
        pinnedQuestLimitReached = len(self.pinnedQuestKeys) >= self.MaxPinnedQuests
        for i, questDesc in self.quests.items():
            if questDesc:
                if self.canDeleteQuest(questDesc):
                    self.questFrames[i].setDeleteCallback(self.__deleteQuest)
                else:
                    self.questFrames[i].setDeleteCallback(None)
                self.questFrames[i].update(questDesc)
                if self.onscreen:
                    self.pinButtons[i].show()
                    if self.__getQuestKey(questDesc) in pinnedQuestKeys:
                        self.pinButtons[i]['text'] = TTLocalizer.QuestPagePinned
                        self.pinButtons[i]['state'] = DGG.DISABLED
                    elif pinnedQuestLimitReached:
                        self.pinButtons[i]['text'] = TTLocalizer.QuestPagePinFull
                        self.pinButtons[i]['state'] = DGG.DISABLED
                    else:
                        self.pinButtons[i]['text'] = TTLocalizer.QuestPagePin
                        self.pinButtons[i]['state'] = DGG.NORMAL
                else:
                    self.pinButtons[i].hide()
            else:
                self.pinButtons[i].hide()
                self.questFrames[i].unbindMouseEnter()

        self.__updatePinnedQuests()
        messenger.send('questPageUpdated')
        return

    def enter(self):
        self.updatePage()
        ShtikerPage.ShtikerPage.enter(self)

    def exit(self):
        ShtikerPage.ShtikerPage.exit(self)

    def showQuestsOnscreenTutorial(self):
        self.setPos(0, 0, -0.2)
        self.showQuestsOnscreen()

    def showQuestsOnscreen(self):
        messenger.send('wakeup')
        timedif = globalClock.getRealTime() - self.lastQuestTime
        if timedif < 0.7:
            return
        self.lastQuestTime = globalClock.getRealTime()
        if self.onscreen or base.localAvatar.invPage.onscreen:
            return
        self.onscreen = 1
        for i in range(ToontownGlobals.MaxQuestCarryLimit):
            if hasattr(self.questFrames[i], 'mapIndex'):
                self.questFrames[i].mapIndex.show()

        self.updatePage()
        self.reparentTo(aspect2d)
        self.setScale(self.OnscreenQuestScale)
        self.pinnedQuestRoot.hide()
        self.title.hide()
        self.show()

    def hideQuestsOnscreenTutorial(self):
        self.setPos(0, 0, 0)
        self.hideQuestsOnscreen()

    def hideQuestsOnscreen(self):
        if not self.onscreen:
            return
        self.onscreen = 0
        for i in range(ToontownGlobals.MaxQuestCarryLimit):
            if hasattr(self.questFrames[i], 'mapIndex'):
                self.questFrames[i].mapIndex.hide()

        self.setScale(1.0)
        self.reparentTo(self.book)
        self.title.show()
        self.hide()
        self.__updatePinnedQuests()

    def canDeleteQuest(self, questDesc):
        return Quests.isQuestJustForFun(questDesc[0], questDesc[3]) and self.onscreen == 0

    def __deleteQuest(self, questDesc):
        base.localAvatar.d_requestDeleteQuest(questDesc)

    def __getQuestKey(self, questDesc):
        if questDesc is None:
            return None
        return tuple(questDesc[:4])

    def __getCurrentQuestMap(self):
        questMap = {}
        for questDesc in base.localAvatar.quests:
            questKey = self.__getQuestKey(questDesc)
            if questKey is not None:
                questMap[questKey] = questDesc
        return questMap

    def __prunePinnedQuests(self):
        questMap = self.__getCurrentQuestMap()
        self.pinnedQuestKeys = [
            questKey for questKey in self.pinnedQuestKeys
            if questKey in questMap]

    def __showPinnedQuestMessage(self, message):
        try:
            base.localAvatar.setSystemMessage(0, message)
        except Exception:
            pass

    def __pinQuest(self, index):
        questDesc = self.quests.get(index)
        if questDesc is None:
            return
        messenger.send('wakeup')
        questKey = self.__getQuestKey(questDesc)
        if questKey in self.pinnedQuestKeys:
            return
        if len(self.pinnedQuestKeys) >= self.MaxPinnedQuests:
            self.__showPinnedQuestMessage(
                TTLocalizer.QuestPagePinnedLimitMessage % self.MaxPinnedQuests)
            return
        self.pinnedQuestKeys.append(questKey)
        self.updatePage()
        self.__showPinnedQuestMessage(
            TTLocalizer.QuestPagePinnedMessage %
            (len(self.pinnedQuestKeys), self.MaxPinnedQuests))

    def __clearPinnedQuest(self, questKey):
        # The friends panel is deliberately drawn over this stack.  Its blank
        # decorative areas do not own a mouse region, so also guard against an
        # X click passing through the open panel.
        friendsListPanel = sys.modules.get(
            'toontown.friends.FriendsListPanel')
        if (friendsListPanel is not None and
                friendsListPanel.isFriendsListShown()):
            return
        if questKey not in self.pinnedQuestKeys:
            return
        messenger.send('wakeup')
        self.pinnedQuestKeys.remove(questKey)
        self.updatePage()

    def __updatePinnedQuests(self):
        if not hasattr(self, 'pinnedQuestRoot'):
            return
        self.__prunePinnedQuests()
        questMap = self.__getCurrentQuestMap()
        pinnedCount = len(self.pinnedQuestKeys)
        if pinnedCount:
            posterScale = self.PinnedQuestScales[pinnedCount - 1]
            posterWidth, posterHeight = self.QuestPosterSize
            posterX = self.PinnedQuestRight - posterWidth * posterScale / 2.0
            step = posterHeight * posterScale + self.PinnedQuestGap
            self.pinnedLabel['text'] = (
                TTLocalizer.QuestPagePinnedLabel if pinnedCount == 1
                else TTLocalizer.QuestPagePinnedLabelPlural)
        else:
            posterScale = 0
            posterX = 0
            step = 0

        for index in range(self.MaxPinnedQuests):
            pinnedQuest = self.pinnedQuests[index]
            unpinButton = self.unpinButtons[index]
            if index < pinnedCount:
                questKey = self.pinnedQuestKeys[index]
                questDesc = questMap[questKey]
                posterZ = (
                    self.PinnedQuestTop - posterHeight * posterScale / 2.0 -
                    index * step)
                pinnedQuest.mouseExitPoster(None)
                pinnedQuest.setPos(posterX, 0, posterZ)
                pinnedQuest.setScale(posterScale)
                pinnedQuest.update(questDesc)
                pinnedQuest.mapIndex.hide()
                pinnedQuest.teleportButton.hide()
                if hasattr(pinnedQuest, 'deleteButton'):
                    pinnedQuest.deleteButton.hide()
                unpinButton['extraArgs'] = [questKey]
                # Compensate for the poster shrink so every X keeps nearly the
                # same on-screen hit target, including a six-task stack.
                unpinButton.setScale(
                    min(0.52, max(0.32, 0.19 / posterScale)))
                unpinButton['state'] = DGG.NORMAL
                unpinButton.show()
                pinnedQuest.show()
            else:
                pinnedQuest.mouseExitPoster(None)
                pinnedQuest.clear()
                pinnedQuest.hide()
                unpinButton['extraArgs'] = [None]
                unpinButton.hide()

        if pinnedCount and self.pinnedQuestAllowed and not self.onscreen:
            self.pinnedQuestRoot.show()
        else:
            self.pinnedQuestRoot.hide()
