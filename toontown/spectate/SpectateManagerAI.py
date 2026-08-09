"""Server side of Toon spectating.

Owns every live spectate session on this district: who is watching whom, the
outstanding requests, and pushing the spectated Toon's location to their
watchers whenever it changes.

The AI mediates the whole handshake rather than letting the two clients talk
directly (the way the teleport handshake does) for two reasons: friends-only
and no-Toon-Bots have to be enforced somewhere a modified client cannot skip,
and the AI is the only place that reliably sees a Toon change zones, which is
what lets a spectator follow through loading screens.
"""

from direct.directnotify import DirectNotifyGlobal
from direct.showbase.DirectObject import DirectObject

from toontown.hood import ZoneUtil
from toontown.spectate import SpectateGlobals as Globals


class SpectateManagerAI(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('SpectateManagerAI')

    def __init__(self, air):
        DirectObject.__init__(self)
        self.air = air
        # spectatorId -> targetId
        self._watching = {}
        # targetId -> [spectatorId, ...] (insertion ordered)
        self._watchers = {}
        # spectatorId -> targetId, for requests awaiting an answer
        self._pending = {}
        # avId -> the exit event we are accepting, so we can drop it cleanly
        self._exitEvents = {}
        # targetId -> the zone-change event we are accepting
        self._zoneEvents = {}

    def destroy(self):
        self.ignoreAll()
        self._watching = {}
        self._watchers = {}
        self._pending = {}
        self._exitEvents = {}
        self._zoneEvents = {}

    # --- queries used by the rest of the AI --------------------------------

    def getSpectatedToon(self, avId):
        """The Toon avId is currently watching, or 0."""
        return self._watching.get(avId, 0)

    def isSpectating(self, avId):
        """True while this Toon is riding along with someone else.

        Every roster in the game (battles, trolleys, elevators, boarding
        groups) asks this before enrolling a Toon.
        """
        return avId in self._watching

    def getSpectators(self, targetId):
        return list(self._watchers.get(targetId, ()))

    # --- request handshake -------------------------------------------------

    def requestSpectate(self, spectatorId, targetId):
        spectator = self.air.doId2do.get(spectatorId)
        target = self.air.doId2do.get(targetId)
        # The requester's own state is checked before anything about the
        # target: "stop spectating first" is the actionable answer whoever
        # they happened to click on, and saying "not your friend" instead
        # would just be confusing.
        if spectator is None:
            deny = Globals.DENY_OFFLINE
        elif self.isSpectating(spectatorId):
            deny = Globals.DENY_SPECTATING
        elif spectatorId in self._pending:
            deny = Globals.DENY_BUSY
        else:
            deny = Globals.denyReasonForRequest(self.air, spectator, target)
        if deny is None:
            if self.isSpectating(targetId):
                deny = Globals.DENY_TARGET_SPECTATING
            elif spectatorId in self.getSpectators(targetId):
                deny = Globals.DENY_BUSY
            elif len(self.getSpectators(targetId)) >= Globals.MAX_SPECTATORS_PER_TOON:
                deny = Globals.DENY_BUSY

        if deny is not None:
            self.__denyRequest(spectator, targetId, deny)
            return

        self._pending[spectatorId] = targetId
        self.__acceptExitEvent(spectatorId)
        self.__acceptExitEvent(targetId)
        target.sendUpdate('spectateRequestFrom', [spectatorId, spectator.getName()])
        self.notify.debug('%s asked to spectate %s' % (spectatorId, targetId))

    def respondSpectate(self, targetId, spectatorId, accept):
        """The target answered a pending request."""
        if self._pending.get(spectatorId) != targetId:
            # Timed out, cancelled, or never existed.  Nothing to do; the
            # spectator has already been told.
            return

        del self._pending[spectatorId]
        spectator = self.air.doId2do.get(spectatorId)
        target = self.air.doId2do.get(targetId)
        if spectator is None or target is None:
            self.__denyRequest(spectator, targetId, Globals.DENY_OFFLINE)
            self.__dropExitEventIfIdle(spectatorId)
            self.__dropExitEventIfIdle(targetId)
            return

        if not accept:
            self.__denyRequest(spectator, targetId, Globals.DENY_REFUSED)
            self.__dropExitEventIfIdle(spectatorId)
            self.__dropExitEventIfIdle(targetId)
            return

        # Re-check: the pair could have drifted while the dialog was up.
        deny = Globals.denyReasonForRequest(self.air, spectator, target)
        if deny is not None:
            self.__denyRequest(spectator, targetId, deny)
            self.__dropExitEventIfIdle(spectatorId)
            self.__dropExitEventIfIdle(targetId)
            return

        self.__beginSession(spectator, target)

    def __denyRequest(self, spectator, targetId, reason):
        self._pending.pop(getattr(spectator, 'doId', 0), None)
        if spectator is not None:
            spectator.sendUpdate('spectateRequestDenied', [targetId, reason])

    # --- session lifecycle -------------------------------------------------

    def __beginSession(self, spectator, target):
        spectatorId = spectator.doId
        targetId = target.doId
        self._watching[spectatorId] = targetId
        self._watchers.setdefault(targetId, []).append(spectatorId)
        self.__acceptExitEvent(spectatorId)
        self.__acceptExitEvent(targetId)
        self.__acceptZoneEvent(target)

        spectator.setSpectating(True)
        spectator.sendUpdate('spectateBegin', [targetId, target.getName()])
        self.__sendFollow(spectator, target)
        self.__sendWatcherCount(targetId)
        self.air.writeServerEvent('spectate-begin', spectatorId, '%s' % targetId)
        self.notify.info('%s is now spectating %s' % (spectatorId, targetId))

    def endSession(self, spectatorId, reason=Globals.END_STOPPED, notifySpectator=True):
        targetId = self._watching.pop(spectatorId, 0)
        if not targetId:
            return False

        watchers = self._watchers.get(targetId)
        if watchers and spectatorId in watchers:
            watchers.remove(spectatorId)
        if not watchers:
            self._watchers.pop(targetId, None)
            self.__dropZoneEvent(targetId)

        spectator = self.air.doId2do.get(spectatorId)
        if spectator is not None:
            spectator.setSpectating(False)
            if notifySpectator:
                spectator.sendUpdate('spectateEnd', [reason])

        self.__sendWatcherCount(targetId)
        self.__dropExitEventIfIdle(spectatorId)
        self.__dropExitEventIfIdle(targetId)
        self.air.writeServerEvent('spectate-end', spectatorId,
                                  '%s reason %s' % (targetId, reason))
        self.notify.info('%s stopped spectating %s (reason %s)'
                         % (spectatorId, targetId, reason))
        return True

    def stopSpectating(self, avId, otherId):
        """Either side ending it.

        avId is whoever sent the request; otherId is who they want it to stop
        for (0 means "whatever I am in").
        """
        if self.isSpectating(avId):
            self.endSession(avId, Globals.END_STOPPED, notifySpectator=True)
            return

        # The target booting a watcher off.
        watchers = self.getSpectators(avId)
        if otherId:
            watchers = [w for w in watchers if w == otherId]
        for spectatorId in watchers:
            self.endSession(spectatorId, Globals.END_KICKED)

    def handleAvatarExit(self, avId):
        """A Toon logged out or left the district."""
        self._pending.pop(avId, None)
        for spectatorId, targetId in list(self._pending.items()):
            if targetId == avId:
                self.__denyRequest(self.air.doId2do.get(spectatorId), avId,
                                   Globals.DENY_OFFLINE)

        if self.isSpectating(avId):
            # Their own client is gone; no point telling it anything.
            self.endSession(avId, Globals.END_SPECTATOR_LEFT, notifySpectator=False)

        for spectatorId in self.getSpectators(avId):
            self.endSession(spectatorId, Globals.END_TARGET_LEFT)

        self.__dropExitEvent(avId)

    # --- following ---------------------------------------------------------

    def __handleZoneChange(self, targetId, newZoneId, oldZoneId):
        target = self.air.doId2do.get(targetId)
        if target is None:
            return
        for spectatorId in self.getSpectators(targetId):
            spectator = self.air.doId2do.get(spectatorId)
            if spectator is not None:
                self.__sendFollow(spectator, target)

    def __sendFollow(self, spectator, target):
        zoneId = target.zoneId or 0
        if not zoneId:
            return
        try:
            hoodId = ZoneUtil.getHoodId(zoneId)
        except Exception:
            # Dynamic zones (minigames, boss battles, estates) have no
            # canonical hood; the client works those out from the zone.
            hoodId = 0
        spectator.sendUpdate('spectateFollow',
                             [self.air.districtId or 0, hoodId, zoneId])

    def __sendWatcherCount(self, targetId):
        target = self.air.doId2do.get(targetId)
        if target is not None:
            target.sendUpdate('spectateWatcherCount',
                              [min(255, len(self.getSpectators(targetId)))])

    # --- event bookkeeping -------------------------------------------------

    def __acceptExitEvent(self, avId):
        if avId in self._exitEvents:
            return
        event = self.air.getAvatarExitEvent(avId)
        self._exitEvents[avId] = event
        self.accept(event, self.handleAvatarExit, extraArgs=[avId])

    def __dropExitEvent(self, avId):
        event = self._exitEvents.pop(avId, None)
        if event:
            self.ignore(event)

    def __dropExitEventIfIdle(self, avId):
        if (avId in self._watching or avId in self._watchers or
                avId in self._pending or avId in list(self._pending.values())):
            return
        self.__dropExitEvent(avId)

    def __acceptZoneEvent(self, target):
        targetId = target.doId
        if targetId in self._zoneEvents:
            return
        event = target.getLogicalZoneChangeEvent()
        self._zoneEvents[targetId] = event
        self.accept(event, self.__handleZoneChange, extraArgs=[targetId])

    def __dropZoneEvent(self, targetId):
        event = self._zoneEvents.pop(targetId, None)
        if event:
            self.ignore(event)
