from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from direct.task.Task import Task
from toontown.fishing import FishBase
from toontown.fishing import FishGlobals
import random


EXIT_MOVIE_CLEAR_DELAY = 1.75


class DistributedFishingSpotAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFishingSpotAI')

    def __init__(self, air, pond=None, x=0, y=0, z=0, h=0, p=0, r=0, index=0):
        DistributedObjectAI.__init__(self, air)
        self.pond = pond
        self.posHpr = [x, y, z, h, p, r]
        self.index = index
        self.avId = 0
        self.activeRod = 0
        self.exitPending = 0
        self.movie = [FishGlobals.NoMovie, FishGlobals.Nothing, 0, 0, 0, 0.0, 0.0]

    def delete(self):
        self.ignoreAll()
        taskMgr.remove(self.uniqueName('finishExit'))
        if self.pond:
            self.pond.removeFishingSpot(self)
        DistributedObjectAI.delete(self)

    def getPondDoId(self):
        if self.pond:
            return self.pond.doId
        return 0

    def getPosHpr(self):
        return self.posHpr

    def getOccupied(self):
        return self.avId

    def getMovie(self):
        return self.movie

    def b_setOccupied(self, avId):
        self.avId = avId
        if avId == 0:
            self.activeRod = 0
            self.exitPending = 0
        self.sendUpdate('setOccupied', [avId])

    def b_setMovie(self, mode, code=FishGlobals.Nothing, itemDesc1=0, itemDesc2=0, itemDesc3=0, power=0.0, heading=0.0):
        self.movie = [mode, code, itemDesc1, itemDesc2, itemDesc3, power, heading]
        self.sendUpdate('setMovie', self.movie)

    def requestEnter(self):
        avId = self.air.getAvatarIdFromSender()
        self.requestEnterForAvatar(avId)

    def requestEnterForAvatar(self, avId):
        """Enter this spot for a known server-side avatar.

        Player clients still use ``requestEnter``.  AI-controlled player
        avatars have no client connection to be the datagram sender, so their
        brain uses this explicit-id entry point while sharing all validation,
        occupancy, movies, and disconnect cleanup with real players.
        """
        av = self.air.doId2do.get(avId)
        if av is None:
            self.notify.warning('requestEnter: unknown avatar %s' % avId)
            return False
        if self.avId not in (0, avId):
            self.notify.debug('requestEnter: fishing spot %s is occupied by %s' % (self.doId, self.avId))
            self.sendUpdateToAvatarId(avId, 'rejectEnter', [])
            return False
        self.activeRod = FishGlobals.clampRodId(av.getFishingRod())
        self.b_setOccupied(avId)
        self.b_setMovie(FishGlobals.EnterMovie)
        self.acceptOnce(self.air.getAvatarExitEvent(avId), self.__handleUnexpectedExit, extraArgs=[avId])
        return True

    def requestExit(self):
        avId = self.air.getAvatarIdFromSender()
        self.requestExitForAvatar(avId)

    def requestExitForAvatar(self, avId):
        if self.avId == avId:
            self.__doExit()
            return True
        else:
            self.notify.debug('requestExit: avatar %s tried to exit spot occupied by %s' % (avId, self.avId))
            return False

    def doCast(self, power, heading):
        avId = self.air.getAvatarIdFromSender()
        self.castForAvatar(avId, power, heading)

    def castForAvatar(self, avId, power, heading):
        if avId != self.avId:
            self.air.writeServerEvent('suspicious', avId, 'DistributedFishingSpotAI.doCast on unowned fishing spot %s' % self.doId)
            return False
        av = self.air.doId2do.get(avId)
        if av is None:
            return False
        power = max(0.0, min(float(power), 1.0))
        heading = max(-FishGlobals.FishingAngleMax,
                      min(float(heading), FishGlobals.FishingAngleMax))
        maxOwnedRod = FishGlobals.clampRodId(av.getFishingRod())
        if self.activeRod < 0 or self.activeRod > maxOwnedRod:
            self.activeRod = maxOwnedRod
        castCost = FishGlobals.getCastCost(self.activeRod)
        if len(av.fishTank) >= av.getMaxFishTank():
            self.b_setMovie(FishGlobals.PullInMovie, FishGlobals.OverTankLimit)
            return False
        if not av.takeMoney(castCost, bUseBank=False):
            self.__doExit()
            return False
        # itemDesc3 is unused by CastMovie in the original protocol, so it can
        # safely tell every client which pole model to display for this cast.
        self.b_setMovie(FishGlobals.CastMovie, FishGlobals.Nothing, 0, 0,
                        self.activeRod, power, heading)
        return True

    def selectRodForAvatar(self, avId, requestedRod):
        if avId != self.avId:
            self.air.writeServerEvent(
                'suspicious', avId,
                'DistributedFishingSpotAI rod selection on unowned fishing spot %s' % self.doId)
            return False
        av = self.air.doId2do.get(avId)
        if av is None:
            return False
        maxOwnedRod = FishGlobals.clampRodId(av.getFishingRod())
        requestedRod = FishGlobals.clampRodId(requestedRod)
        if requestedRod > maxOwnedRod:
            self.air.writeServerEvent(
                'suspicious', avId,
                'DistributedFishingSpotAI requested unowned rod %s (owns through %s)' %
                (requestedRod, maxOwnedRod))
            requestedRod = maxOwnedRod
        self.activeRod = requestedRod
        return True

    def catchForAvatar(self, avId):
        """Resolve one AI avatar cast through the normal reward pipeline."""
        return self.handlePondHitTarget(avId, 0)

    def handlePondHitTarget(self, avId, targetDoId):
        if avId != self.avId:
            self.air.writeServerEvent('suspicious', avId, 'DistributedFishingSpotAI.handlePondHitTarget on unowned fishing spot %s' % self.doId)
            return False
        av = self.air.doId2do.get(avId)
        if av is None:
            return False
        code, itemDesc1, itemDesc2, itemDesc3 = self.__chooseReward(av)
        self.b_setMovie(FishGlobals.PullInMovie, code, itemDesc1, itemDesc2, itemDesc3)
        return True

    def sellFish(self):
        avId = self.air.getAvatarIdFromSender()
        if avId != self.avId:
            return
        av = self.air.doId2do.get(avId)
        if av is None:
            return
        trophyResult = 0
        numFishCaught = len(av.fishCollection)
        if hasattr(self.air, 'fishManager') and self.air.fishManager:
            trophyResult = self.air.fishManager.creditFishTank(av)
            numFishCaught = len(av.fishCollection)
        else:
            value = av.fishTank.getTotalValue()
            if value > 0:
                av.addMoney(value)
                av.b_setFishTank([], [], [])
        self.sendUpdateToAvatarId(avId, 'sellFishComplete', [trophyResult, numFishCaught])

    def __chooseReward(self, av):
        area = self.pond.getArea()
        item = self.air.questManager.findItemInWater(av, area)
        if item is not None:
            return (FishGlobals.QuestItem, item, 0, 0)

        roll = random.randint(1, 100)
        code = FishGlobals.BootItem
        for cutoff in FishGlobals.SortedProbabilityCutoffs:
            if roll <= cutoff:
                code = FishGlobals.ProbabilityDict[cutoff]
                break

        if code == FishGlobals.FishItem:
            try:
                rarityBonus = 0.0
                eventManager = getattr(self.air, 'fishingEventManager', None)
                if eventManager:
                    rarityBonus = eventManager.getRarityBonus(area)
                success, genus, species, weight = FishGlobals.getRandomFishVitals(
                    area, self.activeRod, rarityBonus=rarityBonus)
            except Exception:
                self.notify.warning('Could not roll a fish for area %s; falling back to boot.' % area)
                success, genus, species, weight = (0, 0, 0, 0)
            if success:
                fish = FishBase.FishBase(genus, species, weight)
                collectionResult = av.fishCollection.collectFish(fish)
                if collectionResult != FishGlobals.COLLECT_NO_UPDATE:
                    av.b_setFishCollection(*av.fishCollection.getNetLists())
                    if collectionResult == FishGlobals.COLLECT_NEW_ENTRY:
                        code = FishGlobals.FishItemNewEntry
                    elif collectionResult == FishGlobals.COLLECT_NEW_RECORD:
                        code = FishGlobals.FishItemNewRecord
                addedToTank = av.addFishToTank(fish)
                if addedToTank:
                    self.air.questManager.toonCaughtFish(av, genus, species, area)
                    if eventManager:
                        eventManager.recordCaughtFish(av, area, fish)
                return (code, genus, species, weight)
            code = FishGlobals.BootItem

        if code == FishGlobals.JellybeanItem:
            amount = FishGlobals.Rod2JellybeanDict.get(self.activeRod, FishGlobals.Rod2JellybeanDict[0])
            av.addMoney(amount)
            return (FishGlobals.JellybeanItem, amount, 0, 0)

        return (FishGlobals.BootItem, 0, 0, 0)

    def __handleUnexpectedExit(self, avId):
        if self.avId == avId:
            self.__doExit()

    def __doExit(self):
        avId = self.avId
        if not avId:
            return
        if self.exitPending:
            return
        self.exitPending = 1
        self.ignore(self.air.getAvatarExitEvent(avId))
        self.b_setMovie(FishGlobals.ExitMovie)
        taskMgr.doMethodLater(EXIT_MOVIE_CLEAR_DELAY, self.__finishExit, self.uniqueName('finishExit'), extraArgs=[avId])

    def __finishExit(self, avId):
        if self.avId == avId:
            self.b_setOccupied(0)
        else:
            self.exitPending = 0
        return Task.done
