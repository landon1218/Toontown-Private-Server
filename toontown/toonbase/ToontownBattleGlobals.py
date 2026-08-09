from .ToontownGlobals import *
import math
import random
from . import TTLocalizer
BattleCamFaceOffFov = 30.0
BattleCamFaceOffPos = Point3(0, -10, 4)
BattleCamDefaultPos = Point3(0, -8.6, 16.5)
BattleCamDefaultHpr = Vec3(0, -61, 0)
BattleCamDefaultFov = 80.0
BattleCamMenuBaseFov = 65.0
BattleCamMenuZoomOutScale = 1.2
BattleCamMenuFov = math.degrees(2.0 * math.atan(math.tan(math.radians(BattleCamMenuBaseFov) / 2.0) * BattleCamMenuZoomOutScale))
BattleCamJoinPos = Point3(0, -12, 13)
BattleCamJoinHpr = Vec3(0, -45, 0)
SkipMovie = 0
BaseHp = 15
Tracks = TTLocalizer.BattleGlobalTracks
NPCTracks = TTLocalizer.BattleGlobalNPCTracks
TrackColors = ((211 / 255.0, 148 / 255.0, 255 / 255.0),
 (249 / 255.0, 255 / 255.0, 93 / 255.0),
 (79 / 255.0, 190 / 255.0, 76 / 255.0),
 (93 / 255.0, 108 / 255.0, 239 / 255.0),
 (255 / 255.0, 145 / 255.0, 66 / 255.0),
 (255 / 255.0, 65 / 255.0, 199 / 255.0),
 (67 / 255.0, 243 / 255.0, 255 / 255.0),
 (204 / 255.0, 51 / 255.0, 51 / 255.0),
 (255 / 255.0, 215 / 255.0, 0 / 255.0),
 (123 / 255.0, 63 / 255.0, 0 / 255.0))
HEAL_TRACK = 0
TRAP_TRACK = 1
LURE_TRACK = 2
SOUND_TRACK = 3
THROW_TRACK = 4
SQUIRT_TRACK = 5
DROP_TRACK = 6
HAMMER_TRACK = 7
MAGIC_TRACK = 8
BOOM_TRACK = 9
NPC_RESTOCK_GAGS = 10
NPC_TOONS_HIT = 11
NPC_COGS_MISS = 12
MIN_TRACK_INDEX = 0
MAX_TRACK_INDEX = 9
MIN_LEVEL_INDEX = 0
MAX_LEVEL_INDEX = 8
MAX_UNPAID_LEVEL_INDEX = 4
LAST_REGULAR_GAG_LEVEL = 7
UBER_GAG_LEVEL_INDEX = 8
# Gag EXP credit margin. A gag earns EXP ("credit") only when its level index is
# below the highest Cog level in the battle plus this margin. Cog levels
# (getActualLevel) are 1-based while gag level indices are 0-based, so margin 0
# is vanilla: a "level N" gag (index N-1) needs a Cog of level >= N. Margin 1
# lets a gag one level above the toughest Cog still earn EXP -- e.g. a level-5
# gag (index 4) credits against a level-4 Cog, since 4 < 4 + 1. Shared by the AI
# (which grants EXP), the client gag panel (which greys out no-credit gags), and
# the bot battle planner, so all three stay in agreement. Raise to widen further.
GAG_EXP_LEVEL_MARGIN = 1
NUM_GAG_TRACKS = 10
NEW_GAG_LEVEL_INDEXES = (3, 5)
PLACEHOLDER_GAG_TRACK = THROW_TRACK
PLACEHOLDER_GAG_LEVEL = 0

# One-hit Cog debuffs applied by the five offensive tracks below.  Values are
# percentage points and use the source gag's zero-based level index.
GagEffectPercents = {
    SQUIRT_TRACK: (4, 6, 8, 10, 12, 14, 16, 18, 20),
    THROW_TRACK: (3, 4, 5, 6, 7, 8, 10, 12, 15),
    SOUND_TRACK: (3, 4, 5, 6, 8, 10, 12, 15, 18),
    DROP_TRACK: (3, 4, 5, 6, 7, 8, 10, 12, 15),
    BOOM_TRACK: (3, 4, 5, 6, 7, 8, 10, 12, 15),
}


def getGagEffectPercent(track, level):
    """Return the configured Cog-debuff percentage for one gag."""
    try:
        values = GagEffectPercents.get(int(track))
        level = int(level)
    except (TypeError, ValueError):
        return 0
    if values is None or level < 0 or level >= len(values):
        return 0
    return max(0, int(values[level]))


PropTypeToTrackBonus = {AnimPropTypes.Hydrant: SQUIRT_TRACK,
 AnimPropTypes.Mailbox: THROW_TRACK,
 AnimPropTypes.Trashcan: HEAL_TRACK}
GagBattleMetadata = {}
ConfiguredGagLevels = set()
GagMaxTargets = {}
# Percentage of a damage gag's own damage added when it wakes a Cog from lure.
# The registry can override each level; this fallback keeps old installations
# playable if the JSON file is missing.
LureKnockbackBonuses = (20, 25, 30, 35, 40, 50, 60, 70, 80)
Levels = [[0,
  20,
  200,
  800,
  2000,
  6000,
  10000],
 [0,
  20,
  100,
  800,
  2000,
  6000,
  10000],
 [0,
  20,
  100,
  800,
  2000,
  6000,
  10000],
 [0,
  40,
  200,
  1000,
  2500,
  7500,
  10000],
 [0,
  10,
  50,
  400,
  2000,
  6000,
  10000],
 [0,
  10,
  50,
  400,
  2000,
  6000,
  10000],
 [0,
  20,
  100,
  500,
  2000,
  6000,
  10000],
 [0,
  30,
  200,
  1000,
  2500,
  7500,
  10000]]
Levels += [[0,
  30,
  200,
  1000,
  2500,
  7500,
  10000],
 [0,
  30,
  200,
  1000,
  2500,
  7500,
  10000]]
# Level 9 unlocks at 16,500 EXP and takes another 1,000 EXP to master.
# The gag registry can override these shared client/server fallback values.
regMaxSkill = 16500
UberSkill = 1000
MaxSkill = UberSkill + regMaxSkill
UnpaidMaxSkills = [Levels[0][1] - 1,
 Levels[1][1] - 1,
 Levels[2][1] - 1,
 Levels[3][1] - 1,
 Levels[4][4] - 1,
 Levels[5][4] - 1,
 Levels[6][1] - 1,
 Levels[7][4] - 1,
 Levels[8][4] - 1,
 Levels[9][4] - 1]
ExperienceCap = 200

def gagIsPaidOnly(track, level):
    return Levels[track][level] > UnpaidMaxSkills[track]


def gagIsVelvetRoped(track, level):
    metadata = GagBattleMetadata.get(track, {})
    if not metadata and track >= 0 and track <= MAX_TRACK_INDEX:
        trackNames = ('HEAL', 'TRAP', 'LURE', 'SOUND', 'THROW', 'SQUIRT', 'DROP', 'HAMMER', 'MAGIC', 'BOOM')
        if track < len(trackNames):
            metadata = GagBattleMetadata.get(trackNames[track], {})
    if isinstance(metadata, dict) and 'velvet_rope_after_level' in metadata:
        try:
            return level > int(metadata.get('velvet_rope_after_level'))
        except Exception:
            pass
    if level > 0:
        if track in [THROW_TRACK, SQUIRT_TRACK, HAMMER_TRACK, MAGIC_TRACK, BOOM_TRACK]:
            if level > 3:
                return True
        else:
            return True
    return False


