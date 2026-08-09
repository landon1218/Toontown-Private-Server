"""Client side of Toon spectating.

While a session is live the local Toon is a ghost (the AI put it in ghost
mode) and is snapped onto the spectated Toon every frame.  Riding the local
avatar rather than re-parenting the camera means the ordinary camera, zoom and
loading-screen machinery keeps working untouched -- the spectator simply
stands exactly where their friend stands, so they see what their friend sees.

Following is driven by spectateFollow updates from the AI, so a zone change
survives whatever loading screen it happens to involve.
"""

from direct.directnotify import DirectNotifyGlobal
from direct.showbase.DirectObject import DirectObject

from toontown.hood import ZoneUtil
from toontown.spectate import SpectateGlobals as Globals
from toontown.toonbase import TTLocalizer


class SpectateManager(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('SpectateManager')

    FollowTaskName = 'spectate-follow-target'

    def __init__(self):
        DirectObject.__init__(self)
        self.targetId = 0
        self.targetName = ''
        self.watcherCount = 0
        self._hud = None
        self._requestDialog = None
        self._pendingLocation = None
        self._lastRequestFrom = 0
        self._paused = False

    # --- state -------------------------------------------------------------

    def isSpectating(self):
        return bool(self.targetId)

    def getTarget(self):
        return base.cr.doId2do.get(self.targetId)

    def allowsRequests(self):
        settings = getattr(base, 'settings', None)
        if settings is None:
            return Globals.SETTING_ALLOW_REQUESTS_DEFAULT
        return bool(settings.getSetting(Globals.SETTING_ALLOW_REQUESTS,
                                        Globals.SETTING_ALLOW_REQUESTS_DEFAULT))

    def setAllowsRequests(self, flag):
        settings = getattr(base, 'settings', None)
        if settings is None:
            return
        settings.updateSetting(Globals.SETTING_ALLOW_REQUESTS, bool(flag))
        settings.writeSettings()

    # --- outgoing ----------------------------------------------------------

    def requestSpectate(self, avId):
        if self.isSpectating():
            self.stopSpectating()
        base.localAvatar.sendUpdate('requestSpectate', [avId])

    def stopSpectating(self):
        base.localAvatar.sendUpdate('stopSpectating', [0])
        # Tear down locally straight away so the button feels instant; the AI
        # confirmation is idempotent.
        self.__exitSpectate()

    def kickSpectator(self, avId=0):
        base.localAvatar.sendUpdate('stopSpectating', [avId])

    # --- incoming from the AI ---------------------------------------------

    def handleRequestFrom(self, avId, avName):
        if not self.allowsRequests() or self.isSpectating():
            # Auto-deny: either they turned requests off, or they are busy
            # riding along with someone else.
            base.localAvatar.sendUpdate('respondSpectate', [avId, 0])
            return
        self._lastRequestFrom = avId
        self.__showRequestDialog(avId, avName)

    def handleRequestDenied(self, targetId, reason):
        self.__showMessage(self.__denyText(reason))

    def handleBegin(self, targetId, targetName):
        self.targetId = targetId
        self.targetName = targetName
        self.__enterSpectate()

    def handleEnd(self, reason):
        self.__exitSpectate()
        if reason == Globals.END_TARGET_LEFT:
            self.__showMessage(TTLocalizer.SpectateTargetLeft % self.targetName)
        elif reason == Globals.END_KICKED:
            self.__showMessage(TTLocalizer.SpectateKicked % self.targetName)

    def handleFollow(self, shardId, hoodId, zoneId):
        self._pendingLocation = (shardId, hoodId, zoneId)
        if self.isSpectating():
            self.__goToLocation(shardId, hoodId, zoneId)

    def handleWatcherCount(self, count):
        self.watcherCount = count

    # --- session ----------------------------------------------------------

    def __enterSpectate(self):
        base.localAvatar.disableAvatarControls()
        base.localAvatar.setSpectatorChatFilter(True)
        self.__showHud()
        if self._pendingLocation:
            self.__goToLocation(*self._pendingLocation)
        taskMgr.remove(self.FollowTaskName)
        taskMgr.add(self.__followTask, self.FollowTaskName, priority=45)
        self.notify.info('spectating %s (%s)' % (self.targetName, self.targetId))

    def __exitSpectate(self):
        if not self.isSpectating():
            return
        taskMgr.remove(self.FollowTaskName)
        self.__hideHud()
        self.targetId = 0
        self.targetName = ''
        self._pendingLocation = None
        self._paused = False
        base.localAvatar.setSpectatorChatFilter(False)
        base.localAvatar.enableAvatarControls()

    def __followTask(self, task):
        """Sit exactly where the spectated Toon is.

        Runs after the target's own smoothing has posed it for this frame, so
        the view is a frame-accurate copy rather than a laggy chase.
        """
        target = self.getTarget()
        if target is None:
            # Out of our interest set for a moment -- normal mid-teleport.
            return task.cont
        base.localAvatar.setPosHpr(render, target.getPos(render),
                                   target.getHpr(render))
        return task.cont

    def __goToLocation(self, shardId, hoodId, zoneId):
        place = base.cr.playGame.getPlace()
        if place is None:
            # Mid-transition; the next spectateFollow will catch us up.
            return
        if base.localAvatar.zoneId == zoneId:
            self.__setPaused(False)
            return
        if not hasattr(place, 'requestTeleport'):
            return
        if not hoodId:
            # A dynamically allocated zone: trolley minigames, Cog HQ boss
            # battles, factories and the like.  Those are entered through
            # their own loaders rather than a hood teleport, so the ride-along
            # waits here and picks the Toon back up when they come out.
            self.__setPaused(True)
            return
        if shardId == base.localAvatar.defaultShard:
            shardId = None
        self.__setPaused(False)
        self.notify.debug('following to hood %s zone %s' % (hoodId, zoneId))
        place.requestTeleport(hoodId, zoneId, shardId, self.targetId)

    def __setPaused(self, paused):
        """Waiting for the spectated Toon to come back somewhere followable."""
        if paused == self._paused:
            return
        self._paused = paused
        if self._hud is not None:
            self._hud.setPaused(paused, self.targetName)
        if paused:
            self.notify.info('spectating paused: %s went somewhere that is '
                             'entered through its own loader' % self.targetName)

    # --- ui hooks (filled in by SpectateHud / dialogs) ---------------------

    def __showHud(self):
        from toontown.spectate.SpectateHud import SpectateHud
        if self._hud is None:
            self._hud = SpectateHud(self)
        self._hud.show(self.targetName)

    def __hideHud(self):
        if self._hud is not None:
            self._hud.hide()

    def __showRequestDialog(self, avId, avName):
        from toontown.spectate.SpectateRequestDialog import SpectateRequestDialog
        self.__clearRequestDialog()
        self._requestDialog = SpectateRequestDialog(
            avId, avName, self.__answerRequest)

    def __clearRequestDialog(self):
        if self._requestDialog is not None:
            self._requestDialog.cleanup()
            self._requestDialog = None

    def __answerRequest(self, avId, accept):
        self.__clearRequestDialog()
        base.localAvatar.sendUpdate('respondSpectate', [avId, 1 if accept else 0])

    def __showMessage(self, text):
        if not text:
            return
        base.localAvatar.setSystemMessage(0, text)

    def __denyText(self, reason):
        return {
            Globals.DENY_OFFLINE: TTLocalizer.SpectateDenyOffline,
            Globals.DENY_NOT_FRIENDS: TTLocalizer.SpectateDenyNotFriends,
            Globals.DENY_IS_BOT: TTLocalizer.SpectateDenyIsBot,
            Globals.DENY_SELF: TTLocalizer.SpectateDenySelf,
            Globals.DENY_REFUSED: TTLocalizer.SpectateDenyRefused,
            Globals.DENY_BUSY: TTLocalizer.SpectateDenyBusy,
            Globals.DENY_SPECTATING: TTLocalizer.SpectateDenySpectating,
            Globals.DENY_TARGET_SPECTATING: TTLocalizer.SpectateDenyTargetSpectating,
        }.get(reason, TTLocalizer.SpectateDenyOffline)

    def destroy(self):
        taskMgr.remove(self.FollowTaskName)
        self.__clearRequestDialog()
        if self._hud is not None:
            self._hud.destroy()
            self._hud = None
        self.ignoreAll()
