from panda3d.core import *
from panda3d.otp import *
from toontown.toonbase import ToontownGlobals
from direct.showbase import DirectObject
from direct.fsm import StateData
from direct.gui.DirectGui import *
from panda3d.core import *
from toontown.toonbase import TTLocalizer
from toontown.effects import DistributedFireworkShow
from toontown.parties import DistributedPartyFireworksActivity
from toontown.groupfinder import GroupFinderGlobals
from direct.directnotify import DirectNotifyGlobal

class ShtikerBook(DirectFrame, StateData.StateData):
    notify = DirectNotifyGlobal.directNotify.newCategory('ShtikerBook')
    StickerBookImageScale = (2, 1, 1.5)
    StickerBookImagePos = (0, 0, 0)
    StickerBookPageTabPos = (0.93, 1, 0.575)
    StickerBookNextArrowPos = (0.838, 0, -0.661)
    StickerBookPrevArrowPos = (-0.838, 0, -0.661)
    StickerBookButtonPos = (1.175, 0, -0.83)
    AdminStickerBookButtonPos = (1.175, 0, -0.56)
    AdminBookIconModel = 'phase_3.5/models/gui/tt_m_gui_gm_toontroop_whistle'
    AdminBookIconSearch = '**/*whistleIcon*'
    AdminBookButtonIconScale = 1.4
    AdminBookPageIconScale = 3.4
    GagPageScale = 1.25
    GagPageImageScale = (StickerBookImageScale[0] * GagPageScale,
     StickerBookImageScale[1],
     StickerBookImageScale[2] * GagPageScale)
    GagPageTabPos = (StickerBookPageTabPos[0] * GagPageScale,
     StickerBookPageTabPos[1],
     StickerBookPageTabPos[2] * GagPageScale)
    GagPageNextArrowPos = (StickerBookNextArrowPos[0] * GagPageScale,
     StickerBookNextArrowPos[1],
     StickerBookNextArrowPos[2] * GagPageScale)
    GagPagePrevArrowPos = (StickerBookPrevArrowPos[0] * GagPageScale,
     StickerBookPrevArrowPos[1],
     StickerBookPrevArrowPos[2] * GagPageScale)
    GagPageDrop = -0.12
    GagPageImagePos = (StickerBookImagePos[0],
     StickerBookImagePos[1],
     StickerBookImagePos[2] + GagPageDrop)
    GagPageTabExtraDrop = -0.035
    GagPageTabPos = (GagPageTabPos[0],
     GagPageTabPos[1],
     GagPageTabPos[2] + GagPageDrop + GagPageTabExtraDrop)
    GagPageNextArrowPos = (GagPageNextArrowPos[0],
     GagPageNextArrowPos[1],
     GagPageNextArrowPos[2] + GagPageDrop)
    GagPagePrevArrowPos = (GagPagePrevArrowPos[0],
     GagPagePrevArrowPos[1],
     GagPagePrevArrowPos[2] + GagPageDrop)
    GagPageHudZOffset = 0.28


    def __init__(self, doneEvent):
        DirectFrame.__init__(self, relief=None, sortOrder=DGG.BACKGROUND_SORT_INDEX)
        self.initialiseoptions(ShtikerBook)
        StateData.StateData.__init__(self, doneEvent)
        self.pages = []
        self.pageTabs = []
        self.currPageTabIndex = None
        self.adminPage = None
        self.__restorePageAfterAdminClose = None
        self.pageTabFrame = DirectFrame(parent=self, relief=None, pos=self.StickerBookPageTabPos, scale=1.25)
        self.pageTabFrame.hide()
        self.currPageIndex = None
        self.pageBeforeNews = None
        self.entered = 0
        self.safeMode = 0
        self.__obscured = 0
        self.__shown = 0
        self.__isOpen = 0
        self.__oldMasterNametagsActive = None
        self.__oldMasterArrowsOn = None
        self.__defaultBookOpenButtonPos = None
        self.__defaultBookCloseButtonPos = None
        self.__defaultLaffMeterPos = None
        self.hide()
        self.setPos(0, 0, 0.1)
        self.pageOrder = [TTLocalizer.OptionsPageTitle,
         TTLocalizer.AdminPageTitle,
         TTLocalizer.ShardPageTitle,
         GroupFinderGlobals.PAGE_TITLE,
         TTLocalizer.MapPageTitle,
         TTLocalizer.InventoryPageTitle,
         TTLocalizer.QuestPageToonTasks,
         TTLocalizer.TrackPageShortTitle,
         TTLocalizer.SuitPageTitle,
         TTLocalizer.AchievePageTitle,
         TTLocalizer.BuildingPageTitle,
         TTLocalizer.DisguisePageTitle,
         TTLocalizer.FishPageTitle,
         TTLocalizer.KartPageTitle,
         TTLocalizer.NPCFriendPageTitle,
         TTLocalizer.GardenPageTitle,
         TTLocalizer.GolfPageTitle,
         TTLocalizer.EventsPageName,
         TTLocalizer.NewsPageName]
        return

    def __loadAdminBookIcon(self):
        iconModels = loader.loadModel(self.AdminBookIconModel)
        iconGeom = iconModels.find(self.AdminBookIconSearch)
        if iconGeom.isEmpty():
            iconModels.removeNode()
            return None
        # The whistleIcon geometry is authored with a baked-in vertical offset
        # (~1.16 units) because it's meant to float above a nametag. When it's
        # reused directly as a GUI/book icon that offset pushes the visible
        # geometry off the button/page tab, so it appears invisible. Reparent
        # it under a fresh holder node and recenter it so it sits on-target.
        holder = NodePath('adminBookIcon')
        iconGeom.reparentTo(holder)
        mins = Point3()
        maxs = Point3()
        iconGeom.calcTightBounds(mins, maxs)
        iconGeom.setPos(-(mins + maxs) * 0.5)
        iconModels.removeNode()
        return holder

    def setSafeMode(self, setting):
        self.safeMode = setting

    def __getNametagGlobal(self, getterName, defaultValue):
        getter = getattr(NametagGlobals, getterName, None)
        if getter:
            try:
                return getter()
            except Exception:
                pass
        return defaultValue

    def __setNametagGlobal(self, setterName, value):
        setter = getattr(NametagGlobals, setterName, None)
        if setter:
            setter(value)

    def __hideWorldNametags(self):
        self.__oldMasterNametagsActive = self.__getNametagGlobal('getMasterNametagsActive', 1)
        self.__oldMasterArrowsOn = self.__getNametagGlobal('getMasterArrowsOn', 1)
        self.__setNametagGlobal('setMasterNametagsActive', 0)
        self.__setNametagGlobal('setMasterArrowsOn', 0)

    def __restoreWorldNametags(self):
        if self.__oldMasterNametagsActive is not None:
            self.__setNametagGlobal('setMasterNametagsActive', self.__oldMasterNametagsActive)
            self.__oldMasterNametagsActive = None
        if self.__oldMasterArrowsOn is not None:
            self.__setNametagGlobal('setMasterArrowsOn', self.__oldMasterArrowsOn)
            self.__oldMasterArrowsOn = None

    def __isGagPage(self, page):
        return getattr(page, 'pageName', None) == TTLocalizer.InventoryPageTitle

    def __getNodePosTuple(self, node):
        pos = node.getPos()
        return (pos[0], pos[1], pos[2])

    def __rememberHudDefaults(self):
        if hasattr(self, 'bookOpenButton') and self.bookOpenButton and self.__defaultBookOpenButtonPos is None:
            self.__defaultBookOpenButtonPos = self.__getNodePosTuple(self.bookOpenButton)
        if hasattr(self, 'bookCloseButton') and self.bookCloseButton and self.__defaultBookCloseButtonPos is None:
            self.__defaultBookCloseButtonPos = self.__getNodePosTuple(self.bookCloseButton)
        localAvatar = getattr(base, 'localAvatar', None)
        laffMeter = getattr(localAvatar, 'laffMeter', None)
        if laffMeter and self.__defaultLaffMeterPos is None:
            self.__defaultLaffMeterPos = self.__getNodePosTuple(laffMeter)

    def __offsetPos(self, pos, zOffset):
        return (pos[0], pos[1], pos[2] + zOffset)

    def __applyGagPageHudLayout(self, useGagLayout):
        self.__rememberHudDefaults()
        if useGagLayout:
            zOffset = self.GagPageHudZOffset
        else:
            zOffset = 0
        if hasattr(self, 'bookOpenButton') and self.bookOpenButton and self.__defaultBookOpenButtonPos is not None:
            self.bookOpenButton.setPos(*self.__offsetPos(self.__defaultBookOpenButtonPos, zOffset))
        if hasattr(self, 'bookCloseButton') and self.bookCloseButton and self.__defaultBookCloseButtonPos is not None:
            self.bookCloseButton.setPos(*self.__offsetPos(self.__defaultBookCloseButtonPos, zOffset))
        localAvatar = getattr(base, 'localAvatar', None)
        laffMeter = getattr(localAvatar, 'laffMeter', None)
        if laffMeter and self.__defaultLaffMeterPos is not None:
            laffMeter.setPos(*self.__offsetPos(self.__defaultLaffMeterPos, zOffset))

    def __applyPageLayout(self, page = None):
        if page is None:
            if self.currPageIndex is None:
                return
            page = self.pages[self.currPageIndex]
        useGagLayout = self.__isOpen and self.__isGagPage(page)
        if useGagLayout:
            imageScale = self.GagPageImageScale
            imagePos = self.GagPageImagePos
            pageTabPos = self.GagPageTabPos
            nextArrowPos = self.GagPageNextArrowPos
            prevArrowPos = self.GagPagePrevArrowPos
        else:
            imageScale = self.StickerBookImageScale
            imagePos = self.StickerBookImagePos
            pageTabPos = self.StickerBookPageTabPos
            nextArrowPos = self.StickerBookNextArrowPos
            prevArrowPos = self.StickerBookPrevArrowPos
        self['image_scale'] = imageScale
        self['image_pos'] = imagePos
        self.resetFrameSize()
        if hasattr(self, 'pageTabFrame'):
            self.pageTabFrame.setPos(*pageTabPos)
        if hasattr(self, 'nextArrow'):
            self.nextArrow.setPos(*nextArrowPos)
        if hasattr(self, 'prevArrow'):
            self.prevArrow.setPos(*prevArrowPos)
        self.__applyGagPageHudLayout(useGagLayout)

    def enter(self):
        if base.config.GetBool('want-qa-regression', 0):
            self.notify.info('QA-REGRESSION: SHTICKERBOOK: Open')
        if self.entered:
            return
        self.entered = 1
        messenger.send('releaseDirector')
        messenger.send('stickerBookEntered')
        base.playSfx(self.openSound)
        base.disableMouse()
        base.render.hide()
        base.setBackgroundColor(0.05, 0.15, 0.4)
        base.setCellsAvailable([base.rightCells[0]], 0)
        self.oldMin2dAlpha = NametagGlobals.getMin2dAlpha()
        self.oldMax2dAlpha = NametagGlobals.getMax2dAlpha()
        NametagGlobals.setMin2dAlpha(0.8)
        NametagGlobals.setMax2dAlpha(1.0)
        self.__hideWorldNametags()
        self.__isOpen = 1
        self.__setButtonVisibility()
        self.show()
        self.__applyPageLayout()
        self.showPageArrows()
        if not self.safeMode:
            self.accept('shtiker-page-done', self.__pageDone)
            self.accept(ToontownGlobals.StickerBookHotkey, self.__close)
            self.accept(ToontownGlobals.OptionsPageHotkey, self.__close)
            self.pageTabFrame.show()
        self.pages[self.currPageIndex].enter()
        if hasattr(localAvatar, 'newsButtonMgr') and localAvatar.newsButtonMgr:
            localAvatar.newsButtonMgr.hideNewIssueButton()

    def exit(self):
        if not self.entered:
            return
        self.entered = 0
        messenger.send('stickerBookExited')
        base.playSfx(self.closeSound)
        self.pages[self.currPageIndex].exit()
        base.render.show()
        setBlackBackground = 0
        for obj in list(base.cr.doId2do.values()):
            if isinstance(obj, DistributedFireworkShow.DistributedFireworkShow) or isinstance(obj, DistributedPartyFireworksActivity.DistributedPartyFireworksActivity):
                setBlackBackground = 1

        if setBlackBackground:
            base.setBackgroundColor(Vec4(0, 0, 0, 1))
        else:
            base.setBackgroundColor(ToontownGlobals.DefaultBackgroundColor)
        gsg = base.win.getGsg()
        if gsg:
            base.render.prepareScene(gsg)
        NametagGlobals.setMin2dAlpha(self.oldMin2dAlpha)
        NametagGlobals.setMax2dAlpha(self.oldMax2dAlpha)
        self.__restoreWorldNametags()
        base.setCellsAvailable([base.rightCells[0]], 1)
        self.__isOpen = 0
        self.__applyPageLayout()
        self.hide()
        self.hideButton()
        cleanupDialog('globalDialog')
        self.pageTabFrame.hide()
        self.ignore('shtiker-page-done')
        self.ignore(ToontownGlobals.StickerBookHotkey)
        self.ignore(ToontownGlobals.OptionsPageHotkey)
        self.ignore('arrow_right')
        self.ignore('arrow_left')
        restorePage = self.__restorePageAfterAdminClose
        self.__restorePageAfterAdminClose = None
        if restorePage is not None and restorePage in self.pages:
            self.setPage(restorePage, enterPage=False)
        if base.config.GetBool('want-qa-regression', 0):
            self.notify.info('QA-REGRESSION: SHTICKERBOOK: Close')

    def load(self):
        self.checkGardenStarted = localAvatar.getGardenStarted()
        bookModel = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
        self['image'] = bookModel.find('**/big_book')
        self['image_scale'] = self.StickerBookImageScale
        self['image_pos'] = self.StickerBookImagePos
        self.resetFrameSize()
        self.bookOpenButton = DirectButton(image=(bookModel.find('**/BookIcon_CLSD'), bookModel.find('**/BookIcon_OPEN'), bookModel.find('**/BookIcon_RLVR')), relief=None, pos=self.StickerBookButtonPos, scale=0.305, command=self.__open)
        self.bookCloseButton = DirectButton(image=(bookModel.find('**/BookIcon_OPEN'), bookModel.find('**/BookIcon_CLSD'), bookModel.find('**/BookIcon_RLVR2')), relief=None, pos=self.StickerBookButtonPos, scale=0.305, command=self.__close)
        adminButtonIcon = self.__loadAdminBookIcon()
        if adminButtonIcon is not None:
            self.adminBookOpenButton = DirectButton(image=(bookModel.find('**/BookIcon_CLSD'), bookModel.find('**/BookIcon_OPEN'), bookModel.find('**/BookIcon_RLVR')), relief=None, pos=self.AdminStickerBookButtonPos, scale=0.305, geom=adminButtonIcon, geom_scale=self.AdminBookButtonIconScale, command=self.__openAdmin)
        else:
            adminButtonColor = Vec4(0.42, 0.42, 0.42, 1)
            self.adminBookOpenButton = DirectButton(image=(bookModel.find('**/BookIcon_CLSD'), bookModel.find('**/BookIcon_OPEN'), bookModel.find('**/BookIcon_RLVR')), relief=None, pos=self.AdminStickerBookButtonPos, scale=0.305, image_color=adminButtonColor, image1_color=adminButtonColor, image2_color=Vec4(0.55, 0.55, 0.55, 1), command=self.__openAdmin)
        self.bookOpenButton.hide()
        self.bookCloseButton.hide()
        self.adminBookOpenButton.hide()
        self.nextArrow = DirectButton(parent=self, relief=None, image=(bookModel.find('**/arrow_button'), bookModel.find('**/arrow_down'), bookModel.find('**/arrow_rollover')), scale=(0.1, 0.1, 0.1), pos=self.StickerBookNextArrowPos, command=self.__pageChange, extraArgs=[1])
        self.prevArrow = DirectButton(parent=self, relief=None, image=(bookModel.find('**/arrow_button'), bookModel.find('**/arrow_down'), bookModel.find('**/arrow_rollover')), scale=(-0.1, 0.1, 0.1), pos=self.StickerBookPrevArrowPos, command=self.__pageChange, extraArgs=[-1])
        bookModel.removeNode()
        self.openSound = base.loader.loadSfx('phase_3.5/audio/sfx/GUI_stickerbook_open.ogg')
        self.closeSound = base.loader.loadSfx('phase_3.5/audio/sfx/GUI_stickerbook_delete.ogg')
        self.pageSound = base.loader.loadSfx('phase_3.5/audio/sfx/GUI_stickerbook_turn.ogg')
        return

    def unload(self):
        loader.unloadModel('phase_3.5/models/gui/stickerbook_gui')
        self.destroy()
        self.bookOpenButton.destroy()
        del self.bookOpenButton
        self.bookCloseButton.destroy()
        del self.bookCloseButton
        self.adminBookOpenButton.destroy()
        del self.adminBookOpenButton
        self.nextArrow.destroy()
        del self.nextArrow
        self.prevArrow.destroy()
        del self.prevArrow
        for page in self.pages:
            page.unload()

        del self.pages
        for pageTab in self.pageTabs:
            pageTab.destroy()

        del self.pageTabs
        del self.currPageTabIndex
        del self.openSound
        del self.closeSound
        del self.pageSound

    def addPage(self, page, pageName = 'Page'):
        if pageName not in self.pageOrder:
            self.notify.error('Trying to add page %s in the ShtickerBook. Page not listed in the order.' % pageName)
            return
        # Insert the page at the position dictated by self.pageOrder so pages
        # always appear in a fixed, canonical order regardless of the order in
        # which they happen to load (several pages, e.g. the Cog Disguise page,
        # load lazily and could otherwise land in the wrong spot).
        desiredOrder = self.pageOrder.index(pageName)
        pageIndex = len(self.pages)
        for i, existingPage in enumerate(self.pages):
            existingName = existingPage.pageName
            if existingName in self.pageOrder and self.pageOrder.index(existingName) > desiredOrder:
                pageIndex = i
                break
        self.pages.insert(pageIndex, page)
        if self.currPageIndex is not None and self.currPageIndex >= pageIndex:
            self.currPageIndex += 1
        page.setBook(self)
        page.setPageName(pageName)
        page.reparentTo(self)
        self.addPageTab(page, pageIndex, pageName)
        from toontown.shtiker import MapPage
        if isinstance(page, MapPage.MapPage):
            self.pageBeforeNews = page

    def addPageTab(self, page, pageIndex, pageName = 'Page'):
        tabIndex = len(self.pageTabs)

        def goToPage():
            messenger.send('wakeup')
            base.playSfx(self.pageSound)
            self.setPage(page)
            if base.config.GetBool('want-qa-regression', 0):
                self.notify.info('QA-REGRESSION: SHTICKERBOOK: Browse tabs %s' % page.pageName)
            localAvatar.newsButtonMgr.setGoingToNewsPageFromStickerBook(False)
            localAvatar.newsButtonMgr.showAppropriateButton()

        yOffset = 0.07 * pageIndex
        iconGeom = None
        iconImage = None
        iconScale = 1
        iconColor = Vec4(1)
        buttonPressedCommand = goToPage
        extraArgs = []
        if pageName == TTLocalizer.OptionsPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/switch')
            iconModels.detachNode()
        elif pageName == TTLocalizer.AdminPageTitle:
            iconGeom = self.__loadAdminBookIcon()
            iconScale = self.AdminBookPageIconScale
            if iconGeom is None:
                iconModels = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
                iconGeom = iconModels.find('**/BookIcon_CLSD')
                iconScale = 0.55
                iconColor = Vec4(0.42, 0.42, 0.42, 1)
                iconModels.detachNode()
        elif pageName == TTLocalizer.ShardPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/district')
            iconModels.detachNode()
        elif pageName == GroupFinderGlobals.PAGE_TITLE:
            # The boarding-group invite art is a 0.217 x 0.133 *button*, so at
            # any sane scale it read as a speck next to the 1.0 x 1.0 icons
            # every other tab uses. FriendsBox_Closed is a circle of Toons at
            # 0.367 x 0.371; 2.7 brings it to the same 1.0 the rest sit at.
            iconModels = loader.loadModel('phase_3.5/models/gui/friendslist_gui')
            iconGeom = iconModels.find('**/FriendsBox_Closed')
            iconScale = 2.7
            iconModels.detachNode()
        elif pageName == TTLocalizer.MapPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/teleportIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.InventoryPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/inventory_icons')
            iconGeom = iconModels.find('**/inventory_tart')
            iconScale = 7
            iconModels.detachNode()
        elif pageName == TTLocalizer.QuestPageToonTasks:
            iconModels = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
            iconGeom = iconModels.find('**/questCard')
            iconScale = 0.9
            iconModels.detachNode()
        elif pageName == TTLocalizer.TrackPageShortTitle:
            iconGeom = iconModels = loader.loadModel('phase_3.5/models/gui/filmstrip')
            iconScale = 1.1
            iconColor = Vec4(0.7, 0.7, 0.7, 1)
            iconModels.detachNode()
        elif pageName == TTLocalizer.SuitPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/gui_gear')
            iconModels.detachNode()
        elif pageName == TTLocalizer.AchievePageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/gui_star')
            if iconGeom.isEmpty():
                iconGeom = iconModels.find('**/gui_gear')
            iconColor = Vec4(1, 0.9, 0.25, 1)
            iconModels.detachNode()
        elif pageName == TTLocalizer.BuildingPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/building')
            if iconGeom.isEmpty():
                iconGeom = iconModels.find('**/district')
            iconModels.detachNode()
        elif pageName == TTLocalizer.FishPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/fish')
            iconModels.detachNode()
        elif pageName == TTLocalizer.GardenPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/gardenIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.DisguisePageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/disguise2')
            iconColor = Vec4(0.7, 0.7, 0.7, 1)
            iconModels.detachNode()
        elif pageName == TTLocalizer.NPCFriendPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/playingCard')
            iconImage = iconModels.find('**/card_back')
            iconGeom = iconModels.find('**/logo')
            iconScale = 0.22
            iconModels.detachNode()
        elif pageName == TTLocalizer.KartPageTitle:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/kartIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.GolfPageTitle:
            iconModels = loader.loadModel('phase_6/models/golf/golf_gui')
            iconGeom = iconModels.find('**/score_card_icon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.EventsPageName:
            iconModels = loader.loadModel('phase_4/models/parties/partyStickerbook')
            iconGeom = iconModels.find('**/Stickerbook_PartyIcon')
            iconModels.detachNode()
        elif pageName == TTLocalizer.NewsPageName:
            iconModels = loader.loadModel('phase_3.5/models/gui/sos_textures')
            iconGeom = iconModels.find('**/tt_t_gui_sbk_newsPageTab')
            iconModels.detachNode()
            buttonPressedCommand = self.goToNewsPage
            extraArgs = [page]
        if pageName == TTLocalizer.OptionsPageTitle:
            pageName = TTLocalizer.OptionsTabTitle
        pageTab = DirectButton(parent=self.pageTabFrame, relief=DGG.RAISED, frameSize=(-0.575,
         0.575,
         -0.575,
         0.575), borderWidth=(0.05, 0.05), text=('',
         '',
         pageName,
         ''), text_align=TextNode.ALeft, text_pos=(1, -0.2), text_scale=TTLocalizer.SBpageTab, text_fg=(1, 1, 1, 1), text_shadow=(0, 0, 0, 1), image=iconImage, image_scale=iconScale, geom=iconGeom, geom_scale=iconScale, geom_color=iconColor, pos=(0, 0, -yOffset), scale=0.06, command=buttonPressedCommand, extraArgs=extraArgs)
        self.pageTabs.insert(pageIndex, pageTab)
        if self.currPageTabIndex is not None and self.currPageTabIndex >= pageIndex:
            self.currPageTabIndex += 1
        # Re-space every tab so an inserted tab doesn't overlap the ones that
        # were created after it (yOffset was baked in at creation time).
        for index, tab in enumerate(self.pageTabs):
            tab.setPos(0, 0, -0.07 * index)
        return

    def setPage(self, page, enterPage = True):
        if self.currPageIndex is not None:
            self.pages[self.currPageIndex].exit()
        self.currPageIndex = self.pages.index(page)
        self.setPageTabIndex(self.currPageIndex)
        self.__applyPageLayout(page)
        if enterPage:
            self.showPageArrows()
            page.enter()
        from toontown.shtiker import NewsPage
        if not isinstance(page, NewsPage.NewsPage):
            self.pageBeforeNews = page
        return

    def setPageBeforeNews(self, enterPage = True):
        self.setPage(self.pageBeforeNews, enterPage)
        self.accept(ToontownGlobals.StickerBookHotkey, self.__close)
        self.accept(ToontownGlobals.OptionsPageHotkey, self.__close)

    def setPageTabIndex(self, pageTabIndex):
        if self.currPageTabIndex is not None and pageTabIndex != self.currPageTabIndex:
            self.pageTabs[self.currPageTabIndex]['relief'] = DGG.RAISED
        self.currPageTabIndex = pageTabIndex
        self.pageTabs[self.currPageTabIndex]['relief'] = DGG.SUNKEN
        return

    def isOnPage(self, page):
        result = False
        if self.currPageIndex is not None:
            curPage = self.pages[self.currPageIndex]
            if curPage == page:
                result = True
        return result

    def setAdminPage(self, page):
        self.adminPage = page
        self.__setButtonVisibility()

    def obscureButton(self, obscured):
        self.__obscured = obscured
        self.__setButtonVisibility()

    def isObscured(self):
        return self.__obscured

    def showButton(self):
        self.__shown = 1
        self.__setButtonVisibility()
        localAvatar.newsButtonMgr.showAppropriateButton()

    def hideButton(self):
        self.__shown = 0
        self.__setButtonVisibility()
        localAvatar.newsButtonMgr.request('Hidden')

    def __setButtonVisibility(self):
        if self.__isOpen:
            self.bookOpenButton.hide()
            self.bookCloseButton.show()
            self.adminBookOpenButton.hide()
        elif self.__shown and not self.__obscured:
            self.bookOpenButton.show()
            self.bookCloseButton.hide()
            self.adminBookOpenButton.hide()
        else:
            self.bookOpenButton.hide()
            self.bookCloseButton.hide()
            self.adminBookOpenButton.hide()

    def shouldBookButtonBeHidden(self):
        result = False
        if self.__isOpen:
            pass
        elif self.__shown and not self.__obscured:
            pass
        else:
            result = True
        return result

    def __open(self):
        messenger.send('enterStickerBook')
        if not localAvatar.getGardenStarted():
            for tab in self.pageTabs:
                if tab['text'][2] == TTLocalizer.GardenPageTitle:
                    tab.hide()

    def __openAdmin(self):
        if not self.adminPage:
            return
        if self.currPageIndex is not None:
            self.__restorePageAfterAdminClose = self.pages[self.currPageIndex]
        self.setPage(self.adminPage, enterPage=False)
        self.__open()

    def __close(self):
        base.playSfx(self.closeSound)
        self.doneStatus = {'mode': 'close'}
        messenger.send('exitStickerBook')
        messenger.send(self.doneEvent)

    def closeBook(self):
        self.__close()

    def __pageDone(self):
        page = self.pages[self.currPageIndex]
        pageDoneStatus = page.getDoneStatus()
        if pageDoneStatus:
            if pageDoneStatus['mode'] == 'close':
                self.__close()
            else:
                self.doneStatus = pageDoneStatus
                messenger.send(self.doneEvent)

    def __pageChange(self, offset):
        messenger.send('wakeup')
        base.playSfx(self.pageSound)
        self.pages[self.currPageIndex].exit()
        self.currPageIndex = self.currPageIndex + offset
        messenger.send('stickerBookPageChange-' + str(self.currPageIndex))
        self.currPageIndex = max(self.currPageIndex, 0)
        self.currPageIndex = min(self.currPageIndex, len(self.pages) - 1)
        self.setPageTabIndex(self.currPageIndex)
        page = self.pages[self.currPageIndex]
        # Also announce the page by identity. The numeric event above shifts
        # whenever a page is added, and it already differs between accounts
        # because the admin page only exists for some -- so anything that has
        # to wait for a specific page (the tutorial book walkthrough) keys off
        # this instead.
        messenger.send('stickerBookPageChange-' + page.__class__.__name__)
        self.__applyPageLayout(page)
        self.showPageArrows()
        from toontown.shtiker import NewsPage
        if isinstance(page, NewsPage.NewsPage):
            self.goToNewsPage(page)
        else:
            page.enter()
            self.pageBeforeNews = page

    def showPageArrows(self):
        if self.currPageIndex == len(self.pages) - 1:
            self.prevArrow.show()
            self.nextArrow.hide()
        else:
            self.prevArrow.show()
            self.nextArrow.show()
        self.__checkForNewsPage()
        if self.currPageIndex == 0:
            self.prevArrow.hide()
            self.nextArrow.show()

    def __checkForNewsPage(self):
        from toontown.shtiker import NewsPage
        self.ignore('arrow_left')
        self.ignore('arrow_right')
        if isinstance(self.pages[self.currPageIndex], NewsPage.NewsPage):
            self.ignore('arrow_left')
            self.ignore('arrow_right')
        else:
            self.accept('arrow_right', self.__pageChange, [1])
            self.accept('arrow_left', self.__pageChange, [-1])

    def goToNewsPage(self, page):
        messenger.send('wakeup')
        base.playSfx(self.pageSound)
        localAvatar.newsButtonMgr.setGoingToNewsPageFromStickerBook(True)
        localAvatar.newsButtonMgr.showAppropriateButton()
        self.setPage(page)
        if base.config.GetBool('want-qa-regression', 0):
            self.notify.info('QA-REGRESSION: SHTICKERBOOK: Browse tabs %s' % page.pageName)
        self.ignore(ToontownGlobals.StickerBookHotkey)
        self.ignore(ToontownGlobals.OptionsPageHotkey)
        localAvatar.newsButtonMgr.acceptEscapeKeyPress()

    def disableBookCloseButton(self):
        if self.bookCloseButton:
            self.bookCloseButton['command'] = None
        return

    def enableBookCloseButton(self):
        if self.bookCloseButton:
            self.bookCloseButton['command'] = self.__close

    def disableAllPageTabs(self):
        for button in self.pageTabs:
            button['state'] = DGG.DISABLED

    def enableAllPageTabs(self):
        for button in self.pageTabs:
            button['state'] = DGG.NORMAL
