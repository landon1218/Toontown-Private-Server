from direct.directnotify import DirectNotifyGlobal
from toontown.toonbase import ToontownGlobals


class ActiveHolidayAI:
    """Small compatibility object for systems that expect a holiday manager instance."""

    def __init__(self, holidayId, phase=1):
        self.holidayId = holidayId
        self.phase = phase
        self.running = True

    def getRunningState(self):
        return self.running

    def getCurPhase(self):
        return self.phase

    def triggerSwitch(self, *args, **kwargs):
        # Costume/event managers in this source are mostly client-driven.  Keep the
        # server object harmless so old calls do not crash when the holiday is active.
        return None

    def start(self):
        self.running = True

    def stop(self):
        self.running = False


class HolidayManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('HolidayManagerAI')

    def __init__(self, air):
        self.air = air
        self.currentHolidays = {}

    def isHolidayRunning(self, holidayId):
        return holidayId in self.currentHolidays

    def isMoreXpHolidayRunning(self):
        return ToontownGlobals.MORE_XP_HOLIDAY in self.currentHolidays

    def getCurPhase(self, holidayId):
        holiday = self.currentHolidays.get(holidayId)
        if holiday and hasattr(holiday, 'getCurPhase'):
            return holiday.getCurPhase()
        return 0

    def setCurrentHolidays(self, holidayIds):
        holidayIds = list(dict.fromkeys(holidayIds))
        for holidayId in list(self.currentHolidays.keys()):
            if holidayId not in holidayIds:
                self.endHoliday(holidayId)
        for holidayId in holidayIds:
            if holidayId not in self.currentHolidays:
                self.startHoliday(holidayId)

    def startHoliday(self, holidayId, phase=1):
        if holidayId in self.currentHolidays:
            return
        holiday = ActiveHolidayAI(holidayId, phase)
        self.currentHolidays[holidayId] = holiday
        self._postHolidaySideEffects(holidayId, True)
        self.notify.info('Started holiday %s' % holidayId)

    def endHoliday(self, holidayId):
        holiday = self.currentHolidays.pop(holidayId, None)
        if holiday and hasattr(holiday, 'stop'):
            holiday.stop()
        self._postHolidaySideEffects(holidayId, False)
        self.notify.info('Ended holiday %s' % holidayId)

    def _postHolidaySideEffects(self, holidayId, starting):
        self._postSuitInvasionSideEffects(holidayId, starting)
        # A few older systems check bboard flags instead of the currentHolidays dict.
        try:
            from toontown.ai.BlackCatHolidayMgrAI import BlackCatHolidayMgrAI
            from toontown.minigame.TrolleyHolidayMgrAI import TrolleyHolidayMgrAI
            from toontown.minigame.TrolleyWeekendMgrAI import TrolleyWeekendMgrAI
            posts = {
                ToontownGlobals.BLACK_CAT_DAY: BlackCatHolidayMgrAI.PostName,
                ToontownGlobals.SPOOKY_BLACK_CAT: BlackCatHolidayMgrAI.PostName,
                ToontownGlobals.TROLLEY_HOLIDAY: TrolleyHolidayMgrAI.PostName,
                ToontownGlobals.TROLLEY_WEEKEND: TrolleyWeekendMgrAI.PostName,
            }
            postName = posts.get(holidayId)
            if postName:
                if starting:
                    bboard.post(postName, True)
                elif bboard.has(postName) and not self._otherActiveHolidayUsesPost(holidayId, posts, postName):
                    bboard.remove(postName)
        except Exception:
            pass


    def _postSuitInvasionSideEffects(self, holidayId, starting):
        invasionManager = getattr(self.air, 'suitInvasionManager', None)
        if not invasionManager:
            return
        try:
            if starting:
                invasionManager.holidayStarted(holidayId)
            else:
                invasionManager.holidayEnded(holidayId)
        except Exception:
            self.notify.warning('Could not update suit invasion holiday side effect for %s.' % holidayId)

    def _otherActiveHolidayUsesPost(self, endingHolidayId, posts, postName):
        for holidayId in self.currentHolidays:
            if holidayId != endingHolidayId and posts.get(holidayId) == postName:
                return True
        return False
