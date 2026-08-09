from toontown.toonbase import ToontownGlobals


HotPondAreas = (
    ToontownGlobals.ToontownCentral,
    ToontownGlobals.DonaldsDock,
    ToontownGlobals.DaisyGardens,
    ToontownGlobals.MinniesMelodyland,
    ToontownGlobals.TheBrrrgh,
    ToontownGlobals.DonaldsDreamland,
)

HotPondMinMinutes = 15.0
HotPondMaxMinutes = 30.0
HotPondInitialMinDelay = 5.0
HotPondInitialMaxDelay = 20.0
HotPondMinDelay = 45.0
HotPondMaxDelay = 90.0
HotPondExtraTargets = 2
HotPondTargetWaitScale = 0.55
HotPondRareBonus = 0.15
HotPondValueMultiplier = 1.25

ShortEventMinMinutes = 10.0
ShortEventMaxMinutes = 15.0
ShortEventInitialMinDelay = 20.0
ShortEventInitialMaxDelay = 45.0
ShortEventMinDelay = 60.0
ShortEventMaxDelay = 120.0
BigCatchValueMultiplier = 2.0
RareFishRushBonus = 0.15
MaxRareBonus = 0.35

FishermansFavoriteValueMultiplier = 3.0

# Fishing forecasts are planned from a deterministic yearly seed.  Two
# three-hour windows per day keep the bonuses useful without making them
# constant, while still giving players the entire year's schedule up front.
ScheduleVersion = 1
ScheduleStartHourChoices = (
    (10, 11, 12),
    (17, 18, 19),
)
ScheduleDurationHours = 3
ScheduleRefreshSeconds = 15.0