MaxToonAcc = 95
StartingLevel = 0
CarryLimits = (((10, 0, 0, 0, 0, 0, 0),
  (10, 5, 0, 0, 0, 0, 0),
  (15, 10, 5, 0, 0, 0, 0),
  (20, 15, 10, 5, 0, 0, 0),
  (25, 20, 15, 10, 3, 0, 0),
  (30, 25, 20, 15, 7, 3, 0),
  (30, 25, 20, 15, 7, 3, 1)),
 ((5, 0, 0, 0, 0, 0, 0),
  (7, 3, 0, 0, 0, 0, 0),
  (10, 7, 3, 0, 0, 0, 0),
  (15, 10, 7, 3, 0, 0, 0),
  (15, 15, 10, 5, 3, 0, 0),
  (20, 15, 15, 10, 5, 2, 0),
  (20, 15, 15, 10, 5, 2, 1)),
 ((10, 0, 0, 0, 0, 0, 0),
  (10, 5, 0, 0, 0, 0, 0),
  (15, 10, 5, 0, 0, 0, 0),
  (20, 15, 10, 5, 0, 0, 0),
  (25, 20, 15, 10, 3, 0, 0),
  (30, 25, 20, 15, 7, 3, 0),
  (30, 25, 20, 15, 7, 3, 1)),
 ((10, 0, 0, 0, 0, 0, 0),
  (10, 5, 0, 0, 0, 0, 0),
  (15, 10, 5, 0, 0, 0, 0),
  (20, 15, 10, 5, 0, 0, 0),
  (25, 20, 15, 10, 3, 0, 0),
  (30, 25, 20, 15, 7, 3, 0),
  (30, 25, 20, 15, 7, 3, 1)),
 ((10, 0, 0, 0, 0, 0, 0),
  (10, 5, 0, 0, 0, 0, 0),
  (15, 10, 5, 0, 0, 0, 0),
  (20, 15, 10, 5, 0, 0, 0),
  (25, 20, 15, 10, 3, 0, 0),
  (30, 25, 20, 15, 7, 3, 0),
  (30, 25, 20, 15, 7, 3, 1)),
 ((10, 0, 0, 0, 0, 0, 0),
  (10, 5, 0, 0, 0, 0, 0),
  (15, 10, 5, 0, 0, 0, 0),
  (20, 15, 10, 5, 0, 0, 0),
  (25, 20, 15, 10, 3, 0, 0),
  (30, 25, 20, 15, 7, 3, 0),
  (30, 25, 20, 15, 7, 3, 1)),
 ((10, 0, 0, 0, 0, 0, 0),
  (10, 5, 0, 0, 0, 0, 0),
  (15, 10, 5, 0, 0, 0, 0),
  (20, 15, 10, 5, 0, 0, 0),
  (25, 20, 15, 10, 3, 0, 0),
  (30, 25, 20, 15, 7, 3, 0),
  (30, 25, 20, 15, 7, 3, 1)),
 ((10, 0, 0, 0, 0, 0, 0),
  (10, 5, 0, 0, 0, 0, 0),
  (15, 10, 5, 0, 0, 0, 0),
  (20, 15, 10, 5, 0, 0, 0),
  (25, 20, 15, 10, 3, 0, 0),
 (30, 25, 20, 15, 7, 3, 0),
  (30, 25, 20, 15, 7, 3, 1)))
CarryLimits += (CarryLimits[HAMMER_TRACK], CarryLimits[HAMMER_TRACK])
MaxProps = ((15, 40), (30, 60), (75, 80))
DLF_SKELECOG = 1
DLF_FOREMAN = 2
DLF_VP = 4
DLF_CFO = 8
DLF_SUPERVISOR = 16
DLF_VIRTUAL = 32
DLF_REVIVES = 64
pieNames = ['tart',
 'fruitpie-slice',
 'creampie-slice',
 'fruitpie',
 'creampie',
 'birthday-cake',
 'wedding-cake',
 'lawbook']
hammerNames = ['toy-squeak-hammer',
 'wooden-mallet',
 'cheese-hammer',
 'toy-squeak-hammer',
 'mega-hammer',
 'toy-squeak-hammer',
 'toy-squeak-hammer']
AvProps = (('feather',
  'bullhorn',
  'lipstick',
  'bamboocane',
  'pixiedust',
  'baton',
  'baton'),
 ('banana',
  'rake',
  'marbles',
  'quicksand',
  'trapdoor',
  'tnt',
  'traintrack'),
 ('1dollar',
  'smmagnet',
  '5dollar',
  'bigmagnet',
  '10dollar',
  'hypnogogs',
  'hypnogogs'),
 ('bikehorn',
  'whistle',
  'bugle',
  'aoogah',
  'elephant',
  'foghorn',
  'singing'),
 ('cupcake',
  'fruitpieslice',
  'creampieslice',
  'fruitpie',
  'creampie',
  'cake',
  'cake'),
 ('flower',
  'waterglass',
  'waterballoon',
  'bottle',
  'firehose',
  'stormcloud',
  'stormcloud'),
 ('flowerpot',
  'sandbag',
  'anvil',
  'weight',
  'safe',
  'piano',
  'piano'),
 ('toysqueakhammer',
  'woodenmallet',
  'cheesehammer',
  'oblivion',
  'megahammer',
  'hammer6',
  'hammer7'))
AvProps += (('bentwand',
  'cardsqueeze',
  'smokebombs',
  'rabbitinhat',
  'trickmirror',
  'vanishingbox',
  'grandfinale'),
 ('bottlerocket',
  'shakensoda',
  'gascan',
  'explodingpresent',
  'doublebarrelshotgun',
  'tntstick',
  'starspangledbanner'))
AvPropsNew = (('inventory_feather',
  'inventory_megaphone',
  'inventory_lipstick',
  'inventory_bamboo_cane',
  'inventory_pixiedust',
  'inventory_juggling_cubes',
  'inventory_ladder'),
 ('inventory_bannana_peel',
  'inventory_rake',
  'inventory_marbles',
  'inventory_quicksand_icon',
  'inventory_trapdoor',
  'inventory_tnt',
  'inventory_traintracks'),
 ('inventory_1dollarbill',
  'inventory_small_magnet',
  'inventory_5dollarbill',
  'inventory_big_magnet',
  'inventory_10dollarbill',
  'inventory_hypno_goggles',
  'inventory_screen'),
 ('inventory_bikehorn',
  'inventory_whistle',
  'inventory_bugle',
  'inventory_aoogah',
  'inventory_elephant',
  'inventory_fog_horn',
  'inventory_opera_singer'),
 ('inventory_tart',
  'inventory_fruit_pie_slice',
  'inventory_cream_pie_slice',
  'inventory_fruitpie',
  'inventory_creampie',
  'inventory_cake',
  'inventory_wedding'),
 ('inventory_squirt_flower',
  'inventory_glass_of_water',
  'inventory_water_gun',
  'inventory_seltzer_bottle',
  'inventory_firehose',
  'inventory_storm_cloud',
  'inventory_geyser'),
 ('inventory_flower_pot',
  'inventory_sandbag',
  'inventory_anvil',
  'inventory_weight',
  'inventory_safe_box',
  'inventory_piano',
  'inventory_ship'),
 ('inventory_hammer_lv1',
  'inventory_hammer_lv2',
  'inventory_cheesehammer',
 'inventory_oblivion',
 'inventory_hammer_lv5',
  'inventory_hammer_lv6',
  'inventory_hammer_lv7'))
