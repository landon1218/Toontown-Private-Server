from direct.distributed.DistributedObjectAI import DistributedObjectAI
from direct.distributed.ClockDelta import globalClockDelta
from direct.directnotify import DirectNotifyGlobal
from toontown.suit import SellbotBossGlobals
import random


class DistributedSellbotBarrelCogAI(DistributedObjectAI):
    """A sellbot that flies onto a side ledge during the VP's third round and
    hurls the un-used laugh-barrel prop at random toons. Toons can destroy it
    with pies (tier-based hit points). Managed by DistributedSellbotBossAI."""
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedSellbotBarrelCogAI')

    def __init__(self, air, boss, slot, dnaString, level):
        DistributedObjectAI.__init__(self, air)
        self.boss = boss
        self.slot = slot
        self.dnaString = dnaString
        self.level = level
        self.maxHits = SellbotBossGlobals.getBarrelCogMaxHits(level)
        self.hits = 0
        self.lastHitTime = 0
        self.exploding = 0

    def getBossCogId(self):
        return self.boss.doId

    def getDNAString(self):
        return self.dnaString

    def getSlot(self):
        return self.slot

    def getMaxHits(self):
        return self.maxHits

    def getHits(self):
        return self.hits

    def generate(self):
        DistributedObjectAI.generate(self)
        self.__waitForNextToss()

    def delete(self):
        taskMgr.remove(self.uniqueName('BarrelToss'))
        DistributedObjectAI.delete(self)

    # --- Barrel throwing ---------------------------------------------------
    def __waitForNextToss(self):
        taskName = self.uniqueName('BarrelToss')
        taskMgr.remove(taskName)
        delay = random.uniform(SellbotBossGlobals.BarrelCogTossMin, SellbotBossGlobals.BarrelCogTossMax)
        taskMgr.doMethodLater(delay, self.__doToss, taskName)

    def __doToss(self, task):
        if self.exploding:
            return
        if not self.boss or self.boss.getCurrentOrNextState() != 'BattleThree':
            return
        toons = [toonId for toonId in self.boss.involvedToons if self.air.doId2do.get(toonId)]
        if toons:
            target = self.air.doId2do.get(random.choice(toons))
            if target:
                pos = target.getPos()
                timestamp = globalClockDelta.getFrameNetworkTime()
                self.sendUpdate('throwBarrel', [pos[0], pos[1], pos[2], timestamp])
        self.__waitForNextToss()

    def hitByBarrel(self):
        # Sent by the client whose local toon was caught in the barrel splash.
        avId = self.air.getAvatarIdFromSender()
        if self.exploding:
            return
        if not self.boss or avId not in self.boss.involvedToons:
            return
        toon = self.air.doId2do.get(avId)
        if toon:
            self.boss.damageToon(toon, SellbotBossGlobals.BarrelDamage)

    # --- Taking pie hits ---------------------------------------------------
    def hitCog(self):
        avId = self.air.getAvatarIdFromSender()
        if self.exploding:
            return
        if not self.boss or avId not in self.boss.involvedToons:
            return
        now = globalClock.getFrameTime()
        if now - self.lastHitTime < SellbotBossGlobals.BarrelCogHitCooldown:
            return
        self.lastHitTime = now
        self.hits += 1
        if self.hits >= self.maxHits:
            self.__explode()
        else:
            self.sendUpdate('setHits', [self.hits])

    def __explode(self):
        if self.exploding:
            return
        self.exploding = 1
        taskMgr.remove(self.uniqueName('BarrelToss'))
        self.sendUpdate('setHits', [self.maxHits])
        self.sendUpdate('setExploding', [])
        if self.boss:
            self.boss.barrelCogDied(self)
        # Give clients time to play the explosion before the object goes away.
        taskMgr.doMethodLater(2.0, self.__requestDelete, self.uniqueName('BarrelExplodeDelete'))

    def __requestDelete(self, task):
        self.requestDelete()
