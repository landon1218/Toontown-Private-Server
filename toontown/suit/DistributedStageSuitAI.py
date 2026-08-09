from toontown.suit import DistributedFactorySuitAI
from direct.directnotify import DirectNotifyGlobal
from panda3d.core import Point3, Vec3

class DistributedStageSuitAI(DistributedFactorySuitAI.DistributedFactorySuitAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedStageSuitAI')

    def __init__(self, air, suitPlanner):
        # Always call the parent class's __init__ first
        DistributedFactorySuitAI.DistributedFactorySuitAI.__init__(self, air, suitPlanner)
        
        # Initialize the missing variables with default values
        self.confrontPos = Point3(0, 0, 0)
        self.confrontHpr = Vec3(0, 0, 0)
        self.boss = 0
        self.virtual = 0

    def getConfrontPosHpr(self):
        return (
            self.confrontPos,
            self.confrontHpr,
        )

    def isForeman(self):
        return 0

    def isSupervisor(self):
        return self.boss

    def isVirtual(self):
        return self.virtual