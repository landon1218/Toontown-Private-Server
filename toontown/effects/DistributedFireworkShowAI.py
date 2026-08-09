from otp.ai.AIBaseGlobal import *
from direct.distributed import DistributedObjectAI
from direct.directnotify import DirectNotifyGlobal
from direct.distributed import ClockDelta
from .FireworkShow import FireworkShow
from .FireworkShows import getShowDuration
from . import FireworkGlobals
from direct.task import Task

class DistributedFireworkShowAI(DistributedObjectAI.DistributedObjectAI):

    notify = DirectNotifyGlobal.directNotify.newCategory("DistributedFireworkShowAI")
    def __init__(self, air, fireworkMgr=None):
        DistributedObjectAI.DistributedObjectAI.__init__(self, air)
        self.fireworkMgr = fireworkMgr
        self.eventId = None # either a holiday name constant from ToontownGlobals
                            # or a FireworkShows from PartyGlobals
        self.style = None
        self.timestamp = None
        self.throwAwayShow = FireworkShow()
        self.lastRequestByAvId = {}

    def delete(self):
        del self.throwAwayShow
        taskMgr.remove(self.taskName("waitForShowDone"))
        DistributedObjectAI.DistributedObjectAI.delete(self)

    def d_startShow(self, eventId, style):
        timestamp = ClockDelta.globalClockDelta.getRealNetworkTime()
        self.eventId = eventId
        self.style = style
        self.timestamp = timestamp
        self.sendUpdate("startShow",
                        (self.eventId, self.style, self.timestamp))
        if simbase.air.config.GetBool('want-old-fireworks', 0):
            duration = getShowDuration(self.eventId, self.style)
            taskMgr.doMethodLater(duration, self.fireworkShowDone, self.taskName("waitForShowDone"))
        else:
            
            duration = self.throwAwayShow.getShowDuration(self.eventId)
            
            assert( DistributedFireworkShowAI.notify.debug("startShow: event: %s, networkTime: %s, showDuration: %s" \
            % (self.eventId, self.timestamp, duration) ) )
            
            # Add the start and postShow delays and give ample time for postshow to complete
            duration += 20.0
            taskMgr.doMethodLater(duration, self.fireworkShowDone, self.taskName("waitForShowDone"))

    def fireworkShowDone(self, task):
        self.notify.debug("fireworkShowDone")
        # Tell the firework manager to stop us, we are done
        if self.fireworkMgr:
            self.fireworkMgr.stopShow(self.zoneId)
        return Task.done

    def __getRequestCost(self):
        return max(0, self.air.config.GetInt('firework-request-cost', 1))

    def __getRequestCooldown(self):
        return max(0.0, self.air.config.GetFloat('firework-request-cooldown', 1.0))

    def __isValidFireworkRequest(self, style, color1, color2):
        if style < 0 or style >= len(FireworkGlobals.styleNames):
            return False
        if color1 < 0 or color1 >= len(FireworkGlobals.ColorNames):
            return False
        if color2 < 0 or color2 >= len(FireworkGlobals.ColorNames):
            return False
        return True

    def __hasFireworkPermission(self, av):
        # Public fireworks are only accepted while a managed show is running.
        # Staff/debug servers can opt in to free-fire mode with config.
        if self.air.config.GetBool('allow-free-fireworks', 0):
            return True
        if self.fireworkMgr and self.fireworkMgr.isShowRunning(self.zoneId):
            return True
        return False

    def __isRequestOnCooldown(self, avId):
        now = globalClock.getFrameTime()
        cooldown = self.__getRequestCooldown()
        lastTime = self.lastRequestByAvId.get(avId)
        if lastTime is not None and now - lastTime < cooldown:
            return True
        self.lastRequestByAvId[avId] = now
        return False

    def requestFirework(self, x, y, z, style, color1, color2):
        avId = self.air.getAvatarIdFromSender()
        self.notify.debug("requestFirework: avId: %s, style: %s" % (avId, style))
        av = self.air.doId2do.get(avId)
        if av is None:
            self.notify.warning('requestFirework from unknown avatar %s' % avId)
            return
        if not self.__isValidFireworkRequest(style, color1, color2):
            self.air.writeServerEvent('suspicious', avId, 'invalid firework request style=%s color1=%s color2=%s' % (style, color1, color2))
            return
        if not self.__hasFireworkPermission(av):
            self.air.writeServerEvent('suspicious', avId, 'firework request outside of an active show')
            return
        if self.__isRequestOnCooldown(avId):
            return
        cost = self.__getRequestCost()
        if cost and not av.takeMoney(cost, bUseBank=False):
            return
        self.d_shootFirework(x, y, z, style, color1, color2)

    def d_shootFirework(self, x, y, z, style, color1, color2):
        self.sendUpdate("shootFirework", (x, y, z, style, color1, color2))
