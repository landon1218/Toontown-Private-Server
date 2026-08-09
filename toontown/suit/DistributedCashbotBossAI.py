from panda3d.core import *
from direct.directnotify import DirectNotifyGlobal
from toontown.toonbase import ToontownGlobals
from toontown.coghq import DistributedCashbotBossCraneAI
from toontown.coghq import DistributedCashbotBossSafeAI
from toontown.suit import DistributedCashbotBossGoonAI
from toontown.coghq import DistributedCashbotBossTreasureAI
from toontown.battle import BattleExperienceAI
from toontown.chat import ResistanceChat
from direct.fsm import FSM
from toontown.suit import DistributedBossCogAI
from toontown.suit import DistributedSuitAI
from toontown.suit import SuitDNA
from toontown.suit import BossBattleWaveConfig
import random, math
import functools

class DistributedCashbotBossAI(DistributedBossCogAI.DistributedBossCogAI, FSM.FSM):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedCashbotBossAI')
    maxGoons = 8

    def __init__(self, air):
        DistributedBossCogAI.DistributedBossCogAI.__init__(self, air, 'm')
        FSM.FSM.__init__(self, 'DistributedCashbotBossAI')
        self.cranes = None
        self.safes = None
        self.goons = None
        self.treasures = {}
        self.grabbingTreasures = {}
        self.recycledTreasures = []
        self.healAmount = 0
        self.rewardId = ResistanceChat.getRandomId()
        self.rewardedToons = []
        self.scene = NodePath('scene')
        self.reparentTo(self.scene)
        cn = CollisionNode('walls')
        cs = CollisionSphere(0, 0, 0, 13)
        cn.addSolid(cs)
        cs = CollisionInvSphere(0, 0, 0, 42)
        cn.addSolid(cs)
        self.attachNewNode(cn)
        self.heldObject = None
        self.waitingForHelmet = 0
        self.avatarHelmets = {}
        self.bossMaxDamage = ToontownGlobals.CashbotBossMaxDamage
        return

    def generate(self):
        DistributedBossCogAI.DistributedBossCogAI.generate(self)
        if __dev__:
            self.scene.reparentTo(self.getRender())

    def getHoodId(self):
        return ToontownGlobals.CashbotHQ

    def formatReward(self):
        return str(self.rewardId)

    def makeBattleOneBattles(self):
        self.postBattleState = 'PrepareBattleThree'
        self.initializeBattles(1, ToontownGlobals.CashbotBossBattleOnePosHpr)

    def generateSuits(self, battleNumber):
        cogs = self.invokeSuitPlanner(11, 0)
        skelecogs = self.invokeSuitPlanner(12, 1)
        activeSuits = cogs['activeSuits'] + skelecogs['activeSuits']
        reserveSuits = cogs['reserveSuits'] + skelecogs['reserveSuits']
        random.shuffle(activeSuits)
        while len(activeSuits) > 4:
            suit = activeSuits.pop()
            reserveSuits.append((suit, 100))

        def compareJoinChance(a, b):
            return cmp(a[1], b[1])

        reserveSuits.sort(key=functools.cmp_to_key(compareJoinChance))
        return {'activeSuits': activeSuits, 'reserveSuits': reserveSuits}


    def getCfoPlayerCount(self):
        return max(1, min(8, len(self.involvedToons)))

    def getCfoTimeScale(self):
        toonCount = self.getCfoPlayerCount()
        if toonCount < 6:
            return min(1.75, 1.0 + (6 - toonCount) * 0.15)
        elif toonCount > 6:
            return max(0.85, 1.0 - (toonCount - 6) * 0.075)
        return 1.0

    def getScaledBossAttackDelay(self, attackCode, delayTime):
        return delayTime * self.getCfoTimeScale()

    def getScaledBossDizzyTime(self, delayTime):
        return delayTime * self.getCfoTimeScale()

    def shouldGenerateEmptyBattleSideSuits(self):
        return False

    def generateSuitsForTeam(self, battleNumber, teamSize):
        configuredSuits = BossBattleWaveConfig.makeWaveSuits(self.air, self.zoneId, 'cashbot_cfo', battleNumber, teamSize, self.dna.dept)
        if configuredSuits is not None:
            return configuredSuits
        suitHandles = self.generateSuits(battleNumber)
        return self.__scaleSuitHandlesForTeam(suitHandles, teamSize, battleNumber)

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

    def getScaledGoonLimit(self, baseLimit):
        toonCount = self.getCfoPlayerCount()
        targetLimit = int(round(baseLimit * (float(toonCount) / 6.0)))
        return max(2, min(baseLimit + 4, targetLimit))

    def getScaledInitialGoonCount(self):
        toonCount = self.getCfoPlayerCount()
        if toonCount <= 1:
            return 1
        elif toonCount <= 3:
            return 2
        elif toonCount <= 5:
            return 3
        return 4

    def getScaledGoonDelay(self, delayTime):
        return delayTime * self.getCfoTimeScale()

    def removeToon(self, avId):
        if self.cranes != None:
            for crane in self.cranes:
                crane.removeToon(avId)

        if self.safes != None:
            for safe in self.safes:
                safe.removeToon(avId)

        if self.goons != None:
            for goon in self.goons:
                goon.removeToon(avId)

        DistributedBossCogAI.DistributedBossCogAI.removeToon(self, avId)
        return

    def __makeBattleThreeObjects(self):
        if self.cranes == None:
            self.cranes = []
            for index in range(len(ToontownGlobals.CashbotBossCranePosHprs)):
                crane = DistributedCashbotBossCraneAI.DistributedCashbotBossCraneAI(self.air, self, index)
                crane.generateWithRequired(self.zoneId)
                self.cranes.append(crane)

        if self.safes == None:
            self.safes = []
            for index in range(len(ToontownGlobals.CashbotBossSafePosHprs)):
                safe = DistributedCashbotBossSafeAI.DistributedCashbotBossSafeAI(self.air, self, index)
                safe.generateWithRequired(self.zoneId)
                self.safes.append(safe)

        if self.goons == None:
            self.goons = []
        return

    def __resetBattleThreeObjects(self):
        if self.cranes != None:
            for crane in self.cranes:
                crane.request('Free')

        if self.safes != None:
            for safe in self.safes:
                safe.request('Initial')

        return

    def __deleteBattleThreeObjects(self):
        if self.cranes != None:
            for crane in self.cranes:
                crane.request('Off')
                crane.requestDelete()

            self.cranes = None
        if self.safes != None:
            for safe in self.safes:
                safe.request('Off')
                safe.requestDelete()

            self.safes = None
        if self.goons != None:
            for goon in self.goons:
                goon.request('Off')
                goon.requestDelete()

            self.goons = None
        return

    def doNextAttack(self, task):
        self.__doDirectedAttack()
        if self.heldObject == None and not self.waitingForHelmet:
            self.waitForNextHelmet()
        return

    def __doDirectedAttack(self):
        if self.toonsToAttack:
            toonId = self.toonsToAttack.pop(0)
            while toonId not in self.involvedToons:
                if not self.toonsToAttack:
                    self.b_setAttackCode(ToontownGlobals.BossCogNoAttack)
                    return
                toonId = self.toonsToAttack.pop(0)

            self.toonsToAttack.append(toonId)
            self.b_setAttackCode(ToontownGlobals.BossCogSlowDirectedAttack, toonId)

    def reprieveToon(self, avId):
        if avId in self.toonsToAttack:
            i = self.toonsToAttack.index(avId)
            del self.toonsToAttack[i]
            self.toonsToAttack.append(avId)

    def makeTreasure(self, goon):
        if self.state != 'BattleThree':
            return
        pos = goon.getPos(self)
        v = Vec3(pos[0], pos[1], 0.0)
        if not v.normalize():
            v = Vec3(1, 0, 0)
        v = v * 27
        angle = random.uniform(0.0, 2.0 * math.pi)
        radius = 10
        dx = radius * math.cos(angle)
        dy = radius * math.sin(angle)
        fpos = self.scene.getRelativePoint(self, Point3(v[0] + dx, v[1] + dy, 0))
        if goon.strength <= 10:
            style = ToontownGlobals.ToontownCentral
            healAmount = 3
        else:
            if goon.strength <= 15:
                style = random.choice([ToontownGlobals.DonaldsDock, ToontownGlobals.DaisyGardens, ToontownGlobals.MinniesMelodyland])
                healAmount = 10
            else:
                style = random.choice([ToontownGlobals.TheBrrrgh, ToontownGlobals.DonaldsDreamland])
                healAmount = 12
        if self.recycledTreasures:
            treasure = self.recycledTreasures.pop(0)
            treasure.d_setGrab(0)
            treasure.b_setGoonId(goon.doId)
            treasure.b_setStyle(style)
            treasure.b_setPosition(pos[0], pos[1], 0)
            treasure.b_setFinalPosition(fpos[0], fpos[1], 0)
        else:
            treasure = DistributedCashbotBossTreasureAI.DistributedCashbotBossTreasureAI(self.air, self, goon, style, fpos[0], fpos[1], 0)
            treasure.generateWithRequired(self.zoneId)
        treasure.healAmount = healAmount
        self.treasures[treasure.doId] = treasure

    def grabAttempt(self, avId, treasureId):
        av = self.air.doId2do.get(avId)
        if not av:
            return
        treasure = self.treasures.get(treasureId)
        if treasure:
            if treasure.validAvatar(av):
                del self.treasures[treasureId]
                treasure.d_setGrab(avId)
                self.grabbingTreasures[treasureId] = treasure
                taskMgr.doMethodLater(5, self.__recycleTreasure, treasure.uniqueName('recycleTreasure'), extraArgs=[treasure])
            else:
                treasure.d_setReject()

    def __recycleTreasure(self, treasure):
        if treasure.doId in self.grabbingTreasures:
            del self.grabbingTreasures[treasure.doId]
            self.recycledTreasures.append(treasure)

    def deleteAllTreasures(self):
        for treasure in list(self.treasures.values()):
            treasure.requestDelete()

        self.treasures = {}
        for treasure in list(self.grabbingTreasures.values()):
            taskMgr.remove(treasure.uniqueName('recycleTreasure'))
            treasure.requestDelete()

        self.grabbingTreasures = {}
        for treasure in self.recycledTreasures:
            treasure.requestDelete()

        self.recycledTreasures = []

    def getMaxGoons(self):
        t = self.getBattleThreeTime()
        if t <= 1.0:
            baseLimit = self.maxGoons
        elif t <= 1.1:
            baseLimit = self.maxGoons + 1
        elif t <= 1.2:
            baseLimit = self.maxGoons + 2
        elif t <= 1.3:
            baseLimit = self.maxGoons + 3
        elif t <= 1.4:
            baseLimit = self.maxGoons + 4
        else:
            baseLimit = self.maxGoons + 8
        return self.getScaledGoonLimit(baseLimit)

    def makeGoon(self, side=None):
        if side == None:
            side = random.choice(['EmergeA', 'EmergeB'])
        goon = self.__chooseOldGoon()
        if goon == None:
            if len(self.goons) >= self.getMaxGoons():
                return
            goon = DistributedCashbotBossGoonAI.DistributedCashbotBossGoonAI(self.air, self)
            goon.generateWithRequired(self.zoneId)
            self.goons.append(goon)
        toonCount = self.getCfoPlayerCount()
        goonSpeedScale = max(0.75, min(1.15, 1.0 + (toonCount - 6) * 0.05))
        if self.getBattleThreeTime() > 1.0:
            goon.STUN_TIME = self.getScaledBossDizzyTime(4)
            goon.b_setupGoon(velocity=8 * goonSpeedScale, hFov=90, attackRadius=20, strength=30, scale=1.8)
        else:
            goon.STUN_TIME = self.getScaledBossDizzyTime(self.progressValue(30, 8))
            goon.b_setupGoon(velocity=self.progressRandomValue(3, 7) * goonSpeedScale, hFov=self.progressRandomValue(70, 80), attackRadius=self.progressRandomValue(6, 15), strength=int(self.progressRandomValue(5, 25)), scale=self.progressRandomValue(0.5, 1.5))
        goon.request(side)
        return

    def __chooseOldGoon(self):
        for goon in self.goons:
            if goon.state == 'Off':
                return goon

    def waitForNextGoon(self, delayTime):
        currState = self.getCurrentOrNextState()
        if currState == 'BattleThree':
            taskName = self.uniqueName('NextGoon')
            taskMgr.remove(taskName)
            taskMgr.doMethodLater(delayTime, self.doNextGoon, taskName)

    def stopGoons(self):
        taskName = self.uniqueName('NextGoon')
        taskMgr.remove(taskName)

    def doNextGoon(self, task):
        if self.attackCode != ToontownGlobals.BossCogDizzy:
            self.makeGoon()
        delayTime = self.getScaledGoonDelay(self.progressValue(10, 2))
        self.waitForNextGoon(delayTime)

    def waitForNextHelmet(self):
        currState = self.getCurrentOrNextState()
        if currState == 'BattleThree':
            taskName = self.uniqueName('NextHelmet')
            taskMgr.remove(taskName)
            delayTime = self.getScaledBossAttackDelay(None, self.progressValue(45, 15))
            taskMgr.doMethodLater(delayTime, self.__donHelmet, taskName)
            self.waitingForHelmet = 1

    def __donHelmet(self, task):
        self.waitingForHelmet = 0
        if self.heldObject == None:
            safe = self.safes[0]
            safe.request('Grabbed', self.doId, self.doId)
            self.heldObject = safe
        return

    def stopHelmets(self):
        self.waitingForHelmet = 0
        taskName = self.uniqueName('NextHelmet')
        taskMgr.remove(taskName)

    def acceptHelmetFrom(self, avId):
        now = globalClock.getFrameTime()
        then = self.avatarHelmets.get(avId, None)
        if then == None or now - then > 300:
            self.avatarHelmets[avId] = now
            return 1
        return 0

    def magicWordHit(self, damage, avId):
        if self.heldObject:
            self.heldObject.demand('Dropped', avId, self.doId)
            self.heldObject.avoidHelmet = 1
            self.heldObject = None
            self.waitForNextHelmet()
        else:
            self.recordHit(damage)
        return

    def magicWordReset(self):
        if self.state == 'BattleThree':
            self.__resetBattleThreeObjects()

    def magicWordResetGoons(self):
        if self.state == 'BattleThree':
            if self.goons != None:
                for goon in self.goons:
                    goon.request('Off')
                    goon.requestDelete()

                self.goons = None
            self.__makeBattleThreeObjects()
        return

    def recordHit(self, damage):
        avId = self.air.getAvatarIdFromSender()
        if not self.validate(avId, avId in self.involvedToons, 'recordHit from unknown avatar'):
            return
        if self.state != 'BattleThree':
            return
        self.b_setBossDamage(self.bossDamage + damage)
        if self.bossDamage >= self.bossMaxDamage:
            self.b_setState('Victory')
        else:
            if self.attackCode != ToontownGlobals.BossCogDizzy:
                if damage >= ToontownGlobals.CashbotBossKnockoutDamage:
                    self.b_setAttackCode(ToontownGlobals.BossCogDizzy)
                    self.stopHelmets()
                else:
                    self.b_setAttackCode(ToontownGlobals.BossCogNoAttack)
                    self.stopHelmets()
                    self.waitForNextHelmet()

    def b_setBossDamage(self, bossDamage):
        self.d_setBossDamage(bossDamage)
        self.setBossDamage(bossDamage)

    def setBossDamage(self, bossDamage):
        self.reportToonHealth()
        self.bossDamage = bossDamage

    def d_setBossDamage(self, bossDamage):
        self.sendUpdate('setBossDamage', [bossDamage])

    def d_setRewardId(self, rewardId):
        self.sendUpdate('setRewardId', [rewardId])

    def applyReward(self):
        avId = self.air.getAvatarIdFromSender()
        if avId in self.involvedToons and avId not in self.rewardedToons:
            self.rewardedToons.append(avId)
            toon = self.air.doId2do.get(avId)
            if toon:
                toon.doResistanceEffect(self.rewardId)

    def enterOff(self):
        DistributedBossCogAI.DistributedBossCogAI.enterOff(self)
        self.rewardedToons = []

    def exitOff(self):
        DistributedBossCogAI.DistributedBossCogAI.exitOff(self)

    def enterIntroduction(self):
        DistributedBossCogAI.DistributedBossCogAI.enterIntroduction(self)
        self.__makeBattleThreeObjects()
        self.__resetBattleThreeObjects()

    def exitIntroduction(self):
        DistributedBossCogAI.DistributedBossCogAI.exitIntroduction(self)
        self.__deleteBattleThreeObjects()

    def enterPrepareBattleThree(self):
        self.resetBattles()
        self.__makeBattleThreeObjects()
        self.__resetBattleThreeObjects()
        self.barrier = self.beginBarrier('PrepareBattleThree', self.involvedToons, 55, self.__donePrepareBattleThree)

    def __donePrepareBattleThree(self, avIds):
        self.b_setState('BattleThree')

    def exitPrepareBattleThree(self):
        if self.newState != 'BattleThree':
            self.__deleteBattleThreeObjects()
        self.ignoreBarrier(self.barrier)

    def enterBattleThree(self):
        self.setPosHpr(*ToontownGlobals.CashbotBossBattleThreePosHpr)
        self.__makeBattleThreeObjects()
        self.__resetBattleThreeObjects()
        self.reportToonHealth()
        self.toonsToAttack = self.involvedToons[:]
        random.shuffle(self.toonsToAttack)
        self.b_setBossDamage(0)
        self.battleThreeStart = globalClock.getFrameTime()
        self.resetBattles()
        self.waitForNextAttack(self.getScaledBossAttackDelay(None, 15))
        self.waitForNextHelmet()
        initialGoons = self.getScaledInitialGoonCount()
        if initialGoons >= 1:
            self.makeGoon(side='EmergeA')
        if initialGoons >= 2:
            self.makeGoon(side='EmergeB')
        taskName = self.uniqueName('NextGoon')
        taskMgr.remove(taskName)
        if initialGoons > 2:
            taskMgr.doMethodLater(2 * self.getCfoTimeScale(), self.__doInitialGoons, taskName)
        else:
            self.waitForNextGoon(self.getScaledGoonDelay(10))

    def __doInitialGoons(self, task):
        initialGoons = self.getScaledInitialGoonCount()
        if initialGoons >= 3:
            self.makeGoon(side='EmergeA')
        if initialGoons >= 4:
            self.makeGoon(side='EmergeB')
        self.waitForNextGoon(self.getScaledGoonDelay(10))

    def exitBattleThree(self):
        helmetName = self.uniqueName('helmet')
        taskMgr.remove(helmetName)
        if self.newState != 'Victory':
            self.__deleteBattleThreeObjects()
        self.deleteAllTreasures()
        self.stopAttacks()
        self.stopGoons()
        self.stopHelmets()
        self.heldObject = None
        return

    def enterVictory(self):
        self.resetBattles()
        self.suitsKilled.append({'type': None, 'level': None, 'track': self.dna.dept, 'isSkelecog': 0, 'isForeman': 0, 'isVP': 0, 'isCFO': 1, 'isSupervisor': 0, 'isVirtual': 0, 'activeToons': self.involvedToons[:]})
        self.barrier = self.beginBarrier('Victory', self.involvedToons, 30, self.__doneVictory)
        return

    def __doneVictory(self, avIds):
        self.d_setBattleExperience()
        self.b_setState('Reward')
        BattleExperienceAI.assignRewards(self.involvedToons, self.toonSkillPtsGained, self.suitsKilled, ToontownGlobals.dept2cogHQ(self.dept), self.helpfulToons)
        for toonId in self.involvedToons:
            toon = self.air.doId2do.get(toonId)
            if toon:
                for rewardIndex in range(self.getBossRewardMultiplier(toon)):
                    toon.addResistanceMessage(self.rewardId)
                self.awardBossPromotion(toon)

    def exitVictory(self):
        self.__deleteBattleThreeObjects()

    def enterEpilogue(self):
        DistributedBossCogAI.DistributedBossCogAI.enterEpilogue(self)
        self.d_setRewardId(self.rewardId)
    
    def getNextState(self):
        currState = self.getCurrentOrNextState()
        if currState == "Elevator":
            return "Introduction"
        elif currState == "Introduction":
            return "BattleOne"
        elif currState == "BattleOne":
            return "PrepareBattleThree"
        elif currState == "PrepareBattleThree":
            return "BattleThree"
        elif currState == "BattleThree":
            return "Victory"
        # Do not skip Victory, weird stuff may happen, like not collecting their rewards.
        elif currState == "Reward":
            return "Epilogue"
        
        return None