AvPropsNew += (('inventory_magic_lv1',
  'inventory_magic_lv2',
  'inventory_magic_lv3',
  'inventory_magic_lv4',
  'inventory_magic_lv5',
  'inventory_magic_lv6',
  'inventory_magic_lv7'),
 ('inventory_boom_lv1',
  'inventory_boom_lv2',
  'inventory_boom_lv3',
  'inventory_boom_lv4',
  'inventory_boom_lv5',
  'inventory_boom_lv6',
  'inventory_boom_lv7'))
AvPropStrings = TTLocalizer.BattleGlobalAvPropStrings
AvPropStringsSingular = TTLocalizer.BattleGlobalAvPropStringsSingular
AvPropStringsPlural = TTLocalizer.BattleGlobalAvPropStringsPlural
AvPropAccuracy = ((70,
  70,
  70,
  70,
  70,
  70,
  100),
 (0,
  0,
  0,
  0,
  0,
  0,
  0),
 (50,
  50,
  60,
  60,
  70,
  70,
  90),
 (95,
  95,
  95,
  95,
  95,
  95,
  95),
 (75,
  75,
  75,
  75,
  75,
  75,
  75),
 (95,
  95,
  95,
  95,
  95,
  95,
  95),
 (50,
  50,
  50,
  50,
  50,
  50,
  50),
 (75,
  75,
  75,
  75,
 75,
  75,
  75))
AvPropAccuracy += (AvPropAccuracy[HAMMER_TRACK], AvPropAccuracy[HAMMER_TRACK])
AvLureBonusAccuracy = (60,
 60,
 70,
 70,
 80,
 80,
 100)
AvTrackAccStrings = TTLocalizer.BattleGlobalAvTrackAccStrings
AvPropDamage = ((((8, 10), (Levels[0][0], Levels[0][1])),
  ((15, 18), (Levels[0][1], Levels[0][2])),
  ((25, 30), (Levels[0][2], Levels[0][3])),
  ((40, 45), (Levels[0][3], Levels[0][4])),
  ((60, 70), (Levels[0][4], Levels[0][5])),
  ((90, 120), (Levels[0][5], Levels[0][6])),
  ((210, 210), (Levels[0][6], MaxSkill))),
 (((10, 12), (Levels[1][0], Levels[1][1])),
  ((18, 20), (Levels[1][1], Levels[1][2])),
  ((30, 35), (Levels[1][2], Levels[1][3])),
  ((45, 50), (Levels[1][3], Levels[1][4])),
  ((60, 70), (Levels[1][4], Levels[1][5])),
  ((90, 180), (Levels[1][5], Levels[1][6])),
  ((195, 195), (Levels[1][6], MaxSkill))),
 (((0, 0), (0, 0)),
  ((0, 0), (0, 0)),
  ((0, 0), (0, 0)),
  ((0, 0), (0, 0)),
  ((0, 0), (0, 0)),
  ((0, 0), (0, 0)),
  ((0, 0), (0, 0))),
 (((3, 4), (Levels[3][0], Levels[3][1])),
  ((5, 7), (Levels[3][1], Levels[3][2])),
  ((9, 11), (Levels[3][2], Levels[3][3])),
  ((14, 16), (Levels[3][3], Levels[3][4])),
  ((19, 21), (Levels[3][4], Levels[3][5])),
  ((25, 50), (Levels[3][5], Levels[3][6])),
  ((90, 90), (Levels[3][6], MaxSkill))),
 (((4, 6), (Levels[4][0], Levels[4][1])),
  ((8, 10), (Levels[4][1], Levels[4][2])),
  ((14, 17), (Levels[4][2], Levels[4][3])),
  ((24, 27), (Levels[4][3], Levels[4][4])),
  ((36, 40), (Levels[4][4], Levels[4][5])),
  ((48, 100), (Levels[4][5], Levels[4][6])),
  ((120, 120), (Levels[4][6], MaxSkill))),
 (((3, 4), (Levels[5][0], Levels[5][1])),
  ((6, 8), (Levels[5][1], Levels[5][2])),
  ((10, 12), (Levels[5][2], Levels[5][3])),
  ((18, 21), (Levels[5][3], Levels[5][4])),
  ((27, 30), (Levels[5][4], Levels[5][5])),
  ((36, 80), (Levels[5][5], Levels[5][6])),
  ((105, 105), (Levels[5][6], MaxSkill))),
 (((10, 10), (Levels[6][0], Levels[6][1])),
  ((18, 18), (Levels[6][1], Levels[6][2])),
  ((30, 30), (Levels[6][2], Levels[6][3])),
  ((45, 45), (Levels[6][3], Levels[6][4])),
  ((60, 60), (Levels[6][4], Levels[6][5])),
  ((85, 170), (Levels[6][5], Levels[6][6])),
  ((180, 180), (Levels[6][6], MaxSkill))),
 (((6, 9), (Levels[7][0], Levels[7][1])),
  ((12, 15), (Levels[7][1], Levels[7][2])),
  ((21, 26), (Levels[7][2], Levels[7][3])),
  ((36, 41), (Levels[7][3], Levels[7][4])),
  ((54, 60), (Levels[7][4], Levels[7][5])),
  ((72, 150), (Levels[7][5], Levels[7][6])),
  ((180, 180), (Levels[7][6], MaxSkill))))
AvPropDamage += (AvPropDamage[HAMMER_TRACK], AvPropDamage[HAMMER_TRACK])
ATK_SINGLE_TARGET = 0
ATK_GROUP_TARGET = 1
AvPropTargetCat = ((ATK_SINGLE_TARGET,
  ATK_GROUP_TARGET,
  ATK_SINGLE_TARGET,
  ATK_GROUP_TARGET,
  ATK_SINGLE_TARGET,
  ATK_GROUP_TARGET,
  ATK_GROUP_TARGET),
 (ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET),
 (ATK_GROUP_TARGET,
  ATK_GROUP_TARGET,
  ATK_GROUP_TARGET,
  ATK_GROUP_TARGET,
  ATK_GROUP_TARGET,
  ATK_GROUP_TARGET,
  ATK_GROUP_TARGET),
 (ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_SINGLE_TARGET,
  ATK_GROUP_TARGET))
AvPropTarget = (0,
 3,
 0,
 2,
 3,
 3,
 3,
 3)
AvPropTarget += (AvPropTarget[HAMMER_TRACK], AvPropTarget[HAMMER_TRACK])


def isConfiguredGagLevel(track, level):
    try:
        return (int(track), int(level)) in ConfiguredGagLevels
    except Exception:
        return False


def isPlaceholderGag(track, level):
    if isConfiguredGagLevel(track, level):
        return False
    return track >= MIN_TRACK_INDEX and track <= MAX_TRACK_INDEX and level in NEW_GAG_LEVEL_INDEXES


def getResolvedGagTrackLevel(track, level):
    if isPlaceholderGag(track, level):
        return (PLACEHOLDER_GAG_TRACK, PLACEHOLDER_GAG_LEVEL)
    return (track, level)


def gagHealsCaster(track, level):
    """Return whether this Toon-Up gag includes the Toon who used it.

    Stock group Toon-Up gags intentionally leave their user out.  Custom gags
    opt in through the shared gag registry.  Check both the resolved prop and
    the movie behavior so client and AI still agree if one table was populated
    before a registry reload.
    """
    try:
        track = int(track)
        level = int(level)
    except Exception:
        return False
    if track != HEAL_TRACK:
        return False
    try:
        if AvProps[track][level] == 'laughing-gas':
            return True
    except Exception:
        pass
    try:
        levelData = GagBattleRegistry.getTrackLevel('HEAL', level)
        movieData = levelData.get('movie', {}) if isinstance(levelData, dict) else {}
        if not isinstance(movieData, dict):
            return False
        if movieData.get('heals_caster'):
            return True
        return movieData.get('behavior') in ('laughing_gas', 'rainbow_toonup')
    except Exception:
        return False


