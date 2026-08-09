from datetime import datetime
from math import ceil
import random
import time

import pytz

from direct.directnotify import DirectNotifyGlobal
from direct.task import Task

from toontown.fishing import FishingEventGlobals
from toontown.fishing import FishingEventSchedule
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import TTLocalizer


class FishingEventManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('FishingEventManagerAI')

    HotPondEndTask = 'fishing-event-hot-pond-end'
    ShortEventEndTask = 'fishing-event-short-end'
    ScheduleTask = 'fishing-event-schedule'
    DoubleValueEndTask = 'fishing-event-double-value-end'

    def __init__(self, air):
        self.air = air
        self.hotPondArea = None
        self.bigCatchBonus = False
        self.rareFishRush = False
        self.favoriteDay = None
        self.favoriteFish = None
        self.hotPondFishByAvId = {}
        self.manualHotPondOverride = False
        self.manualShortEventOverride = False

    def start(self):
        if not self.__getConfigBool('want-fishing-events', True):
            return
        self.__syncScheduledEvents()
        taskMgr.remove(self.ScheduleTask)
        taskMgr.doMethodLater(
            FishingEventGlobals.ScheduleRefreshSeconds,
            self.__scheduleTask,
            self.ScheduleTask)

    def stop(self):
        taskMgr.remove(self.HotPondEndTask)
        taskMgr.remove(self.ShortEventEndTask)
        taskMgr.remove(self.ScheduleTask)
        taskMgr.remove(self.DoubleValueEndTask)
        self.manualHotPondOverride = False
        self.manualShortEventOverride = False

    def startHotPond(self, area=None, durationMinutes=None):
        if area is None:
            area = random.choice(FishingEventGlobals.HotPondAreas)
        if area not in FishingEventGlobals.HotPondAreas:
            return 'That zone is not a playground pond.'
        if durationMinutes is None or durationMinutes <= 0:
            durationMinutes = self.__randomMinutes(
                'fishing-hot-pond-min-minutes',
                'fishing-hot-pond-max-minutes',
                FishingEventGlobals.HotPondMinMinutes,
                FishingEventGlobals.HotPondMaxMinutes)

        self.manualHotPondOverride = True
        self.hotPondArea = area
        self.refreshPonds()
        taskMgr.remove(self.HotPondEndTask)
        taskMgr.doMethodLater(durationMinutes * 60.0, self.__hotPondEndTask, self.HotPondEndTask)
        self.air.writeServerEvent('fishing-event-hot-pond-start', 0, '%s|%s' % (area, durationMinutes))
        return 'Hot pond started at %s for %.1f minutes.' % (self.__getAreaName(area), durationMinutes)

    def endHotPond(self, scheduleNext=True):
        self.manualHotPondOverride = False
        if self.hotPondArea is None:
            if scheduleNext:
                self.__syncScheduledEvents()
            return 'No hot pond is active.'
        area = self.hotPondArea
        self.hotPondArea = None
        self.refreshPonds()
        taskMgr.remove(self.HotPondEndTask)
        self.air.writeServerEvent('fishing-event-hot-pond-end', 0, '%s' % area)
        if scheduleNext:
            self.__syncScheduledEvents()
        return 'Hot pond ended at %s.' % (self.__getAreaName(area),)

    def startBigCatchBonus(self, durationMinutes=None):
        if durationMinutes is None or durationMinutes <= 0:
            durationMinutes = self.__randomMinutes(
                'fishing-short-event-min-minutes',
                'fishing-short-event-max-minutes',
                FishingEventGlobals.ShortEventMinMinutes,
                FishingEventGlobals.ShortEventMaxMinutes)

        if self.rareFishRush:
            self.endRareFishRush(scheduleNext=False)
        self.manualShortEventOverride = True
        self.bigCatchBonus = True
        taskMgr.remove(self.ShortEventEndTask)
        taskMgr.doMethodLater(durationMinutes * 60.0, self.__shortEventEndTask, self.ShortEventEndTask)
        self.air.writeServerEvent('fishing-event-big-catch-start', 0, '%s' % durationMinutes)
        return 'Big Catch Bonus started for %.1f minutes.' % durationMinutes

    def endBigCatchBonus(self, scheduleNext=True):
        self.manualShortEventOverride = False
        if not self.bigCatchBonus:
            if scheduleNext:
                self.__syncScheduledEvents()
            return 'Big Catch Bonus is not active.'
        self.bigCatchBonus = False
        taskMgr.remove(self.ShortEventEndTask)
        self.air.writeServerEvent('fishing-event-big-catch-end', 0, '')
        if scheduleNext:
            self.__syncScheduledEvents()
        return 'Big Catch Bonus ended.'

    def startRareFishRush(self, durationMinutes=None):
        if durationMinutes is None or durationMinutes <= 0:
            durationMinutes = self.__randomMinutes(
                'fishing-short-event-min-minutes',
                'fishing-short-event-max-minutes',
                FishingEventGlobals.ShortEventMinMinutes,
                FishingEventGlobals.ShortEventMaxMinutes)

        if self.bigCatchBonus:
            self.endBigCatchBonus(scheduleNext=False)
        self.manualShortEventOverride = True
        self.rareFishRush = True
        taskMgr.remove(self.ShortEventEndTask)
        taskMgr.doMethodLater(durationMinutes * 60.0, self.__shortEventEndTask, self.ShortEventEndTask)
        self.air.writeServerEvent('fishing-event-rare-rush-start', 0, '%s' % durationMinutes)
        return 'Rare Fish Rush started for %.1f minutes.' % durationMinutes

    def endRareFishRush(self, scheduleNext=True):
        self.manualShortEventOverride = False
        if not self.rareFishRush:
            if scheduleNext:
                self.__syncScheduledEvents()
            return 'Rare Fish Rush is not active.'
        self.rareFishRush = False
        taskMgr.remove(self.ShortEventEndTask)
        self.air.writeServerEvent('fishing-event-rare-rush-end', 0, '')
        if scheduleNext:
            self.__syncScheduledEvents()
        return 'Rare Fish Rush ended.'

    def startDoubleValueEvent(self, durationMinutes=None):
        if not getattr(self.air, 'newsManager', None):
            return 'News manager is not ready.'
        self.air.newsManager.startHolidayNow(ToontownGlobals.JELLYBEAN_FISHING_HOLIDAY)
        if durationMinutes is not None and durationMinutes > 0:
            taskMgr.remove(self.DoubleValueEndTask)
            taskMgr.doMethodLater(durationMinutes * 60.0, self.__doubleValueEndTask, self.DoubleValueEndTask)
            return '2x Fish Value Event started for %.1f minutes.' % durationMinutes
        return '2x Fish Value Event started.'

    def endDoubleValueEvent(self):
        if not getattr(self.air, 'newsManager', None):
            return 'News manager is not ready.'
        self.air.newsManager.endHolidayNow(ToontownGlobals.JELLYBEAN_FISHING_HOLIDAY)
        taskMgr.remove(self.DoubleValueEndTask)
        return '2x Fish Value Event ended.'

    def rollFishermansFavorite(self, force=False):
        todayDate = self.__getCurrentDateTime().date()
        today = todayDate.toordinal()
        if not force and self.favoriteDay == today and self.favoriteFish is not None:
            return self.favoriteFish
        schedule = FishingEventSchedule.getScheduleForDate(todayDate)
        self.favoriteDay = today
        self.favoriteFish = schedule['favoriteFish']
        if self.favoriteFish is not None:
            self.air.writeServerEvent('fishing-event-favorite', 0, '%s|%s' % self.favoriteFish)
        return self.favoriteFish

    def isHotPond(self, area):
        return self.hotPondArea == area

    def getTargetCount(self, area, baseCount):
        if self.isHotPond(area):
            return baseCount + self.__getConfigInt('fishing-hot-pond-extra-targets',
                                                   FishingEventGlobals.HotPondExtraTargets)
        return baseCount

    def getTargetWaitScale(self, area):
        if self.isHotPond(area):
            return self.__getConfigFloat('fishing-hot-pond-target-wait-scale',
                                         FishingEventGlobals.HotPondTargetWaitScale)
        return 1.0

    def getRarityBonus(self, area):
        bonus = 0.0
        if self.isHotPond(area):
            bonus += self.__getConfigFloat('fishing-hot-pond-rare-bonus',
                                           FishingEventGlobals.HotPondRareBonus)
        if self.rareFishRush:
            bonus += self.__getConfigFloat('fishing-rare-rush-bonus',
                                           FishingEventGlobals.RareFishRushBonus)
        return min(bonus, FishingEventGlobals.MaxRareBonus)

    def getGlobalValueMultiplier(self, genus, species):
        multiplier = 1.0
        if self.bigCatchBonus:
            multiplier *= self.__getConfigFloat('fishing-big-catch-value-multiplier',
                                                FishingEventGlobals.BigCatchValueMultiplier)
        if self.favoriteFish == (genus, species):
            multiplier *= self.__getConfigFloat('fishing-favorite-value-multiplier',
                                                FishingEventGlobals.FishermansFavoriteValueMultiplier)
        return multiplier

    def getHotPondValueMultiplier(self, av, fish):
        if self.__hasHotPondFishBonus(av, fish):
            return self.__getConfigFloat('fishing-hot-pond-value-multiplier',
                                         FishingEventGlobals.HotPondValueMultiplier)
        return 1.0

    def recordCaughtFish(self, av, area, fish):
        if not av or not fish or not self.isHotPond(area):
            return
        self.hotPondFishByAvId.setdefault(av.doId, []).append(fish.getVitals())

    def clearSoldFish(self, av, tankFish):
        if not av:
            return
        bonusFish = self.hotPondFishByAvId.get(av.doId)
        if not bonusFish:
            return
        for fish in tankFish:
            vitals = fish.getVitals()
            if vitals in bonusFish:
                bonusFish.remove(vitals)
        if not bonusFish:
            del self.hotPondFishByAvId[av.doId]

    def applyHotPondValueBonus(self, value, av, fish):
        multiplier = self.getHotPondValueMultiplier(av, fish)
        if multiplier == 1.0:
            return value
        return int(ceil(value * multiplier))

    def refreshPonds(self):
        try:
            from toontown.fishing.DistributedFishingPondAI import DistributedFishingPondAI
            for obj in list(self.air.doId2do.values()):
                if isinstance(obj, DistributedFishingPondAI):
                    obj.createTargets(obj.zoneId)
        except Exception:
            self.notify.warning('Could not refresh fishing ponds for event change.')

    def getFavoriteFishName(self):
        if self.favoriteFish is None:
            return 'None'
        genus, species = self.favoriteFish
        return TTLocalizer.FishSpeciesNames[genus][species]

    def getStatusText(self):
        favoriteFish = TTLocalizer.FishingForecastNone
        if self.favoriteFish is not None:
            favoriteFish = TTLocalizer.FishingForecastFavorite % (
                self.getFavoriteFishName(),)
        hotPond = TTLocalizer.FishingForecastNone
        if self.hotPondArea is not None:
            hotPond = self.__getAreaName(self.hotPondArea)
        shortEvent = TTLocalizer.FishingForecastNone
        if self.bigCatchBonus:
            shortEvent = TTLocalizer.FishingForecastBigCatch
        elif self.rareFishRush:
            shortEvent = TTLocalizer.FishingForecastRareRush
        return TTLocalizer.FishingForecastMessage % {
            'fish': favoriteFish,
            'pond': hotPond,
            'bonus': shortEvent
        }

    def __scheduleTask(self, task):
        self.__syncScheduledEvents()
        return Task.again

    def __hotPondEndTask(self, task):
        self.endHotPond()
        return Task.done

    def __shortEventEndTask(self, task):
        if self.bigCatchBonus:
            self.endBigCatchBonus()
        elif self.rareFishRush:
            self.endRareFishRush()
        return Task.done

    def __doubleValueEndTask(self, task):
        self.endDoubleValueEvent()
        return Task.done

    def __syncScheduledEvents(self):
        now = self.__getCurrentDateTime()
        schedule = FishingEventSchedule.getScheduleForDate(now.date())
        today = now.date().toordinal()

        if self.__getConfigBool('want-fishermans-favorite', True):
            favoriteFish = schedule['favoriteFish']
        else:
            favoriteFish = None
        if self.favoriteDay != today or self.favoriteFish != favoriteFish:
            self.favoriteDay = today
            self.favoriteFish = favoriteFish
            if favoriteFish is not None:
                self.air.writeServerEvent(
                    'fishing-event-favorite', 0, '%s|%s' % favoriteFish)

        activeEvent = FishingEventSchedule.getActiveEvent(now)
        if activeEvent and self.__getConfigBool('want-scheduled-hot-ponds', True):
            hotPondArea = activeEvent['area']
        else:
            hotPondArea = None
        if not self.manualHotPondOverride:
            self.__setScheduledHotPond(hotPondArea)

        bonus = None
        if activeEvent and self.__getConfigBool('want-scheduled-fishing-bonuses', True):
            bonus = activeEvent['bonus']
        if not self.manualShortEventOverride:
            self.__setScheduledBonus(bonus)

    def __setScheduledHotPond(self, area):
        if self.hotPondArea == area:
            return
        oldArea = self.hotPondArea
        self.hotPondArea = area
        self.refreshPonds()
        if oldArea is not None:
            self.air.writeServerEvent(
                'fishing-event-hot-pond-end', 0, '%s' % oldArea)
        if area is not None:
            self.air.writeServerEvent(
                'fishing-event-hot-pond-start', 0, '%s|scheduled' % area)

    def __setScheduledBonus(self, bonus):
        wantBigCatch = bonus == FishingEventSchedule.BonusBigCatch
        wantRareRush = bonus == FishingEventSchedule.BonusRareFishRush
        if self.bigCatchBonus != wantBigCatch:
            self.bigCatchBonus = wantBigCatch
            eventName = (
                'fishing-event-big-catch-start'
                if wantBigCatch else
                'fishing-event-big-catch-end')
            self.air.writeServerEvent(eventName, 0, 'scheduled' if wantBigCatch else '')
        if self.rareFishRush != wantRareRush:
            self.rareFishRush = wantRareRush
            eventName = (
                'fishing-event-rare-rush-start'
                if wantRareRush else
                'fishing-event-rare-rush-end')
            self.air.writeServerEvent(eventName, 0, 'scheduled' if wantRareRush else '')

    def __hasHotPondFishBonus(self, av, fish):
        if not av or not fish:
            return False
        bonusFish = self.hotPondFishByAvId.get(av.doId)
        return bool(bonusFish and fish.getVitals() in bonusFish)

    def __getAreaName(self, area):
        name = ToontownGlobals.hoodNameMap.get(area)
        if isinstance(name, (tuple, list)):
            return name[-1]
        if name:
            return str(name)
        return str(area)

    def __getCurrentDateTime(self):
        timeManager = getattr(self.air, 'toontownTimeManager', None)
        if timeManager:
            try:
                return timeManager.getCurServerDateTime()
            except Exception:
                pass
        try:
            timeZone = pytz.timezone(self.__getConfigString(
                'server-timezone', TTLocalizer.TimeZone))
            return datetime.fromtimestamp(time.time(), timeZone)
        except Exception:
            return datetime.fromtimestamp(time.time())

    def __randomMinutes(self, minName, maxName, minDefault, maxDefault):
        minMinutes = self.__getConfigFloat(minName, minDefault)
        maxMinutes = self.__getConfigFloat(maxName, maxDefault)
        if maxMinutes < minMinutes:
            maxMinutes = minMinutes
        return random.uniform(minMinutes, maxMinutes)

    def __getConfigBool(self, name, default):
        try:
            return simbase.config.GetBool(name, default)
        except Exception:
            try:
                return config.GetBool(name, default)
            except Exception:
                return default

    def __getConfigFloat(self, name, default):
        try:
            return simbase.config.GetFloat(name, default)
        except Exception:
            try:
                return config.GetFloat(name, default)
            except Exception:
                return default

    def __getConfigInt(self, name, default):
        try:
            return simbase.config.GetInt(name, default)
        except Exception:
            try:
                return config.GetInt(name, default)
            except Exception:
                return default

    def __getConfigString(self, name, default):
        try:
            return simbase.config.GetString(name, default)
        except Exception:
            try:
                return config.GetString(name, default)
            except Exception:
                return default
