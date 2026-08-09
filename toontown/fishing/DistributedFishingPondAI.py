from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from toontown.fishing import FishGlobals
from toontown.fishing import FishingTargetGlobals
from toontown.fishing.DistributedFishingTargetAI import DistributedFishingTargetAI


class DistributedFishingPondAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFishingPondAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.area = None
        self.targets = []
        self.fishingSpots = []

    def delete(self):
        self.deleteTargets()
        self.fishingSpots = []
        DistributedObjectAI.delete(self)

    def setArea(self, area):
        self.area = area

    def getArea(self):
        return self.area

    def createTargets(self, zoneId):
        """Generate the moving fish shadows for this pond.

        The client-side target/shadow/bubble logic already exists.  The missing
        piece was the AI object that owns the target movement and publishes it to
        clients.
        """
        self.deleteTargets()
        numTargets = FishingTargetGlobals.getNumTargets(self.area)
        eventManager = getattr(self.air, 'fishingEventManager', None)
        if eventManager:
            numTargets = eventManager.getTargetCount(self.area, numTargets)
        for index in range(numTargets):
            target = DistributedFishingTargetAI(self.air, self, index)
            target.generateWithRequired(zoneId)
            target.start()
            self.targets.append(target)

    def deleteTargets(self):
        for target in self.targets:
            target.requestDelete()
        self.targets = []


    def addFishingSpot(self, spot):
        if spot not in self.fishingSpots:
            self.fishingSpots.append(spot)

    def removeFishingSpot(self, spot):
        if spot in self.fishingSpots:
            self.fishingSpots.remove(spot)

    def hitTarget(self, targetDoId):
        """Resolve a client-side bob/shadow collision into a catch reward.

        The client detects the bob touching a moving fish shadow locally and then
        sends that hit to the pond.  The previous AI implementation created the
        targets, but never forwarded this pond-level hit back into the occupied
        fishing spot, so the client stayed in waitForAI forever.

        Sentinel target ids outside the real doId range carry rod selections
        rather than catches; see FishGlobals.getRodSelectionTarget.
        """
        avId = self.air.getAvatarIdFromSender()
        requestedRod = FishGlobals.getRodSelectionFromTarget(targetDoId)
        if requestedRod is not None:
            spot = self.__getSpotForAvatar(avId)
            if spot is None:
                self.air.writeServerEvent('suspicious', avId,
                                          'DistributedFishingPondAI rod selection with no occupied fishing spot for pond %s' % self.doId)
                return
            spot.selectRodForAvatar(avId, requestedRod)
            return

        target = self.air.doId2do.get(targetDoId)
        if target not in self.targets:
            self.air.writeServerEvent('suspicious', avId,
                                      'DistributedFishingPondAI.hitTarget invalid target %s for pond %s' % (targetDoId, self.doId))
            return

        spot = self.__getSpotForAvatar(avId)
        if spot is None:
            self.air.writeServerEvent('suspicious', avId,
                                      'DistributedFishingPondAI.hitTarget with no occupied fishing spot for pond %s' % self.doId)
            return

        spot.handlePondHitTarget(avId, targetDoId)

    def __getSpotForAvatar(self, avId):
        for spot in list(self.fishingSpots):
            if spot.getOccupied() == avId:
                return spot

        # Some older zone-generation paths may not have registered spots with
        # the pond.  Keep a safe fallback so fishing still completes instead of
        # leaving the toon waiting forever.
        for obj in list(self.air.doId2do.values()):
            if getattr(obj, 'pond', None) is self:
                getOccupied = getattr(obj, 'getOccupied', None)
                if getOccupied and getOccupied() == avId:
                    self.addFishingSpot(obj)
                    return obj
        return None
