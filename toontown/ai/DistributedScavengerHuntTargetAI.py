from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI


class DistributedScavengerHuntTargetAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedScavengerHuntTargetAI')

    def attemptScavengerHunt(self):
        # Base targets do not know which reward movie to play.  Holiday-specific
        # subclasses route this to the NewsManagerAI reward handlers.
        self.notify.debug('Base scavenger hunt target %s was attempted.' % getattr(self, 'doId', 0))
