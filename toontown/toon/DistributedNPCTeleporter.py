"""Client half of Rosie Hopscotch's teleport service.

Rosie doesn't live on an npc_origin node the way interior NPCs do -- there
aren't any in the playgrounds -- so the AI ships her a position in setSpot and
she places herself against render.  See TeleporterGlobals.TELEPORTER_POSITIONS.

When the AI approves a destination it echoes the zone back in setMovie; this
class then releases the Toon back to 'walk' and calls Place.requestTeleport,
which is the same entry point the Shticker Book map uses.  That gives the
ordinary teleport-out movie -- the Toon pulls out a portal and jumps in -- and
the ordinary teleport-in at the far end, with no special-casing here.
"""

from panda3d.core import *
from .DistributedNPCToonBase import *
from . import NPCToons
from . import TeleporterGlobals
from . import TeleporterGui
from direct.task.Task import Task
from toontown.toonbase import TTLocalizer


class DistributedNPCTeleporter(DistributedNPCToonBase):

    def __init__(self, cr):
        DistributedNPCToonBase.__init__(self, cr)
        self.isLocalToon = 0
        self.av = None
        self.gui = None
        self.spot = (0.0, 0.0, 0.0, 0.0)
        self.lerpCameraSeq = None
        return

    def disable(self):
        self.ignoreAll()
        taskMgr.remove(self.uniqueName('popupTeleporterGUI'))
        if self.lerpCameraSeq:
            self.lerpCameraSeq.finish()
            self.lerpCameraSeq = None
        self.__destroyGui()
        self.av = None
        base.localAvatar.posCamera(0, 0)
        DistributedNPCToonBase.disable(self)
        return

    def setSpot(self, x, y, z, h):
        self.spot = (x, y, z, h)

    def initToonState(self):
        self.setAnimState('neutral', 0.9, None, None)
        self.reparentTo(render)
        self.initPos()

    def initPos(self):
        """Put Rosie back on her spot.

        The base class clears the matrix instead, which is right for an NPC
        parented to an npc_origin node but would drop Rosie at render's origin.
        Called on generate and again on resetShop, since setupAvatars turns her
        to face the customer.
        """
        x, y, z, h = self.spot
        self.setPosHpr(x, y, z, h, 0.0, 0.0)

    def handleCollisionSphereEnter(self, collEntry):
        place = base.cr.playGame.getPlace()
        if place:
            place.fsm.request('stopped')
        self.sendUpdate('avatarEnter', [])

    def __handleUnexpectedExit(self):
        self.notify.warning('unexpected exit')
        self.av = None
        return

    # --- gui ----------------------------------------------------------------

    def __destroyGui(self):
        if self.gui:
            self.gui.destroy()
            self.gui = None

    def popupTeleporterGUI(self, task):
        self.setChatAbsolute('', CFSpeech)
        self.gui = TeleporterGui.TeleporterGui(
            destinations=TeleporterGlobals.getDestinations(),
            hoodsVisited=base.localAvatar.hoodsVisited,
            totalMoney=base.localAvatar.getTotalMoney(),
            goCallback=self.__handleGo,
            cancelCallback=self.__handleCancel)
        return Task.done

    def __handleGo(self, zoneId):
        self.__destroyGui()
        self.sendUpdate('requestDestination', [zoneId])

    def __handleCancel(self):
        self.__destroyGui()
        self.sendUpdate('cancelTeleport', [])
        self.resetShop()

    def resetShop(self):
        self.ignoreAll()
        taskMgr.remove(self.uniqueName('popupTeleporterGUI'))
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
        """Hand the approved destination to the place's teleport machinery.

        resetShop has already put the place back in 'walk'; that matters because
        the 'stopped' state the picker runs in only transitions to 'walk', so
        requestTeleport would be refused from there.
        """
        place = base.cr.playGame.getPlace()
        if place is None:
            self.notify.warning('no place to teleport from')
            return
        hoodId, zoneId = TeleporterGlobals.getTeleportTarget(zoneId)
        # shardId None means "stay on this district" and avId -1 means "not
        # following a friend" -- the same pair Place.handleBookCloseTeleport
        # uses for a map teleport.
        place.requestTeleport(hoodId, zoneId, None, -1)

    def setMovie(self, mode, npcId, avId, zoneId, timestamp):
        self.isLocalToon = avId == base.localAvatar.doId
        if mode == NPCToons.PURCHASE_MOVIE_CLEAR:
            return
        if mode == NPCToons.PURCHASE_MOVIE_TIMEOUT:
            taskMgr.remove(self.uniqueName('popupTeleporterGUI'))
            self.__destroyGui()
            self.setChatAbsolute(TTLocalizer.TeleporterTookTooLong, CFSpeech | CFTimeout)
            self.resetShop()
        elif mode == NPCToons.PURCHASE_MOVIE_START:
            self.av = base.cr.doId2do.get(avId)
            if self.av is None:
                self.notify.warning('Avatar %d not found in doId' % avId)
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
            self.setChatAbsolute(TTLocalizer.TeleporterGreeting, CFSpeech | CFTimeout)
            if self.isLocalToon:
                taskMgr.doMethodLater(1.0, self.popupTeleporterGUI, self.uniqueName('popupTeleporterGUI'))
        elif mode == NPCToons.PURCHASE_MOVIE_COMPLETE:
            self.setChatAbsolute(TTLocalizer.TeleporterGoodbye, CFSpeech | CFTimeout)
            # resetShop has to run first: it hands the Toon back to 'walk', and
            # requestTeleport is refused from the 'stopped' state the picker
            # runs in.
            self.resetShop()
            if self.isLocalToon:
                self.__doTeleport(zoneId)
        elif mode == NPCToons.PURCHASE_MOVIE_NO_MONEY:
            self.__destroyGui()
            cost = TeleporterGlobals.getCost(zoneId)
            self.setChatAbsolute(TTLocalizer.TeleporterNeedJellybeans % cost,
                                 CFSpeech | CFTimeout)
            self.resetShop()
        elif mode == TeleporterGlobals.TELEPORT_MOVIE_NOT_VISITED:
            self.__destroyGui()
            self.setChatAbsolute(TTLocalizer.TeleporterNeverBeenThere, CFSpeech | CFTimeout)
            self.resetShop()
        return
