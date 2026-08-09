from panda3d.core import *
from direct.gui.DirectGui import *
from direct.directnotify import DirectNotifyGlobal
from direct.task.Task import Task

from . import ShtikerPage
from toontown.minigame import ClerkPurchase
from toontown.suit import SuitDNA
from toontown.battle import SuitBattleGlobals
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals


class AdminBookClerkPurchase(ClerkPurchase.ClerkPurchase):
    notify = DirectNotifyGlobal.directNotify.newCategory('AdminBookClerkPurchase')
    activateMode = 'adminStorePurchase'

    def handlePurchase(self, track, level):
        messenger.send('admin-gag-shop-bought-gag', [track, level])
        self.showStatusText('Admin purchase requested.')

    def checkForBroke(self):
        self.pointDisplay['text'] = str(self.toon.getMoney())
        self.isBroke = 0
        if self.toon.inventory.activateMode != self.activateMode:
            self.toon.inventory.setActivateMode(self.activateMode)


class AdminPage(ShtikerPage.ShtikerPage):
    notify = DirectNotifyGlobal.directNotify.newCategory('AdminPage')

    AdminShopDuration = 9999
    MaxAdminLaff = 125
    MaxAdminGagLimit = 255

    TabOrder = [
        ('player', 'Player'),
        ('gags', 'Gags'),
        ('spawns', 'Cog Spawns'),
        ('invasions', 'Invasions'),
        ('events', 'Events'),
        ('districts', 'Districts'),
        ('testing', 'Testing')
    ]

    def __init__(self):
        ShtikerPage.ShtikerPage.__init__(self)
        self.widgets = []
        self.buttons = []
        self.optionMenus = []
        self.tabFrames = {}
        self.tabButtons = {}
        self.currentTab = 'player'
        self.buildParent = None
        self.laffEntry = None
        self.gagLimitEntry = None
        self.invasionCountEntry = None
        self.invasionMinutesEntry = None
        self.multiplierEventEntry = None
        self.multiplierMinutesEntry = None
        self.multiplierEventMenu = None
        self.multiplierEventMenuItems = ['Jellybeans', 'Gag XP']
        self.multiplierEventTypes = ['jellybean', 'gag']
        self.selectedMultiplierEventType = 'jellybean'
        self.gagShopPurchase = None
        self.gagShopDoneEvent = 'adminBookGagShopDone'
        self.gagShopPlace = None
        self.selectedGagTrack = 0
        self.selectedGagLevel = 1
        self.selectedSuitIndex = 0
        self.selectedSuitLevel = 1
        self.suitMenuItems = []
        self.suitIndexes = []
        self.suitLevelMenu = None
        self.selectedCogIndex = 0
        self.selectedDistrictTarget = 'current'
        self.selectedDistrictTargets = []
        self.districtTargetLabels = []
        self.trackMenuItems = []
        self.levelMenuItems = []
        self.cogMenuItems = []
        self.districtMenuItems = []
        self.districtTargets = []
        self.districtTargetNames = {}
        self.cogTypes = []

    def load(self):
        ShtikerPage.ShtikerPage.load(self)
        self.title = DirectLabel(parent=self, relief=None, text=TTLocalizer.AdminPageTitle,
                                 text_scale=0.085, pos=(0, 0, 0.64))
        self.widgets.append(self.title)

        guiButton = loader.loadModel('phase_3/models/gui/quit_button')
        self.buttonImage = (guiButton.find('**/QuitBtn_UP'),
                            guiButton.find('**/QuitBtn_DN'),
                            guiButton.find('**/QuitBtn_RLVR'))

        self.__buildMenuData()
        self.__buildTabButtons()
        self.__buildTabFrames()
        self.__selectTab(self.currentTab)

        self.statusLabel = DirectLabel(parent=self, relief=None, text='',
                                       text_scale=0.032, text_align=TextNode.ACenter,
                                       text_fg=(0.12, 0.12, 0.12, 1), text_wordwrap=35,
                                       pos=(0, 0, -0.665), textMayChange=1)
        self.widgets.append(self.statusLabel)
        guiButton.removeNode()

    def unload(self):
        self.__cleanupGagShop()
        taskMgr.remove('admin-gag-shop-start')
        for menu in self.optionMenus:
            menu.destroy()
        for button in self.buttons:
            button.destroy()
        for widget in self.widgets:
            widget.destroy()
        self.optionMenus = []
        self.buttons = []
        self.widgets = []
        self.tabFrames = {}
        self.tabButtons = {}
        self.laffEntry = None
        self.gagLimitEntry = None
        self.invasionCountEntry = None
        self.invasionMinutesEntry = None
        self.multiplierEventEntry = None
        self.multiplierMinutesEntry = None
        self.multiplierEventMenu = None
        self.districtTargetLabels = []
        self.suitLevelMenu = None
        self.buildParent = None
        ShtikerPage.ShtikerPage.unload(self)

    def enter(self):
        if self.laffEntry:
            hp = getattr(base.localAvatar, 'maxHp', None) or base.localAvatar.getMaxHp()
            self.laffEntry.enterText(str(hp))
        if self.gagLimitEntry:
            self.gagLimitEntry.enterText(str(base.localAvatar.getMaxCarry()))
        self.__setStatus('')
        ShtikerPage.ShtikerPage.enter(self)

    def exit(self):
        for entry in (self.laffEntry, self.gagLimitEntry, self.invasionCountEntry,
                      self.invasionMinutesEntry, self.multiplierEventEntry,
                      self.multiplierMinutesEntry):
            if entry:
                entry['focus'] = 0
        ShtikerPage.ShtikerPage.exit(self)

    def __buildTabButtons(self):
        startX = -0.78
        step = 0.26
        for index, (tabKey, tabName) in enumerate(self.TabOrder):
            button = DirectButton(parent=self, relief=None, image=self.buttonImage,
                                  image_scale=(0.62, 1, 0.28), text=tabName,
                                  text_scale=0.025, text_pos=(0, -0.010),
                                  text_fg=(0.05, 0.05, 0.05, 1), textMayChange=1,
                                  pos=(startX + (index * step), 0, 0.535), scale=0.68,
                                  command=self.__selectTab, extraArgs=[tabKey])
            self.buttons.append(button)
            self.tabButtons[tabKey] = button

    def __buildTabFrames(self):
        for tabKey, tabName in self.TabOrder:
            frame = DirectFrame(parent=self, relief=None, frameColor=(1, 1, 1, 0),
                                frameSize=(-0.94, 0.88, -0.63, 0.47), pos=(0, 0, 0))
            frame.hide()
            self.widgets.append(frame)
            self.tabFrames[tabKey] = frame

        self.buildParent = self.tabFrames.get('player')
        self.__buildPlayerTab()
        self.buildParent = self.tabFrames.get('gags')
        self.__buildGagsTab()
        self.buildParent = self.tabFrames.get('spawns')
        self.__buildCogSpawnsTab()
        self.buildParent = self.tabFrames.get('invasions')
        self.__buildInvasionsTab()
        self.buildParent = self.tabFrames.get('events')
        self.__buildEventsTab()
        self.buildParent = self.tabFrames.get('districts')
        self.__buildDistrictsTab()
        self.buildParent = self.tabFrames.get('testing')
        self.__buildTestingTab()
        self.buildParent = None

    def __selectTab(self, tabKey):
        if tabKey not in self.tabFrames:
            tabKey = 'player'
        self.currentTab = tabKey
        for key, frame in list(self.tabFrames.items()):
            if key == tabKey:
                frame.show()
            else:
                frame.hide()
        for key, button in list(self.tabButtons.items()):
            if key == tabKey:
                button['text_fg'] = (0.62, 0.17, 0.04, 1)
            else:
                button['text_fg'] = (0.05, 0.05, 0.05, 1)

    def __buildPlayerTab(self):
        self.__makePanel((-0.86, -0.10, 0.08, 0.43))
        self.__makePanel((-0.86, -0.10, -0.22, 0.01))
        self.__makePanel((-0.02, 0.78, -0.22, 0.43))
        self.__makePanel((-0.86, 0.78, -0.59, -0.30))

        self.__makeLabel('Player Tools', (-0.48, 0, 0.38), 0.050)
        self.__makeButton('Fill Jellybean Jar', (-0.48, 0, 0.285), 'fill-beans', 0,
                          imageScale=(0.95, 1, 0.45), textScale=0.034, buttonScale=0.68)
        self.__makeButton('Discover All Maps', (-0.48, 0, 0.200), 'unlock-maps', 0,
                          imageScale=(0.95, 1, 0.45), textScale=0.031, buttonScale=0.68)

        self.__makeLabel('Task Slots', (-0.48, 0, -0.045), 0.043)
        # Six slots are too wide for one row inside this panel, so they wrap
        # into two rows of three.
        for slot in range(1, ToontownGlobals.MaxQuestCarryLimit + 1):
            row, column = divmod(slot - 1, 3)
            self.__makeButton(str(slot), (-0.64 + column * 0.16, 0, -0.105 - row * 0.07),
                              'task-slots', slot, imageScale=(0.43, 1, 0.40),
                              textScale=0.043, buttonScale=0.66)

        self.__makeLabel('Toon Stats', (0.38, 0, 0.38), 0.050)
        self.__makeLabel('Laff', (0.08, 0, 0.235), 0.034, align=TextNode.ARight)
        self.laffEntry = DirectEntry(parent=self.__parent(), relief=DGG.SUNKEN, scale=0.045,
                                     pos=(0.16, 0, 0.220), frameColor=(0.9, 0.9, 0.65, 1),
                                     borderWidth=(0.08, 0.08), numLines=1, width=3.3,
                                     text_align=TextNode.ALeft, cursorKeys=1,
                                     command=self.__setLaffFromEntry)
        self.widgets.append(self.laffEntry)
        self.__makeButton('Set', (0.39, 0, 0.220), None, 0, command=self.__setLaffFromEntry,
                          imageScale=(0.48, 1, 0.38), textScale=0.034, buttonScale=0.68)
        self.__makeButton('125', (0.57, 0, 0.220), None, 0, command=self.__setMaxLaff,
                          imageScale=(0.48, 1, 0.38), textScale=0.034, buttonScale=0.68)

        self.__makeLabel('Suit Disguise', (0.38, 0, 0.055), 0.043)
        self.__makeLabel('Suit', (0.08, 0, -0.035), 0.031, align=TextNode.ARight)
        self.suitMenu = self.__makeOptionMenu(self.suitMenuItems, (0.14, 0, -0.030),
                                              self.__selectSuit, scale=0.033,
                                              textScale=0.64, width=0.48)
        self.suitLevelMenu = self.__makeOptionMenu(self.__getSuitLevelItems(self.selectedSuitIndex),
                                                   (0.55, 0, -0.030), self.__selectSuitLevel,
                                                   scale=0.033, textScale=0.64, width=0.20)
        self.__makeButton('Apply', (0.71, 0, -0.030), None, 0, command=self.__applySuitUnlock,
                          imageScale=(0.47, 1, 0.35), textScale=0.028, buttonScale=0.64)
        self.__selectSuit(self.suitMenuItems[0] if self.suitMenuItems else None)

        self.__makeLabel('This tab is for toon/account-side changes. Server roles can allow Player without allowing Gags, Events, or Districts.',
                         (-0.04, 0, -0.435), 0.031)

    def __buildGagsTab(self):
        self.__makePanel((-0.86, -0.10, 0.07, 0.43))
        self.__makePanel((-0.86, -0.10, -0.23, 0.00))
        self.__makePanel((-0.02, 0.78, -0.23, 0.43))
        self.__makePanel((-0.86, 0.78, -0.59, -0.32))

        self.__makeLabel('Gag Inventory', (-0.48, 0, 0.38), 0.050)
        self.__makeButton('Gag Shop', (-0.48, 0, 0.295), None, 0,
                          command=self.__openGagShop,
                          imageScale=(0.95, 1, 0.45), textScale=0.036, buttonScale=0.68)
        self.__makeButton('Restock All', (-0.48, 0, 0.215), 'restock-gags', 0,
                          imageScale=(0.95, 1, 0.45), textScale=0.035, buttonScale=0.68)
        self.__makeButton('Refill Top Gags', (-0.48, 0, 0.135), 'refill-top-gags', 0,
                          imageScale=(0.95, 1, 0.45), textScale=0.034, buttonScale=0.68)

        self.__makeLabel('Gag Limit', (-0.76, 0, -0.085), 0.032, align=TextNode.ARight)
        self.gagLimitEntry = DirectEntry(parent=self.__parent(), relief=DGG.SUNKEN, scale=0.045,
                                         pos=(-0.68, 0, -0.100), frameColor=(0.9, 0.9, 0.65, 1),
                                         borderWidth=(0.08, 0.08), numLines=1, width=3.3,
                                         text_align=TextNode.ALeft, cursorKeys=1,
                                         command=self.__setGagLimitFromEntry)
        self.widgets.append(self.gagLimitEntry)
        self.__makeButton('Set', (-0.45, 0, -0.100), None, 0, command=self.__setGagLimitFromEntry,
                          imageScale=(0.48, 1, 0.38), textScale=0.033, buttonScale=0.68)
        self.__makeButton(str(ToontownGlobals.MaxCarryLimit), (-0.31, 0, -0.100), None, 0,
                          command=self.__setDefaultGagLimit,
                          imageScale=(0.43, 1, 0.38), textScale=0.031, buttonScale=0.66)
        self.__makeButton(str(self.MaxAdminGagLimit), (-0.18, 0, -0.100), None, 0,
                          command=self.__setMaxGagLimit,
                          imageScale=(0.43, 1, 0.38), textScale=0.031, buttonScale=0.66)

        self.__makeLabel('Gag Unlocks', (0.38, 0, 0.38), 0.050)
        self.__makeLabel('Track', (0.08, 0, 0.265), 0.032, align=TextNode.ARight)
        self.gagTrackMenu = self.__makeOptionMenu(self.trackMenuItems, (0.14, 0, 0.270),
                                                  self.__selectGagTrack, scale=0.037,
                                                  textScale=0.70, width=0.30)
        self.__makeLabel('Level', (0.47, 0, 0.265), 0.032, align=TextNode.ARight)
        self.gagLevelMenu = self.__makeOptionMenu(self.levelMenuItems, (0.53, 0, 0.270),
                                                  self.__selectGagLevel, scale=0.037,
                                                  textScale=0.70, width=0.23)
        self.__makeButton('Set Track Level', (0.38, 0, 0.165), None, 0,
                          command=self.__applyGagUnlock,
                          imageScale=(0.82, 1, 0.40), textScale=0.030, buttonScale=0.68)
        self.__makeButton('Reset Track', (0.21, 0, 0.055), None, 0,
                          command=self.__resetSelectedGagTrack,
                          imageScale=(0.62, 1, 0.36), textScale=0.027, buttonScale=0.64)
        self.__makeButton('Unlock All', (0.42, 0, 0.055), 'unlock-all-gags', 0,
                          imageScale=(0.62, 1, 0.36), textScale=0.027, buttonScale=0.64)
        self.__makeButton('Reset All', (0.63, 0, 0.055), 'reset-all-gags', 0,
                          imageScale=(0.62, 1, 0.36), textScale=0.027, buttonScale=0.64)

        self.__makeLabel('Gag permissions are separate from Player permissions, so helpers can restock/test gags without getting event or district controls.',
                         (-0.04, 0, -0.445), 0.031)

    def __buildCogSpawnsTab(self):
        self.__makePanel((-0.86, 0.78, -0.59, 0.43))
        self.__makeLabel('Cog Spawns', (-0.04, 0, 0.35), 0.055)
        self.__makeLabel('Reserved for the live street-spawn editor/config upgrade. The tab is already split out so Cog Spawn permissions can be added without reshuffling the book again.',
                         (-0.04, 0, 0.17), 0.035)
        self.__makeLabel('Suggested next actions for this tab: street cog mix, V2.0 chance, V2.0 cap, special V2-only cogs, and per-street invasion V2 chance.',
                         (-0.04, 0, -0.02), 0.032)

    def __buildInvasionsTab(self):
        self.__makePanel((-0.86, 0.78, -0.59, 0.43))
        self.__makeLabel('Cog Invasions', (-0.04, 0, 0.36), 0.053)
        self.__makeLabel('Cog', (-0.72, 0, 0.235), 0.031, align=TextNode.ARight)
        self.cogMenu = self.__makeOptionMenu(self.cogMenuItems, (-0.66, 0, 0.240),
                                             self.__selectCog, scale=0.035,
                                             textScale=0.64, width=0.52)
        self.__makeLabel('Count', (-0.72, 0, 0.090), 0.030, align=TextNode.ARight)
        self.invasionCountEntry = DirectEntry(parent=self.__parent(), relief=DGG.SUNKEN, scale=0.042,
                                              pos=(-0.66, 0, 0.077), frameColor=(0.9, 0.9, 0.65, 1),
                                              borderWidth=(0.08, 0.08), numLines=1, width=4.0,
                                              text_align=TextNode.ALeft, cursorKeys=1,
                                              initialText='1000', command=self.__applyInvasion)
        self.widgets.append(self.invasionCountEntry)
        self.__makeLabel('Minutes', (-0.22, 0, 0.090), 0.030, align=TextNode.ARight)
        self.invasionMinutesEntry = DirectEntry(parent=self.__parent(), relief=DGG.SUNKEN, scale=0.042,
                                                pos=(-0.14, 0, 0.077), frameColor=(0.9, 0.9, 0.65, 1),
                                                borderWidth=(0.08, 0.08), numLines=1, width=3.5,
                                                text_align=TextNode.ALeft, cursorKeys=1,
                                                initialText='60', command=self.__applyInvasion)
        self.widgets.append(self.invasionMinutesEntry)
        label = DirectLabel(parent=self.__parent(), relief=None, text='Targets: This District',
                            text_scale=0.031, text_align=TextNode.ACenter,
                            text_fg=(0.12, 0.12, 0.12, 1), text_wordwrap=34,
                            pos=(-0.04, 0, -0.075), textMayChange=1)
        self.widgets.append(label)
        self.districtTargetLabels.append(label)
        self.__makeButton('Start Invasion', (-0.04, 0, -0.210), None, 0,
                          command=self.__applyInvasion,
                          imageScale=(0.92, 1, 0.42), textScale=0.034, buttonScale=0.70)
        self.__makeLabel('Use the Districts tab to choose This District, All Districts, or a custom set of districts before pressing Start.',
                         (-0.04, 0, -0.400), 0.032)

    def __buildEventsTab(self):
        self.__makePanel((-0.86, 0.78, -0.59, 0.43))
        self.__makeLabel('Multiplier Events', (-0.04, 0, 0.36), 0.053)
        self.__makeLabel('Type', (-0.70, 0, 0.230), 0.030, align=TextNode.ARight)
        self.multiplierEventMenu = self.__makeOptionMenu(self.multiplierEventMenuItems, (-0.64, 0, 0.235),
                                                         self.__selectMultiplierEventType, scale=0.035,
                                                         textScale=0.66, width=0.32)
        self.__makeLabel('Multiplier', (-0.19, 0, 0.230), 0.030, align=TextNode.ARight)
        self.multiplierEventEntry = DirectEntry(parent=self.__parent(), relief=DGG.SUNKEN, scale=0.042,
                                                pos=(-0.09, 0, 0.218), frameColor=(0.9, 0.9, 0.65, 1),
                                                borderWidth=(0.08, 0.08), numLines=1, width=2.1,
                                                text_align=TextNode.ALeft, cursorKeys=1,
                                                initialText='2', command=self.__startMultiplierEvent)
        self.widgets.append(self.multiplierEventEntry)
        self.__makeLabel('Minutes', (0.29, 0, 0.230), 0.030, align=TextNode.ARight)
        self.multiplierMinutesEntry = DirectEntry(parent=self.__parent(), relief=DGG.SUNKEN, scale=0.042,
                                                  pos=(0.37, 0, 0.218), frameColor=(0.9, 0.9, 0.65, 1),
                                                  borderWidth=(0.08, 0.08), numLines=1, width=2.5,
                                                  text_align=TextNode.ALeft, cursorKeys=1,
                                                  initialText='60', command=self.__startMultiplierEvent)
        self.widgets.append(self.multiplierMinutesEntry)
        self.__makeButton('Start', (-0.35, 0, 0.055), None, 0, command=self.__startMultiplierEvent,
                          imageScale=(0.55, 1, 0.36), textScale=0.029, buttonScale=0.66)
        self.__makeButton('Stop Selected', (-0.10, 0, 0.055), None, 0, command=self.__stopMultiplierEvent,
                          imageScale=(0.72, 1, 0.36), textScale=0.027, buttonScale=0.66)
        self.__makeButton('Stop All', (0.16, 0, 0.055), None, 0, command=self.__stopAllMultiplierEvents,
                          imageScale=(0.62, 1, 0.36), textScale=0.027, buttonScale=0.66)
        self.__makeButton('Status', (0.39, 0, 0.055), 'multiplier-event-status', 0,
                          imageScale=(0.55, 1, 0.36), textScale=0.027, buttonScale=0.66)
        self.__makeLabel('Events are protected by the Events role, so you can let a staff member run jellybean/gag events without giving them Player or Gag controls.',
                         (-0.04, 0, -0.245), 0.032)

    def __buildDistrictsTab(self):
        self.__makePanel((-0.86, 0.78, -0.59, 0.43))
        self.__makeLabel('District Targeting', (-0.04, 0, 0.36), 0.053)
        self.__makeLabel('District', (-0.73, 0, 0.210), 0.031, align=TextNode.ARight)
        self.districtMenu = self.__makeOptionMenu(self.districtMenuItems, (-0.66, 0, 0.215),
                                                  self.__selectDistrictTarget, scale=0.035,
                                                  textScale=0.62, width=0.52)
        self.__makeButton('Add Target', (-0.09, 0, 0.215), None, 0, command=self.__addDistrictTarget,
                          imageScale=(0.60, 1, 0.34), textScale=0.026, buttonScale=0.64)
        self.__makeButton('Clear', (0.15, 0, 0.215), None, 0, command=self.__clearDistrictTargets,
                          imageScale=(0.48, 1, 0.34), textScale=0.026, buttonScale=0.64)
        label = DirectLabel(parent=self.__parent(), relief=None, text='Targets: This District',
                            text_scale=0.034, text_align=TextNode.ACenter,
                            text_fg=(0.12, 0.12, 0.12, 1), text_wordwrap=34,
                            pos=(-0.04, 0, 0.035), textMayChange=1)
        self.widgets.append(label)
        self.districtTargetLabels.append(label)
        self.__makeLabel('Cross-district invasion orders require both Invasions and Districts permissions on the server.',
                         (-0.04, 0, -0.185), 0.034)
        self.__makeLabel('Tip: choose All Districts once, or add several individual districts to build a custom target list.',
                         (-0.04, 0, -0.315), 0.031)

    def __buildTestingTab(self):
        self.__makePanel((-0.86, 0.78, -0.59, 0.43))
        self.__makeLabel('Testing / Safety', (-0.04, 0, 0.36), 0.053)
        self.__makeLabel('The server now checks admin_book_roles.json before every Admin Book action and writes each accepted or rejected request to logs/admin_book_actions.log.',
                         (-0.04, 0, 0.135), 0.034)
        self.__makeLabel('Unknown future actions fall under the Testing permission until they are assigned to a safer category.',
                         (-0.04, 0, -0.075), 0.032)

    def __buildMenuData(self):
        self.trackMenuItems = []
        for track in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
            self.trackMenuItems.append(ToontownBattleGlobals.Tracks[track].capitalize())
        self.levelMenuItems = ['Locked']
        maxLevels = max([len(levels) for levels in ToontownBattleGlobals.Levels[:ToontownBattleGlobals.NUM_GAG_TRACKS]])
        for level in range(1, maxLevels + 1):
            self.levelMenuItems.append('Level %s' % level)
        self.suitMenuItems = []
        self.suitIndexes = []
        maxSuits = SuitDNA.suitsPerDept * len(SuitDNA.suitDepts)
        for suitIndex in range(min(maxSuits, len(SuitDNA.suitHeadTypes))):
            cogType = SuitDNA.suitHeadTypes[suitIndex]
            if cogType not in SuitBattleGlobals.SuitAttributes:
                continue
            deptName = SuitDNA.suitDeptFullnames[SuitDNA.suitDepts[suitIndex // SuitDNA.suitsPerDept]]
            self.suitIndexes.append(suitIndex)
            self.suitMenuItems.append('%s (%s)' % (SuitBattleGlobals.SuitAttributes[cogType]['name'], deptName))
        if not self.suitMenuItems:
            self.suitIndexes = [0]
            self.suitMenuItems = ['Flunky (Bossbot)']
        self.cogTypes = []
        self.cogMenuItems = []
        for cogType in SuitDNA.suitHeadTypes:
            if cogType not in SuitBattleGlobals.SuitAttributes:
                continue
            self.cogTypes.append(cogType)
            self.cogMenuItems.append(SuitBattleGlobals.SuitAttributes[cogType]['name'])
        if not self.cogMenuItems:
            self.cogTypes = ['cc']
            self.cogMenuItems = ['Cold Caller']
        self.__buildDistrictMenuData()

    def __buildDistrictMenuData(self):
        self.districtMenuItems = ['This District', 'All Districts']
        self.districtTargets = ['current', 'all']
        self.districtTargetNames = {'current': 'This District', 'all': 'All Districts'}
        districtMap = getattr(base.cr, 'activeDistrictMap', {})
        currentDistrict = getattr(base.cr, 'distributedDistrict', None)
        currentDistrictId = getattr(currentDistrict, 'doId', None)
        districtRows = []
        for shardId, district in list(districtMap.items()):
            try:
                if hasattr(district, 'getAvailable') and not district.getAvailable():
                    continue
            except Exception:
                pass
            name = getattr(district, 'name', '') or str(shardId)
            label = name
            if currentDistrictId and shardId == currentDistrictId:
                label += ' (Current)'
            districtRows.append((str(label), int(shardId)))
        districtRows.sort(key=lambda row: row[0].lower())
        for label, shardId in districtRows:
            target = str(shardId)
            self.districtMenuItems.append(label)
            self.districtTargets.append(target)
            self.districtTargetNames[target] = label

    def __parent(self):
        return self.buildParent or self

    def __makePanel(self, frameSize):
        frame = DirectFrame(parent=self.__parent(), relief=DGG.RIDGE,
                            frameSize=frameSize,
                            frameColor=(0.96, 0.95, 0.82, 0.35),
                            borderWidth=(0.004, 0.004))
        self.widgets.append(frame)
        return frame

    def __makeLabel(self, text, pos, scale, align=TextNode.ACenter):
        label = DirectLabel(parent=self.__parent(), relief=None, text=text, text_scale=scale,
                            text_align=align, text_fg=(0.15, 0.1, 0.04, 1),
                            text_wordwrap=36, pos=pos)
        self.widgets.append(label)
        return label

    def __makeButton(self, text, pos, action, value, command=None,
                     imageScale=(0.7, 1, 0.6), textScale=0.05, buttonScale=0.8):
        if command is None:
            command = self.__sendAdminBookAction
            extraArgs = [action, value]
        else:
            extraArgs = []
        button = DirectButton(parent=self.__parent(), relief=None, image=self.buttonImage,
                              image_scale=imageScale, text=text,
                              text_scale=textScale, text_pos=(0, -0.018),
                              text_fg=(0.05, 0.05, 0.05, 1), textMayChange=0,
                              pos=pos, scale=buttonScale, command=command,
                              extraArgs=extraArgs)
        self.buttons.append(button)
        return button

    def __makeOptionMenu(self, items, pos, command, scale=0.05, textScale=0.8, width=0.3):
        menu = DirectOptionMenu(parent=self.__parent(), relief=DGG.RAISED, items=items,
                                initialitem=0, scale=scale, pos=pos,
                                text_scale=textScale, text_align=TextNode.ALeft,
                                popupMarker_pos=(width, 0, 0),
                                command=command)
        self.optionMenus.append(menu)
        return menu

    def __setStatus(self, text):
        if hasattr(self, 'statusLabel'):
            self.statusLabel['text'] = text

    def __sendAdminBookAction(self, action, value):
        messenger.send('wakeup')
        magicWordManager = getattr(base.cr, 'magicWordManager', None)
        if not magicWordManager:
            self.__setStatus('Admin manager is not available.')
            return False
        magicWordManager.sendUpdate('requestAdminBookAction', [action, int(value)])
        self.__setStatus('Request sent.')
        return True

    def __setLaffFromEntry(self, *args):
        if not self.laffEntry:
            return
        text = self.laffEntry.get().strip()
        try:
            laff = int(text)
        except Exception:
            self.__setStatus('Enter a laff number.')
            return
        if not 1 <= laff <= self.MaxAdminLaff:
            self.__setStatus('Laff must be 1-%s.' % self.MaxAdminLaff)
            return
        self.__sendAdminBookAction('set-laff', laff)

    def __setMaxLaff(self):
        if self.laffEntry:
            self.laffEntry.enterText(str(self.MaxAdminLaff))
        self.__sendAdminBookAction('set-laff', self.MaxAdminLaff)

    def __setGagLimitFromEntry(self, *args):
        if not self.gagLimitEntry:
            return
        text = self.gagLimitEntry.get().strip()
        try:
            gagLimit = int(text)
        except Exception:
            self.__setStatus('Enter a gag limit number.')
            return
        if not 1 <= gagLimit <= self.MaxAdminGagLimit:
            self.__setStatus('Gag limit must be 1-%s.' % self.MaxAdminGagLimit)
            return
        self.__sendAdminBookAction('set-gag-limit', gagLimit)

    def __setDefaultGagLimit(self):
        if self.gagLimitEntry:
            self.gagLimitEntry.enterText(str(ToontownGlobals.MaxCarryLimit))
        self.__sendAdminBookAction('set-gag-limit', ToontownGlobals.MaxCarryLimit)

    def __setMaxGagLimit(self):
        if self.gagLimitEntry:
            self.gagLimitEntry.enterText(str(self.MaxAdminGagLimit))
        self.__sendAdminBookAction('set-gag-limit', self.MaxAdminGagLimit)

    def __selectGagTrack(self, trackName):
        if trackName in self.trackMenuItems:
            self.selectedGagTrack = self.trackMenuItems.index(trackName)

    def __selectGagLevel(self, levelName):
        if levelName in self.levelMenuItems:
            self.selectedGagLevel = self.levelMenuItems.index(levelName)

    def __applyGagUnlock(self):
        encoded = int(self.selectedGagTrack) * 100 + int(self.selectedGagLevel)
        self.__sendAdminBookAction('set-gag-level', encoded)

    def __resetSelectedGagTrack(self):
        self.__sendAdminBookAction('reset-gag', int(self.selectedGagTrack))

    def __getSuitLevelRange(self, suitIndex):
        try:
            cogType = SuitDNA.suitHeadTypes[suitIndex]
            baseLevel = SuitBattleGlobals.SuitAttributes[cogType]['level']
        except Exception:
            baseLevel = 0
        lastCog = suitIndex % SuitDNA.suitsPerDept >= SuitDNA.suitsPerDept - 1
        if lastCog:
            maxLevel = ToontownGlobals.MaxCogSuitLevel
        else:
            maxLevel = baseLevel + 4
        return baseLevel + 1, maxLevel + 1

    def __getSuitLevelItems(self, suitIndex):
        minLevel, maxLevel = self.__getSuitLevelRange(suitIndex)
        return ['Level %s' % level for level in range(minLevel, maxLevel + 1)]

    def __selectSuit(self, suitName):
        if suitName in self.suitMenuItems:
            self.selectedSuitIndex = self.suitIndexes[self.suitMenuItems.index(suitName)]
        if self.suitLevelMenu:
            items = self.__getSuitLevelItems(self.selectedSuitIndex)
            self.suitLevelMenu['items'] = items
            self.suitLevelMenu.set(len(items) - 1, fCommand=0)
            self.__selectSuitLevel(items[-1])

    def __selectSuitLevel(self, levelName):
        try:
            self.selectedSuitLevel = int(str(levelName).split()[-1])
        except Exception:
            self.selectedSuitLevel = self.__getSuitLevelRange(self.selectedSuitIndex)[0]

    def __applySuitUnlock(self):
        minLevel, maxLevel = self.__getSuitLevelRange(self.selectedSuitIndex)
        level = min(max(int(self.selectedSuitLevel), minLevel), maxLevel)
        action = 'set-suit|%s|%s' % (int(self.selectedSuitIndex), level)
        self.__sendAdminBookAction(action, 0)

    def __selectCog(self, cogName):
        if cogName in self.cogMenuItems:
            self.selectedCogIndex = self.cogMenuItems.index(cogName)

    def __selectDistrictTarget(self, districtName):
        if districtName in self.districtMenuItems:
            index = self.districtMenuItems.index(districtName)
            if 0 <= index < len(self.districtTargets):
                self.selectedDistrictTarget = self.districtTargets[index]
                if self.selectedDistrictTarget == 'all':
                    self.selectedDistrictTargets = ['all']
                elif self.selectedDistrictTargets == ['all']:
                    self.selectedDistrictTargets = []
                self.__updateDistrictTargetLabels()

    def __getCurrentDistrictTarget(self):
        currentDistrict = getattr(base.cr, 'distributedDistrict', None)
        currentDistrictId = getattr(currentDistrict, 'doId', None)
        if not currentDistrictId:
            currentDistrictId = getattr(base.localAvatar, 'defaultShard', None)
        if currentDistrictId:
            currentDistrictId = str(int(currentDistrictId))
            self.districtTargetNames[currentDistrictId] = 'This District'
            return currentDistrictId
        return 'current'

    def __addDistrictTarget(self):
        target = str(self.selectedDistrictTarget or 'current')
        if target == 'current':
            target = self.__getCurrentDistrictTarget()
        if target == 'all':
            self.selectedDistrictTargets = ['all']
        else:
            if 'all' in self.selectedDistrictTargets:
                self.selectedDistrictTargets = []
            if target not in self.selectedDistrictTargets:
                self.selectedDistrictTargets.append(target)
        self.__updateDistrictTargetLabels()

    def __clearDistrictTargets(self):
        self.selectedDistrictTargets = []
        self.selectedDistrictTarget = 'current'
        self.__updateDistrictTargetLabels()

    def __getSelectedDistrictTargetPayload(self):
        if self.selectedDistrictTargets:
            if 'all' in self.selectedDistrictTargets:
                return 'all'
            return ','.join([str(target).replace('|', '') for target in self.selectedDistrictTargets])
        return str(self.selectedDistrictTarget or 'current').replace('|', '')

    def __getDistrictTargetText(self):
        if self.selectedDistrictTargets:
            if 'all' in self.selectedDistrictTargets:
                names = ['All Districts']
            else:
                names = [self.districtTargetNames.get(target, str(target)) for target in self.selectedDistrictTargets]
        else:
            names = [self.districtTargetNames.get(self.selectedDistrictTarget, 'This District')]
        text = ', '.join(names)
        if len(text) > 56:
            text = text[:53] + '...'
        return 'Targets: ' + text

    def __updateDistrictTargetLabels(self):
        text = self.__getDistrictTargetText()
        for label in self.districtTargetLabels:
            if label:
                label['text'] = text

    def __getEntryInt(self, entry, label, minimum, maximum):
        if not entry:
            raise ValueError('%s is missing.' % label)
        text = entry.get().strip()
        try:
            value = int(text)
        except Exception:
            raise ValueError('Enter a number for %s.' % label)
        if not minimum <= value <= maximum:
            raise ValueError('%s must be %s-%s.' % (label, minimum, maximum))
        return value

    def __selectMultiplierEventType(self, eventTypeName):
        if eventTypeName in self.multiplierEventMenuItems:
            index = self.multiplierEventMenuItems.index(eventTypeName)
            if 0 <= index < len(self.multiplierEventTypes):
                self.selectedMultiplierEventType = self.multiplierEventTypes[index]

    def __startMultiplierEvent(self, *args):
        try:
            multiplier = self.__getEntryInt(self.multiplierEventEntry, 'Event Multiplier', 2, 99)
            minutes = self.__getEntryInt(self.multiplierMinutesEntry, 'Event Minutes', 1, 10080)
        except ValueError as error:
            self.__setStatus(str(error))
            return
        eventType = str(self.selectedMultiplierEventType or 'jellybean').replace('|', '')
        action = 'start-multiplier-event|%s|%s|%s' % (eventType, multiplier, minutes)
        self.__sendAdminBookAction(action, 0)
        self.__setStatus('Starting %sx %s event for %s minutes.' % (multiplier, self.__getMultiplierEventDisplayName(eventType), minutes))

    def __stopMultiplierEvent(self):
        eventType = str(self.selectedMultiplierEventType or 'jellybean').replace('|', '')
        action = 'stop-multiplier-event|%s' % eventType
        self.__sendAdminBookAction(action, 0)
        self.__setStatus('Stopping %s event.' % self.__getMultiplierEventDisplayName(eventType))

    def __stopAllMultiplierEvents(self):
        self.__sendAdminBookAction('stop-multiplier-event|all', 0)
        self.__setStatus('Stopping all multiplier events.')

    def __getMultiplierEventDisplayName(self, eventType):
        if eventType == 'gag':
            return 'Gag XP'
        return 'Jellybean'

    def __applyInvasion(self, *args):
        try:
            count = self.__getEntryInt(self.invasionCountEntry, 'How Many', 1, 9999)
            minutes = self.__getEntryInt(self.invasionMinutesEntry, 'Minutes', 1, 999)
        except ValueError as error:
            self.__setStatus(str(error))
            return
        target = self.__getSelectedDistrictTargetPayload()
        action = 'start-invasion|%s|%s|%s|%s' % (int(self.selectedCogIndex), count, minutes, target)
        self.__sendAdminBookAction(action, 0)

    def __openGagShop(self):
        if self.gagShopPurchase:
            self.__setStatus('Gag shop is already open.')
            return
        self.__setStatus('Opening gag shop...')
        taskMgr.remove('admin-gag-shop-start')
        try:
            if self.book:
                self.book.closeBook()
        except Exception:
            self.notify.warning('Could not close sticker book before opening gag shop.')
        taskMgr.doMethodLater(0.1, self.__startGagShopTask, 'admin-gag-shop-start')

    def __startGagShopTask(self, task):
        self.__startGagShop()
        return Task.done

    def __startGagShop(self):
        if self.gagShopPurchase:
            return
        place = None
        try:
            place = base.cr.playGame.getPlace()
            if place and hasattr(place, 'fsm'):
                place.fsm.request('purchase')
                self.gagShopPlace = place
        except Exception:
            self.gagShopPlace = None
        self.acceptOnce(self.gagShopDoneEvent, self.__handleGagShopDone)
        self.accept('admin-gag-shop-bought-gag', self.__handleGagShopBoughtGag)
        self.accept('inventory-deletion', self.__handleGagShopDeletedGag)
        self.gagShopPurchase = AdminBookClerkPurchase(base.localAvatar, self.AdminShopDuration, self.gagShopDoneEvent)
        self.gagShopPurchase.load()
        self.gagShopPurchase.enter()

    def __handleGagShopBoughtGag(self, track, level):
        encoded = int(track) * 100 + int(level)
        self.__sendAdminBookAction('buy-gag', encoded)

    def __handleGagShopDeletedGag(self, track, level):
        encoded = int(track) * 100 + int(level)
        self.__sendAdminBookAction('delete-gag', encoded)

    def __handleGagShopDone(self):
        self.__sendAdminBookAction('gag-shop-sync', 0)
        self.__cleanupGagShop()
        self.__setStatus('Gag shop closed.')

    def __cleanupGagShop(self):
        self.ignore(self.gagShopDoneEvent)
        self.ignore('admin-gag-shop-bought-gag')
        self.ignore('inventory-deletion')
        if self.gagShopPurchase:
            try:
                self.gagShopPurchase.exit()
            except Exception:
                pass
            try:
                self.gagShopPurchase.unload()
            except Exception:
                pass
            self.gagShopPurchase = None
        if self.gagShopPlace:
            try:
                if hasattr(self.gagShopPlace, 'fsm') and self.gagShopPlace.fsm.getCurrentState().getName() == 'purchase':
                    self.gagShopPlace.fsm.request('walk')
            except Exception:
                pass
            self.gagShopPlace = None
