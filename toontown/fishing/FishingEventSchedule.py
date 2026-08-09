import datetime

from toontown.fishing import FishGlobals
from toontown.fishing import FishingEventGlobals


BonusNone = 0
BonusBigCatch = 1
BonusRareFishRush = 2


def _nextValue(value):
    # This deliberately avoids Python's process-randomized hash and the global
    # random generator.  A given calendar year therefore produces the exact
    # same plan on every AI and client process.
    value ^= (value << 13) & 2147483647
    value ^= value >> 17
    value ^= (value << 5) & 2147483647
    return value & 2147483647


def _getFishList():
    fish = []
    for genus in FishGlobals.getGenera():
        for species in range(len(FishGlobals.getSpecies(genus))):
            fish.append((genus, species))
    return fish


def getScheduleForDate(dateValue):
    if isinstance(dateValue, datetime.datetime):
        dateValue = dateValue.date()

    dayOfYear = dateValue.timetuple().tm_yday
    value = (
        dateValue.year * 366 +
        dayOfYear * 37 +
        FishingEventGlobals.ScheduleVersion * 1000003
    ) & 2147483647

    fish = _getFishList()
    value = _nextValue(value)
    favoriteFish = fish[value % len(fish)] if fish else None

    events = []
    previousAreaIndex = None
    areas = FishingEventGlobals.HotPondAreas
    value = _nextValue(value)
    bonusWindow = value % len(FishingEventGlobals.ScheduleStartHourChoices)
    value = _nextValue(value)
    scheduledBonus = (
        BonusBigCatch if value % 2 else BonusRareFishRush)
    for windowIndex, startHourChoices in enumerate(
            FishingEventGlobals.ScheduleStartHourChoices):
        value = _nextValue(value)
        startHour = startHourChoices[value % len(startHourChoices)]

        value = _nextValue(value)
        areaIndex = value % len(areas)
        if previousAreaIndex is not None and areaIndex == previousAreaIndex:
            areaIndex = (areaIndex + 1 + value % (len(areas) - 1)) % len(areas)
        previousAreaIndex = areaIndex

        bonus = scheduledBonus if windowIndex == bonusWindow else BonusNone
        events.append({
            'start': (startHour, 0),
            'end': (startHour + FishingEventGlobals.ScheduleDurationHours, 0),
            'area': areas[areaIndex],
            'bonus': bonus,
        })

    return {
        'date': dateValue,
        'favoriteFish': favoriteFish,
        'events': tuple(events),
    }


def getActiveEvent(dateTime):
    schedule = getScheduleForDate(dateTime.date())
    currentMinute = dateTime.hour * 60 + dateTime.minute
    for event in schedule['events']:
        startMinute = event['start'][0] * 60 + event['start'][1]
        endMinute = event['end'][0] * 60 + event['end'][1]
        if startMinute <= currentMinute < endMinute:
            return event
    return None
