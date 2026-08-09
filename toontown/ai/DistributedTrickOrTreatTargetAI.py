from direct.directnotify import DirectNotifyGlobal
from toontown.ai.DistributedScavengerHuntTargetAI import DistributedScavengerHuntTargetAI


class DistributedTrickOrTreatTargetAI(DistributedScavengerHuntTargetAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedTrickOrTreatTargetAI')

    def attemptScavengerHunt(self):
        if hasattr(self.air, 'newsManager') and self.air.newsManager:
            self.air.newsManager.handleTrickOrTreatAttempt(self)
