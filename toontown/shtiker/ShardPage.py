from panda3d.core import *
from . import ShtikerPage
from direct.task.Task import Task
from direct.gui.DirectGui import *
from panda3d.core import *
from toontown.toonbase import TTLocalizer
from direct.directnotify import DirectNotifyGlobal
from toontown.hood import ZoneUtil
from toontown.toonbase import ToontownGlobals
from toontown.distributed import ToontownDistrictStats
from toontown.toontowngui import TTDialog
from toontown.battle import SuitBattleGlobals
from toontown.suit import Suit
from toontown.suit import SuitDNA
import functools
POP_COLORS_NTT = (Vec4(0.0, 1.0, 0.0, 1.0), Vec4(1.0, 1.0, 0.0, 1.0), Vec4(1.0, 0.0, 0.0, 1.0))
POP_COLORS = (Vec4(0.4, 0.4, 1.0, 1.0), Vec4(0.4, 1.0, 0.4, 1.0), Vec4(1.0, 0.4, 0.4, 1.0))
ALERT_COLOR = Vec4(0.6, 0.1, 0.1, 1.0)

class ShardPage(ShtikerPage.ShtikerPage):
    notify = DirectNotifyGlobal.directNotify.newCategory('ShardPage')
    FavoriteSettingsName = 'district-favorites'
    RecentSettingsName = 'district-recent'
    SortSettingsName = 'district-sort-mode'
    MaxRecentDistricts = 8

    def __init__(self):
        ShtikerPage.ShtikerPage.__init__(self)
        self.shardButtonMap = {}
        self.shardButtons = []
        self.scrollList = None
        self.textRolloverColor = Vec4(1, 1, 0, 1)
        self.textDownColor = Vec4(0.5, 0.9, 1, 1)
        self.textDisabledColor = Vec4(0.4, 0.8, 0.4, 1)
        self.ShardInfoUpdateInterval = 5.0
        self.lowPop, self.midPop, self.highPop = base.getShardPopLimits()
        self.showPop = config.GetBool('show-total-population', 0)
        self.noTeleport = config.GetBool('shard-page-disable', 0)
        self.selectedShardId = None
        self.hoverShardId = None
        self.lastShardClick = (None, 0.0)
        self.lastWVPop = 0
        self.teleportButton = None
        self.districtNameLabel = None
        self.districtPopLabel = None
        self.invasionAlertLabel = None
        self.cogHeadNode = None
        self.confirm = None
        self.shardOrder = []
        self.favorites = []
        self.recentShards = []
        self.sortMode = 'recent'
        self.sortButton = None
        self.scrollTitle = None
        self.starModel = None
        return

    def load(self):
        main_text_scale = 0.06
        title_text_scale = 0.12
        panel_xcoord = 0.4
        self.title = DirectLabel(parent=self, relief=None, text=TTLocalizer.ShardPageTitle, text_scale=title_text_scale, textMayChange=0, pos=(0, 0, 0.6))
        self.totalPopulationText = DirectLabel(parent=self, relief=None, text=TTLocalizer.ShardPageTotalPopulation % 1, text_scale=0.055, text_fg=ALERT_COLOR, textMayChange=1, text_align=TextNode.ACenter, pos=(0, 0, 0.5))
        self.districtNameLabel = DirectLabel(parent=self, relief=None, text='', text_scale=0.1, text_wordwrap=8, textMayChange=1, text_align=TextNode.ACenter, pos=(panel_xcoord, 0, 0.39))
        self.districtPopLabel = DirectLabel(parent=self, relief=None, text='', text_scale=main_text_scale, textMayChange=1, text_align=TextNode.ACenter, pos=(panel_xcoord, 0, 0.3))
        self.cogHeadNode = self.attachNewNode('invasionCogHead')
        self.cogHeadNode.setPos(panel_xcoord, 0, 0.02)
        self.cogHeadNode.setScale(1.5)
        self.invasionAlertLabel = DirectLabel(parent=self, relief=None, text='', text_scale=0.055, text_wordwrap=11, text_fg=ALERT_COLOR, textMayChange=1, text_align=TextNode.ACenter, pos=(panel_xcoord, 0, -0.26))
        guiButton = loader.loadModel('phase_3/models/gui/quit_button')
        self.teleportButton = DirectButton(parent=self, relief=None, image=(guiButton.find('**/QuitBtn_UP'), guiButton.find('**/QuitBtn_DN'), guiButton.find('**/QuitBtn_RLVR')), image_scale=(0.9, 1, 1.5), image_color=(0.4, 0.9, 0.4, 1), text=TTLocalizer.ShardPageTeleportHere, text_scale=0.055, text_pos=(0, 0.035), textMayChange=0, pos=(panel_xcoord, 0, -0.45), command=self.confirmSelectedShard)
        guiButton.removeNode()
        self.teleportButton.hide()
        self.gui = loader.loadModel('phase_3.5/models/gui/friendslist_gui')
        self.starModel = loader.loadModel('phase_3.5/models/gui/name_star')
        self.__loadDistrictPreferences()
        guiButton = loader.loadModel('phase_3/models/gui/quit_button')
        self.sortButton = DirectButton(
            parent=self, relief=None,
            image=(guiButton.find('**/QuitBtn_UP'),
                   guiButton.find('**/QuitBtn_DN'),
                   guiButton.find('**/QuitBtn_RLVR')),
            image_scale=(0.65, 1, 1.2), image_color=(0.55, 0.75, 1, 1),
            text='', text_scale=0.045, text_pos=(0, 0.025),
            textMayChange=1, pos=(-0.45, 0, 0.47),
            command=self.toggleSortMode)
        guiButton.removeNode()
        self.__updateSortButton()
        self.listXorigin = -0.02
        self.listFrameSizeX = 0.67
        self.listZorigin = -0.96
        self.listFrameSizeZ = 1.04
        self.arrowButtonScale = 1.3
        self.itemFrameXorigin = -0.237
        self.itemFrameZorigin = 0.365
        self.buttonXstart = self.itemFrameXorigin + 0.293
        self.regenerateScrollList()
        return

    def unload(self):
        self.gui.removeNode()
        if self.starModel:
            self.starModel.removeNode()
            self.starModel = None
        if self.sortButton:
            self.sortButton.destroy()
            self.sortButton = None
        del self.title
        del self.totalPopulationText
        self.__clearInvasionHead()
        if self.cogHeadNode:
            self.cogHeadNode.removeNode()
            self.cogHeadNode = None
        if self.districtNameLabel:
            self.districtNameLabel.destroy()
            self.districtNameLabel = None
        if self.districtPopLabel:
            self.districtPopLabel.destroy()
            self.districtPopLabel = None
        if self.invasionAlertLabel:
            self.invasionAlertLabel.destroy()
            self.invasionAlertLabel = None
        if self.teleportButton:
            self.teleportButton.destroy()
            self.teleportButton = None
        self.scrollList.destroy()
        del self.scrollList
        del self.shardButtons
        taskMgr.remove('ShardPageUpdateTask-doLater')
        ShtikerPage.ShtikerPage.unload(self)

    def regenerateScrollList(self):
        selectedIndex = 0
        if self.scrollList:
            selectedIndex = self.scrollList.getSelectedIndex()
            for button in self.shardButtons:
                button.detachNode()

            self.scrollList.destroy()
            self.scrollList = None
        self.scrollList = DirectScrolledList(parent=self, relief=None, pos=(-0.5, 0, 0), incButton_image=(self.gui.find('**/FndsLst_ScrollUp'),
         self.gui.find('**/FndsLst_ScrollDN'),
         self.gui.find('**/FndsLst_ScrollUp_Rllvr'),
         self.gui.find('**/FndsLst_ScrollUp')), incButton_relief=None, incButton_scale=(self.arrowButtonScale, self.arrowButtonScale, -self.arrowButtonScale), incButton_pos=(self.buttonXstart, 0, self.itemFrameZorigin - 0.999), incButton_image3_color=Vec4(1, 1, 1, 0.2), decButton_image=(self.gui.find('**/FndsLst_ScrollUp'),
         self.gui.find('**/FndsLst_ScrollDN'),
         self.gui.find('**/FndsLst_ScrollUp_Rllvr'),
         self.gui.find('**/FndsLst_ScrollUp')), decButton_relief=None, decButton_scale=(self.arrowButtonScale, self.arrowButtonScale, self.arrowButtonScale), decButton_pos=(self.buttonXstart, 0, self.itemFrameZorigin + 0.227), decButton_image3_color=Vec4(1, 1, 1, 0.2), itemFrame_pos=(self.itemFrameXorigin, 0, self.itemFrameZorigin), itemFrame_scale=1.0, itemFrame_relief=DGG.SUNKEN, itemFrame_frameSize=(self.listXorigin,
         self.listXorigin + self.listFrameSizeX,
         self.listZorigin,
         self.listZorigin + self.listFrameSizeZ), itemFrame_frameColor=(0.85, 0.95, 1, 1), itemFrame_borderWidth=(0.01, 0.01), numItemsVisible=15, forceHeight=0.065, items=self.shardButtons)
        self.scrollTitle = DirectFrame(
            parent=self.scrollList, text=TTLocalizer.ShardPageScrollTitle,
            text_scale=0.06, text_align=TextNode.ACenter, relief=None,
            pos=(self.buttonXstart, 0, self.itemFrameZorigin + 0.127))
        self.scrollList.scrollTo(selectedIndex)
        return

    def askForShardInfoUpdate(self, task = None):
        ToontownDistrictStats.refresh('shardInfoUpdated')
        taskMgr.doMethodLater(self.ShardInfoUpdateInterval, self.askForShardInfoUpdate, 'ShardPageUpdateTask-doLater')
        return Task.done

    def makeShardButton(self, shardId, shardName, shardPop):
        shardButtonParent = DirectFrame()
        favoriteButton = DirectButton(
            parent=shardButtonParent, relief=None, geom=self.starModel,
            geom_scale=0.035, geom_color=(0.45, 0.47, 0.5, 0.65),
            geom1_color=(1.0, 0.82, 0.18, 1),
            geom2_color=(1.0, 0.9, 0.35, 1),
            pos=(0.025, 0, 0.012), command=self.toggleFavorite,
            extraArgs=[shardId])
        if shardId == ToontownGlobals.WelcomeValleyToken:
            favoriteButton.hide()
        shardButtonL = DirectButton(parent=shardButtonParent, relief=None, text=shardName, text_scale=0.06, text_align=TextNode.ALeft, text1_bg=self.textDownColor, text2_bg=self.textRolloverColor, text3_fg=self.textDisabledColor, textMayChange=0, pos=(0.065, 0, 0), command=self.selectShard, extraArgs=[shardId])
        if self.showPop:
            popText = str(shardPop)
            if shardPop == None:
                popText = ''
            shardButtonR = DirectButton(parent=shardButtonParent, relief=None, text=popText, text_scale=0.06, text_align=TextNode.ALeft, text1_bg=self.textDownColor, text2_bg=self.textRolloverColor, text3_fg=self.textDisabledColor, textMayChange=1, pos=(0.5, 0, 0), command=self.selectShard, extraArgs=[shardId])
        else:
            model = loader.loadModel('phase_3.5/models/gui/matching_game_gui')
            button = model.find('**/minnieCircle')
            shardButtonR = DirectButton(parent=shardButtonParent, relief=None, image=button, image_scale=(0.3, 1, 0.3), image2_scale=(0.35, 1, 0.35), image_color=self.getPopColor(shardPop), pos=(0.6, 0, 0.0125), text=self.getPopText(shardPop), text_scale=0.06, text_align=TextNode.ACenter, text_pos=(-0.0125, -0.0125), text_fg=Vec4(0, 0, 0, 0), text1_fg=Vec4(0, 0, 0, 0), text2_fg=Vec4(0, 0, 0, 1), text3_fg=Vec4(0, 0, 0, 0), command=self.selectShard, extraArgs=[shardId])
            del model
            del button
        cogIcons = loader.loadModel('phase_3/models/gui/cog_icons')
        invasionMarker = DirectFrame(parent=shardButtonParent, relief=None, geom=cogIcons.find('**/cog'), geom_scale=0.05, geom_color=Vec4(0.25, 0.25, 0.3, 1), pos=(0.485, 0, 0.02))
        cogIcons.removeNode()
        invasionMarker.hide()
        for button in (shardButtonL, shardButtonR):
            button.bind(DGG.ENTER, self.enterShardButton, extraArgs=[shardId])
            button.bind(DGG.EXIT, self.exitShardButton, extraArgs=[shardId])
            button.bind(DGG.B1CLICK, self.handleShardClick, extraArgs=[shardId])
        return (shardButtonParent,
         shardButtonR,
         shardButtonL,
         invasionMarker,
         favoriteButton)

    def __loadDistrictPreferences(self):
        settings = getattr(base, 'settings', None)
        if settings is None:
            return
        favorites = settings.getSetting(self.FavoriteSettingsName, [])
        recent = settings.getSetting(self.RecentSettingsName, [])
        sortMode = settings.getSetting(self.SortSettingsName, 'recent')
        self.favorites = list(favorites) if isinstance(favorites, list) else []
        self.recentShards = list(recent) if isinstance(recent, list) else []
        self.sortMode = sortMode if sortMode in ('recent', 'alphabetical') else 'recent'

    def __saveDistrictPreference(self, name, value):
        settings = getattr(base, 'settings', None)
        if settings is None:
            return
        settings.updateSetting(name, value)
        settings.writeSettings()

    def __updateSortButton(self):
        if self.sortButton is None:
            return
        if self.sortMode == 'recent':
            self.sortButton['text'] = TTLocalizer.ShardPageSortRecent
        else:
            self.sortButton['text'] = TTLocalizer.ShardPageSortAlphabetical

    def toggleSortMode(self):
        if self.sortMode == 'recent':
            self.sortMode = 'alphabetical'
        else:
            self.sortMode = 'recent'
        self.__saveDistrictPreference(self.SortSettingsName, self.sortMode)
        self.__updateSortButton()
        self.updateScrollList()

    def toggleFavorite(self, shardId):
        if shardId == ToontownGlobals.WelcomeValleyToken:
            return
        if shardId in self.favorites:
            self.favorites.remove(shardId)
        else:
            self.favorites.append(shardId)
        self.__saveDistrictPreference(
            self.FavoriteSettingsName, self.favorites)
        self.updateScrollList()

    def recordRecentShard(self, shardId):
        if shardId in (None, ToontownGlobals.WelcomeValleyToken):
            return
        if shardId in self.recentShards:
            self.recentShards.remove(shardId)
        self.recentShards.insert(0, shardId)
        self.recentShards = self.recentShards[:self.MaxRecentDistricts]
        self.__saveDistrictPreference(
            self.RecentSettingsName, self.recentShards)

    def __getShardSortKey(self, shardTuple):
        shardId, name, pop, WVPop = shardTuple
        favoriteRank = 0 if shardId in self.favorites else 1
        if self.sortMode == 'recent':
            try:
                recentRank = self.recentShards.index(shardId)
            except ValueError:
                recentRank = self.MaxRecentDistricts + 1
            return (favoriteRank, recentRank, name.lower())
        return (favoriteRank, name.lower())

    def getShard(self, shardId):
        return base.cr.activeDistrictMap.get(shardId)

    def getShardName(self, shardId):
        if shardId == ToontownGlobals.WelcomeValleyToken:
            return TTLocalizer.WelcomeValley[-1]
        shard = self.getShard(shardId)
        if shard:
            return shard.name
        return ''

    def getShardPop(self, shardId):
        if shardId == ToontownGlobals.WelcomeValleyToken:
            return self.lastWVPop
        shard = self.getShard(shardId)
        if shard:
            return shard.avatarCount
        return 0

    def getShardInvasionStatus(self, shardId):
        shard = self.getShard(shardId)
        status = getattr(shard, 'invasionStatus', None)
        if not status or not status[0] or not status[1]:
            return None
        return status

    def enterShardButton(self, shardId, event):
        self.hoverShardId = shardId
        self.selectShard(shardId)

    def exitShardButton(self, shardId, event):
        if self.hoverShardId == shardId:
            self.hoverShardId = None

    def handleShardClick(self, shardId, event):
        now = globalClock.getRealTime()
        lastShardId, lastTime = self.lastShardClick
        self.lastShardClick = (shardId, now)
        if lastShardId == shardId and now - lastTime <= 0.45:
            self.requestShardTeleport(shardId, confirm=False)

    def selectShard(self, shardId):
        self.selectedShardId = shardId
        self.updateDistrictPanel()

    def updateDistrictPanel(self):
        shardId = self.selectedShardId
        if shardId is None or (shardId != ToontownGlobals.WelcomeValleyToken and not self.getShard(shardId)):
            self.selectedShardId = None
            self.districtNameLabel['text'] = ''
            self.districtPopLabel['text'] = ''
            self.invasionAlertLabel['text'] = ''
            self.__clearInvasionHead()
            self.teleportButton.hide()
            return
        self.districtNameLabel['text'] = self.getShardName(shardId)
        self.districtPopLabel['text'] = TTLocalizer.ShardPagePopulation % self.getShardPop(shardId)
        status = self.getShardInvasionStatus(shardId)
        if status:
            msgType, cogType, numRemaining, skeleton = status
            self.invasionAlertLabel['text'] = self.getInvasionAlertText(cogType, skeleton)
            self.__setInvasionHead(cogType)
        else:
            self.invasionAlertLabel['text'] = ''
            self.__clearInvasionHead()
        if self.canRequestShard(shardId):
            self.teleportButton.show()
        else:
            self.teleportButton.hide()

    def getInvasionAlertText(self, cogType, skeleton):
        cogNameP = cogType
        if cogType in SuitBattleGlobals.SuitAttributes:
            cogNameP = SuitBattleGlobals.SuitAttributes[cogType]['pluralname']
        if skeleton:
            return TTLocalizer.ShardPageSkeletonInvasionAlert % cogNameP
        return TTLocalizer.ShardPageInvasionAlert % cogNameP

    def __setInvasionHead(self, cogType):
        if getattr(self, 'invasionHeadType', None) == cogType:
            return
        self.__clearInvasionHead()
        if not SuitDNA.isKnownSuitType(cogType):
            return
        try:
            self.invasionHead = Suit.attachSuitHead(self.cogHeadNode, cogType)
            self.invasionHead.setPos(0, 0, 0)
            self.invasionHeadType = cogType
        except Exception:
            self.notify.warning('Could not build invasion head for cog type: %s' % cogType)
            self.__clearInvasionHead()

    def __clearInvasionHead(self):
        head = getattr(self, 'invasionHead', None)
        if head:
            head.removeNode()
        self.invasionHead = None
        self.invasionHeadType = None
        return

    def canRequestShard(self, shardId):
        currentShardId = self.getCurrentShardId()
        return shardId != currentShardId and not self.book.safeMode

    def confirmSelectedShard(self):
        if self.selectedShardId is not None:
            self.requestShardTeleport(self.selectedShardId, confirm=True)

    def requestShardTeleport(self, shardId, confirm=True):
        if not self.canRequestShard(shardId):
            return
        pop = self.getShardPop(shardId)
        if self.getPopChoiceHandler(pop) == self.shardChoiceReject:
            self.shardChoiceReject(shardId)
            return
        if not confirm:
            self.choseShard(shardId)
            return
        shardName = self.getShardName(shardId) or str(shardId)
        self.confirm = TTDialog.TTGlobalDialog(doneEvent='shardTeleportConfirmDone', message=TTLocalizer.ShardPageTeleportConfirm % shardName, style=TTDialog.TwoChoice, okButtonText=TTLocalizer.ShardPageTeleport)
        self.confirm.show()
        self.confirmShardId = shardId
        self.accept('shardTeleportConfirmDone', self.__handleTeleportConfirm)

    def getPopColor(self, pop):
        if base.cr.productName == 'JP':
            if pop < self.midPop:
                color1 = POP_COLORS_NTT[0]
                color2 = POP_COLORS_NTT[1]
                popRange = self.midPop - self.lowPop
                pop = pop - self.lowPop
            else:
                color1 = POP_COLORS_NTT[1]
                color2 = POP_COLORS_NTT[2]
                popRange = self.highPop - self.midPop
                pop = pop - self.midPop
            popPercent = pop / float(popRange)
            if popPercent > 1:
                popPercent = 1
            newColor = color2 * popPercent + color1 * (1 - popPercent)
        elif pop <= self.lowPop:
            newColor = POP_COLORS[0]
        elif pop <= self.midPop:
            newColor = POP_COLORS[1]
        else:
            newColor = POP_COLORS[2]
        return newColor

    def getPopText(self, pop):
        if pop <= self.lowPop:
            popText = TTLocalizer.ShardPageLow
        elif pop <= self.midPop:
            popText = TTLocalizer.ShardPageMed
        else:
            popText = TTLocalizer.ShardPageHigh
        return popText

    def getPopChoiceHandler(self, pop):
        if base.cr.productName == 'JP':
            handler = self.choseShard
        elif pop <= self.midPop:
            if self.noTeleport and not self.showPop:
                handler = self.shardChoiceReject
            else:
                handler = self.choseShard
        elif self.showPop:
            handler = self.choseShard
        else:
            handler = self.shardChoiceReject
        return handler

    def getCurrentZoneId(self):
        try:
            zoneId = base.cr.playGame.getPlace().getZoneId()
        except:
            zoneId = None

        return zoneId

    def getCurrentShardId(self):
        zoneId = self.getCurrentZoneId()
        if zoneId != None and ZoneUtil.isWelcomeValley(zoneId):
            return ToontownGlobals.WelcomeValleyToken
        else:
            return base.localAvatar.defaultShard
        return

    def updateScrollList(self):
        curShardTuples = base.cr.listActiveShards()
        if (base.cr.welcomeValleyManager and
                ConfigVariableBool('show-welcome-valley-district', False).value):
            curShardTuples.append((ToontownGlobals.WelcomeValleyToken,
             TTLocalizer.WelcomeValley[-1],
             0,
             0))
        curShardTuples.sort(key=self.__getShardSortKey)
        newShardOrder = [shardTuple[0] for shardTuple in curShardTuples]
        currentShardId = self.getCurrentShardId()
        anyChanges = newShardOrder != self.shardOrder
        self.shardOrder = newShardOrder
        totalPop = 0
        totalWVPop = 0
        currentMap = {}
        self.shardButtons = []
        for i in range(len(curShardTuples)):
            shardId, name, pop, WVPop = curShardTuples[i]
            totalPop += pop
            totalWVPop += WVPop
            currentMap[shardId] = 1
            buttonTuple = self.shardButtonMap.get(shardId)
            if buttonTuple == None:
                buttonTuple = self.makeShardButton(shardId, name, pop)
                self.shardButtonMap[shardId] = buttonTuple
                anyChanges = 1
            elif self.showPop:
                buttonTuple[1]['text'] = str(pop)
            else:
                buttonTuple[1]['image_color'] = self.getPopColor(pop)
                if not base.cr.productName == 'JP':
                    buttonTuple[1]['text'] = self.getPopText(pop)
                    buttonTuple[1]['command'] = self.selectShard
                    buttonTuple[2]['command'] = self.selectShard
            if self.getShardInvasionStatus(shardId):
                buttonTuple[3].show()
            else:
                buttonTuple[3].hide()
            if shardId in self.favorites:
                buttonTuple[4]['geom_color'] = (1.0, 0.78, 0.12, 1)
            else:
                buttonTuple[4]['geom_color'] = (0.45, 0.47, 0.5, 0.65)
            self.shardButtons.append(buttonTuple[0])
            if self.book.safeMode:
                buttonTuple[1]['state'] = DGG.DISABLED
                buttonTuple[2]['state'] = DGG.DISABLED
            else:
                buttonTuple[1]['state'] = DGG.NORMAL
                buttonTuple[2]['state'] = DGG.NORMAL

        self.lastWVPop = totalWVPop
        for shardId, buttonTuple in list(self.shardButtonMap.items()):
            if shardId not in currentMap:
                buttonTuple[0].destroy()
                del self.shardButtonMap[shardId]
                anyChanges = 1

        buttonTuple = self.shardButtonMap.get(ToontownGlobals.WelcomeValleyToken)
        if buttonTuple:
            if self.showPop:
                buttonTuple[1]['text'] = str(totalWVPop)
            else:
                buttonTuple[1]['image_color'] = self.getPopColor(totalWVPop)
                if not base.cr.productName == 'JP':
                    buttonTuple[1]['text'] = self.getPopText(totalWVPop)
                    buttonTuple[1]['command'] = self.selectShard
                    buttonTuple[2]['command'] = self.selectShard
        if anyChanges:
            self.regenerateScrollList()
        self.totalPopulationText['text'] = TTLocalizer.ShardPageTotalPopulation % totalPop
        if self.hoverShardId is not None:
            self.selectedShardId = self.hoverShardId
        if self.selectedShardId is None or (self.selectedShardId != ToontownGlobals.WelcomeValleyToken and not self.getShard(self.selectedShardId)):
            self.selectedShardId = currentShardId
        self.updateDistrictPanel()
        return

    def enter(self):
        self.__loadDistrictPreferences()
        self.__updateSortButton()
        self.recordRecentShard(self.getCurrentShardId())
        self.askForShardInfoUpdate()
        self.updateScrollList()
        currentShardId = self.getCurrentShardId()
        buttonTuple = self.shardButtonMap.get(currentShardId)
        if buttonTuple:
            i = self.shardButtons.index(buttonTuple[0])
            self.scrollList.scrollTo(i, centered=1)
        ShtikerPage.ShtikerPage.enter(self)
        self.accept('shardInfoUpdated', self.updateScrollList)

    def exit(self):
        self.ignore('shardInfoUpdated')
        self.ignore('confirmDone')
        self.ignore('shardTeleportConfirmDone')
        self.selectedShardId = None
        self.hoverShardId = None
        if self.teleportButton:
            self.teleportButton.hide()
        taskMgr.remove('ShardPageUpdateTask-doLater')
        ShtikerPage.ShtikerPage.exit(self)

    def shardChoiceReject(self, shardId):
        self.confirm = TTDialog.TTGlobalDialog(doneEvent='confirmDone', message=TTLocalizer.ShardPageChoiceReject, style=TTDialog.Acknowledge)
        self.confirm.show()
        self.accept('confirmDone', self.__handleConfirm)

    def __handleConfirm(self):
        self.ignore('confirmDone')
        self.confirm.cleanup()
        del self.confirm

    def __handleTeleportConfirm(self):
        status = self.confirm.doneStatus
        shardId = self.confirmShardId
        self.ignore('shardTeleportConfirmDone')
        self.confirm.cleanup()
        del self.confirm
        del self.confirmShardId
        if status == 'ok':
            self.choseShard(shardId)

    def _clearDistrictTransferLocation(self):
        if hasattr(base.cr, '_districtTransferLocation'):
            del base.cr._districtTransferLocation

    def _captureDistrictTransferLocation(self, shardId, zoneId):
        # District transfers are a live-session operation.  Keep this snapshot
        # only on the client repository so it is never written to the avatar
        # database and therefore cannot affect logout/login spawn behavior.
        self._clearDistrictTransferLocation()
        if zoneId is None or ZoneUtil.isWelcomeValley(zoneId):
            return False

        try:
            whereId = ZoneUtil.getToonWhereName(zoneId)
        except Exception:
            return False

        # Preserve positions only in public exterior areas whose geometry is
        # identical in every district.  Other places retain the original
        # fallback-to-playground behavior.
        if whereId not in ('playground', 'street', 'cogHQExterior', 'factoryExterior'):
            return False

        try:
            pos = base.localAvatar.getPos(base.render)
            hpr = base.localAvatar.getHpr(base.render)
            posHpr = (float(pos[0]), float(pos[1]), float(pos[2]),
                      float(hpr[0]), float(hpr[1]), float(hpr[2]))
        except Exception:
            return False

        base.cr._districtTransferLocation = {
            'shardId': shardId,
            'zoneId': zoneId,
            'posHpr': posHpr,
        }
        return True

    def choseShard(self, shardId):
        zoneId = self.getCurrentZoneId()
        canonicalHoodId = ZoneUtil.getCanonicalHoodId(base.localAvatar.lastHood)
        currentShardId = self.getCurrentShardId()
        if shardId == currentShardId:
            return
        self.recordRecentShard(shardId)
        if shardId == ToontownGlobals.WelcomeValleyToken:
            self._clearDistrictTransferLocation()
            self.doneStatus = {'mode': 'teleport',
             'hood': ToontownGlobals.WelcomeValleyToken}
            messenger.send(self.doneEvent)
        elif shardId == base.localAvatar.defaultShard:
            self._clearDistrictTransferLocation()
            self.doneStatus = {'mode': 'teleport',
             'hood': canonicalHoodId}
            messenger.send(self.doneEvent)
        else:
            try:
                place = base.cr.playGame.getPlace()
            except:
                try:
                    place = base.cr.playGame.hood.loader.place
                except:
                    place = base.cr.playGame.hood.place

            if self._captureDistrictTransferLocation(shardId, zoneId):
                targetZoneId = zoneId
                targetHoodId = ZoneUtil.getHoodId(zoneId)
            else:
                targetZoneId = canonicalHoodId
                targetHoodId = canonicalHoodId

            place.requestTeleport(targetHoodId, targetZoneId, shardId, -1)