def getGagMovieBehavior(track, level, default = None):
    try:
        track = int(track)
        level = int(level)
    except Exception:
        return default
    trackNames = ('HEAL', 'TRAP', 'LURE', 'SOUND', 'THROW', 'SQUIRT', 'DROP', 'HAMMER', 'MAGIC', 'BOOM')
    if track < 0 or track >= len(trackNames):
        return default
    try:
        levelData = GagBattleRegistry.getTrackLevel(trackNames[track], level)
        movieData = levelData.get('movie', {}) if isinstance(levelData, dict) else {}
        if isinstance(movieData, dict) and movieData.get('behavior'):
            return movieData.get('behavior')
    except Exception:
        pass
    return default


STAR_WAND_MAGIC_LEVEL = 0
WIZARD_HAT_MAGIC_LEVEL = 1
PROTECTION_SPELL_MAGIC_LEVEL = 2
WITCHES_CAULDRON_MAGIC_LEVEL = 3
MAGIC_LAMP_MAGIC_LEVEL = 4
SHRINK_RAY_MAGIC_LEVEL = 5
MAGIC_MIRROR_MAGIC_LEVEL = 6
MAGICAL_SEAL_MAGIC_LEVEL = 7
GRAND_FINALE_MAGIC_LEVEL = 8

# Magical Seal movie states and per-Cog release flags.  These values are sent
# in the battle movie packet so every client plays the authoritative delayed
# damage result instead of trying to reconstruct it locally.
MAGICAL_SEAL_MOVIE_NONE = 0
MAGICAL_SEAL_MOVIE_ACTIVE = 1
MAGICAL_SEAL_MOVIE_RELEASE = 2
MAGICAL_SEAL_FLAG_DIED = 0x01
MAGICAL_SEAL_FLAG_REVIVED = 0x02

# Magic Lamp wish outcomes.  The AI rolls one of these per cast and ships it to
# the clients in the otherwise-unused hp-bonus field of the attack record.
MAGIC_LAMP_OUTCOME_MISS = 1
MAGIC_LAMP_OUTCOME_HEAL = 2
MAGIC_LAMP_OUTCOME_BEANS = 3
MAGIC_LAMP_OUTCOME_SKIP = 4
MAGIC_LAMP_OUTCOME_REVIVE = 5
MAGIC_LAMP_OUTCOME_ORDER = ('miss', 'heal', 'beans', 'skip', 'revive')
MAGIC_LAMP_OUTCOME_CODES = {
    'miss': MAGIC_LAMP_OUTCOME_MISS,
    'heal': MAGIC_LAMP_OUTCOME_HEAL,
    'beans': MAGIC_LAMP_OUTCOME_BEANS,
    'skip': MAGIC_LAMP_OUTCOME_SKIP,
    'revive': MAGIC_LAMP_OUTCOME_REVIVE,
}
# (fresh unlock table, next-magic-gag-unlocked table); overridable per key from
# the gag registry's wish_odds_fresh / wish_odds_unlocked blocks.
MAGIC_LAMP_ODDS_FRESH = {'miss': 35, 'heal': 25, 'beans': 20, 'skip': 18, 'revive': 2}
MAGIC_LAMP_ODDS_UNLOCKED = {'miss': 17, 'heal': 30, 'beans': 25, 'skip': 20, 'revive': 8}
MAGIC_LAMP_BEAN_AMOUNT = 50


def isStarWandGag(track, level):
    """Return whether this attack is the Cog-hexing Star Wand (Magic level 1).

    The Star Wand is a normal single-target damage gag (unlike the higher Magic
    gags it deals HP), but on a hit it also jinxes the struck Cog so that Cog's
    next attack misses.  Its movie is tagged with the 'star_wand' behavior.
    """
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == STAR_WAND_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'star_wand')
    except Exception:
        return False


def getStarWandJinxAttacks(exp):
    """How many of the hexed Cog's upcoming attacks the Star Wand jinx eats.

    Scales with the caster's Magic experience across the level-1 gag's live XP
    span: a fresh gag jinxes 1 attack, halfway to the next Magic gag it jinxes
    2, and once the level-2 Magic gag is unlocked it jinxes 3.
    """
    try:
        exp = int(exp)
    except Exception:
        exp = 0
    try:
        minExp = Levels[MAGIC_TRACK][STAR_WAND_MAGIC_LEVEL]
        if STAR_WAND_MAGIC_LEVEL + 1 < len(Levels[MAGIC_TRACK]):
            nextExp = Levels[MAGIC_TRACK][STAR_WAND_MAGIC_LEVEL + 1]
        else:
            nextExp = minExp + 1
    except Exception:
        return 1
    if exp >= nextExp:
        return 3
    span = max(1, nextExp - minExp)
    progress = float(exp - minExp) / float(span)
    if progress >= 0.5:
        return 2
    return 1


def isWizardHatGag(track, level):
    """Return whether this attack is the Toon-targeting Wizard's Hat gag."""
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == WIZARD_HAT_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'wizard_hat')
    except Exception:
        return False


def isProtectionSpellGag(track, level):
    """Return whether this attack is the team-buff Protection Spell gag."""
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == PROTECTION_SPELL_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'protection_spell')
    except Exception:
        return False


def isWitchesCauldronGag(track, level):
    """Return whether this attack is the team gag-restock Witches Cauldron."""
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == WITCHES_CAULDRON_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'witches_cauldron')
    except Exception:
        return False


def isMagicLampGag(track, level):
    """Return whether this attack is the wish-granting Magic Lamp gag."""
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == MAGIC_LAMP_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'magic_lamp')
    except Exception:
        return False


def isMagicMirrorGag(track, level):
    """Return whether this attack is the persistent Cog-reflecting mirror."""
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == MAGIC_MIRROR_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'magic_mirror')
    except Exception:
        return False


def isShrinkRayGag(track, level):
    """Return whether this attack is the single-Cog-shrinking Shrink Ray gag.

    Like the Star Wand it is a 0-damage single-Cog-targeted Magic gag (so it uses
    the normal Cog target picker), but on a hit it shrinks the struck Cog --
    reducing its size, attack damage and HP pool for several rounds.  Its movie is
    tagged with the 'shrink_ray' behavior.
    """
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == SHRINK_RAY_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'shrink_ray')
    except Exception:
        return False


def isMagicalSealGag(track, level):
    """Return whether this is the two-round delayed-damage Magical Seal."""
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == MAGICAL_SEAL_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'magical_seal')
    except Exception:
        return False


def isGrandFinaleGag(track, level):
    """Return whether this is the Cog-transforming Grand Finale.

    Grand Finale does not deal conventional HP damage.  Every living Cog in
    the group is transformed for the movie and then removed from the battle,
    including Version 2.0 Cogs that would ordinarily consume a revive.
    """
    try:
        return (int(track) == MAGIC_TRACK and
                int(level) == GRAND_FINALE_MAGIC_LEVEL and
                getGagMovieBehavior(track, level, '') == 'grand_finale')
    except Exception:
        return False


