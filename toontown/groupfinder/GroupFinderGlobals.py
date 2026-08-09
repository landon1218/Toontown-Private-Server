"""Shared constants for the in-game Group Finder.

This module is imported by the client, by the AI, and by ShtikerBook at import
time, so it deliberately has no Panda or Toontown dependencies.  Every string
here is wire data as well as a UI label: the AI validates incoming requests by
membership in these tuples, so renaming an entry retires any live listing that
still carries the old value.
"""

PAGE_TITLE = 'Group Finder'
MAX_GROUP_SIZE = 4
MAX_VISIBLE_GROUPS = 40
# ToontownGlobals.MaxHpLimit. Kept as a literal so this module stays importable
# from the AI and from ShtikerBook without pulling in ToontownGlobals.
MAX_MIN_LAFF = 200

ACTIVITIES = (
    'Cog Building',
    'Sellbot Factory',
    'Cashbot Mint',
    'Lawbot Office',
    'Bossbot Country Club',
    'Cog Boss',
    'Street Cog Battle',
    'ToonTask Help',
    'Gag Training',
    'Other',
)

# How the Shticker Book page files the listings.  Order is the order the
# sections appear in, and every entry in ACTIVITIES must appear in exactly one
# category (tools/test_group_finder.py checks that).  The last category is the
# fallback for an activity this table has not been taught about yet.
CATEGORIES = (
    ('Cog Buildings', ('Cog Building',)),
    ('Cog HQ Complexes', ('Sellbot Factory', 'Cashbot Mint',
                         'Lawbot Office', 'Bossbot Country Club')),
    ('Cog Bosses', ('Cog Boss',)),
    ('Streets & ToonTasks', ('Street Cog Battle', 'ToonTask Help',
                             'Gag Training')),
    ('Anything Else', ('Other',)),
)

CATEGORY_NAMES = tuple(name for name, unusedActivities in CATEGORIES)

_CATEGORY_BY_ACTIVITY = dict(
    (activity, name)
    for name, activities in CATEGORIES for activity in activities)

DEFAULT_OBJECTIVES = ('General Help',)

OBJECTIVES = {
    'Cog Building': ('1 Story', '2 Stories', '3 Stories', '4 Stories', '5 Stories'),
    'Sellbot Factory': ('Short Route', 'Medium Route', 'Long Route'),
    'Cashbot Mint': ('Coin Mint', 'Dollar Mint', 'Bullion Mint'),
    'Lawbot Office': ('Office A', 'Office B', 'Office C', 'Office D'),
    'Bossbot Country Club': ('Front Three', 'Middle Six', 'Back Nine'),
    'Cog Boss': ('VP', 'CFO', 'CJ', 'CEO'),
    'Street Cog Battle': ('Any Cogs', 'ToonTask Cogs', 'Cog Invasion'),
    'ToonTask Help': ('Current ToonTask', 'Multiple ToonTasks'),
    'Gag Training': ('Street Battles', 'Cog Building', 'Cog Facility'),
    'Other': DEFAULT_OBJECTIVES,
}

PURPOSES = ('Questing', 'Training', 'Questing + Training', 'Farming')

GAG_TRACKS = (
    'Any Gag Track',
    'Toon-Up',
    'Trap',
    'Lure',
    'Sound',
    'Throw',
    'Squirt',
    'Drop',
    'Hammer',
    'Magic',
    'Boom',
)

ANY_COG_TYPE = 'Any Cog Type'

COG_TYPES = (
    ANY_COG_TYPE,
    'Bossbot',
    'Lawbot',
    'Cashbot',
    'Sellbot',
    'Support Bot',
)

# DistributedBuildingAI.track letters: the four standard SuitDNA.suitDepts
# entries plus the separate Support Bot department.
COG_TRACK_TO_TYPE = {
    'c': 'Bossbot',
    'l': 'Lawbot',
    'm': 'Cashbot',
    's': 'Sellbot',
    'u': 'Support Bot',
}

# Activities where the Cog department is a real part of what is being
# advertised.  Facility and boss listings already name their department in the
# activity itself, so they do not carry a separate Cog type.
COG_TYPE_ACTIVITIES = frozenset((
    'Cog Building',
    'Street Cog Battle',
))

