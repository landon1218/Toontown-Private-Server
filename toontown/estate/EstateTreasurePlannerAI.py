"""Regenerating ice-cream cones for an estate's outdoor recovery area."""

from toontown.safezone import DistributedETreasureAI
from toontown.safezone import RegenTreasurePlannerAI


class EstateTreasurePlannerAI(RegenTreasurePlannerAI.RegenTreasurePlannerAI):

    def __init__(self, zoneId, spawnPoints):
        self._estateSpawnPoints = list(spawnPoints or [])
        self.healAmount = max(
            1, simbase.config.GetInt('estate-ice-cream-heal', 12))
        spawnInterval = max(
            1.0,
            simbase.config.GetFloat(
                'estate-ice-cream-spawn-interval', 4.0))
        maxTreasures = min(
            len(self._estateSpawnPoints),
            max(1, simbase.config.GetInt(
                'estate-ice-cream-max',
                len(self._estateSpawnPoints))))
        RegenTreasurePlannerAI.RegenTreasurePlannerAI.__init__(
            self,
            zoneId,
            DistributedETreasureAI.DistributedETreasureAI,
            'EstateTreasurePlanner',
            spawnInterval,
            maxTreasures)

    def initSpawnPoints(self):
        self.spawnPoints = list(self._estateSpawnPoints)
        return self.spawnPoints
