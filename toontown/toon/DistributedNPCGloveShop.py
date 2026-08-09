"""Client side of the playground service NPCs.

Mitts Malone still runs the glove recolor shop.  Rosie Hopscotch now reuses the
same proven distributed class and network fields, but opens the teleport picker
instead.  Reusing this class avoids a second custom DC protocol getting out of
sync between the client and AI server.
"""

from panda3d.core import *
from .DistributedNPCToonBase import *
from . import NPCToons
from . import ToonDNA
from . import GloveShopGlobals
from . import GloveShopGui
from . import TeleporterGlobals
from . import TeleporterGui
from direct.task.Task import Task
from toontown.toonbase import TTLocalizer


class DistributedNPCGloveShop(DistributedNPCToonBase):

    INTERACTION_RESPONSE_TIMEOUT = 6.0

    def __init__(self, cr):
        DistributedNPCToonBase.__init__(self, cr)
        self.isLocalToon = 0
        self.av = None
        self.gui = None
        self.spot = (0.0, 0.0, 0.0, 0.0)
        self.lerpCameraSeq = None
        self.serviceNpcId = 0
        self.pendingTeleportZone = None
        self.waitingForMovie = False
        self.serviceActive = False
        # The glove color the customer walked in wearing, so we can put it back
        # if they don't go through with the purchase.  None means "no custom
        # color", i.e. fall back to the palette index.
        self.previewOriginal = None
        self.previewing = False
        return

    def disable(self):
        self.ignoreAll()
        taskMgr.remove(self.uniqueName('popupGloveGUI'))
        taskMgr.remove(self.uniqueName('serviceResponseTimeout'))
        if self.lerpCameraSeq:
            self.lerpCameraSeq.finish()
            self.lerpCameraSeq = None
        self.__restorePreview()
        self.__destroyGui()
        self.av = None
        self.pendingTeleportZone = None
        self.waitingForMovie = False
        self.serviceActive = False
        base.localAvatar.posCamera(0, 0)
        DistributedNPCToonBase.disable(self)
        return

    def setSpot(self, x, y, z, h):
        self.spot = (x, y, z, h)
        # Required fields arrive before initToonState, while live admin edits
        # arrive after the NPC is already parented to render.  Only the latter
        # should reposition immediately.
        if not self.isEmpty() and self.getParent() == render:
            self.initPos()

    def initToonState(self):
        self.setAnimState('neutral', 0.9, None, None)
        self.reparentTo(render)
        self.initPos()

    def initPos(self):
        """Put a playground service NPC back on its configured spot."""
        x, y, z, h = self.spot
        self.setPosHpr(x, y, z, h, 0.0, 0.0)

    def __isTeleporter(self, npcId = None):
        if npcId is None:
            npcId = self.serviceNpcId
        return TeleporterGlobals.isTeleporterNpcId(npcId)

    def handleCollisionSphereEnter(self, collEntry):
        place = base.cr.playGame.getPlace()
        if place:
            place.fsm.request('stopped')
        self.waitingForMovie = True
        taskMgr.remove(self.uniqueName('serviceResponseTimeout'))
        taskMgr.doMethodLater(self.INTERACTION_RESPONSE_TIMEOUT,
                              self.__serviceResponseTimedOut,
                              self.uniqueName('serviceResponseTimeout'))
        self.sendUpdate('avatarEnter', [])

    def __serviceResponseTimedOut(self, task):
        """Never leave the local Toon frozen if the AI fails to answer."""
        if not self.waitingForMovie:
            return Task.done
        self.notify.warning('service NPC did not answer avatarEnter; releasing local Toon')
        self.waitingForMovie = False
        # cancelGloveColor is part of the shared, known-good DC protocol.  It is
        # also Rosie's cancel field now, so this safely clears either service.
        self.sendUpdate('cancelGloveColor', [])
        self.isLocalToon = 1
        self.resetShop()
        return Task.done

    def freeAvatar(self):
        """Release a rejected customer and cancel the local response guard."""
        taskMgr.remove(self.uniqueName('serviceResponseTimeout'))
        self.waitingForMovie = False
        DistributedNPCToonBase.freeAvatar(self)

    def __handleUnexpectedExit(self):
        self.notify.warning('unexpected exit')
        self.av = None
        return

    # --- glove preview ------------------------------------------------------

    def __beginPreview(self):
        style = base.localAvatar.style
        self.previewOriginal = style.getCustomColor(ToonDNA.CUSTOM_GLOVE)
        self.previewing = True

    def __applyPreview(self, color):
        style = base.localAvatar.style
        style.setCustomColor(ToonDNA.CUSTOM_GLOVE, color)
        base.localAvatar.generateToonColor()

    def __restorePreview(self):
        if not self.previewing:
            return
        self.previewing = False
        style = base.localAvatar.style
        style.setCustomColor(ToonDNA.CUSTOM_GLOVE, self.previewOriginal)
        base.localAvatar.generateToonColor()
        self.previewOriginal = None

    def __commitPreview(self):
        # The purchase went through; the AI's setDNAString broadcast is what
        # makes it real, so just stop tracking the old color.
        self.previewing = False
        self.previewOriginal = None

    # --- gui ----------------------------------------------------------------

    def __destroyGui(self):
        if self.gui:
            self.gui.destroy()
            self.gui = None

    def popupGloveGUI(self, task):
        """Open the correct service GUI for the NPC currently talking to us."""
        self.setChatAbsolute('', CFSpeech)
        try:
            if self.__isTeleporter():
                self.gui = TeleporterGui.TeleporterGui(
                    destinations=TeleporterGlobals.getDestinations(),
                    hoodsVisited=base.localAvatar.hoodsVisited,
                    totalMoney=base.localAvatar.getTotalMoney(),
                    goCallback=self.__handleTeleportGo,
                    cancelCallback=self.__handleCancel)
            else:
                self.__beginPreview()
                color = self.previewOriginal
                if color is None:
                    color = base.localAvatar.style.getGloveColor()
                canAfford = base.localAvatar.getTotalMoney() >= GloveShopGlobals.GLOVE_COLOR_COST
                self.gui = GloveShopGui.GloveShopGui(color=color,
                                                    changeCallback=self.__applyPreview,
                                                    buyCallback=self.__handleBuy,
                                                    cancelCallback=self.__handleCancel,
                                                    canAfford=canAfford)
        except Exception as error:
            # A GUI construction error used to leave the Toon permanently in
            # the stopped state.  Log it and unwind the service cleanly.
            self.notify.warning('could not open service GUI: %s' % error)
            self.__destroyGui()
            self.__restorePreview()
            self.sendUpdate('cancelGloveColor', [])
            self.isLocalToon = 1
            self.resetShop()
        return Task.done

    def __handleBuy(self, rgb):
        self.__destroyGui()
        self.sendUpdate('requestGloveColor', [rgb[0], rgb[1], rgb[2]])

    def __handleTeleportGo(self, zoneId):
        self.pendingTeleportZone = zoneId
        self.__destroyGui()
        b0, b1, b2 = TeleporterGlobals.encodeDestination(zoneId)
        # The existing requestGloveColor field is three uint8 values, enough to
        # carry a 24-bit zone id without adding another fragile DC field.
        self.sendUpdate('requestGloveColor', [b0, b1, b2])

    def __handleCancel(self):
        self.__destroyGui()
        self.__restorePreview()
        self.pendingTeleportZone = None
        self.sendUpdate('cancelGloveColor', [])
        self.resetShop()

    def resetShop(self):
        self.ignoreAll()
        taskMgr.remove(self.uniqueName('popupGloveGUI'))
        taskMgr.remove(self.uniqueName('serviceResponseTimeout'))
        self.waitingForMovie = False
        self.serviceActive = False
        if self.lerpCameraSeq:
            self.lerpCameraSeq.finish()
            self.lerpCameraSeq = None
        self.__destroyGui()
        self.initPos()
        self.startLookAround()
        self.detectAvatars()
        if self.isLocalToon:
            self.freeAvatar()
        return Task.done

    # --- teleport -----------------------------------------------------------

    def __doTeleport(self, zoneId):
        place = base.cr.playGame.getPlace()
        if place is None:
            self.notify.warning('no place to teleport from')
            return
        hoodId, zoneId = TeleporterGlobals.getTeleportTarget(zoneId)
        place.requestTeleport(hoodId, zoneId, None, -1)

    # --- shared movie protocol ---------------------------------------------

    def setMovie(self, mode, npcId, avId, timestamp):
        """Handle both Mitts and Rosie over the original four-field movie."""
        taskMgr.remove(self.uniqueName('serviceResponseTimeout'))
        self.waitingForMovie = False
        if npcId:
            self.serviceNpcId = npcId
        isTeleporter = self.__isTeleporter(npcId or self.serviceNpcId)
        self.isLocalToon = avId == base.localAvatar.doId

        if mode == NPCToons.PURCHASE_MOVIE_CLEAR:
            # CLEAR normally follows a specific result, but it is also the AI's
            # last-resort cleanup after malformed or interrupted requests.
            # Release a locally active picker instead of leaving it stopped.
            if self.serviceActive:
                self.isLocalToon = 1
                self.pendingTeleportZone = None
                self.__restorePreview()
                self.resetShop()
            return
        if mode == NPCToons.PURCHASE_MOVIE_TIMEOUT:
            taskMgr.remove(self.uniqueName('popupGloveGUI'))
            self.__destroyGui()
            self.__restorePreview()
            if isTeleporter:
                self.setChatAbsolute(TTLocalizer.TeleporterTookTooLong, CFSpeech | CFTimeout)
            else:
                self.setChatAbsolute(TTLocalizer.GloveShopTookTooLong, CFSpeech | CFTimeout)
            self.pendingTeleportZone = None
            self.resetShop()
        elif mode == NPCToons.PURCHASE_MOVIE_START:
            self.serviceActive = self.isLocalToon
            self.av = base.cr.doId2do.get(avId)
            if self.av is None:
                self.notify.warning('Avatar %d not found in doId' % avId)
                self.isLocalToon = 1
                self.resetShop()
                return
            self.accept(self.av.uniqueName('disable'), self.__handleUnexpectedExit)
            self.setupAvatars(self.av)
            if self.isLocalToon:
                camera.wrtReparentTo(render)
                self.lerpCameraSeq = camera.posQuatInterval(1,
                                                            Point3(-5, 9, self.getHeight() - 0.5),
                                                            Point3(-150, -2, 0),
                                                            other=self,
                                                            blendType='easeOut',
                                                            name=self.uniqueName('lerpCamera'))
                self.lerpCameraSeq.start()
            greeting = (TTLocalizer.TeleporterGreeting if isTeleporter
                        else TTLocalizer.GloveShopGreeting)
            self.setChatAbsolute(greeting, CFSpeech | CFTimeout)
            if self.isLocalToon:
                taskMgr.doMethodLater(1.0, self.popupGloveGUI, self.uniqueName('popupGloveGUI'))
        elif mode == NPCToons.PURCHASE_MOVIE_COMPLETE:
            if isTeleporter:
                zoneId = self.pendingTeleportZone
                self.setChatAbsolute(TTLocalizer.TeleporterGoodbye, CFSpeech | CFTimeout)
                self.resetShop()
                if self.isLocalToon and TeleporterGlobals.isDestination(zoneId):
                    self.__doTeleport(zoneId)
                else:
                    self.notify.warning('teleporter completed without a valid pending destination: %s' % zoneId)
                self.pendingTeleportZone = None
            else:
                self.__commitPreview()
                self.setChatAbsolute(TTLocalizer.GloveShopGoodbye, CFSpeech | CFTimeout)
                self.resetShop()
        elif mode == NPCToons.PURCHASE_MOVIE_NO_MONEY:
            self.__destroyGui()
            self.__restorePreview()
            if isTeleporter:
                cost = TeleporterGlobals.getCost(self.pendingTeleportZone)
                if cost is None:
                    cost = 0
                self.setChatAbsolute(TTLocalizer.TeleporterNeedJellybeans % cost,
                                     CFSpeech | CFTimeout)
                self.pendingTeleportZone = None
            else:
                self.setChatAbsolute(TTLocalizer.GloveShopNeedJellybeans % GloveShopGlobals.GLOVE_COLOR_COST,
                                     CFSpeech | CFTimeout)
            self.resetShop()
        elif mode == TeleporterGlobals.TELEPORT_MOVIE_NOT_VISITED and isTeleporter:
            self.__destroyGui()
            self.setChatAbsolute(TTLocalizer.TeleporterNeverBeenThere, CFSpeech | CFTimeout)
            self.pendingTeleportZone = None
            self.resetShop()
        return
