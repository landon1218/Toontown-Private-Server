"""AI Toon participation in Cog boss battles.

The stock boss objects remain authoritative.  This module only supplies the
client responses an AI Toon cannot send for itself: boss-movie barriers,
position/pie visuals, and the same cage and pie-hit requests used by a real
Sellbot VP client.  Gag rounds continue to be handled by
DistributedBattleBaseAI and BotBattleAI.
"""

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.ClockDelta import globalClockDelta
from direct.task import Task

from toontown.bots import BotMinigames
from toontown.coghq import CogDisguiseGlobals
from toontown.suit import SuitDNA
from toontown.toonbase import ToontownGlobals


COG_BOSS = 'Cog Boss'
SELLBOT_VP = 'VP'

SUPPORTED_BOSSES = (SELLBOT_VP,)

# The lobby elevator is model-relative on the client.  This stable lobby point
# is only the public Group Finder gathering anchor; boarding still goes through
# the live DistributedVPElevatorAI object.
BOSS_EXTERIORS = {
    SELLBOT_VP: (
        ToontownGlobals.SellbotLobby,
        ((0.0, -12.0, 0.0), 180.0)),
}


def normalizeObjective(objective):
    return objective if objective in SUPPORTED_BOSSES else SELLBOT_VP


def exteriorFor(objective):
    return BOSS_EXTERIORS[normalizeObjective(objective)]


def toonCanEnterVP(toon):
    """Whether this Toon has the disguise and merits required for the VP."""
    try:
        deptIndex = SuitDNA.suitDepts.index('s')
        if not CogDisguiseGlobals.isSuitComplete(
                toon.getCogParts(), deptIndex):
            return False
        return bool(toon.readyForPromotion(deptIndex))
    except Exception:
        return False


def promotionBossSpec(toon):
    """Return a VP run when this Toon has earned its Sellbot promotion."""
    if not toonCanEnterVP(toon):
        return None
    deptIndex = SuitDNA.suitDepts.index('s')
    if (CogDisguiseGlobals.isMaxCogSuit(toon, deptIndex)
            and not CogDisguiseGlobals.isEligibleForV2Promotion(
                toon, deptIndex)
            and not CogDisguiseGlobals.canAdvanceCosmeticCogSuitLevel(
                toon, deptIndex)):
        return None
    return {
        'activity': COG_BOSS,
        'objective': SELLBOT_VP,
        'facilityId': 0,
        'needsNewbie': False,
        'newbieLevel': 0,
        'promotion': True,
        'complete': False,
    }