def getMagicalSealBuff(exp):
    """Return ``(rounds, stored_percent)`` for Magical Seal.

    Its mastery span runs from the slot-8 unlock to Grand Finale's slot-9
    unlock.  It interpolates through the requested anchors: 15% when fresh,
    35% halfway through that span, and 50% when Grand Finale unlocks.
    """
    rounds = 2
    percents = (15, 35, 50)
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', MAGICAL_SEAL_MAGIC_LEVEL)
        rounds = max(1, int(levelData.get('seal_rounds', rounds)))
        configured = levelData.get('seal_storage_percent', percents)
        if isinstance(configured, (list, tuple)) and len(configured) == 3:
            percents = tuple(max(0, min(100, int(value))) for value in configured)
    except Exception:
        pass
    try:
        exp = int(exp)
        minExp = int(Levels[MAGIC_TRACK][MAGICAL_SEAL_MAGIC_LEVEL])
        maxExp = max(minExp + 1,
                     int(Levels[MAGIC_TRACK][MAGICAL_SEAL_MAGIC_LEVEL + 1]))
    except Exception:
        return rounds, percents[0]
    halfwayExp = minExp + (maxExp - minExp) / 2.0
    if exp <= minExp:
        percent = percents[0]
    elif exp < halfwayExp:
        progress = float(exp - minExp) / max(1.0, halfwayExp - minExp)
        percent = percents[0] + (percents[1] - percents[0]) * progress
    elif exp < maxExp:
        progress = float(exp - halfwayExp) / max(1.0, maxExp - halfwayExp)
        percent = percents[1] + (percents[2] - percents[1]) * progress
    else:
        percent = percents[2]
    return rounds, max(0, min(100, int(round(percent))))


def gagTargetsToon(track, level):
    """True for non-Toon-Up gags whose selected target is an active Toon.

    These gags are cast on a Toon (or, for team buffs like the Protection Spell
    and Witches Cauldron, on the caster themselves) rather than on a Cog, so the
    battle routes their target index through the active-Toon list.
    """
    return (isWizardHatGag(track, level) or
            isProtectionSpellGag(track, level) or
            isWitchesCauldronGag(track, level) or
            isMagicLampGag(track, level) or
            isMagicMirrorGag(track, level))


def getMagicMirrorBuff(exp):
    """Return (rounds, reflection chance) for the level-7 Magic Mirror.

    The middle tier begins halfway between the mirror's unlock threshold and
    the next Magic gag.  The final tier begins exactly when that next gag is
    unlocked.  Values can be tuned through ``mirror_tiers`` in the gag battle
    registry without changing battle code.
    """
    tiers = ((2, 35), (3, 45), (4, 60))
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', MAGIC_MIRROR_MAGIC_LEVEL)
        configured = levelData.get('mirror_tiers', ()) if isinstance(levelData, dict) else ()
        parsed = []
        for tier in configured:
            if not isinstance(tier, dict):
                continue
            parsed.append((max(1, int(tier.get('rounds', 1))),
                           max(0, min(100, int(tier.get('reflect_chance', 0))))))
        if len(parsed) == 3:
            tiers = tuple(parsed)
    except Exception:
        pass
    try:
        exp = int(exp)
        minExp = Levels[MAGIC_TRACK][MAGIC_MIRROR_MAGIC_LEVEL]
        nextExp = Levels[MAGIC_TRACK][MAGIC_MIRROR_MAGIC_LEVEL + 1]
    except Exception:
        return tiers[0]
    halfwayExp = minExp + max(1, nextExp - minExp) // 2
    if exp >= nextExp:
        return tiers[2]
    if exp >= halfwayExp:
        return tiers[1]
    return tiers[0]


def getWizardHatBuff(exp):
    """Return (rounds, damage percent, accuracy points) for Magic experience.

    The three configured tiers divide this gag's live XP span into thirds, so
    changing its unlock thresholds in the gag registry also moves the tier
    boundaries without another code change.
    """
    tiers = ((3, 10, 5), (5, 18, 8), (7, 25, 12))
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', WIZARD_HAT_MAGIC_LEVEL)
        configured = levelData.get('buff_tiers', ()) if isinstance(levelData, dict) else ()
        parsed = []
        for tier in configured:
            if not isinstance(tier, dict):
                continue
            parsed.append((int(tier.get('rounds', 0)),
                           int(tier.get('damage_bonus', 0)),
                           int(tier.get('accuracy_bonus', 0))))
        if len(parsed) == 3:
            tiers = tuple(parsed)
    except Exception:
        pass
    try:
        exp = int(exp)
    except Exception:
        exp = 0
    minExp = Levels[MAGIC_TRACK][WIZARD_HAT_MAGIC_LEVEL]
    nextExp = Levels[MAGIC_TRACK][WIZARD_HAT_MAGIC_LEVEL + 1]
    span = max(1, nextExp - minExp)
    progress = max(0.0, min(1.0, float(exp - minExp) / float(span)))
    if progress >= 2.0 / 3.0:
        return tiers[2]
    if progress >= 1.0 / 3.0:
        return tiers[1]
    return tiers[0]


def getProtectionSpellBuff(exp):
    """Return (rounds, cog damage reduction percent) for Magic experience.

    Mirrors getWizardHatBuff: the three configured tiers divide this gag's live
    XP span into thirds, so changing its unlock thresholds in the gag registry
    also moves the tier boundaries without another code change.
    """
    tiers = ((1, 20), (2, 25), (3, 30))
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', PROTECTION_SPELL_MAGIC_LEVEL)
        configured = levelData.get('buff_tiers', ()) if isinstance(levelData, dict) else ()
        parsed = []
        for tier in configured:
            if not isinstance(tier, dict):
                continue
            parsed.append((int(tier.get('rounds', 0)),
                           int(tier.get('damage_reduction', 0))))
        if len(parsed) == 3:
            tiers = tuple(parsed)
    except Exception:
        pass
    try:
        exp = int(exp)
    except Exception:
        exp = 0
    minExp = Levels[MAGIC_TRACK][PROTECTION_SPELL_MAGIC_LEVEL]
    nextExp = Levels[MAGIC_TRACK][PROTECTION_SPELL_MAGIC_LEVEL + 1]
    span = max(1, nextExp - minExp)
    progress = max(0.0, min(1.0, float(exp - minExp) / float(span)))
    if progress >= 2.0 / 3.0:
        return tiers[2]
    if progress >= 1.0 / 3.0:
        return tiers[1]
    return tiers[0]


def getShrinkRayTiers():
    """The three Shrink Ray tiers as ((rounds, reductionPct, sizePct) x3).

    Read from the gag registry's debuff_tiers block when present, else the
    built-in defaults.  reductionPct is the percent cut applied to the struck
    Cog's HP pool and attack damage; sizePct is the Cog's on-screen scale as a
    percent of normal.
    """
    tiers = ((2, 25, 55), (4, 33, 45), (6, 50, 35))
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', SHRINK_RAY_MAGIC_LEVEL)
        configured = levelData.get('debuff_tiers', ()) if isinstance(levelData, dict) else ()
        parsed = []
        for tier in configured:
            if not isinstance(tier, dict):
                continue
            parsed.append((int(tier.get('rounds', 0)),
                           int(tier.get('reduction', 0)),
                           int(tier.get('size', 100))))
        if len(parsed) == 3:
            tiers = tuple(parsed)
    except Exception:
        pass
    return tiers


def getShrinkRayDebuff(exp):
    """Return (tierIndex, rounds, reductionPct, sizePct) for the Shrink Ray.

    Like getProtectionSpellBuff the three tiers divide this gag's live XP span
    into thirds, so retuning its unlock thresholds in the gag registry moves the
    tier boundaries for free.  tierIndex (1..3) is shipped to the clients so their
    movie can expand the tier via getShrinkRayTierByIndex.  Tier 1 (just unlocked)
    = 2 rounds, -25% HP/atk, shrink to 55% size.
    """
    tiers = getShrinkRayTiers()
    try:
        exp = int(exp)
    except Exception:
        exp = 0
    minExp = Levels[MAGIC_TRACK][SHRINK_RAY_MAGIC_LEVEL]
    if SHRINK_RAY_MAGIC_LEVEL + 1 < len(Levels[MAGIC_TRACK]):
        nextExp = Levels[MAGIC_TRACK][SHRINK_RAY_MAGIC_LEVEL + 1]
    else:
        nextExp = minExp + 1
    span = max(1, nextExp - minExp)
    progress = max(0.0, min(1.0, float(exp - minExp) / float(span)))
    if progress >= 2.0 / 3.0:
        index = 3
    elif progress >= 1.0 / 3.0:
        index = 2
    else:
        index = 1
    rounds, reduction, sizePct = tiers[index - 1]
    return (index, rounds, reduction, sizePct)


