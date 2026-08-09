from datetime import datetime, timedelta
import calendar
import time

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from direct.task import Task

from toontown.toonbase import ToontownGlobals


class NewsManagerAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('NewsManagerAI')

    # The client calendar code already knows how to display these shapes:
    #   weekly:    (holidayId, weekday) where Monday is 0
    #   yearly:    (holidayId, (startMonth, startDay, hour, minute), (endMonth, endDay, hour, minute))
    #   oncely:    (holidayId, (year, month, day, hour, minute), (year, month, day, hour, minute))
    #   relative:  (holidayId, (month, weekdayOccurrence, weekday, hour, minute, second), ...)
    #   multiple:  (holidayId, [((year, month, day, hour, minute), (year, month, day, hour, minute)), ...])
    WeeklyCalendarHolidays = [
        (ToontownGlobals.CIRCUIT_RACING, 0),
        (ToontownGlobals.FISH_BINGO_NIGHT, 2),
        (ToontownGlobals.TROLLEY_HOLIDAY, 3),
        (ToontownGlobals.SILLY_SATURDAY_BINGO, 5),
    ]

    YearlyCalendarHolidays = [
        (ToontownGlobals.NEWYEARS_FIREWORKS, (12, 31, 0, 0), (1, 2, 0, 0)),
        (ToontownGlobals.TOP_TOONS_MARATHON, (1, 1, 0, 0), (1, 2, 0, 0)),
        (ToontownGlobals.MARCH_INVASION, (3, 1, 0, 0), (3, 8, 0, 0)),
        (ToontownGlobals.BOSSCOG_INVASION, (3, 8, 0, 0), (3, 15, 0, 0)),
        (ToontownGlobals.VALENTINES_DAY, (2, 9, 0, 0), (2, 16, 23, 59)),
        (ToontownGlobals.FEBRUARY14_FIREWORKS, (2, 14, 0, 0), (2, 15, 0, 0)),
        (ToontownGlobals.IDES_OF_MARCH, (3, 15, 0, 0), (3, 16, 0, 0)),
        (ToontownGlobals.TAX_DAY_INVASION, (4, 15, 0, 0), (4, 16, 0, 0)),
        (ToontownGlobals.APRIL_FOOLS_COSTUMES, (4, 1, 0, 0), (4, 8, 23, 59)),
        (ToontownGlobals.PRE_JULY_4_DOWNSIZER_INVASION, (7, 1, 0, 0), (7, 4, 0, 0)),
        (ToontownGlobals.PRE_JULY_4_BIGWIG_INVASION, (7, 1, 0, 0), (7, 4, 0, 0)),
        (ToontownGlobals.JULY4_FIREWORKS, (7, 4, 0, 0), (7, 5, 0, 0)),
        (ToontownGlobals.COMBO_FIREWORKS, (7, 4, 0, 0), (7, 5, 0, 0)),
        (ToontownGlobals.JULY14_FIREWORKS, (7, 14, 0, 0), (7, 15, 0, 0)),
        (ToontownGlobals.JELLYBEAN_TROLLEY_HOLIDAY_MONTH, (8, 1, 0, 0), (8, 8, 0, 0)),
        (ToontownGlobals.JELLYBEAN_FISHING_HOLIDAY_MONTH, (8, 8, 0, 0), (8, 15, 0, 0)),
        (ToontownGlobals.JELLYBEAN_PARTIES_HOLIDAY_MONTH, (8, 15, 0, 0), (8, 22, 0, 0)),
        (ToontownGlobals.BANK_UPGRADE_HOLIDAY, (8, 22, 0, 0), (8, 29, 0, 0)),
        (ToontownGlobals.SELLBOT_SURPRISE_1, (9, 1, 0, 0), (9, 2, 0, 0)),
        (ToontownGlobals.SELLBOT_SURPRISE_2, (9, 2, 0, 0), (9, 3, 0, 0)),
        (ToontownGlobals.SELLBOT_SURPRISE_3, (9, 3, 0, 0), (9, 4, 0, 0)),
        (ToontownGlobals.SELLBOT_SURPRISE_4, (9, 4, 0, 0), (9, 5, 0, 0)),
        (ToontownGlobals.CASHBOT_CONUNDRUM_1, (9, 8, 0, 0), (9, 9, 0, 0)),
        (ToontownGlobals.CASHBOT_CONUNDRUM_2, (9, 9, 0, 0), (9, 10, 0, 0)),
        (ToontownGlobals.CASHBOT_CONUNDRUM_3, (9, 10, 0, 0), (9, 11, 0, 0)),
        (ToontownGlobals.CASHBOT_CONUNDRUM_4, (9, 11, 0, 0), (9, 12, 0, 0)),
        (ToontownGlobals.LAWBOT_GAMBIT_1, (9, 15, 0, 0), (9, 16, 0, 0)),
        (ToontownGlobals.LAWBOT_GAMBIT_2, (9, 16, 0, 0), (9, 17, 0, 0)),
        (ToontownGlobals.LAWBOT_GAMBIT_3, (9, 17, 0, 0), (9, 18, 0, 0)),
        (ToontownGlobals.LAWBOT_GAMBIT_4, (9, 18, 0, 0), (9, 19, 0, 0)),
        (ToontownGlobals.TROUBLE_BOSSBOTS_1, (9, 22, 0, 0), (9, 23, 0, 0)),
        (ToontownGlobals.TROUBLE_BOSSBOTS_2, (9, 23, 0, 0), (9, 24, 0, 0)),
        (ToontownGlobals.TROUBLE_BOSSBOTS_3, (9, 24, 0, 0), (9, 25, 0, 0)),
        (ToontownGlobals.TROUBLE_BOSSBOTS_4, (9, 25, 0, 0), (9, 26, 0, 0)),
        (ToontownGlobals.HALLOWEEN_PROPS, (10, 1, 0, 0), (11, 1, 0, 0)),
        (ToontownGlobals.HALLOWEEN_COSTUMES, (10, 24, 0, 0), (11, 1, 0, 0)),
        (ToontownGlobals.TRICK_OR_TREAT, (10, 24, 0, 0), (11, 1, 0, 0)),
        (ToontownGlobals.BLACK_CAT_DAY, (10, 31, 0, 0), (11, 1, 0, 0)),
        (ToontownGlobals.SKELECOG_INVASION, (10, 31, 0, 0), (11, 1, 0, 0)),
        (ToontownGlobals.OCTOBER31_FIREWORKS, (10, 31, 0, 0), (11, 1, 0, 0)),
        (ToontownGlobals.MR_HOLLYWOOD_INVASION, (11, 19, 0, 0), (11, 20, 0, 0)),
        (ToontownGlobals.NOVEMBER19_FIREWORKS, (11, 19, 0, 0), (11, 20, 0, 0)),
        (ToontownGlobals.WINTER_DECORATIONS, (12, 1, 0, 0), (1, 4, 0, 0)),
        (ToontownGlobals.DECEMBER_INVASION, (12, 26, 0, 0), (1, 1, 0, 0)),
        (ToontownGlobals.WINTER_CAROLING, (12, 14, 0, 0), (1, 4, 0, 0)),
        (ToontownGlobals.WACKY_WINTER_DECORATIONS, (1, 4, 0, 0), (1, 9, 0, 0)),
        (ToontownGlobals.WACKY_WINTER_CAROLING, (1, 4, 0, 0), (1, 9, 0, 0)),
    ]

    OncelyCalendarHolidays = []

    RelativelyCalendarHolidays = []

    MultipleStartHolidays = []

    TrickOrTreatHolidayIds = (ToontownGlobals.TRICK_OR_TREAT, ToontownGlobals.SPOOKY_TRICK_OR_TREAT)
    WinterCarolingHolidayIds = (ToontownGlobals.WINTER_CAROLING, ToontownGlobals.WACKY_WINTER_CAROLING)

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.holidayIdList = []
        self.trickOrTreatGoals = {}
        self.winterCarolingGoals = {}
        self._calendarTaskName = 'news-manager-ai-holiday-calendar'

    def generate(self):
        DistributedObjectAI.generate(self)
        self.updateHolidayIdList()
        self.startHolidayCalendarTask()

    def delete(self):
        self.stopHolidayCalendarTask()
        DistributedObjectAI.delete(self)

    def startHolidayCalendarTask(self):
        self.stopHolidayCalendarTask()
        updateMinutes = self._getConfigFloat('holiday-calendar-update-minutes', 5.0)
        if updateMinutes > 0:
            taskMgr.doMethodLater(updateMinutes * 60.0, self.__holidayCalendarTask, self._calendarTaskName)

    def stopHolidayCalendarTask(self):
        taskMgr.remove(self._calendarTaskName)

    def __holidayCalendarTask(self, task):
        self.updateHolidayIdList()
        return Task.again

    def _getConfigBool(self, name, default):
        try:
            return simbase.config.GetBool(name, default)
        except Exception:
            try:
                return config.GetBool(name, default)
            except Exception:
                return default

    def _getConfigFloat(self, name, default):
        try:
            return simbase.config.GetFloat(name, default)
        except Exception:
            try:
                return config.GetFloat(name, default)
            except Exception:
                return default

    def getWeeklyCalendarHolidays(self):
        return self.WeeklyCalendarHolidays

    def getYearlyCalendarHolidays(self):
        return self.YearlyCalendarHolidays

    def getOncelyCalendarHolidays(self):
        return self.OncelyCalendarHolidays

    def getRelativelyCalendarHolidays(self):
        return self.RelativelyCalendarHolidays

    def getMultipleStartHolidays(self):
        return self.MultipleStartHolidays

    def getHolidayIdList(self):
        return self.holidayIdList

    def sendSystemMessage(self, message, style=0):
        self.sendUpdate('sendSystemMessage', [message, style])

    def isHolidayRunning(self, holidayId):
        return holidayId in self.holidayIdList

    def updateHolidayIdList(self, now=None):
        if now is None:
            now = self._getCurrentDateTime()
        if self._getConfigBool('want-holiday-calendar', True):
            holidayIds = self.getActiveHolidayIds(now)
        else:
            holidayIds = []
            multiplierEventManager = getattr(self.air, 'multiplierEventManager', None)
            if multiplierEventManager:
                holidayIds.extend(multiplierEventManager.getActiveHolidayIds())
        self.setHolidayIdList(holidayIds)

    def setHolidayIdList(self, holidayIdList):
        holidayIdList = list(dict.fromkeys(holidayIdList))
        if holidayIdList == self.holidayIdList:
            return
        oldHolidayIds = self.holidayIdList
        self.holidayIdList = holidayIdList
        self.notify.info('Active holidays changed from %s to %s' % (oldHolidayIds, self.holidayIdList))
        if hasattr(self.air, 'holidayManager') and self.air.holidayManager:
            self.air.holidayManager.setCurrentHolidays(self.holidayIdList)
        self.sendUpdate('setHolidayIdList', [self.holidayIdList])

    def startHolidayNow(self, holidayId):
        if holidayId not in self.holidayIdList:
            self.setHolidayIdList(self.holidayIdList + [holidayId])

    def endHolidayNow(self, holidayId):
        if holidayId in self.holidayIdList:
            self.setHolidayIdList([x for x in self.holidayIdList if x != holidayId])

    def getActiveHolidayIds(self, now):
        active = []
        for item in self.WeeklyCalendarHolidays:
            if item[1] == now.weekday():
                active.append(item[0])
        for item in self.YearlyCalendarHolidays:
            if self._isYearlyHolidayActive(item, now):
                active.append(item[0])
        for item in self.OncelyCalendarHolidays:
            if self._isOncelyHolidayActive(item, now):
                active.append(item[0])
        for item in self.RelativelyCalendarHolidays:
            if self._isRelativelyHolidayActive(item, now):
                active.append(item[0])
        for item in self.MultipleStartHolidays:
            if self._isMultipleStartHolidayActive(item, now):
                active.append(item[0])
        multiplierEventManager = getattr(self.air, 'multiplierEventManager', None)
        if multiplierEventManager:
            try:
                active.extend(multiplierEventManager.getActiveHolidayIds())
            except Exception:
                self.notify.warning('Could not append active multiplier event holiday ids.')
        return active

    def _getCurrentDateTime(self):
        if hasattr(self.air, 'toontownTimeManager') and self.air.toontownTimeManager:
            try:
                return self.air.toontownTimeManager.getCurServerDateTime()
            except Exception:
                pass
        return datetime.fromtimestamp(time.time())

    def _localDateTime(self, year, month, day, hour, minute, second=0, tzinfo=None):
        result = datetime(year, month, day, hour, minute, second)
        if tzinfo is not None:
            try:
                return tzinfo.localize(result)
            except Exception:
                return result.replace(tzinfo=tzinfo)
        return result

    def _makeYearlyDateTime(self, year, dateTuple, tzinfo=None):
        return self._localDateTime(year, dateTuple[0], dateTuple[1], dateTuple[2], dateTuple[3], 0, tzinfo)

    def _isYearlyHolidayActive(self, item, now):
        tzinfo = getattr(now, 'tzinfo', None)
        start = self._makeYearlyDateTime(now.year, item[1], tzinfo)
        end = self._makeYearlyDateTime(now.year, item[2], tzinfo)
        if end <= start:
            if now < end:
                start = self._makeYearlyDateTime(now.year - 1, item[1], tzinfo)
            else:
                end = self._makeYearlyDateTime(now.year + 1, item[2], tzinfo)
        return start <= now < end

    def _isOncelyHolidayActive(self, item, now):
        tzinfo = getattr(now, 'tzinfo', None)
        start = self._localDateTime(item[1][0], item[1][1], item[1][2], item[1][3], item[1][4], 0, tzinfo)
        end = self._localDateTime(item[2][0], item[2][1], item[2][2], item[2][3], item[2][4], 0, tzinfo)
        return start <= now < end

    def _isMultipleStartHolidayActive(self, item, now):
        for startTuple, endTuple in item[1]:
            tzinfo = getattr(now, 'tzinfo', None)
            start = self._localDateTime(startTuple[0], startTuple[1], startTuple[2], startTuple[3], startTuple[4], 0, tzinfo)
            end = self._localDateTime(endTuple[0], endTuple[1], endTuple[2], endTuple[3], endTuple[4], 0, tzinfo)
            if start <= now < end:
                return True
        return False

    def _isRelativelyHolidayActive(self, item, now):
        # Relative entries are used for holidays like "the Nth weekday of a month".
        # This mirrors the client calendar display format, but evaluates the real date on the AI.
        i = 1
        while i + 1 < len(item):
            tzinfo = getattr(now, 'tzinfo', None)
            start = self._relativeTupleToDateTime(now.year, item[i], tzinfo)
            end = self._relativeTupleToDateTime(now.year, item[i + 1], tzinfo)
            if end <= start:
                end = self._relativeTupleToDateTime(now.year + 1, item[i + 1], tzinfo)
                if now < start:
                    start = self._relativeTupleToDateTime(now.year - 1, item[i], tzinfo)
            if start <= now < end:
                return True
            i += 2
        return False

    def _relativeTupleToDateTime(self, year, item, tzinfo=None):
        month, repNum, weekday, hour, minute, second = item
        monthDays = calendar.monthcalendar(year, month)
        matches = [week[weekday] for week in monthDays if week[weekday] != 0]
        if repNum > len(matches):
            repNum = len(matches)
        day = matches[repNum - 1]
        return self._localDateTime(year, month, day, hour, minute, second, tzinfo)

    def _getAvatarFromSender(self):
        avId = self.air.getAvatarIdFromSender()
        if not avId:
            return None
        return self.air.doId2do.get(avId)

    def _claimGoal(self, store, avId, goalKey):
        goals = store.setdefault(avId, set())
        if goalKey in goals:
            return False
        goals.add(goalKey)
        return True

    def handleTrickOrTreatAttempt(self, target, targetKey=None):
        av = self._getAvatarFromSender()
        if not av:
            return
        if targetKey is None:
            targetKey = getattr(target, 'doId', 0)
        if not self._isAvatarCloseEnoughToTarget(av, target):
            self.notify.warning('Ignoring trick-or-treat attempt from %s; toon is not near target %s.' % (av.doId, targetKey))
            return
        if not self._isAnyHolidayRunning(self.TrickOrTreatHolidayIds):
            av.sendUpdate('trickOrTreatTargetMet', [0])
            return
        if not self._claimGoal(self.trickOrTreatGoals, av.doId, targetKey):
            av.sendUpdate('trickOrTreatTargetMet', [0])
            return
        beanAmount = ToontownGlobals.TOT_REWARD_JELLYBEAN_AMOUNT
        av.addMoney(beanAmount)
        av.sendUpdate('trickOrTreatTargetMet', [beanAmount])
        pumpkinMinutes = int(self._getConfigFloat('trick-or-treat-pumpkin-minutes', 120.0))
        if pumpkinMinutes > 0:
            expireTime = int(time.time() / 60 + 0.5) + pumpkinMinutes
            av.b_setCheesyEffect(ToontownGlobals.CEPumpkin, 0, expireTime)

    def handleWinterCarolingAttempt(self, target, targetKey=None):
        av = self._getAvatarFromSender()
        if not av:
            return
        if targetKey is None:
            targetKey = getattr(target, 'doId', 0)
        if not self._isAvatarCloseEnoughToTarget(av, target):
            self.notify.warning('Ignoring caroling attempt from %s; toon is not near target %s.' % (av.doId, targetKey))
            return
        if not self._isAnyHolidayRunning(self.WinterCarolingHolidayIds):
            av.sendUpdate('winterCarolingTargetMet', [0])
            return
        if not self._claimGoal(self.winterCarolingGoals, av.doId, targetKey):
            av.sendUpdate('winterCarolingTargetMet', [0])
            return
        beanAmount = ToontownGlobals.TOT_REWARD_JELLYBEAN_AMOUNT
        av.addMoney(beanAmount)
        av.sendUpdate('winterCarolingTargetMet', [beanAmount])
        snowmanMinutes = int(self._getConfigFloat('winter-caroling-snowman-minutes', 120.0))
        if snowmanMinutes > 0:
            expireTime = int(time.time() / 60 + 0.5) + snowmanMinutes
            av.b_setCheesyEffect(ToontownGlobals.CESnowMan, 0, expireTime)

    def _isAnyHolidayRunning(self, holidayIds):
        for holidayId in holidayIds:
            if holidayId in self.holidayIdList:
                return True
        return False

    def _isAvatarCloseEnoughToTarget(self, av, target):
        # Standalone scavenger targets do not always have position data in this source,
        # so only enforce checks when both objects expose comparable zone/position info.
        if hasattr(target, 'zoneId') and hasattr(av, 'zoneId') and target.zoneId != av.zoneId:
            return False
        try:
            return av.getDistance(target) <= self._getConfigFloat('scavenger-hunt-target-distance', 40.0)
        except Exception:
            return True

    # Compatibility helpers for older manager classes.
    def trolleyHolidayStart(self):
        self.startHolidayNow(ToontownGlobals.TROLLEY_HOLIDAY)

    def trolleyHolidayEnd(self):
        self.endHolidayNow(ToontownGlobals.TROLLEY_HOLIDAY)

    def trolleyWeekendStart(self):
        self.startHolidayNow(ToontownGlobals.TROLLEY_WEEKEND)

    def trolleyWeekendEnd(self):
        self.endHolidayNow(ToontownGlobals.TROLLEY_WEEKEND)
