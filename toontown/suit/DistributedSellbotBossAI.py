from otp.ai.AIBaseGlobal import *
from direct.distributed.ClockDelta import *
from toontown.suit import DistributedBossCogAI
from direct.directnotify import DirectNotifyGlobal
from otp.avatar import DistributedAvatarAI
from toontown.suit import DistributedSuitAI
from toontown.battle import BattleExperienceAI
from direct.fsm import FSM
from toontown.toonbase import ToontownGlobals
from toontown.toon import InventoryBase
from toontown.toonbase import TTLocalizer
from toontown.battle import BattleBase
from toontown.toon import NPCToons
from toontown.suit import SellbotBossGlobals
from toontown.suit import SuitDNA
from toontown.suit import DistributedSellbotBarrelCogAI
from toontown.suit import BossBattleWaveConfig
from toontown.coghq import CogDisguiseGlobals
import random

class DistributedSellbotBossAI(DistributedBossCogAI.DistributedBossCogAI, FSM.FSM):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedSellbotBossAI')
    limitHitCount = 6
    numPies = ToontownGlobals.FullPies

    def __init__(self, air):
        DistributedBossCogAI.DistributedBossCogAI.__init__(self, air, 's')
        FSM.FSM.__init__(self, 'DistributedSellbotBossAI')
        self.doobers = []
        self.nerfed = ToontownGlobals.SELLBOT_NERF_HOLIDAY in self.air.holidayManager.currentHolidays
        if self.nerfed:
            self.bossMaxDamage = ToontownGlobals.SellbotBossMaxDamageNerfed
            self.pieHitToonup = SellbotBossGlobals.PieToonupNerfed
            self.pieDamageMult = SellbotBossGlobals.PieDamageMultNerfed
            self.hitCountDamage = SellbotBossGlobals.HitCountDamageNerfed
        else:
            self.bossMaxDamage = ToontownGlobals.SellbotBossMaxDamage
            self.pieHitToonup = SellbotBossGlobals.PieToonup
            self.pieDamageMult = SellbotBossGlobals.PieDamageMult
            self.hitCountDamage = SellbotBossGlobals.HitCountDamage
        self.recoverRate = 0
        self.recoverStartTime = 0
        self.lastHitTime = 0
        self.barrelCogs = []

    def generateWithRequired(self, zoneId):
        self.numRentalDiguises, self.numNormalDiguises = self.countDisguises()
        self.__setCagedToonNpcId()
        DistributedBossCogAI.DistributedBossCogAI.generateWithRequired(self, zoneId)
        from toontown.bots import BotBosses
        self.botBossController = BotBosses.SellbotVPControllerAI(self)
        self.botBossController.start()

    def delete(self):
        controller = getattr(self, 'botBossController', None)
        if controller is not None:
            controller.destroy()
            self.botBossController = None
        self.destroyEasyModeBarrels()
        self.__cleanupBarrelCogs()
        return DistributedBossCogAI.DistributedBossCogAI.delete(self)

    def getHoodId(self):
        return ToontownGlobals.SellbotHQ

    def getCagedToonNpcId(self):
        return self.cagedToonNpcId

    def __setCagedToonNpcId(self):

        def npcFriendsMaxStars(stars):
            return [ id for id in list(NPCToons.npcFriends.keys()) if NPCToons.getNPCTrackLevelHpRarity(id)[3] <= stars ]

        if self.numRentalDiguises >= 4:
            self.cagedToonNpcId = random.choice(NPCToons.npcFriendsMinMaxStars(3, 3))
        else:
            if 1 <= self.numRentalDiguises <= 3:
                self.cagedToonNpcId = random.choice(NPCToons.npcFriendsMinMaxStars(3, 4))
            else:
                self.cagedToonNpcId = random.choice(NPCToons.npcFriendsMinMaxStars(3, 5))

    def magicWordHit(self, damage, avId):
        if self.attackCode != ToontownGlobals.BossCogDizzyNow:
            self.hitBossInsides()
        self.hitBoss(damage)

    def hitBoss(self, bossDamage):
        avId = self.air.getAvatarIdFromSender()
        if not self.validate(avId, avId in self.involvedToons, 'DistributedSellbotBossAI.hitBoss from unknown avatar'):
            return
        self.validate(avId, bossDamage == 1, 'invalid bossDamage %s' % bossDamage)
        bossDamage = int(round(bossDamage * self.pieDamageMult))
        if bossDamage < 1:
            return
        currState = self.getCurrentOrNextState()
        if currState != 'BattleThree':
            return
        if self.attackCode != ToontownGlobals.BossCogDizzyNow:
            return
        bossDamage = min(self.getBossDamage() + bossDamage, self.bossMaxDamage)
        self.b_setBossDamage(bossDamage, 0, 0)
        self.lastHitTime = globalClock.getFrameTime()
        if self.bossDamage >= self.bossMaxDamage:
            self.setState('NearVictory')
        else:
            self.__recordHit()

    def hitBossInsides(self):
        avId = self.air.getAvatarIdFromSender()
        if not self.validate(avId, avId in self.involvedToons, 'hitBossInsides from unknown avatar'):
            return
        currState = self.getCurrentOrNextState()
        if currState != 'BattleThree':
            return
        self.b_setAttackCode(ToontownGlobals.BossCogDizzyNow)
        self.b_setBossDamage(self.getBossDamage(), 0, 0)
        self.lastHitTime = globalClock.getFrameTime()

    def hitToon(self, toonId):
        avId = self.air.getAvatarIdFromSender()
        if not self.validate(avId, avId != toonId, 'hitToon on self'):
            return
        if avId not in self.involvedToons or toonId not in self.involvedToons:
            return
        toon = self.air.doId2do.get(toonId)
        if toon:
            self.healToon(toon, self.pieHitToonup)

    def getDamageMultiplier(self):
        if self.nerfed:
            return SellbotBossGlobals.AttackMultNerfed
        else:
            return SellbotBossGlobals.AttackMult

    def getVpPlayerCount(self):
        return max(1, min(8, len(self.involvedToons)))

    def getVpTimeScale(self):
        toonCount = self.getVpPlayerCount()
        if toonCount < 6:
            return min(1.75, 1.0 + (6 - toonCount) * 0.15)
        elif toonCount > 6:
            return max(0.85, 1.0 - (toonCount - 6) * 0.075)
        return 1.0

    def getScaledBossAttackDelay(self, attackCode, delayTime):
        return delayTime * self.getVpTimeScale()

    def getScaledBossDizzyTime(self, delayTime):
        return delayTime * self.getVpTimeScale()

    def shouldGenerateEmptyBattleSideSuits(self):
        return False

    def touchCage(self):
        avId = self.air.getAvatarIdFromSender()
        currState = self.getCurrentOrNextState()
        if currState != 'BattleThree' and currState != 'NearVictory':
            return
        if not self.validate(avId, avId in self.involvedToons, 'touchCage from unknown avatar'):
            return
        toon = simbase.air.doId2do.get(avId)
        if toon:
            toon.b_setNumPies(self.numPies)
            toon.__touchedCage = 1
            self.__goodJump(avId)

    def finalPieSplat(self):
        if self.state != 'NearVictory':
            return
        self.b_setState('Victory')

    def doNextAttack(self, task):
        if self.attackCode == ToontownGlobals.BossCogDizzyNow:
            attackCode = ToontownGlobals.BossCogRecoverDizzyAttack
        else:
            attackCode = random.choice([ToontownGlobals.BossCogAreaAttack, ToontownGlobals.BossCogFrontAttack, ToontownGlobals.BossCogDirectedAttack, ToontownGlobals.BossCogDirectedAttack, ToontownGlobals.BossCogDirectedAttack, ToontownGlobals.BossCogDirectedAttack])
        if attackCode == ToontownGlobals.BossCogAreaAttack:
            self.__doAreaAttack()
        else:
            if attackCode == ToontownGlobals.BossCogDirectedAttack:
                self.__doDirectedAttack()
            else:
                self.b_setAttackCode(attackCode)

    def __doAreaAttack(self):
        self.b_setAttackCode(ToontownGlobals.BossCogAreaAttack)
        if self.recoverRate:
            newRecoverRate = min(200, self.recoverRate * 1.2)
        else:
            newRecoverRate = 2
        now = globalClock.getFrameTime()
        self.b_setBossDamage(self.getBossDamage(), newRecoverRate, now)

    def __doDirectedAttack(self):
        if self.nearToons:
            toonId = random.choice(self.nearToons)
            self.b_setAttackCode(ToontownGlobals.BossCogDirectedAttack, toonId)
        else:
            self.__doAreaAttack()

    def b_setBossDamage(self, bossDamage, recoverRate, recoverStartTime):
        self.d_setBossDamage(bossDamage, recoverRate, recoverStartTime)
        self.setBossDamage(bossDamage, recoverRate, recoverStartTime)

    def setBossDamage(self, bossDamage, recoverRate, recoverStartTime):
        self.bossDamage = bossDamage
        self.recoverRate = recoverRate
        self.recoverStartTime = recoverStartTime

    def getBossDamage(self):
        now = globalClock.getFrameTime()
        elapsed = now - self.recoverStartTime
        return int(max(self.bossDamage - self.recoverRate * elapsed / 60.0, 0))

    def d_setBossDamage(self, bossDamage, recoverRate, recoverStartTime):
        timestamp = globalClockDelta.localToNetworkTime(recoverStartTime)
        self.sendUpdate('setBossDamage', [bossDamage, recoverRate, timestamp])

    def waitForNextStrafe(self, delayTime):
        currState = self.getCurrentOrNextState()
        if currState == 'BattleThree':
            taskName = self.uniqueName('NextStrafe')
            taskMgr.remove(taskName)
            taskMgr.doMethodLater(delayTime, self.doNextStrafe, taskName)

    def stopStrafes(self):
        taskName = self.uniqueName('NextStrafe')
        taskMgr.remove(taskName)

    def doNextStrafe(self, task):
        if self.attackCode != ToontownGlobals.BossCogDizzyNow:
            side = random.choice([0, 1])
            direction = random.choice([0, 1])
            self.sendUpdate('doStrafe', [side, direction])
        delayTime = 9 * self.getVpTimeScale()
        self.waitForNextStrafe(delayTime)

    def __sendDooberIds(self):
        dooberIds = []
        for suit in self.doobers:
            dooberIds.append(suit.doId)

        self.sendUpdate('setDooberIds', [dooberIds])

    def d_cagedToonBattleThree(self, index, avId):
        self.sendUpdate('cagedToonBattleThree', [index, avId])

    def formatReward(self):
        return str(self.cagedToonNpcId)

    def makeBattleOneBattles(self):
        self.postBattleState = 'RollToBattleTwo'
        self.initializeBattles(1, ToontownGlobals.SellbotBossBattleOnePosHpr)
    
    @staticmethod
    def getEndOfBattleMovieDuration():
        return 5

    def generateSuits(self, battleNumber):
        return self.__generateSellbotVpBattleSuits(battleNumber, 3)

    def generateSuitsForTeam(self, battleNumber, teamSize):
        configuredSuits = BossBattleWaveConfig.makeWaveSuits(self.air, self.zoneId, 'sellbot_vp', battleNumber, teamSize, self.dna.dept)
        if configuredSuits is not None:
            return configuredSuits
        return self.__generateSellbotVpBattleSuits(battleNumber, teamSize)

    def __getSellbotVpBattleSuitCount(self, teamSize):
        teamSize = max(1, min(4, teamSize))
        if teamSize >= 3:
            return 3
        return 2

    def __getSellbotVpBattleSuitLevel(self, battleNumber):
        if battleNumber == 1:
            return random.randint(5, 7)
        return random.randint(6, 8)

    def __makeSellbotVpBattleSuit(self, battleNumber):
        suitLevel = self.__getSellbotVpBattleSuitLevel(battleNumber)
        suitType = SuitDNA.getRandomSuitType(suitLevel)
        suit = DistributedSuitAI.DistributedSuitAI(self.air, None)
        suit.dna = SuitDNA.SuitDNA()
        suit.dna.newSuitRandom(suitType, self.dna.dept)
        suit.setLevel(suitLevel)
        suit.generateWithRequired(self.zoneId)
        if battleNumber == 2:
            suit.b_setSkelecog(1)
        return suit

    def __generateSellbotVpBattleSuits(self, battleNumber, teamSize):
        if teamSize <= 0:
            return {'activeSuits': [], 'reserveSuits': []}
        suitCount = self.__getSellbotVpBattleSuitCount(teamSize)
        activeSuits = []
        for _index in range(suitCount):
            activeSuits.append(self.__makeSellbotVpBattleSuit(battleNumber))
        return {'activeSuits': activeSuits, 'reserveSuits': []}

    def __getSuitStrength(self, suit):
        return (getattr(suit, 'maxHP', 0), getattr(suit, 'level', 0), getattr(suit, 'doId', 0))

    def __deleteSuit(self, suit):
        if suit:
            suit.requestDelete()

    def __makeExtraSuitFromTemplate(self, template):
        suit = DistributedSuitAI.DistributedSuitAI(self.air, None)
        suit.dna = SuitDNA.SuitDNA()
        suit.dna.newSuit(template.dna.name)
        suit.setLevel(template.getActualLevel())
        suit.setSkeleRevives(template.getSkeleRevives())
        if template.getSkelecog():
            suit.setSkelecog(1)
        suit.generateWithRequired(self.zoneId)
        return suit

    def __scaleSuitHandlesForTeam(self, suitHandles, teamSize, battleNumber):
        activeSuits = suitHandles.get('activeSuits', [])
        reserveSuits = suitHandles.get('reserveSuits', [])
        allSuits = activeSuits + [info[0] for info in reserveSuits]
        totalSuits = len(allSuits)
        if teamSize <= 0 or totalSuits <= 0:
            for suit in allSuits:
                self.__deleteSuit(suit)
            return {'activeSuits': [], 'reserveSuits': []}

        teamSize = max(1, min(4, teamSize))
        targetTotal = int(round(totalSuits * (float(teamSize) / 3.0)))
        targetTotal = max(1, targetTotal)

        if targetTotal == totalSuits:
            return suitHandles

        if targetTotal < totalSuits:
            activeTarget = min(len(activeSuits), targetTotal)
            if activeTarget < min(2, targetTotal) and len(activeSuits) >= min(2, targetTotal):
                activeTarget = min(2, targetTotal)
            keptActive = sorted(activeSuits, key=self.__getSuitStrength, reverse=True)[:activeTarget]
            remainingTarget = targetTotal - len(keptActive)
            keptReserve = sorted(reserveSuits, key=lambda info: info[1])[:remainingTarget]
            kept = set(keptActive + [info[0] for info in keptReserve])
            for suit in allSuits:
                if suit not in kept:
                    self.__deleteSuit(suit)
            return {'activeSuits': keptActive, 'reserveSuits': keptReserve}

        extraNeeded = targetTotal - totalSuits
        templates = sorted(allSuits, key=self.__getSuitStrength, reverse=True)
        if not templates:
            return suitHandles
        nextJoinChance = 50
        if reserveSuits:
            nextJoinChance = max([info[1] for info in reserveSuits]) + 10
        for i in range(extraNeeded):
            template = templates[i % len(templates)]
            extraSuit = self.__makeExtraSuitFromTemplate(template)
            reserveSuits.append((extraSuit, min(100, nextJoinChance + i * 10)))
        return {'activeSuits': activeSuits, 'reserveSuits': reserveSuits}

    def removeToon(self, avId):
        toon = simbase.air.doId2do.get(avId)
        if toon:
            toon.b_setNumPies(0)
        DistributedBossCogAI.DistributedBossCogAI.removeToon(self, avId)

    def enterOff(self):
        DistributedBossCogAI.DistributedBossCogAI.enterOff(self)
        self.__resetDoobers()

    def enterElevator(self):
        DistributedBossCogAI.DistributedBossCogAI.enterElevator(self)
        self.b_setBossDamage(0, 0, 0)
        if self.nerfed:
            self.createEasyModeBarrels()

    def enterIntroduction(self):
        DistributedBossCogAI.DistributedBossCogAI.enterIntroduction(self)
        self.__makeDoobers()
        self.b_setBossDamage(0, 0, 0)

    def exitIntroduction(self):
        DistributedBossCogAI.DistributedBossCogAI.exitIntroduction(self)
        self.__resetDoobers()

    def enterRollToBattleTwo(self):
        self.divideToons()
        self.barrier = self.beginBarrier('RollToBattleTwo', self.involvedToons, 45, self.__doneRollToBattleTwo)

    def __doneRollToBattleTwo(self, avIds):
        self.b_setState('PrepareBattleTwo')

    def exitRollToBattleTwo(self):
        self.ignoreBarrier(self.barrier)

    def enterPrepareBattleTwo(self):
        self.barrier = self.beginBarrier('PrepareBattleTwo', self.involvedToons, 30, self.__donePrepareBattleTwo)
        self.makeBattleTwoBattles()

    def __donePrepareBattleTwo(self, avIds):
        self.b_setState('BattleTwo')

    def exitPrepareBattleTwo(self):
        self.ignoreBarrier(self.barrier)

    def makeBattleTwoBattles(self):
        self.postBattleState = 'PrepareBattleThree'
        self.initializeBattles(2, ToontownGlobals.SellbotBossBattleTwoPosHpr)

    def enterBattleTwo(self):
        if self.battleA:
            self.battleA.startBattle(self.toonsA, self.suitsA)
        if self.battleB:
            self.battleB.startBattle(self.toonsB, self.suitsB)

    def exitBattleTwo(self):
        self.resetBattles()

    def enterPrepareBattleThree(self):
        self.barrier = self.beginBarrier('PrepareBattleThree', self.involvedToons, 30, self.__donePrepareBattleThree)

    def __donePrepareBattleThree(self, avIds):
        self.b_setState('BattleThree')

    def exitPrepareBattleThree(self):
        self.ignoreBarrier(self.barrier)

    def enterBattleThree(self):
        self.resetBattles()
        self.setPieType()
        self.b_setBossDamage(0, 0, 0)
        self.battleThreeStart = globalClock.getFrameTime()
        for toonId in self.involvedToons:
            toon = simbase.air.doId2do.get(toonId)
            if toon:
                toon.__touchedCage = 0

        self.waitForNextAttack(self.getScaledBossAttackDelay(None, 5))
        self.waitForNextStrafe(9 * self.getVpTimeScale())
        self.cagedToonDialogIndex = 100
        self.__saySomethingLater()
        self.lastHitTime = globalClock.getFrameTime()
        self.__waitForCrawlBack()
        self.__makeBarrelCogs()

    def __saySomething(self, task=None):
        index = None
        avId = 0
        if len(self.involvedToons) == 0:
            return
        avId = random.choice(self.involvedToons)
        toon = simbase.air.doId2do.get(avId)
        if toon.__touchedCage:
            if self.cagedToonDialogIndex <= TTLocalizer.CagedToonBattleThreeMaxAdvice:
                index = self.cagedToonDialogIndex
                self.cagedToonDialogIndex += 1
            elif random.random() < 0.2:
                index = random.randrange(100, TTLocalizer.CagedToonBattleThreeMaxAdvice + 1)
        else:
            index = random.randrange(20, TTLocalizer.CagedToonBattleThreeMaxTouchCage + 1)
        if index:
            self.d_cagedToonBattleThree(index, avId)
        self.__saySomethingLater()
        return

    def __saySomethingLater(self, delayTime=15):
        taskName = self.uniqueName('CagedToonSaySomething')
        taskMgr.remove(taskName)
        taskMgr.doMethodLater(delayTime, self.__saySomething, taskName)

    def __goodJump(self, avId):
        currState = self.getCurrentOrNextState()
        if currState != 'BattleThree':
            return
        index = random.randrange(10, TTLocalizer.CagedToonBattleThreeMaxGivePies + 1)
        self.d_cagedToonBattleThree(index, avId)
        self.__saySomethingLater()

    def __waitForCrawlBack(self):
        taskName = self.uniqueName('CrawlBack')
        taskMgr.remove(taskName)
        taskMgr.doMethodLater(1, self.__checkCrawlBack, taskName)

    def __checkCrawlBack(self, task):
        if self.getCurrentOrNextState() != 'BattleThree':
            return
        now = globalClock.getFrameTime()
        # While stunned the toons are actively hitting him, so hold position.
        # If he's already recovering (e.g. from an area attack) leave that be.
        if self.attackCode != ToontownGlobals.BossCogDizzyNow and not self.recoverRate:
            idle = now - self.lastHitTime
            if idle >= SellbotBossGlobals.BossCrawlBackDelay and self.getBossDamage() > 0:
                self.b_setBossDamage(self.getBossDamage(), SellbotBossGlobals.BossCrawlBackRate, now)
        self.__waitForCrawlBack()

    def __getBarrelCogCap(self):
        # One side cog per involved toon (never more slots than we defined).
        return min(len(self.involvedToons), len(SellbotBossGlobals.BarrelCogSlots))

    def __getFreeBarrelSlot(self):
        used = set(cog.slot for cog in self.barrelCogs)
        for slot in range(len(SellbotBossGlobals.BarrelCogSlots)):
            if slot not in used:
                return slot
        return None

    def __makeOneBarrelCog(self, slot):
        level = random.randint(1, 8)
        dna = SuitDNA.SuitDNA()
        dna.newSuitRandom(level, self.dna.dept)
        cog = DistributedSellbotBarrelCogAI.DistributedSellbotBarrelCogAI(self.air, self, slot, dna.makeNetString(), level)
        cog.generateWithRequired(self.zoneId)
        self.barrelCogs.append(cog)

    def __makeBarrelCogs(self):
        self.__cleanupBarrelCogs()
        for _index in range(self.__getBarrelCogCap()):
            slot = self.__getFreeBarrelSlot()
            if slot is not None:
                self.__makeOneBarrelCog(slot)

    def barrelCogDied(self, cog):
        if cog in self.barrelCogs:
            self.barrelCogs.remove(cog)
        if self.getCurrentOrNextState() == 'BattleThree':
            taskMgr.doMethodLater(SellbotBossGlobals.BarrelCogRespawnDelay, self.__respawnBarrelCog, self.uniqueName('BarrelRespawn-%d' % cog.slot))

    def __respawnBarrelCog(self, task):
        if self.getCurrentOrNextState() != 'BattleThree':
            return
        if len(self.barrelCogs) >= self.__getBarrelCogCap():
            return
        slot = self.__getFreeBarrelSlot()
        if slot is not None:
            self.__makeOneBarrelCog(slot)

    def __cleanupBarrelCogs(self):
        for slot in range(len(SellbotBossGlobals.BarrelCogSlots)):
            taskMgr.remove(self.uniqueName('BarrelRespawn-%d' % slot))
        for cog in self.barrelCogs:
            cog.requestDelete()
        self.barrelCogs = []

    def exitBattleThree(self):
        self.stopAttacks()
        self.stopStrafes()
        taskMgr.remove(self.uniqueName('CrawlBack'))
        self.__cleanupBarrelCogs()
        taskName = self.uniqueName('CagedToonSaySomething')
        taskMgr.remove(taskName)

    def enterNearVictory(self):
        self.resetBattles()

    def exitNearVictory(self):
        pass

    def enterVictory(self):
        self.resetBattles()
        self.suitsKilled.append({'type': None, 'level': None, 'track': self.dna.dept, 'isSkelecog': 0, 'isForeman': 0, 'isVP': 1, 'isCFO': 0, 'isSupervisor': 0, 'isVirtual': 0, 'activeToons': self.involvedToons[:]})
        self.barrier = self.beginBarrier('Victory', self.involvedToons, 10, self.__doneVictory)
        return

    def __doneVictory(self, avIds):
        self.d_setBattleExperience()
        self.b_setState('Reward')
        BattleExperienceAI.assignRewards(self.involvedToons, self.toonSkillPtsGained, self.suitsKilled, ToontownGlobals.dept2cogHQ(self.dept), self.helpfulToons)
        for toonId in self.involvedToons:
            toon = self.air.doId2do.get(toonId)
            if toon:
                configMax = simbase.config.GetInt('max-sos-cards', 16)
                if configMax == 8:
                    maxNumCalls = 1
                else:
                    maxNumCalls = 2
                maxNumCalls *= self.getBossRewardMultiplier(toon)
                if not toon.attemptAddNPCFriend(self.cagedToonNpcId, numCalls=maxNumCalls):
                    self.notify.info('%s.unable to add NPCFriend %s to %s.' % (self.doId, self.cagedToonNpcId, toonId))
                promoted = self.awardBossPromotion(toon)
                self.sendUpdateToAvatarId(toonId, 'toonPromoted', [promoted])

    def exitVictory(self):
        self.takeAwayPies()

    def enterFrolic(self):
        DistributedBossCogAI.DistributedBossCogAI.enterFrolic(self)
        self.b_setBossDamage(0, 0, 0)

    def __resetDoobers(self):
        for suit in self.doobers:
            suit.requestDelete()

        self.doobers = []

    def __makeDoobers(self):
        self.__resetDoobers()
        for i in range(8):
            suit = DistributedSuitAI.DistributedSuitAI(self.air, None)
            level = random.randrange(len(SuitDNA.suitsPerLevel))
            suit.dna = SuitDNA.SuitDNA()
            suit.dna.newSuitRandom(level=level, dept=self.dna.dept)
            suit.setLevel(level)
            suit.generateWithRequired(self.zoneId)
            self.doobers.append(suit)

        self.__sendDooberIds()
        return

    def setPieType(self):
        for toonId in self.involvedToons:
            toon = simbase.air.doId2do.get(toonId)
            if toon:
                toon.d_setPieType(4)

    def takeAwayPies(self):
        for toonId in self.involvedToons:
            toon = simbase.air.doId2do.get(toonId)
            if toon:
                toon.b_setNumPies(0)

    def __recordHit(self):
        now = globalClock.getFrameTime()
        self.hitCount += 1
        if self.hitCount < self.limitHitCount or self.bossDamage < self.hitCountDamage:
            return
        self.b_setAttackCode(ToontownGlobals.BossCogRecoverDizzyAttack)

    def createEasyModeBarrels(self):
        self.barrels = []
        for entId, entDef in SellbotBossGlobals.BarrelDefs.items():
            barrelType = entDef['type']
            barrel = barrelType(self.air, entId)
            SellbotBossGlobals.setBarrelAttr(barrel, entId)
            barrel.generateWithRequired(self.zoneId)
            self.barrels.append(barrel)

    def destroyEasyModeBarrels(self):
        if hasattr(self, 'barrels') and self.barrels:
            for barrel in self.barrels:
                barrel.requestDelete()

            self.barrels = []

    def getNextState(self):
        currState = self.getCurrentOrNextState()
        if currState == "Elevator":
            return "Introduction"
        elif currState == "Introduction":
            return "BattleOne"
        elif currState == "BattleOne":
            return "RollToBattleTwo"
        elif currState == "RollToBattleTwo":
            return "PrepareBattleTwo"
        elif currState in ("PrepareBattleTwo", "BattleTwo"):
            return "PrepareBattleThree"
        elif currState in ("PrepareBattleThree", "BattleThree", "NearVictory"):
            return "Victory"
        # Do not skip Victory, weird stuff may happen, like not collecting their rewards.
        elif currState == "Reward":
            return "Epilogue"
        
        return None
