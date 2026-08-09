from toontown.suit import DistributedFactorySuitAI
from direct.directnotify import DirectNotifyGlobal
from panda3d.core import Point3, Vec3

class DistributedMintSuitAI(DistributedFactorySuitAI.DistributedFactorySuitAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedMintSuitAI')

    def __init__(self, air, suitPlanner):
        DistributedFactorySuitAI.DistributedFactorySuitAI.__init__(self, air, suitPlanner)
        # Defaults so getConfrontPosHpr is safe before requestBattle has set
        # them -- the bots reach in and assign these directly (BotFactories).
        self.confrontPos = Point3(0, 0, 0)
        self.confrontHpr = Vec3(0, 0, 0)

    def isForeman(self):
        return 0

    def isSupervisor(self):
        return self.boss

    def isVirtual(self):
        return 0
