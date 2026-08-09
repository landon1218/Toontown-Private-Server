from direct.directnotify import DirectNotifyGlobal
from toontown.ai.DistributedScavengerHuntTargetAI import DistributedScavengerHuntTargetAI


class DistributedWinterCarolingTargetAI(DistributedScavengerHuntTargetAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedWinterCarolingTargetAI')

    def attemptScavengerHunt(self):
        if hasattr(self.air, 'newsManager') and self.air.newsManager:
            self.air.newsManager.handleWinterCarolingAttempt(self)