NOTICE_MESSAGES = {
    'created': 'Your group is now listed.',
    'joined': 'You joined the group.',
    'left': 'You left the group.',
    'kicked': 'You were removed from the group.',
    'disbanded': 'The group was disbanded.',
    'full': 'That group is already full.',
    'laff': 'You do not meet that group\'s Laff requirement.',
    'busy': 'You cannot do that while busy or in battle.',
    'missing': 'That group is no longer available.',
    'already': 'You are already in a group.',
    'leaderOnly': 'Only the group leader can do that.',
    'teleportDenied': 'You cannot teleport to the leader right now.',
    'started': 'The group is gathering at the leader\'s elevator.',
    'startWaiting': 'At least one other Toon must join before starting.',
    'startBusy': 'Every group member must be free and out of battle before starting.',
    'startCooldown': 'Please wait a moment before starting the group again.',
    'readyCheck': 'The leader asked if everyone is ready. Say No with SpeedChat if you need more time.',
    'readyDeclined': 'A group member is not ready yet. The group will keep waiting.',
    'boardBusy': 'The whole group could not board that elevator. Everyone will keep waiting outside.',
    'invalid': 'The group request was not valid.',
}

# Notices that report a refusal rather than a result. Both the page and the HUD
# colour these as warnings, so keep the two surfaces reading one list.
WARNING_NOTICES = frozenset((
    'full', 'laff', 'busy', 'missing', 'leaderOnly', 'teleportDenied',
    'invalid', 'kicked', 'disbanded', 'startWaiting', 'startBusy',
    'startCooldown', 'readyDeclined', 'boardBusy',
))


def objectivesFor(activity):
    """Return the goal choices offered for one activity."""
    return OBJECTIVES.get(activity, DEFAULT_OBJECTIVES)


def categoryFor(activity):
    """The section heading a listing for ``activity`` is filed under."""
    return _CATEGORY_BY_ACTIVITY.get(str(activity or ''), CATEGORY_NAMES[-1])


def categoryRank(name):
    """Sort position of a category, so sections keep a fixed order."""
    try:
        return CATEGORY_NAMES.index(name)
    except ValueError:
        return len(CATEGORY_NAMES)


def supportsCogType(activity):
    """Whether a listing for this activity advertises a Cog department."""
    return activity in COG_TYPE_ACTIVITIES


def cogTypeForTrack(track):
    """Map a building's ``track`` letter onto a listing's Cog type."""
    return COG_TRACK_TO_TYPE.get(str(track or '').lower()[:1], ANY_COG_TYPE)


def activityLabel(group):
    """Headline for a listing, e.g. ``Sellbot Building``."""
    activity = str(group.get('activity', '') or '') or 'Group'
    cogType = str(group.get('cogType', '') or '')
    if (activity == 'Cog Building' and supportsCogType(activity)
            and cogType and cogType != ANY_COG_TYPE):
        return '%s Building' % cogType
    return activity


def objectiveLabel(group):
    """Sub-heading for a listing: the goal, plus the Cog type when it adds
    something the headline does not already say."""
    objective = str(group.get('objective', '') or '')
    activity = str(group.get('activity', '') or '')
    cogType = str(group.get('cogType', '') or '')
    showCogType = (supportsCogType(activity) and cogType
                   and cogType != ANY_COG_TYPE
                   and activity != 'Cog Building')
    if showCogType:
        return '%s  |  %s' % (objective, cogType) if objective else cogType
    return objective


def areaLabel(group):
    """Street and playground without repeating the district on every row."""
    street = str(group.get('streetName', '') or '')
    playground = str(group.get('playgroundName', '') or '')
    area = street
    if playground and playground != street:
        area = ('%s, %s' % (street, playground)) if street else playground
    return area or 'Location unavailable'


def locationLabel(group):
    """Complete public location for listing details and the compact HUD."""
    area = areaLabel(group)
    district = str(group.get('districtName', '') or '')
    if area and district:
        return '%s  |  %s' % (area, district)
    return area or district or 'Location unavailable'