class SellbotVPControllerAI:
    """Drive clientless AI Toon responses during one generated VP battle."""

    notify = DirectNotifyGlobal.directNotify.newCategory(
        'SellbotVPControllerAI')

    UPDATE_PERIOD = 0.25
    PIE_FLIGHT_SECONDS = 0.55
    PIE_RECOVERY_SECONDS = 0.30
    FINAL_PIE_DELAY = 1.35
    RUN_LIMIT = 7200.0

    def __init__(self, boss):
        self.boss = boss
        self.air = boss.air
        self.botIds = []
        self.humanIds = []
        self.started = False
        self.finished = False
        self.victory = False
        self.deadline = globalClock.getFrameTime() + self.RUN_LIMIT
        self.touchedCage = set()
        self.pendingPie = None
        self.nextPieAt = 0.0
        self.pieToonCursor = 0
        self.pieSequences = {}
        self.nearVictoryAt = 0.0
        self.finalPieQueued = False
        self.taskName = 'toonBossBots-%s' % boss.doId

    def start(self):
        botManager = getattr(self.air, 'botManager', None)
        if botManager is None:
            return False
        party = []
        for avId in (list(getattr(self.boss, 'looseToons', ()) or ()) +
                     list(getattr(self.boss, 'involvedToons', ()) or ())):
            if avId not in party:
                party.append(avId)
        self.botIds = [
            avId for avId in party if botManager.isBot(avId)]
        if not self.botIds:
            return False
        self.humanIds = [
            avId for avId in party if avId not in self.botIds]
        self.started = True
        for avId in self.botIds:
            toon = self.__activeToon(avId)
            if toon is not None:
                self.__placeToon(
                    toon, (float((self.botIds.index(avId) * 4) - 6),
                           -15.0, 0.0), 180.0)
            brain = botManager.activeBots.get(avId)
            if brain is not None:
                brain.bossEntered(
                    self.boss.doId, COG_BOSS, SELLBOT_VP)
        taskMgr.remove(self.taskName)
        taskMgr.doMethodLater(
            self.UPDATE_PERIOD, self.__update, self.taskName)
        self.notify.info(
            'Sellbot VP %s started with %s AI Toon(s), %s real Toon(s)' %
            (self.boss.doId, len(self.botIds), len(self.humanIds)))
        return True

    def destroy(self):
        taskMgr.remove(self.taskName)
        if self.started and not self.finished:
            self.__notifyBrains(False)
        self.finished = True
        self.boss = None
        self.air = None

    def __update(self, task):
        if (self.finished or self.boss is None or
                self.boss.isDeleted()):
            return Task.done
        if globalClock.getFrameTime() >= self.deadline:
            self.notify.warning(
                'Sellbot VP %s AI run timed out' % self.boss.doId)
            self.__finish(False)
            return Task.done

        # Every VP cutscene and every reserve-join movie uses the ordinary
        # DistributedObject barrier protocol.  A bot has no client to echo the
        # context, so acknowledge only its own pending entries.
        self.__acknowledgeBarriers(self.boss)
        self.__acknowledgeBarriers(getattr(self.boss, 'battleA', None))
        self.__acknowledgeBarriers(getattr(self.boss, 'battleB', None))

        state = self.boss.getCurrentOrNextState()
        if state == 'BattleThree':
            self.__runPieRound()
        elif state == 'NearVictory':
            self.__runFinalPie()
        elif state == 'Epilogue':
            self.__finish(True)
            return Task.done
        elif state == 'Off':
            self.__finish(False)
            return Task.done
        return Task.again

    def __acknowledgeBarriers(self, obj):
        if obj is None:
            return
        try:
            barriers = list(obj.getBarrierData() or ())
        except Exception:
            return
        for context, unusedName, pendingIds in barriers:
            for avId in self.botIds:
                if avId not in pendingIds:
                    continue
                BotMinigames.asAvatar(
                    self.air, avId, obj.setBarrierReady, context)

    def __runPieRound(self):
        for avId in self.botIds:
            if avId in self.touchedCage:
                continue
            toon = self.__activeToon(avId)
            if toon is None or avId not in self.boss.involvedToons:
                continue
            BotMinigames.asAvatar(
                self.air, avId, self.boss.touchCage)
            if getattr(toon, 'numPies', 0) > 0:
                self.touchedCage.add(avId)

        now = globalClock.getFrameTime()
        if self.pendingPie is not None:
            if now >= self.pendingPie['due']:
                self.__landPendingPie()
            return
        if now < self.nextPieAt:
            return
        avId = self.__nextPieToon()
        if not avId:
            return
        if self.boss.attackCode == ToontownGlobals.BossCogDizzyNow:
            self.__queuePie(
                avId, ToontownGlobals.PieCodeBossCog, 'hitBoss')
        else:
            self.__queuePie(
                avId, ToontownGlobals.PieCodeBossInsides,
                'hitBossInsides')

    def __runFinalPie(self):
        now = globalClock.getFrameTime()
        if not self.nearVictoryAt:
            self.nearVictoryAt = now
        if self.pendingPie is not None:
            if now >= self.pendingPie['due']:
                self.__landPendingPie()
            return
        if (self.finalPieQueued or
                now < self.nearVictoryAt + self.FINAL_PIE_DELAY):
            return
        avId = self.__nextPieToon()
        if avId:
            self.finalPieQueued = True
            self.__queuePie(
                avId, ToontownGlobals.PieCodeBossCog, 'finalPieSplat')

    def __nextPieToon(self):
        if not self.botIds:
            return 0
        for unused in range(len(self.botIds)):
            avId = self.botIds[
                self.pieToonCursor % len(self.botIds)]
            self.pieToonCursor += 1
            if (avId in self.boss.involvedToons and
                    self.__activeToon(avId) is not None):
                return avId
        return 0

    def __queuePie(self, avId, pieCode, action):
        toon = self.__activeToon(avId)
        if toon is None:
            return
        damage = min(
            float(self.boss.getBossDamage()) /
            max(1.0, float(self.boss.bossMaxDamage)), 1.0)
        bossY = (float(ToontownGlobals.SellbotBossBottomPos[1]) +
                 (float(ToontownGlobals.SellbotBossDeathPos[1]) -
                  float(ToontownGlobals.SellbotBossBottomPos[1])) * damage)
        index = self.botIds.index(avId)
        x = (index - (len(self.botIds) - 1) * 0.5) * 4.0
        y = bossY - 18.0
        z = float(ToontownGlobals.SellbotBossBottomPos[2])
        self.__placeToon(toon, (x, y, z), 0.0)

        sequence = (int(self.pieSequences.get(avId, 0)) + 1) % 255
        self.pieSequences[avId] = sequence
        pitch = 10.0 if action == 'hitBossInsides' else 18.0
        timestamp = globalClockDelta.getFrameNetworkTime(bits=32)
        toon.sendUpdate('tossPie', [
            x, y, z, 0.0, pitch, 0.0,
            sequence, 75, timestamp])
        targetZ = z + (
            1.0 if pieCode == ToontownGlobals.PieCodeBossInsides
            else 5.0)
        self.pendingPie = {
            'avId': avId,
            'sequence': sequence,
            'pieCode': pieCode,
            'action': action,
            'target': (0.0, bossY, targetZ),
            'due': globalClock.getFrameTime() + self.PIE_FLIGHT_SECONDS,
        }

    def __landPendingPie(self):
        pie = self.pendingPie
        self.pendingPie = None
        if pie is None:
            return
        toon = self.__activeToon(pie['avId'])
        if toon is None:
            return
        target = pie['target']
        timestamp = globalClockDelta.getFrameNetworkTime(bits=32)
        toon.sendUpdate('pieSplat', [
            target[0], target[1], target[2],
            pie['sequence'], pie['pieCode'], timestamp])
        action = getattr(self.boss, pie['action'], None)
        if action is not None:
            BotMinigames.asAvatar(
                self.air, pie['avId'], action,
                *(() if pie['action'] != 'hitBoss' else (1,)))
        self.nextPieAt = (
            globalClock.getFrameTime() + self.PIE_RECOVERY_SECONDS)

    def __placeToon(self, toon, pos, heading):
        if toon.getBattleId():
            return
        toon.setPosHpr(
            pos[0], pos[1], pos[2], heading, 0.0, 0.0)
        if toon.zoneId != self.boss.zoneId:
            toon.b_setLocation(toon.parentId, self.boss.zoneId)
        try:
            toon.b_clearSmoothing()
            toon.sendCurrentPosition()
        except Exception:
            pass
        toon.b_setAnimState('Happy', 1.0)

    def __activeToon(self, avId):
        toon = self.air.doId2do.get(avId)
        if toon is None:
            return None
        try:
            if toon.isDeleted() or toon.getHp() <= 0:
                return None
        except Exception:
            return None
        return toon

    def __notifyBrains(self, success):
        botManager = getattr(self.air, 'botManager', None)
        for avId in list(self.botIds):
            brain = (botManager.activeBots.get(avId)
                     if botManager is not None else None)
            if brain is not None:
                brain.bossFinished(
                    self.boss.doId,
                    bool(success and avId in self.boss.involvedToons))

    def __finish(self, success):
        if self.finished:
            return
        self.finished = True
        self.victory = bool(success)
        taskMgr.remove(self.taskName)
        self.__notifyBrains(success)
        for avId in list(self.botIds):
            if self.boss.isToonKnown(avId):
                self.boss.removeToon(avId)
