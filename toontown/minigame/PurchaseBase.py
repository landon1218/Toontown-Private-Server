from toontown.toonbase.ToontownBattleGlobals import *
from toontown.toonbase import ToontownGlobals
from direct.fsm import StateData
from toontown.shtiker.PurchaseManagerConstants import *
from direct.gui.DirectGui import *
from panda3d.core import *
from direct.task import Task
from direct.fsm import State
from direct.fsm import ClassicFSM, State
from toontown.toonbase import TTLocalizer
from toontown.toontowngui.TeaserPanel import TeaserPanel

class PurchaseBase(StateData.StateData):
    activateMode = 'purchase'
    UsualSettingsName = 'gag-usual-templates'
    # The admin book's shop (AdminPage.AdminBookClerkPurchase) buys through its
    # own path, so it does not get the usual buttons.
    UsualButtonModes = ('purchase', 'storePurchase')

    # Both purchase screens sit on the same widened gag panel
    # (InventoryNew.StorePurchase*), so the jar, the status line and the two
    # usual buttons are placed from one set of numbers here and the subclasses
    # only add their own buttons.  The jar drops into the recessed niche in the
    # panel's left tab with the usual buttons stacked below it, clear of the
    # trashcan InventoryNew parents at the foot of the same tab; the status line
    # is centred over the gag grid.
    #
    # The jar's image scale is per-axis on purpose.  aspect2d is pinned to 4:3
    # in etc/Configrc.prc while the window is wider than that, so art is
    # stretched sideways by ~1.333; narrowing the jar by that factor renders it
    # at its true proportions instead of bloated.  JarScale then sizes the whole
    # label -- jar and bean count together -- to the niche, which is 0.28 wide
    # and, unlike the tab it sits in, is centred at -1.08 rather than -1.1133.
    JarPos = (-1.08, 0.0, 0.2)
    JarScale = 0.75
    JarImageScale = (0.86, 1, 1)
    StatusLabelPos = (-0.02, 0, 0.6929)
    SaveUsualButtonPos = (-1.08, 0, -0.13)
    BuyUsualButtonPos = (-1.08, 0, -0.28)
    UsualButtonImageScale = (0.56, 1, 0.72)
    UsualButtonTextScale = 0.038

    def __init__(self, toon, doneEvent):
        StateData.StateData.__init__(self, doneEvent)
        self.toon = toon
        self.fsm = ClassicFSM.ClassicFSM('Purchase', [State.State('purchase', self.enterPurchase, self.exitPurchase, ['done']), State.State('done', self.enterDone, self.exitDone, ['purchase'])], 'done', 'done')
        self.fsm.enterInitialState()

    def load(self, purchaseModels = None):
        if purchaseModels == None:
            purchaseModels = loader.loadModel('phase_4/models/gui/purchase_gui')
        self.music = base.loader.loadMusic('phase_4/audio/bgm/FF_safezone.ogg')
        self.jarImage = self.prepareGuiImage(purchaseModels.find('**/Jar'))
        self.jarImage.reparentTo(hidden)
        self.frame = DirectFrame(relief=None)
        self.frame.hide()
        self.title = DirectLabel(parent=self.frame, relief=None, pos=(0.0, 0.0, 0.83), scale=1.2, image=self.prepareGuiImage(purchaseModels.find('**/Goofys_Sign')), text=TTLocalizer.GagShopName, text_fg=(0.6, 0.2, 0, 1), text_scale=0.09, text_wordwrap=10, text_pos=(0, 0.025, 0), text_font=ToontownGlobals.getSignFont())
        self.pointDisplay = DirectLabel(parent=self.frame, relief=None, pos=self.JarPos, text=str(self.toon.getMoney()), text_scale=0.2, text_fg=(0.95, 0.95, 0, 1), text_shadow=(0, 0, 0, 1), text_pos=(0, -0.1, 0), image=self.jarImage, image_scale=self.JarImageScale, text_font=ToontownGlobals.getSignFont())
        self.pointDisplay.setScale(self.JarScale)
        self.statusLabel = DirectLabel(parent=self.frame, relief=None, pos=self.StatusLabelPos, text=TTLocalizer.GagShopYouHave % self.toon.getMoney(), text_scale=TTLocalizer.PBstatusLabel, text_fg=(0.05, 0.14, 0.4, 1))
        if self.toon.getMoney() == 1:
            self.statusLabel['text'] = TTLocalizer.GagShopYouHaveOne
        self.isBroke = 0
        self._teaserPanel = None
        self.loadUsualButtons(purchaseModels)
        return

    def loadUsualButtons(self, purchaseModels):
        if self.activateMode not in self.UsualButtonModes:
            return
        usualButtonImages = (purchaseModels.find('**/PurchScrn_BTN_UP'),
         purchaseModels.find('**/PurchScrn_BTN_DN'),
         purchaseModels.find('**/PurchScrn_BTN_RLVR'))
        self.saveUsualButton = DirectButton(
            parent=self.frame,
            relief=None,
            pos=self.SaveUsualButtonPos,
            image=usualButtonImages,
            image_scale=self.UsualButtonImageScale,
            image_color=(0.72, 0.95, 1.0, 1.0),
            text=TTLocalizer.GagShopSaveUsual,
            text_fg=(0, 0.1, 0.7, 1),
            text_scale=self.UsualButtonTextScale,
            text_pos=(0, 0.01, 0),
            command=self.__handleSaveUsual)
        self.buyUsualButton = DirectButton(
            parent=self.frame,
            relief=None,
            pos=self.BuyUsualButtonPos,
            image=usualButtonImages,
            image_scale=self.UsualButtonImageScale,
            image_color=(0.72, 1.0, 0.72, 1.0),
            text=TTLocalizer.GagShopBuyUsual,
            text_fg=(0, 0.1, 0.7, 1),
            text_scale=self.UsualButtonTextScale,
            text_pos=(0, 0.01, 0),
            command=self.__handleBuyUsual)
        if self.__loadUsual() is None:
            self.buyUsualButton['state'] = DGG.DISABLED

    def hasUsualButtons(self):
        return hasattr(self, 'saveUsualButton')

    def wantUsualButtons(self):
        # The gag tutorial drives the panel itself, so keep the bulk buttons out
        # of it; subclasses with their own tutorial add to this.
        return not self.toon.inventory.gagTutMode

    def prepareGuiImage(self, image):
        if not image.isEmpty():
            image.setTransparency(TransparencyAttrib.MAlpha, 1)
        return image

    def unload(self):
        if self._teaserPanel:
            self._teaserPanel.destroy()
            self._teaserPanel = None
        self.jarImage.removeNode()
        del self.jarImage
        self.frame.destroy()
        del self.frame
        del self.title
        del self.pointDisplay
        del self.statusLabel
        if self.hasUsualButtons():
            del self.saveUsualButton
            del self.buyUsualButton
        del self.music
        del self.fsm
        return

    def __handleSelection(self, track, level):
        if self.activateMode != 'adminStorePurchase' and gagIsPaidOnly(track, level):
            if not base.cr.isPaid():
                self._teaserPanel = TeaserPanel('restockGags', self._teaserDone)
                return
        self.handlePurchase(track, level)

    def _teaserDone(self):
        self._teaserPanel.destroy()
        self._teaserPanel = None
        return

    def handlePurchase(self, track, level):
        if self.toon.getMoney() <= 0:
            return
        ret = self.toon.inventory.addItem(track, level)
        if ret == -2:
            text = TTLocalizer.GagShopTooManyProps
        elif ret == -1:
            text = TTLocalizer.GagShopTooManyOfThatGag % TTLocalizer.BattleGlobalAvPropStringsPlural[track][level]
        elif ret == 0:
            text = TTLocalizer.GagShopInsufficientSkill
        else:
            text = TTLocalizer.GagShopYouPurchased % TTLocalizer.BattleGlobalAvPropStringsSingular[track][level]
            self.toon.inventory.updateGUI(track, level)
            self.toon.setMoney(self.toon.getMoney() - 1)
            messenger.send('boughtGag')
        self.showStatusText(text)

    def showStatusText(self, text):
        self.statusLabel['text'] = text
        taskMgr.remove('resetStatusText')
        taskMgr.doMethodLater(2.0, self.resetStatusText, 'resetStatusText')

    def resetStatusText(self, task):
        self.statusLabel['text'] = ''
        return Task.done

    def checkForBroke(self):
        money = self.toon.getMoney()
        self.pointDisplay['text'] = str(money)
        if money == 0:
            if not self.isBroke:
                self.toon.inventory.setActivateModeBroke()
                taskMgr.doMethodLater(2.25, self.showBrokeMsg, 'showBrokeMsgTask')
                self.isBroke = 1
        else:
            if self.isBroke:
                self.toon.inventory.setActivateMode(self.activateMode)
                taskMgr.remove('showBrokeMsgTask')
                self.isBroke = 0
            if money == 1:
                self.statusLabel['text'] = TTLocalizer.GagShopYouHaveOne
            else:
                self.statusLabel['text'] = TTLocalizer.GagShopYouHave % money

    def showBrokeMsg(self, task):
        self.statusLabel['text'] = TTLocalizer.GagShopOutOfJellybeans
        return Task.done

    def handleDone(self, playAgain):
        messenger.send(self.doneEvent)

    def enter(self):
        self.fsm.request('purchase')

    def exit(self):
        self.music.stop()
        self.fsm.request('done')

    def getPanelFrame(self):
        # The gag panel the screen's widgets ride on; it only exists once the
        # inventory has been put into this screen's activate mode.
        return self.toon.inventory.purchaseFrame

    def enterPurchase(self):
        self.frame.show()
        if self.activateMode == 'adminStorePurchase':
            self.toon.inventory.enableUberGags(1)
        else:
            self.toon.inventory.enableUberGags(0)
        self.toon.inventory.show()
        self.toon.inventory.reparentTo(self.frame)
        self.toon.inventory.setActivateMode(self.activateMode)
        panelFrame = self.getPanelFrame()
        self.pointDisplay.reparentTo(panelFrame)
        self.statusLabel.reparentTo(panelFrame)
        if self.hasUsualButtons():
            self.saveUsualButton.reparentTo(panelFrame)
            self.buyUsualButton.reparentTo(panelFrame)
            if self.wantUsualButtons():
                self.saveUsualButton.show()
                self.buyUsualButton.show()
            else:
                self.saveUsualButton.hide()
                self.buyUsualButton.hide()
        self.checkForBroke()
        self.acceptOnce('purchaseOver', self.handleDone)
        self.accept('inventory-selection', self.__handleSelection)
        self.accept(self.toon.uniqueName('moneyChange'), self.__moneyChange)

    def exitPurchase(self):
        self.frame.hide()
        self.toon.inventory.enableUberGags(1)
        self.toon.inventory.reparentTo(hidden)
        self.toon.inventory.hide()
        self.pointDisplay.reparentTo(self.frame)
        self.statusLabel.reparentTo(self.frame)
        if self.hasUsualButtons():
            self.saveUsualButton.reparentTo(self.frame)
            self.buyUsualButton.reparentTo(self.frame)
        self.ignore('purchaseOver')
        self.ignore('inventory-selection')
        self.ignore(self.toon.uniqueName('moneyChange'))
        taskMgr.remove('resetStatusText')
        taskMgr.remove('showBrokeMsgTask')

    def __moneyChange(self, money):
        self.checkForBroke()

    def enterDone(self):
        pass

    def exitDone(self):
        pass

    def __getUsualKey(self):
        return str(int(self.toon.doId))

    def __getUsualSettings(self):
        settings = getattr(base, 'settings', None)
        if settings is None:
            return (None, {})
        templates = settings.getSetting(self.UsualSettingsName, {})
        if not isinstance(templates, dict):
            templates = {}
        return (settings, templates)

    def __sanitizeUsual(self, template):
        if not isinstance(template, (list, tuple)):
            return None
        sanitized = []
        for track in range(len(Tracks)):
            if track >= len(template) or not isinstance(template[track], (list, tuple)):
                return None
            row = []
            for level in range(len(Levels[track])):
                try:
                    amount = int(template[track][level])
                except (IndexError, TypeError, ValueError):
                    amount = 0
                if level > LAST_REGULAR_GAG_LEVEL:
                    amount = 0
                amount = max(0, min(amount, self.toon.inventory.getMax(track, level)))
                row.append(amount)
            sanitized.append(row)
        return sanitized

    def __loadUsual(self):
        settings, templates = self.__getUsualSettings()
        if settings is None:
            return None
        return self.__sanitizeUsual(templates.get(self.__getUsualKey()))

    def __handleSaveUsual(self):
        settings, templates = self.__getUsualSettings()
        if settings is None:
            self.showStatusText(TTLocalizer.GagShopUsualSaveFailed)
            return
        template = []
        total = 0
        for track in range(len(Tracks)):
            row = []
            for level in range(len(Levels[track])):
                if level <= LAST_REGULAR_GAG_LEVEL:
                    amount = self.toon.inventory.numItem(track, level)
                else:
                    amount = 0
                row.append(amount)
                total += amount
            template.append(row)
        templates[self.__getUsualKey()] = template
        settings.updateSetting(self.UsualSettingsName, templates)
        try:
            settings.writeSettings()
        except Exception:
            self.notify.warning('Could not save gag usual for Toon %s.' % self.toon.doId)
            self.showStatusText(TTLocalizer.GagShopUsualSaveFailed)
            return
        self.buyUsualButton['state'] = DGG.NORMAL
        self.showStatusText(TTLocalizer.GagShopUsualSaved % total)

    def __countMissingUsual(self, template):
        missing = 0
        for track in range(len(Tracks)):
            for level in range(min(len(Levels[track]), LAST_REGULAR_GAG_LEVEL + 1)):
                missing += max(
                    0, template[track][level] -
                    self.toon.inventory.numItem(track, level))
        return missing

    def __handleBuyUsual(self):
        template = self.__loadUsual()
        if template is None:
            self.buyUsualButton['state'] = DGG.DISABLED
            self.showStatusText(TTLocalizer.GagShopUsualMissing)
            return
        missingBefore = self.__countMissingUsual(template)
        if missingBefore == 0:
            self.showStatusText(TTLocalizer.GagShopUsualFull)
            return
        purchased = 0
        # Restock the harder-to-replace high-level gags first. Cycling tracks
        # at each level also keeps a low jellybean balance from favoring one
        # entire gag track over all the others.
        for level in range(LAST_REGULAR_GAG_LEVEL, -1, -1):
            for track in range(len(Tracks)):
                target = template[track][level]
                while (self.toon.getMoney() - purchased > 0 and
                       self.toon.inventory.numItem(track, level) < target):
                    result = self.toon.inventory.addItem(track, level)
                    if result <= 0:
                        break
                    purchased += 1
        if purchased:
            self.toon.inventory.updateGUI()
            self.toon.setMoney(self.toon.getMoney() - purchased)
            # One ordered update is enough for the whole refill. Both the clerk
            # AI and the trolley's PurchaseManager validate the resulting pouch
            # and the jellybean difference, not the individual gags.
            messenger.send('boughtGag')
        remaining = self.__countMissingUsual(template)
        if purchased == 0:
            if self.toon.getMoney() <= 0:
                self.showStatusText(TTLocalizer.GagShopOutOfJellybeans)
            else:
                self.showStatusText(TTLocalizer.GagShopUsualNoRoom)
        elif remaining:
            self.showStatusText(TTLocalizer.GagShopUsualPartial % {
                'bought': purchased,
                'remaining': remaining
            })
        else:
            self.showStatusText(TTLocalizer.GagShopUsualBought % purchased)
