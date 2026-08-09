from panda3d.core import *
from toontown.coghq import DistributedHealBarrelAI
from toontown.coghq import DistributedGagBarrelAI
PieToonup = 1
PieToonupNerfed = 2
PieDamageMult = 1.0
PieDamageMultNerfed = 2.0
AttackMult = 1.0
AttackMultNerfed = 0.5
HitCountDamage = 35
HitCountDamageNerfed = 50
# If the VP goes this many seconds without being stunned or hit, he slowly
# crawls back toward his starting position (bossDamage recovers over time).
BossCrawlBackDelay = 35
# Boss-damage points recovered per minute while idling (higher = faster return).
BossCrawlBackRate = 60
BarrelDefs = {8000: {'type': DistributedHealBarrelAI.DistributedHealBarrelAI,
        'pos': Point3(15, 23, 0),
        'hpr': Vec3(-45, 0, 0),
        'rewardPerGrab': 50,
        'rewardPerGrabMax': 0},
 8001: {'type': DistributedGagBarrelAI.DistributedGagBarrelAI,
        'pos': Point3(15, -23, 0),
        'hpr': Vec3(-135, 0, 0),
        'gagLevel': 3,
        'gagLevelMax': 0,
        'gagTrack': 3,
        'rewardPerGrab': 10,
        'rewardPerGrabMax': 0},
 8002: {'type': DistributedGagBarrelAI.DistributedGagBarrelAI,
        'pos': Point3(21, 20, 0),
        'hpr': Vec3(-45, 0, 0),
        'gagLevel': 3,
        'gagLevelMax': 0,
        'gagTrack': 4,
        'rewardPerGrab': 10,
        'rewardPerGrabMax': 0},
 8003: {'type': DistributedGagBarrelAI.DistributedGagBarrelAI,
        'pos': Point3(21, -20, 0),
        'hpr': Vec3(-135, 0, 0),
        'gagLevel': 3,
        'gagLevelMax': 0,
        'gagTrack': 5,
        'rewardPerGrab': 10,
        'rewardPerGrabMax': 0}}

def setBarrelAttr(barrel, entId):
    for defAttr, defValue in BarrelDefs[entId].items():
        setattr(barrel, defAttr, defValue)


BarrelsStartPos = (0, -36, -8)
BarrelsFinalPos = (0, -36, 0)

# --- Barrel-throwing side cogs (BattleThree side hazard) -------------------
# The un-used laugh-barrel prop the side cogs hurl at toons.
BarrelCogModel = 'phase_5/models/cogdominium/tt_m_ara_cbr_laughBarrel'
# One landing slot per possible toon (max 8). Each entry is
# (landingPos, flyInStartPos). The VP's two side decks are at z=18; the old
# x=+/-24, z=4 points were inside the central pit walls instead of on them.
BarrelCogSlots = (((-65, -25, 18), (-105, -25, 36)),
                  ((65, -25, 18), (105, -25, 36)),
                  ((-68, -5, 18), (-108, -5, 36)),
                  ((68, -5, 18), (108, -5, 36)),
                  ((-65, 12, 18), (-105, 12, 36)),
                  ((65, 12, 18), (105, 12, 36)),
                  ((-55, 24, 18), (-95, 24, 36)),
                  ((55, 24, 18), (95, 24, 36)))
# Point each cog turns to face when it lands (looks in toward the arena floor).
BarrelCogFacePos = (0, -20, 0)
# Seconds a cog waits between barrel tosses (randomized in this range).
BarrelCogTossMin = 12
BarrelCogTossMax = 18
# Seconds the barrel remains airborne after the Cog releases it. The wind-up
# also shows the target shadow, giving the Toon additional warning.
BarrelReactTime = 2.5
# The standard Toon drop-shadow model uses scale 0.4. Keep this warning just
# larger than that for the whole fall, then grow it subtly as impact nears.
BarrelShadowStartScale = 0.46
BarrelShadowScale = 0.5
# The stock throw-object motion releases its prop about two thirds of the way
# through. The animation is speed-adjusted to preserve BarrelReactTime.
BarrelCogTossReleaseFraction = 0.67
# A toon within this many feet of the impact point when the barrel lands is hit.
BarrelHitRadius = 6.0
# Damage + knockdown dealt by a barrel that connects.
BarrelDamage = 15
# Server-side cooldown (seconds) between pie hits that a cog will count.
BarrelCogHitCooldown = 0.4
# Delay before a destroyed side cog flies back in (still capped 1-per-toon).
BarrelCogRespawnDelay = 12


def getBarrelCogMaxHits(level):
    # Low tier (levels 1-3) take 1 hit, mid tier (4-5) take 2, high tier (6-8)
    # take 3 hits to destroy.
    if level <= 3:
        return 1
    elif level <= 5:
        return 2
    return 3
