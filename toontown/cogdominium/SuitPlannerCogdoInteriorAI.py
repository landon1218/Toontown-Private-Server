import random

from direct.directnotify import DirectNotifyGlobal

from toontown.battle import SuitBattleGlobals
from toontown.building.SuitPlannerInteriorAI import SuitPlannerInteriorAI
from toontown.cogdominium import CogdoFieldOfficeGlobals
from toontown.suit import BossBattleWaveConfig
from toontown.suit import DistributedSuitAI
from toontown.suit import SuitDNA

# Which boss_battle_waves.json battle phase each kind of Field Office floor
# pulls its Cogs from.
WAVE_PHASE_FLOOR = 1
WAVE_PHASE_BOSS = 2


class SuitPlannerCogdoInteriorAI(SuitPlannerInteriorAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('SuitPlannerCogdoInteriorAI')

    def __init__(self, cogdoLayout, bldgLevel, bldgTrack, zone):
        self._cogdoLayout = cogdoLayout
        self._fieldOfficeTrack = CogdoFieldOfficeGlobals.getTrack(bldgTrack)
        SuitPlannerInteriorAI.__init__(self, self._cogdoLayout.getNumGameFloors(), bldgLevel, bldgTrack, zone, respectInvasions = 0)

    def _genSuitInfos(self, numFloors, bldgLevel, bldgTrack):
        SuitPlannerInteriorAI._genSuitInfos(self, self._cogdoLayout.getNumFloors(), bldgLevel, bldgTrack)

    def _isBossFloor(self, floor):
        return (self._cogdoLayout.hasBossBattle() and
                self._cogdoLayout.getBossBattleFloor() == floor)

    def genFloorSuits(self, floor, teamSize=0):
        """Field Office waves come from config/boss_battle_waves.json so they
        can be tuned in the wave editor; a missing or disabled entry falls
        back to the stock building planner."""
        if teamSize:
            phase = WAVE_PHASE_BOSS if self._isBossFloor(floor) else WAVE_PHASE_FLOOR
            suitHandles = BossBattleWaveConfig.makeWaveSuits(
                simbase.air, self.zoneId,
                CogdoFieldOfficeGlobals.getWaveKey(self._fieldOfficeTrack),
                phase, teamSize, defaultDept=self._fieldOfficeTrack)
            if suitHandles:
                return suitHandles
            self.notify.debug(
                'no configured wave for %s floor %s, using the building planner'
                % (self._fieldOfficeTrack, floor))
        return SuitPlannerInteriorAI.genFloorSuits(self, floor)

    def genFinalBossSuits(self, zoneId):
        """The department's level 15 Cog plus its Support Bot escort.

        Returned boss-first; the caller relies on that ordering.
        """
        suits = []
        boss = self.__genFinalBoss(zoneId)
        if boss is None:
            return suits
        suits.append(boss)
        suits.extend(self.__genSupportBots(
            zoneId, CogdoFieldOfficeGlobals.FinalBossSupportBots))
        return suits

    def __genFinalBoss(self, zoneId):
        suitName = CogdoFieldOfficeGlobals.getBossSuitName(self._fieldOfficeTrack)
        maxLevel = SuitBattleGlobals.getCogMaxActualLevel(suitName)
        level = min(CogdoFieldOfficeGlobals.FinalBossLevel, maxLevel)
        if level < CogdoFieldOfficeGlobals.FinalBossLevel:
            self.notify.warning(
                "%s's stat table only reaches level %s; the Field Office boss "
                'will be that level instead of %s'
                % (suitName, maxLevel, CogdoFieldOfficeGlobals.FinalBossLevel))
        try:
            suit = DistributedSuitAI.DistributedSuitAI(simbase.air, None)
            suit.dna = SuitDNA.SuitDNA()
            suit.dna.newSuit(suitName)
            suit.setLevel(level)
            suit.generateWithRequired(zoneId)
            suit.node().setName('suit-%s' % suit.doId)
        except Exception as error:
            self.notify.warning('could not generate the Field Office boss: %s' % error)
            return None
        return suit

    def __genSupportBots(self, zoneId, count):
        names = list(SuitDNA.supportBotHeadTypes)
        random.shuffle(names)
        bots = []
        for suitName in names[:max(0, count)]:
            try:
                bot = DistributedSuitAI.DistributedSuitAI(simbase.air, None)
                bot.dna = SuitDNA.SuitDNA()
                bot.dna.newSuit(suitName)
                # Top of its own band: the escort should keep up with a level
                # 15 boss without borrowing stats it has no rows for.
                bot.setLevel(SuitBattleGlobals.getCogMaxActualLevel(suitName))
                bot.generateWithRequired(zoneId)
                bot.node().setName('suit-%s' % bot.doId)
            except Exception as error:
                self.notify.warning('could not generate a support bot: %s' % error)
                continue
            bots.append(bot)
        return bots
