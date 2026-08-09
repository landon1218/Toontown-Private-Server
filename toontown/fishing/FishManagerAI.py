from direct.directnotify import DirectNotifyGlobal
from toontown.fishing import FishGlobals
from toontown.quest import QuestRewardCounter


class FishManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('FishManagerAI')

    def __init__(self, air):
        self.air = air

    def creditFishTank(self, av):
        """Sell a toon's current fish tank and credit any new collection/trophy progress.

        Returns true when the sale awards at least one new fishing trophy.  The
        fisherman and pet clerk use that return value to choose the trophy movie.
        """
        if av is None or av.fishTank is None:
            return 0

        tankFish = list(av.fishTank.getFish())
        if not tankFish:
            return 0

        value = self.__getTankValue(av, tankFish)
        oldTrophies = list(getattr(av, 'fishingTrophies', []))
        collectionChanged = 0

        for fish in tankFish:
            collectResult = av.fishCollection.collectFish(fish)
            if collectResult != FishGlobals.COLLECT_NO_UPDATE:
                collectionChanged = 1

        if collectionChanged:
            av.b_setFishCollection(*av.fishCollection.getNetLists())

        newTrophies = self.__calcFishingTrophies(av)
        awardedTrophy = any(trophy not in oldTrophies for trophy in newTrophies)
        if newTrophies != oldTrophies:
            av.b_setFishingTrophies(newTrophies)
            self.__refreshFishingLaffBoost(av)

        if value > 0:
            value = av.addMoney(value)
        av.b_setFishTank([], [], [])
        eventManager = getattr(self.air, 'fishingEventManager', None)
        if eventManager:
            eventManager.clearSoldFish(av, tankFish)

        self.air.writeServerEvent('fishing-sell', av.doId, '%s|%s|%s|%s' % (
            len(tankFish), value, len(av.fishCollection), len(newTrophies)))
        return int(awardedTrophy)

    def __getTankValue(self, av, tankFish):
        eventManager = getattr(self.air, 'fishingEventManager', None)
        value = 0
        for fish in tankFish:
            fishValue = FishGlobals.getValue(fish.getGenus(), fish.getSpecies(), fish.getWeight(), av=av)
            if eventManager:
                fishValue = eventManager.applyHotPondValueBonus(fishValue, av, fish)
            value += fishValue
        return value

    def __calcFishingTrophies(self, av):
        numFish = len(av.fishCollection)
        numTrophies = min(numFish // FishGlobals.FISH_PER_BONUS, len(FishGlobals.TrophyDict))
        return list(range(numTrophies))

    def __refreshFishingLaffBoost(self, av):
        qrc = QuestRewardCounter.QuestRewardCounter()
        oldMaxHp = av.getMaxHp()
        qrc.fixAvatar(av)
        if av.getMaxHp() > oldMaxHp:
            av.toonUp(av.getMaxHp())