def getShrinkRayTierByIndex(index):
    """Client-side expansion of a Shrink Ray tier index (1..3) shipped by the AI.

    Returns (rounds, reductionPct, sizePct); clamps out-of-range indexes.
    """
    tiers = getShrinkRayTiers()
    try:
        index = int(index)
    except Exception:
        index = 1
    index = max(1, min(3, index))
    return tiers[index - 1]


def getWitchesCauldronRestock(exp):
    """Return (numTracks, numGags) the Witches Cauldron refills for Magic exp.

    Like getWizardHatBuff / getProtectionSpellBuff the three tiers divide this
    gag's live XP span into thirds, so retuning its unlock thresholds in the gag
    registry moves the tier boundaries for free.  Tier 1 (just unlocked) refills
    5 gags from 1 track, as designed.
    """
    tiers = ((1, 5), (2, 7), (3, 10))
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', WITCHES_CAULDRON_MAGIC_LEVEL)
        configured = levelData.get('restock_tiers', ()) if isinstance(levelData, dict) else ()
        parsed = []
        for tier in configured:
            if not isinstance(tier, dict):
                continue
            parsed.append((max(1, int(tier.get('tracks', 1))),
                           max(0, int(tier.get('gags', 0)))))
        if len(parsed) == 3:
            tiers = tuple(parsed)
    except Exception:
        pass
    try:
        exp = int(exp)
    except Exception:
        exp = 0
    minExp = Levels[MAGIC_TRACK][WITCHES_CAULDRON_MAGIC_LEVEL]
    if WITCHES_CAULDRON_MAGIC_LEVEL + 1 < len(Levels[MAGIC_TRACK]):
        nextExp = Levels[MAGIC_TRACK][WITCHES_CAULDRON_MAGIC_LEVEL + 1]
    else:
        nextExp = minExp + 1
    span = max(1, nextExp - minExp)
    progress = max(0.0, min(1.0, float(exp - minExp) / float(span)))
    if progress >= 2.0 / 3.0:
        return tiers[2]
    if progress >= 1.0 / 3.0:
        return tiers[1]
    return tiers[0]


def _magicLampOddsTable(levelData, key, default):
    table = dict(default)
    try:
        configured = levelData.get(key) if isinstance(levelData, dict) else None
        if isinstance(configured, dict):
            for outcome in MAGIC_LAMP_OUTCOME_ORDER:
                if outcome in configured:
                    table[outcome] = max(0, int(configured[outcome]))
    except Exception:
        pass
    return table


def getMagicLampOdds(exp):
    """Return {outcome name: percent} for the caster's Magic experience.

    The odds slide linearly from the fresh-unlock table to the unlocked table as
    the caster's Magic exp travels this gag's live XP span (unlock exp of the
    lamp -> unlock exp of the next Magic gag), then lock at the unlocked table.
    Both tables are registry-tunable and the result is normalized to sum 100
    (any rounding remainder lands on the miss slot).
    """
    try:
        exp = int(exp)
    except Exception:
        exp = 0
    levelData = {}
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', MAGIC_LAMP_MAGIC_LEVEL)
    except Exception:
        pass
    fresh = _magicLampOddsTable(levelData, 'wish_odds_fresh', MAGIC_LAMP_ODDS_FRESH)
    unlocked = _magicLampOddsTable(levelData, 'wish_odds_unlocked', MAGIC_LAMP_ODDS_UNLOCKED)
    try:
        minExp = Levels[MAGIC_TRACK][MAGIC_LAMP_MAGIC_LEVEL]
        if MAGIC_LAMP_MAGIC_LEVEL + 1 < len(Levels[MAGIC_TRACK]):
            nextExp = Levels[MAGIC_TRACK][MAGIC_LAMP_MAGIC_LEVEL + 1]
        else:
            nextExp = minExp + 1
    except Exception:
        return dict(fresh)
    span = max(1, nextExp - minExp)
    progress = max(0.0, min(1.0, float(exp - minExp) / float(span)))
    odds = {}
    for outcome in MAGIC_LAMP_OUTCOME_ORDER:
        blended = float(fresh[outcome]) + (float(unlocked[outcome]) - float(fresh[outcome])) * progress
        odds[outcome] = max(0, int(round(blended)))
    # Normalize rounding drift onto the miss slot so the roll always covers
    # exactly 0-99.
    total = sum(odds.values())
    odds['miss'] = max(0, odds['miss'] + (100 - total))
    return odds


def getMagicLampHeal(maxHp):
    """Laff restored to every battling Toon by the healing wish (1/3 max)."""
    try:
        return max(1, int(maxHp) // 3)
    except Exception:
        return 1


def getMagicLampReviveHp(maxHp):
    """Laff a Toon comes back with when the revive wish saves them (1/3 max)."""
    try:
        return max(1, int(maxHp) // 3)
    except Exception:
        return 1


def getMagicLampBeanAmount():
    """Jellybeans every battling Toon receives from the jellybean wish."""
    try:
        levelData = GagBattleRegistry.getTrackLevel('MAGIC', MAGIC_LAMP_MAGIC_LEVEL)
        amount = int(levelData.get('bean_amount', MAGIC_LAMP_BEAN_AMOUNT))
        if amount > 0:
            return amount
    except Exception:
        pass
    return MAGIC_LAMP_BEAN_AMOUNT


def rollMagicLampOutcome(exp, rng=None):
    """Roll one wish outcome code for a lamp cast (AI-side authoritative)."""
    odds = getMagicLampOdds(exp)
    roller = rng if rng is not None else random
    roll = roller.randint(0, 99)
    threshold = 0
    for outcome in MAGIC_LAMP_OUTCOME_ORDER:
        threshold += odds[outcome]
        if roll < threshold:
            return MAGIC_LAMP_OUTCOME_CODES[outcome]
    return MAGIC_LAMP_OUTCOME_MISS


def witchesCauldronTrackLevels(track):
    """Regular, real (non-placeholder) gag levels a track can be restocked with.

    This is a structural list (which levels exist as gags) independent of any
    Toon's unlock progress; the global cauldron roll draws from it and each Toon
    rerolls to a level they actually have when the gag is applied.
    """
    levels = []
    try:
        track = int(track)
    except Exception:
        return levels
    for level in range(0, LAST_REGULAR_GAG_LEVEL + 1):
        if not isPlaceholderGag(track, level):
            levels.append(level)
    return levels


def _witchesCauldronToonHasTrack(toon, track):
    try:
        return bool(toon.hasTrackAccess(track))
    except Exception:
        return False


def witchesCauldronToonTracks(toon):
    """Tracks a single Toon can use that the cauldron is able to restock."""
    tracks = []
    for track in range(NUM_GAG_TRACKS):
        if witchesCauldronTrackLevels(track) and _witchesCauldronToonHasTrack(toon, track):
            tracks.append(track)
    return tracks


def witchesCauldronAvailableTracks(toons):
    """Restock pool = tracks EVERY active Toon can use (the intersection).

    Picking from the intersection guarantees a chosen track is valid for all
    Toons, so only individual gag levels are ever rerolled per Toon.
    """
    tracks = []
    toons = [toon for toon in toons if toon is not None]
    for track in range(NUM_GAG_TRACKS):
        if not witchesCauldronTrackLevels(track):
            continue
        if toons and all(_witchesCauldronToonHasTrack(toon, track) for toon in toons):
            tracks.append(track)
    return tracks


def rollWitchesCauldronGags(seed, casterExp, toons, caster):
    """Deterministically roll the global set of gags the cauldron spits out.

    Both the AI (authoritative restock) and every client's movie (the visual
    shower) call this with the same seed and Toon data so they agree on which
    gag icons appear.  Levels are drawn from the active Toons' shared unlocks,
    never from every level that merely exists in the track.  Returns a list of
    (track, level) of length numGags.
    """
    numTracks, numGags = getWitchesCauldronRestock(casterExp)
    toons = [toon for toon in toons if toon is not None]
    available = witchesCauldronAvailableTracks(toons)
    levelPools = {}
    for track in available:
        shared = None
        for toon in toons:
            unlocked = set(witchesCauldronToonUnlockedLevels(toon, track))
            shared = unlocked if shared is None else shared.intersection(unlocked)
        levels = sorted(shared or ())
        if levels:
            levelPools[track] = levels
    available = [track for track in available if track in levelPools]
    if not available and caster is not None:
        # No track is shared by everyone (rare, early game): fall back to the
        # caster's own tracks so the cast still does something.
        for track in witchesCauldronToonTracks(caster):
            levels = witchesCauldronToonUnlockedLevels(caster, track)
            if levels:
                available.append(track)
                levelPools[track] = levels
    if not available or numGags <= 0:
        return []
    rng = random.Random(seed)
    count = max(1, min(int(numTracks), len(available)))
    chosenTracks = rng.sample(list(available), count)
    result = []
    for _ in range(int(numGags)):
        track = rng.choice(chosenTracks)
        levels = levelPools[track]
        if not levels:
            continue
        result.append((track, rng.choice(levels)))
    return result


def witchesCauldronToonUnlockedLevels(toon, track):
    """Non-placeholder regular levels in a track this Toon has actually unlocked."""
    levels = []
    try:
        expLevel = toon.experience.getExpLevel(track)
    except Exception:
        return levels
    for level in witchesCauldronTrackLevels(track):
        if level <= expLevel:
            levels.append(level)
    return levels


def getSourceGagLevel(level):
    sourceLevel = level
    for insertIndex in NEW_GAG_LEVEL_INDEXES:
        if level > insertIndex:
            sourceLevel -= 1
    return sourceLevel


def getExpandedGagLevel(sourceLevel):
    # NPC/SOS definitions are stored with the original vanilla gag level
    # numbers.  Custom inserted gag slots shift those levels in the expanded
    # tables, so translate source levels before battle math/movie playback uses
    # them.
    expandedLevel = sourceLevel
    for insertIndex in NEW_GAG_LEVEL_INDEXES:
        if expandedLevel >= insertIndex:
            expandedLevel += 1
    return expandedLevel


def _getInsertedThreshold(oldLevels, finalLevel):
    sourceLevel = getSourceGagLevel(finalLevel)
    return int((oldLevels[sourceLevel - 1] + oldLevels[sourceLevel]) / 2)


def _expandLevelThresholds(oldLevels):
    newLevels = []
    for level in range(MAX_LEVEL_INDEX + 1):
        if level in NEW_GAG_LEVEL_INDEXES:
            newLevels.append(_getInsertedThreshold(oldLevels, level))
        else:
            newLevels.append(oldLevels[getSourceGagLevel(level)])
    return newLevels


def _expandLevelTuple(oldValues, placeholderValue = None):
    newValues = []
    for level in range(MAX_LEVEL_INDEX + 1):
        if level in NEW_GAG_LEVEL_INDEXES and placeholderValue is not None:
            newValues.append(placeholderValue)
        else:
            newValues.append(oldValues[getSourceGagLevel(level)])
    return tuple(newValues)


def _expandTrackTuples(oldRows, placeholderValue = None):
    return tuple([_expandLevelTuple(row, placeholderValue) for row in oldRows])


def _expandCarryLimits(oldLimits):
    newLimits = []
    for expLevel in range(MAX_LEVEL_INDEX + 1):
        oldExpLevel = getSourceGagLevel(expLevel)
        newLimits.append(_expandLevelTuple(oldLimits[oldExpLevel]))
    return tuple(newLimits)


def _expandDamageRows(oldDamageRows):
    placeholderDamage = oldDamageRows[THROW_TRACK][PLACEHOLDER_GAG_LEVEL][0]
    newRows = []
    for track in range(len(oldDamageRows)):
        row = []
        for level in range(MAX_LEVEL_INDEX + 1):
            if isPlaceholderGag(track, level):
                damageRange = placeholderDamage
            else:
                damageRange = oldDamageRows[track][getSourceGagLevel(level)][0]
            if level < MAX_LEVEL_INDEX:
                expRange = (Levels[track][level], Levels[track][level + 1])
            else:
                expRange = (Levels[track][level], MaxSkill)
            row.append((damageRange, expRange))
        newRows.append(tuple(row))
    return tuple(newRows)


def _expandTargetCategories(oldCategories):
    return tuple([_expandLevelTuple(row, ATK_SINGLE_TARGET) for row in oldCategories])


def _expandGagTablesForNineLevels():
    global Levels
    global UnpaidMaxSkills
    global CarryLimits
    global pieNames
    global hammerNames
    global AvProps
    global AvPropsNew
    global AvPropAccuracy
    global AvLureBonusAccuracy
    global AvPropDamage
    global AvPropTargetCat
    Levels = [_expandLevelThresholds(row) for row in Levels]
    UnpaidMaxSkills = [Levels[0][1] - 1,
     Levels[1][1] - 1,
     Levels[2][1] - 1,
     Levels[3][1] - 1,
     Levels[4][4] - 1,
     Levels[5][4] - 1,
     Levels[6][1] - 1,
     Levels[7][4] - 1,
     Levels[8][4] - 1,
     Levels[9][4] - 1]
    CarryLimits = tuple([_expandCarryLimits(trackLimits) for trackLimits in CarryLimits])
    pieNames = list(_expandLevelTuple(pieNames, pieNames[PLACEHOLDER_GAG_LEVEL]))
    hammerNames = list(_expandLevelTuple(hammerNames, hammerNames[PLACEHOLDER_GAG_LEVEL]))
    AvProps = _expandTrackTuples(AvProps, AvProps[THROW_TRACK][PLACEHOLDER_GAG_LEVEL])
    AvPropsNew = _expandTrackTuples(AvPropsNew, AvPropsNew[THROW_TRACK][PLACEHOLDER_GAG_LEVEL])
    AvPropAccuracy = _expandTrackTuples(AvPropAccuracy, AvPropAccuracy[THROW_TRACK][PLACEHOLDER_GAG_LEVEL])
    AvLureBonusAccuracy = _expandLevelTuple(AvLureBonusAccuracy)
    AvPropDamage = _expandDamageRows(AvPropDamage)
    AvPropTargetCat = _expandTargetCategories(AvPropTargetCat)


_expandGagTablesForNineLevels()

GagBattleTrackConstants = {
    'HEAL': HEAL_TRACK,
    'TRAP': TRAP_TRACK,
    'LURE': LURE_TRACK,
    'SOUND': SOUND_TRACK,
    'THROW': THROW_TRACK,
    'SQUIRT': SQUIRT_TRACK,
    'DROP': DROP_TRACK,
    'HAMMER': HAMMER_TRACK,
    'MAGIC': MAGIC_TRACK,
    'BOOM': BOOM_TRACK,
}
try:
    from . import GagBattleRegistry
    GagBattleRegistry.applyRegistryToGlobals(globals(), GagBattleTrackConstants)
except Exception as error:
    print('ToontownBattleGlobals: could not apply gag battle registry: %s' % error)

def getGagMaxTargets(track, level, default = None):
    try:
        return GagMaxTargets.get((int(track), int(level)), default)
    except Exception:
        return default


def getGagBattleMetadata(track, key = None, default = None):
    metadata = GagBattleMetadata.get(track, {})
    if not metadata and track >= 0 and track <= MAX_TRACK_INDEX:
        trackNames = ('HEAL', 'TRAP', 'LURE', 'SOUND', 'THROW', 'SQUIRT', 'DROP', 'HAMMER', 'MAGIC', 'BOOM')
        if track < len(trackNames):
            metadata = GagBattleMetadata.get(trackNames[track], {})
    if key is None:
        return metadata if isinstance(metadata, dict) else {}
    if isinstance(metadata, dict) and key in metadata:
        return metadata.get(key)
    return default


def gagUsesLureKnockbackBonus(track):
    value = getGagBattleMetadata(track, 'uses_lure_knockback_bonus', None)
    if value is not None:
        return bool(value)
    return track in (THROW_TRACK, SQUIRT_TRACK, HAMMER_TRACK, MAGIC_TRACK, BOOM_TRACK)


def gagClearsLure(track):
    value = getGagBattleMetadata(track, 'clears_lure', None)
    if value is not None:
        return bool(value)
    return track in (THROW_TRACK, SQUIRT_TRACK, SOUND_TRACK, HAMMER_TRACK, MAGIC_TRACK, BOOM_TRACK)


def getLureKnockbackBonus(level):
    try:
        level = max(0, min(int(level), len(LureKnockbackBonuses) - 1))
        return max(0, int(LureKnockbackBonuses[level]))
    except Exception:
        return 50


def getGagMissDamageRatio(track):
    value = getGagBattleMetadata(track, 'miss_damage_ratio', None)
    if value is None:
        return 0.35 if track == HAMMER_TRACK else 0.0
    try:
        return max(0.0, float(value))
    except Exception:
        return 0.0


def getGagLuredHealRatio(track):
    value = getGagBattleMetadata(track, 'lured_heal_ratio', None)
    if value is None:
        return 0.25 if track == HAMMER_TRACK else 0.0
    try:
        return max(0.0, float(value))
    except Exception:
        return 0.0


def getGagLuredBackfireRatio(track):
    value = getGagBattleMetadata(track, 'lured_backfire_ratio', None)
    if value is None:
        return 0.15 if track == BOOM_TRACK else 0.0
    try:
        return max(0.0, float(value))
    except Exception:
        return 0.0


# Counterfeit Promotion: the LURE track's inserted "level 4" gag (index 3).
# It demotes the lured Cog by 1-3 levels based on the thrower's lure exp.
PROMOTION_LETTER_LURE_LEVEL = 3
# Flunky Lure replaces the second inserted LURE placeholder (expanded index 5).
FLUNKY_LURE_LEVEL = 5


def getPromotionLetterDemotion(exp):
    """How many levels a Counterfeit Promotion demotes at the given lure exp.

    Tiers derive from the live gag thresholds so rebalancing the registry
    rebalances the demotion breakpoints too: fresh gag = 1, halfway to the
    next lure gag = 2, next gag unlocked = 3.  Both the AI (authoritative)
    and the client movie (display) use this same function.
    """
    try:
        exp = int(exp)
    except Exception:
        return 1
    unlockSkill = Levels[LURE_TRACK][PROMOTION_LETTER_LURE_LEVEL]
    nextSkill = Levels[LURE_TRACK][PROMOTION_LETTER_LURE_LEVEL + 1]
    halfwaySkill = int((unlockSkill + nextSkill) / 2)
    if exp >= nextSkill:
        return 3
    if exp >= halfwaySkill:
        return 2
    return 1


def getAvPropAccuracy(track, level):
    track, level = getResolvedGagTrackLevel(track, level)
    return AvPropAccuracy[track][level]


def getAvPropDamage(attackTrack, attackLevel, exp, organicBonus = False, propBonus = False, propAndOrganicBonusStack = False):
    attackTrack, attackLevel = getResolvedGagTrackLevel(attackTrack, attackLevel)
    minD = AvPropDamage[attackTrack][attackLevel][0][0]
    maxD = AvPropDamage[attackTrack][attackLevel][0][1]
    minE = AvPropDamage[attackTrack][attackLevel][1][0]
    maxE = AvPropDamage[attackTrack][attackLevel][1][1]
    expVal = min(exp, maxE)
    expPerHp = float(maxE - minE + 1) / float(maxD - minD + 1)
    damage = math.floor((expVal - minE) / expPerHp) + minD
    if damage <= 0:
        damage = minD
    if propAndOrganicBonusStack:
        originalDamage = damage
        if organicBonus:
            damage += getDamageBonus(originalDamage)
        if propBonus:
            damage += getDamageBonus(originalDamage)
    elif organicBonus or propBonus:
        damage += getDamageBonus(damage)
    return damage


def getDamageBonus(normal):
    bonus = int(normal * 0.1)
    if bonus < 1 and normal > 0:
        bonus = 1
    return bonus


def isGroup(track, level):
    return AvPropTargetCat[AvPropTarget[track]][level]


def getCreditMultiplier(floorIndex):
    return 1 + floorIndex * 0.5


def getFactoryCreditMultiplier(factoryId):
    return 2.0


def getFactoryMeritMultiplier(factoryId):
    return 4.0


def getMintCreditMultiplier(mintId):
    return {CashbotMintIntA: 2.0,
     CashbotMintIntB: 2.5,
     CashbotMintIntC: 3.0}.get(mintId, 1.0)


def getStageCreditMultiplier(floor):
    return getCreditMultiplier(floor)


def getCountryClubCreditMultiplier(countryClubId):
    return {BossbotCountryClubIntA: 2.0,
     BossbotCountryClubIntB: 2.5,
     BossbotCountryClubIntC: 3.0}.get(countryClubId, 1.0)


def getBossBattleCreditMultiplier(battleNumber):
    return 1 + battleNumber


def getInvasionMultiplier():
    return 2.0


def getMoreXpHolidayMultiplier():
    return 2.0


def encodeUber(trackList):
    bitField = 0
    for trackIndex in range(len(trackList)):
        if trackList[trackIndex] > 0:
            bitField += pow(2, trackIndex)

    return bitField


def decodeUber(flagMask):
    if flagMask == 0:
        return []
    maxPower = 16
    workNumber = flagMask
    workPower = maxPower
    trackList = []
    while workPower >= 0:
        if workNumber >= pow(2, workPower):
            workNumber -= pow(2, workPower)
            trackList.insert(0, 1)
        else:
            trackList.insert(0, 0)
        workPower -= 1

    endList = len(trackList)
    foundOne = 0
    while not foundOne:
        if trackList[endList - 1] == 0:
            trackList.pop(endList - 1)
            endList -= 1
        else:
            foundOne = 1

    return trackList


def getUberFlag(flagMask, index):
    decode = decodeUber(flagMask)
    if index >= len(decode):
        return 0
    else:
        return decode[index]


def getUberFlagSafe(flagMask, index):
    if flagMask == 'unknown' or flagMask < 0:
        return -1
    else:
        return getUberFlag(flagMask, index)
