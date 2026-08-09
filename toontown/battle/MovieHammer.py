from panda3d.core import *
from direct.interval.IntervalGlobal import *
from .BattleBase import *
from .BattleProps import *
from .BattleSounds import *
from toontown.toon.ToonDNA import *
from toontown.suit.SuitDNA import *
from direct.directnotify import DirectNotifyGlobal
import functools
import math
import os
from . import MovieCamera
from . import MovieUtil
from .MovieUtil import calcAvgSuitPos

notify = DirectNotifyGlobal.directNotify.newCategory('MovieHammer')

hitSoundFiles = ('AA_tart_only.ogg', 'AA_slice_only.ogg', 'AA_slice_only.ogg', 'AA_slice_only.ogg', 'AA_slice_only.ogg', 'AA_wholepie_only.ogg', 'AA_wholepie_only.ogg')
toySqueakHammerLevel = 0
woodenMalletLevel = 1
cheeseHammerLevel = 2
sledgeHammerLevel = 3
toySqueakHammerSqueakSoundFile = 'hammer_squeak.ogg'
woodenMalletPulloutSoundFile = 'HG_wooden_mallet_pullout.ogg'
woodenMalletBonkSoundFile = 'hammer_bonk.ogg'
sledgeHammerHitSoundFile = 'HG_sledge_hit.ogg'
toySqueakHammerImpactSoundLeadFrames = 3
ratioMissToHit = 1.5
tHammerShrink = 0.7
hammerPropScaleInDuration = 0.25
hammerPropScaleOutDuration = 0.2
hammerFlyTaskName = 'MovieHammer-hammerFly'

# Hammer is a melee gag.  Character creation is locked to Large-body/Large-leg
# Toons, so there is exactly one custom animation per split part.  The Toon runs
# up to the Cog and then plays a single "use_hammer" animation that contains
# both the pullout and the smash.
#
# Split-part BAMs live under resources/phase_5/models/char but are referenced
# model-path-relative (do NOT put "resources/" in these paths):
#   large_body_use_hammer.bam / large_legs_use_hammer.bam / large_head_use_hammer.bam
# The addon's new export naming (body_use_hammer.bam, legs_use_hammer.bam,
# head_use_hammer.bam) is accepted too, so future re-exports keep working.
hammerAnimFps = 24.0
hammerUseAnim = 'hammer-use'
hammerUseStartFrame = 0
hammerUseEndFrame = 154
hammerCharAnimDir = 'phase_5/models/char'
hammerCharAnimDirs = ('phase_5/models/char', 'phase_3.5/models/char')
hammerUseAnimPaths = {
    'legs': (
        'phase_5/models/char/large_legs_use_hammer.bam',
        'phase_5/models/char/legs_use_hammer.bam'),
    'torso': (
        'phase_5/models/char/large_body_use_hammer.bam',
        'phase_5/models/char/body_use_hammer.bam'),
    'head': (
        'phase_5/models/char/large_head_use_hammer.bam',
        'phase_5/models/char/head_use_hammer.bam')
}
# The custom exports are authored for the 1000 LOD only; loading lower LODs just
# produces noisy bind warnings and can yield bogus interval durations.
hammerPartLods = {
    'legs': ('1000',),
    'torso': ('1000',),
    'head': ('1000',)
}
# Keep hammer motion driven by the torso skeleton with the legs as a companion
# track.  The standalone head export is a species-baked marker and layering it on
# arbitrary Toon heads collapses/offsets the head, so the head follows the
# torso's neck/head joints instead of being animated separately.
hammerSplitCompanionParts = ('legs',)

# Authored cues within the 0-154 use_hammer animation.  The damage timestamp is
# shared by the Cog reaction, health update, damage text, and impact sounds.
hammerPulloutFrame = 6
hammerDamageFrame = 91
tHammerPropAppears = hammerPulloutFrame / hammerAnimFps
tHammerDamage = hammerDamageFrame / hammerAnimFps
toySqueakHammerImpactSoundLeadTime = toySqueakHammerImpactSoundLeadFrames / hammerAnimFps

hammerMinGoodDuration = 0.05
hammerFallbackDuration = 1.0
hammerMissingUseDuration = tHammerDamage + 0.25
hammerFallbackDamageTime = 0.5
hammerAnimLoadCacheAttr = '_hammerUseAnimsLoaded'
hammerCameraPulloutDurationKey = '_hammerPulloutDuration'

# Melee approach timing.
tHammerRunToSuit = 1.0
tHammerRunBack = 1.0
tHammerReturnDelay = 0.25
# How far in front of the Cog the Toon stops before swinging.  Larger = the
# Toon keeps more distance (it was stopping too close at 3.2).
hammerSuitDistance = 5.5

# Building Buster is authored as a 65-frame, 30 FPS Actor.  Its hammer face is
# on local -X, so a -90 heading offset points that end at the Cog line.
buildingBusterPropName = 'buildingbuster'
buildingBusterActorName = 'building-buster'
buildingBusterAnimFps = 30.0
buildingBusterStartFrame = 0
buildingBusterEndFrame = 64
buildingBusterDamageFrame = 63
buildingBusterHeadingOffset = -90.0
buildingBusterRunToControls = 0.8
buildingBusterRunBack = 0.8
buildingBusterScaleIn = 0.25
buildingBusterScaleOut = 0.25
buildingBusterControlsOffset = 8.0
buildingBusterLeverFallbackDuration = 1.0
buildingBusterBattleScale = 0.38
buildingBusterControlsScale = 0.7
buildingBusterTowardSuitsOffset = 1.75
buildingBusterStickLookAtPoint = Point3(0.3, 0, 0.1)
buildingBusterStickLookAtUp = Vec3(0, -1, 0)


def addHit(dict, suitId, hitCount):
    if suitId in dict:
        dict[suitId] += hitCount
    else:
        dict[suitId] = hitCount


def doHammers(hammers):
    if len(hammers) == 0:
        return (None, None)
    suitHammersDict = {}
    for hammer in hammers:
        if attackAffectsGroup(hammer['track'], hammer['level']):
            pass
        else:
            suitId = hammer['target']['suit'].doId
            if suitId in suitHammersDict:
                suitHammersDict[suitId].append(hammer)
            else:
                suitHammersDict[suitId] = [hammer]

    suitHammers = list(suitHammersDict.values())

    def compFunc(a, b):
        if len(a) > len(b):
            return 1
        elif len(a) < len(b):
            return -1
        return 0

    suitHammers.sort(key=functools.cmp_to_key(compFunc))
    totalHitDict = {}
    singleHitDict = {}
    groupHitDict = {}
    for hammer in hammers:
        if attackAffectsGroup(hammer['track'], hammer['level']):
            for i in range(len(hammer['target'])):
                target = hammer['target'][i]
                suitId = target['suit'].doId
                if target['hp'] > 0:
                    addHit(groupHitDict, suitId, 1)
                    addHit(totalHitDict, suitId, 1)
                else:
                    addHit(groupHitDict, suitId, 0)
                    addHit(totalHitDict, suitId, 0)
        else:
            suitId = hammer['target']['suit'].doId
            if hammer['target']['hp'] > 0:
                addHit(singleHitDict, suitId, 1)
                addHit(totalHitDict, suitId, 1)
            else:
                addHit(singleHitDict, suitId, 0)
                addHit(totalHitDict, suitId, 0)

    notify.debug('singleHitDict = %s' % singleHitDict)
    notify.debug('groupHitDict = %s' % groupHitDict)
    notify.debug('totalHitDict = %s' % totalHitDict)
    delay = 0.0
    mtrack = Parallel()
    for st in suitHammers:
        if len(st) > 0:
            ival = __doSuitHammers(st)
            if ival:
                mtrack.append(Sequence(Wait(delay), ival))
            delay = delay + TOON_THROW_SUIT_DELAY

    retTrack = Sequence()
    retTrack.append(mtrack)
    groupHammerIvals = Parallel()
    groupHammers = []
    for hammer in hammers:
        if attackAffectsGroup(hammer['track'], hammer['level']):
            groupHammers.append(hammer)

    for hammer in groupHammers:
        tracks = __throwGroupHammer(hammer, 0, groupHitDict)
        if tracks:
            for track in tracks:
                groupHammerIvals.append(track)

    retTrack.append(groupHammerIvals)
    camDuration = retTrack.getDuration()
    camPulloutDuration = __getHammerCameraPulloutDuration(hammers, camDuration)
    camTrack = MovieCamera.chooseHammerShot(hammers, camDuration, camPulloutDuration)
    return (retTrack, camTrack)


def __getHammerCameraPulloutDuration(hammers, camDuration):
    for hammer in hammers:
        pulloutDuration = hammer.get(hammerCameraPulloutDurationKey)
        if pulloutDuration is not None:
            return min(max(pulloutDuration, 0.0), max(camDuration, 0.0))
    return 0.0


def __doSuitHammers(hammers):
    toonTracks = Parallel()
    delay = 0.0
    hitCount = 0
    for hammer in hammers:
        if hammer['target']['hp'] > 0:
            hitCount += 1
        else:
            break

    for hammer in hammers:
        tracks = __throwHammer(hammer, delay, hitCount)
        if tracks:
            for track in tracks:
                toonTracks.append(track)
        delay = delay + TOON_THROW_DELAY

    return toonTracks


def __getToySqueakHammerSoundTrack(hitSuit, node=None, hitTime=None, pulloutTime=0.0):
    # Level 1 toy squeaky hammer: squeak when pulled out, squeak again on the
    # bonk.  Nothing else.
    if hitTime is None:
        hitTime = tHammerDamage
    squeakSound = globalBattleSoundCache.getSound(toySqueakHammerSqueakSoundFile)
    soundTrack = Parallel(Sequence(Wait(max(pulloutTime, 0.0)), SoundInterval(squeakSound, node=node)))
    if hitSuit:
        impactSoundTime = max(hitTime - toySqueakHammerImpactSoundLeadTime, 0.0)
        soundTrack.append(Sequence(Wait(impactSoundTime), SoundInterval(squeakSound, node=node)))
    return soundTrack


def __getWoodenMalletSoundTrack(hitSuit, node=None, hitTime=None, pulloutTime=0.0):
    # The wooden mallet and cheese hammer share the pullout swoosh and heavy
    # bonk sounds.
    if hitTime is None:
        hitTime = tHammerDamage
    pulloutSound = globalBattleSoundCache.getSound(woodenMalletPulloutSoundFile)
    soundTrack = Parallel(Sequence(Wait(max(pulloutTime, 0.0)), SoundInterval(pulloutSound, node=node)))
    if hitSuit:
        bonkSound = globalBattleSoundCache.getSound(woodenMalletBonkSoundFile)
        soundTrack.append(Sequence(Wait(max(hitTime, 0.0)), SoundInterval(bonkSound, node=node)))
    return soundTrack


def __getSledgeHammerSoundTrack(hitSuit, node=None, hitTime=None, pulloutTime=0.0):
    # The level 4 sledge hammer reuses the wooden mallet pullout sound on prop
    # spawn, then plays the custom sledge impact
    # sound on a successful hit.
    if hitTime is None:
        hitTime = tHammerDamage
    pulloutSound = globalBattleSoundCache.getSound(woodenMalletPulloutSoundFile)
    soundTrack = Parallel(Sequence(Wait(max(pulloutTime, 0.0)), SoundInterval(pulloutSound, node=node)))
    if hitSuit:
        hitSound = globalBattleSoundCache.getSound(sledgeHammerHitSoundFile)
        soundTrack.append(Sequence(Wait(max(hitTime, 0.0)), SoundInterval(hitSound, node=node)))
    return soundTrack


def __getSoundTrack(level, hitSuit, node=None, hitTime=None, pulloutTime=0.0):
    sourceLevel = getSourceGagLevel(level)
    propName = AvProps[HAMMER_TRACK][level]
    if hitTime is None:
        hitTime = tHammerDamage
    if propName == 'toysqueakhammer' or sourceLevel == toySqueakHammerLevel:
        return __getToySqueakHammerSoundTrack(hitSuit, node, hitTime, pulloutTime)
    if propName in ('woodenmallet', 'cheesehammer'):
        return __getWoodenMalletSoundTrack(hitSuit, node, hitTime, pulloutTime)
    if propName in ('sledgehammer', 'oblivion', 'starhammer', 'christmascracker', buildingBusterPropName):
        return __getSledgeHammerSoundTrack(hitSuit, node, hitTime, pulloutTime)
    throwSound = globalBattleSoundCache.getSound('AA_pie_throw_only.ogg')
    throwTrack = Sequence(Wait(max(hitTime - 0.25, 0.0)), SoundInterval(throwSound, node=node))
    if hitSuit:
        hitSound = globalBattleSoundCache.getSound(hitSoundFiles[min(sourceLevel, len(hitSoundFiles) - 1)])
        hitTrack = Sequence(Wait(hitTime), SoundInterval(hitSound, node=node))
        return Parallel(throwTrack, hitTrack)
    return throwTrack


def __getHammer(level):
    propName = AvProps[HAMMER_TRACK][level]
    hammerName = {
        'toysqueakhammer': 'toy-squeak-hammer',
        'woodenmallet': 'wooden-mallet',
        'cheesehammer': 'cheese-hammer',
        'sledgehammer': 'sledge-hammer',
        'oblivion': 'oblivion-hammer',
        'starhammer': 'star-hammer',
        'megahammer': 'mega-hammer',
        'christmascracker': 'christmas-cracker',
        buildingBusterPropName: buildingBusterActorName,
    }.get(propName, hammerNames[min(level, len(hammerNames) - 1)])
    hammer = globalPropPool.getProp(hammerName)
    return hammer


def __getToonName(toon):
    try:
        return toon.getName()
    except Exception:
        return str(toon)


def __asPathTuple(value):
    if not value:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return (value,)


def __resolveHammerAnimPath(animPath):
    if not animPath:
        return None
    # Keep model-path-relative resources model-path-relative so loadAnims does
    # not accidentally search for resources/phase_5/... instead of phase_5/....
    if os.path.exists(animPath):
        return animPath
    filename = Filename(animPath)
    if filename.resolveFilename(getModelPath().getValue()):
        return animPath
    return None


def __findHammerAnimPath(partName):
    for animPath in __asPathTuple(hammerUseAnimPaths.get(partName)):
        resolvedPath = __resolveHammerAnimPath(animPath)
        if resolvedPath:
            return resolvedPath

    attempted = ', '.join(__asPathTuple(hammerUseAnimPaths.get(partName)))
    if attempted:
        notify.warning('Hammer %s BAM was not found. Tried: %s' % (partName, attempted))
    else:
        notify.warning('Hammer has no %s BAM path configured.' % partName)
    return None


def __getHammerPartLods(partName):
    return hammerPartLods.get(partName, ('1000',))


def __rememberHammerAnimLoad(toon, loadKey, loadedLods):
    loadedAnims = getattr(toon, hammerAnimLoadCacheAttr, None)
    if loadedAnims is None:
        loadedAnims = {}
        setattr(toon, hammerAnimLoadCacheAttr, loadedAnims)
    loadedAnims[loadKey] = loadedLods
    return loadedLods


def __loadHammerPartAnim(toon, partName):
    # ToonAnimUserRegistry installs hammer-use into the normal split-part Actor
    # dictionaries before Toons are generated.  Prefer that binding so Hammer
    # behaves like every stock Toon animation and does not inherit pie-throw.
    registryLods = []
    for lodName in __getHammerPartLods(partName):
        try:
            animControl = toon.getAnimControl(
                hammerUseAnim, partName, lodName, allowAsyncBind=False)
            if animControl:
                registryLods.append(lodName)
        except Exception:
            pass
    if registryLods:
        return tuple(registryLods)

    # Keep the direct loader as a compatibility fallback for Toons created
    # before the registry was installed or for a source tree using alternate
    # exported filenames.
    animPath = __findHammerAnimPath(partName)
    if not animPath:
        return ()

    loadedAnims = getattr(toon, hammerAnimLoadCacheAttr, None)
    loadKey = '%s:%s:%s' % (partName, hammerUseAnim, animPath)
    if loadedAnims is not None and loadKey in loadedAnims:
        return loadedAnims.get(loadKey)

    animDict = {hammerUseAnim: animPath}
    loadedLods = []
    for lodName in __getHammerPartLods(partName):
        try:
            toon.loadAnims(animDict, partName, lodName)
            animControl = toon.getAnimControl(hammerUseAnim, partName, lodName, allowAsyncBind=False)
            if animControl:
                loadedLods.append(lodName)
            else:
                notify.warning('Could not bind %s for %s %s LOD %s.' % (animPath, __getToonName(toon), partName, lodName))
        except Exception as e:
            notify.warning('Could not load %s for %s %s LOD %s: %s' % (animPath, __getToonName(toon), partName, lodName, e))

    if not loadedLods:
        notify.warning('Could not load %s on toon %s %s part.' % (animPath, __getToonName(toon), partName))

    return __rememberHammerAnimLoad(toon, loadKey, tuple(loadedLods))


def __makeHammerActorInterval(toon, partName, duration=None):
    loadedLods = __loadHammerPartAnim(toon, partName)
    if not loadedLods:
        return None
    lodName = None
    if len(loadedLods) == 1:
        lodName = loadedLods[0]

    try:
        if duration is None:
            track = ActorInterval(toon, hammerUseAnim, partName=partName, lodName=lodName,
                                  startFrame=hammerUseStartFrame, endFrame=hammerUseEndFrame)
        else:
            track = ActorInterval(toon, hammerUseAnim, partName=partName, lodName=lodName,
                                  startFrame=hammerUseStartFrame, endFrame=hammerUseEndFrame,
                                  duration=duration)
    except Exception as e:
        notify.warning('Could not create %s interval on toon %s %s part: %s' % (hammerUseAnim, __getToonName(toon), partName, e))
        return None

    try:
        trackDuration = track.getDuration()
    except Exception:
        trackDuration = None

    # A bad bind can still produce an ActorInterval, but it advances instantly.
    # Treat that as failed so the gag never appears to skip its custom section.
    if trackDuration is not None and trackDuration <= hammerMinGoodDuration:
        notify.warning('%s on toon %s %s part bound with duration %.3f; using fallback for that part.' % (hammerUseAnim, __getToonName(toon), partName, trackDuration))
        return None

    return track


def __makeHammerSplitAnimInterval(toon):
    torsoTrack = __makeHammerActorInterval(toon, 'torso')
    if not torsoTrack:
        return None

    animDuration = torsoTrack.getDuration()
    track = Parallel()
    track.append(torsoTrack)

    # Legs are the only companion track; the head follows the torso neck/head
    # joints so species-specific head meshes stay intact.
    for partName in hammerSplitCompanionParts:
        partTrack = __makeHammerActorInterval(toon, partName, animDuration)
        if partTrack:
            track.append(partTrack)

    return track


def __beginHammerCustomAnim(toon):
    # A Toon can still have the stock pie-throw controls running on individual
    # split parts when a custom battle movie takes over.  Stop those controls
    # immediately before hammer-use starts; the Hammer ActorIntervals below
    # then become the only animation driving the legs and torso.
    for partName in ('legs', 'torso'):
        try:
            toon.stop(partName=partName)
        except Exception:
            pass


def __resetHammerCustomAnimParts(toon):
    # Explicitly restore the split Toon parts to neutral after the custom
    # part-animations finish.  Whole-body run/neutral intervals do not always
    # clear a previously played sub-part animation cleanly.
    for partName in ('legs', 'torso', 'head'):
        try:
            toon.loop('neutral', partName=partName)
        except Exception:
            pass


def __makeMissingHammerInterval(toon, duration):
    # Do not fall back to the throw placeholder: seeing throw here hides the real
    # load problem.  Hold neutral for the expected duration instead.
    notify.warning('%s was selected for toon %s, but the BAM did not load; holding neutral instead of playing throw.' % (hammerUseAnim, __getToonName(toon)))
    return Sequence(Func(toon.loop, 'neutral'), Wait(duration))


def __getHammerUseIntervalInfo(toon):
    useTrack = __makeHammerSplitAnimInterval(toon)
    if not useTrack:
        return (__makeMissingHammerInterval(toon, hammerMissingUseDuration), 0, hammerFallbackDuration, tHammerDamage)

    animDuration = useTrack.getDuration()
    damageOffset = tHammerDamage
    if animDuration <= damageOffset:
        notify.warning('%s on toon %s is %.3f sec, shorter than damage frame %d; clamping hit timing.' % (hammerUseAnim, __getToonName(toon), animDuration, hammerDamageFrame))
        damageOffset = max(animDuration - 0.05, 0.0)

    return (useTrack, 1, animDuration, damageOffset)


def __getHammerPropShowOffset(animDuration, customUse):
    if not customUse:
        return 0.0
    # The authored use_hammer has the hammer enter the right hand at frame 6.
    # Clamp in case a partial/fallback bind is shorter than expected.
    return min(tHammerPropAppears, max(animDuration - 0.05, 0.0))


def __getHammerPropTrack(hammer, hands, battle, hammerScale, showOffset, animDuration):
    propScaleDuration = min(max(animDuration - showOffset, 0.1), hammerPropScaleInDuration)
    return Sequence(Wait(showOffset),
                    Func(__doHammerPropShow, hammer, hands, battle),
                    Func(hammer.setScale, MovieUtil.PNT3_NEARZERO),
                    LerpScaleInterval(hammer, propScaleDuration, hammerScale, startScale=MovieUtil.PNT3_NEARZERO))


def __getHammerPropShrinkOutTrack(hammer, battle, hammerScale):
    return Sequence(LerpScaleInterval(hammer, hammerPropScaleOutDuration, MovieUtil.PNT3_NEARZERO, startScale=hammerScale),
                    Func(__doHammerPropRemove, hammer, battle))


def __getHammerSuitReactInterval(suit, level):
    # Hammer levels 5-9 use the same full-body flatten reaction as the 45-ton
    # weight.  Lower hammers keep the lighter head-mash/drop-react response.
    anim = 'flatten' if level >= 4 else 'drop-react'
    return ActorInterval(suit, anim)


def __hammerTargetWasLured(battle, target):
    # A positive lure knockback bonus is authoritative movie evidence that the
    # Cog was lured when Hammer connected.  Keep two fallbacks for old/custom
    # battle implementations that expose the lure state directly.
    if max(0, int(target.get('kbbonus', 0))) > 0:
        return True
    suit = target.get('suit')
    try:
        return bool(battle.isSuitLured(suit))
    except Exception:
        return suit in getattr(battle, 'luredSuits', ())


def __getHammerLuredHealAmount(hammerAttack):
    ratio = getGagLuredHealRatio(HAMMER_TRACK)
    if ratio <= 0.0:
        return 0
    targets = hammerAttack.get('target', [])
    if not isinstance(targets, list):
        targets = [targets]
    hpbonus = max(0, int(hammerAttack.get('hpbonus', 0)))
    totalDamage = 0
    battle = hammerAttack['battle']
    for target in targets:
        if not isinstance(target, dict) or not __hammerTargetWasLured(battle, target):
            continue
        baseDamage = max(0, int(target.get('hp', 0)))
        if baseDamage <= 0:
            continue
        kbDamage = max(0, int(target.get('kbbonus', 0)))
        totalDamage += baseDamage + kbDamage + hpbonus
    if totalDamage <= 0:
        return 0
    return int(math.ceil(float(totalDamage) * ratio))


def __getHammerLuredHealTrack(hammerAttack, impactTime):
    heal = __getHammerLuredHealAmount(hammerAttack)
    toon = hammerAttack['toon']
    if heal <= 0 or getattr(toon, 'hp', None) is None:
        return None
    targets = hammerAttack.get('target', [])
    if not isinstance(targets, list):
        targets = [targets]
    luredTargets = [target for target in targets
                    if isinstance(target, dict) and
                    __hammerTargetWasLured(hammerAttack['battle'], target) and
                    target.get('hp', 0) > 0]
    # Let the Cog's Lure knockback and same-track bonus numbers finish first,
    # then pop the lifesteal so the +Laff visibly follows the damage it used.
    bonusDelay = 0.0
    if any(max(0, int(target.get('kbbonus', 0))) > 0 for target in luredTargets):
        bonusDelay += 0.75
    if max(0, int(hammerAttack.get('hpbonus', 0))) > 0 and luredTargets:
        bonusDelay += 0.75
    # DistributedToon.toonUp caps the preview at max Laff and shows the normal
    # green +HP flytext.  The AI commits the same deterministic heal at movieDone.
    return Sequence(Wait(impactTime + bonusDelay + 0.05), Func(toon.toonUp, heal))


def __calcHammerAttackPos(toon, battle, targetPos):
    origPos, origHpr = battle.getActorPosHpr(toon)
    approachVec = Vec3(origPos - targetPos)
    approachVec.setZ(0.0)
    if approachVec.length() < 0.01:
        approachVec = Vec3(0.0, -1.0, 0.0)
    else:
        approachVec.normalize()
    attackPos = Point3(targetPos + approachVec * hammerSuitDistance)
    attackPos.setZ(origPos.getZ())
    return attackPos


def __hammerRunToPoint(toon, battle, targetPos):
    attackPos = __calcHammerAttackPos(toon, battle, targetPos)
    return Sequence(Func(toon.headsUp, battle, attackPos),
                    Parallel(ActorInterval(toon, 'run', duration=tHammerRunToSuit),
                             LerpPosInterval(toon, tHammerRunToSuit, attackPos, other=battle)),
                    Func(toon.headsUp, battle, targetPos))


def __hammerRunBack(toon, battle, origPos, origHpr):
    return Sequence(Func(toon.headsUp, battle, origPos),
                    Parallel(ActorInterval(toon, 'run', duration=tHammerRunBack),
                             LerpPosInterval(toon, tHammerRunBack, origPos, other=battle)),
                    Func(toon.setHpr, battle, origHpr),
                    Func(toon.loop, 'neutral'))


def __doHammerPropShow(hammer, hands, battle):
    MovieUtil.showProps([hammer], hands)
    battle.movie.needRestoreRenderProp(hammer)


def __doHammerPropRemove(hammer, battle):
    MovieUtil.removeProp(hammer)
    battle.movie.clearRenderProp(hammer)


def __headingTo(sourcePos, targetPos):
    direction = Vec3(targetPos - sourcePos)
    direction.setZ(0.0)
    if direction.length() < 0.01:
        return 0.0
    return math.degrees(math.atan2(-direction.getX(), direction.getY()))


def __getBuildingBusterPositions(origPos, avgSuitPos):
    towardSuits = Vec3(avgSuitPos - origPos)
    towardSuits.setZ(0.0)
    if towardSuits.length() < 0.01:
        towardSuits = Vec3(0.0, 1.0, 0.0)
    else:
        towardSuits.normalize()
    midpoint = Point3((origPos + avgSuitPos) * 0.5)
    busterPos = Point3(midpoint + towardSuits * buildingBusterTowardSuitsOffset)
    busterPos.setZ(origPos.getZ())
    controlsPos = Point3(midpoint - towardSuits * buildingBusterControlsOffset)
    controlsPos.setZ(origPos.getZ())
    return busterPos, controlsPos


def __makeBuildingBusterControls():
    """Build a standalone copy of the CFO crane podium and its movable stick."""
    controls = NodePath('building-buster-controls')
    controlModel = loader.loadModel('phase_10/models/cogHQ/CBCraneControls.bam')
    controlModel.reparentTo(controls)
    cc = NodePath('cc')
    column = controlModel.find('**/column')
    if not column.isEmpty():
        column.getChildren().reparentTo(cc)
        cc.reparentTo(column)
    else:
        cc.reparentTo(controls)
    stickHinge = cc.attachNewNode('stickHinge')
    stick = loader.loadModel('phase_10/models/cogHQ/CBCraneStick.bam')
    stick.reparentTo(stickHinge)
    stickHinge.setHpr(0, 90, 0)
    stick.setHpr(0, -90, 0)
    stick.flattenLight()
    bottom = controlModel.find('**/bottom')
    if not bottom.isEmpty():
        bottom.wrtReparentTo(cc)
    return controls, controlModel, cc, bottom, stickHinge


def __showBuildingBusterControls(controls, battle, pos, targetPos):
    controls.reparentTo(battle)
    controls.setPos(pos)
    controls.setHpr(__headingTo(pos, targetPos), 0, 0)
    controls.setScale(MovieUtil.PNT3_NEARZERO)


def __showBuildingBusterProp(prop, battle, pos, targetPos):
    prop.reparentTo(battle)
    prop.setPos(pos)
    prop.setHpr(__headingTo(pos, targetPos) + buildingBusterHeadingOffset, 0, 0)
    battle.movie.needRestoreRenderProp(prop)


def __removeBuildingBusterControls(controls):
    controls.removeNode()


def __fitBuildingBusterControlsToToon(controls, controlModel, cc, bottom,
                                      stickHinge, toon):
    """Apply the CFO crane's own Toon-to-joystick alignment procedure."""
    toonScale = toon.getGeomNode().getChild(0).getSz(render)
    controlModel.setScale(toonScale)
    cc.setPos(0, 0, 0)
    toon.setPosHpr(controls, 0, 0, 0, 0, 0, 0)
    toon.pose('leverNeutral', 0)
    toon.update()
    handPos = toon.rightHand.getPos(cc)
    cc.setPos(handPos.getX(), handPos.getY(), handPos.getZ() - 1)
    if not bottom.isEmpty():
        # The rest of the control column follows the Toon hand, but its foot
        # must stay planted.  Preserve the moved X/Y, detach it from cc, and
        # anchor it to the Toon floor instead of restoring its old X/Y.
        bottom.wrtReparentTo(controls)
        bottom.setZ(toon, 0.0)
    stickHinge.lookAt(toon.rightHand, buildingBusterStickLookAtPoint,
                      buildingBusterStickLookAtUp)


def __followBuildingBusterLever(unusedValue, stickHinge, toon):
    # The pull animation moves the Toon hand.  The CFO crane performs this same
    # update every frame so its stick stays inside that hand.
    toon.update()
    stickHinge.lookAt(toon.rightHand, buildingBusterStickLookAtPoint,
                      buildingBusterStickLookAtUp)


def __makeLeverInterval(toon, animName, duration=None):
    try:
        if duration is None:
            interval = ActorInterval(toon, animName)
        else:
            interval = ActorInterval(toon, animName, duration=duration)
        return interval, interval.getDuration()
    except Exception as e:
        notify.warning('Could not play CFO %s animation on toon %s: %s' %
                       (animName, __getToonName(toon), e))
        fallbackDuration = duration if duration is not None else buildingBusterLeverFallbackDuration
        return Sequence(Func(toon.loop, 'neutral'), Wait(fallbackDuration)), fallbackDuration


def __throwBuildingBuster(hammerAttack, delay):
    toon = hammerAttack['toon']
    battle = hammerAttack['battle']
    level = hammerAttack['level']
    hpbonus = hammerAttack['hpbonus']
    targets = hammerAttack['target']
    avgSuitPos = calcAvgSuitPos(hammerAttack)
    origPos, origHpr = battle.getActorPosHpr(toon)
    busterPos, controlsPos = __getBuildingBusterPositions(origPos, avgSuitPos)
    controls, controlModel, cc, bottom, stickHinge = __makeBuildingBusterControls()
    buster = __getHammer(level)
    busterScale = buster.getScale() * buildingBusterBattleScale
    controlsScale = Vec3(buildingBusterControlsScale)
    propDuration = float(buildingBusterEndFrame - buildingBusterStartFrame + 1) / buildingBusterAnimFps
    leverReach, leverReachDuration = __makeLeverInterval(toon, 'leverReach')
    leverPull, unusedLeverPullDuration = __makeLeverInterval(toon, 'leverPull', propDuration)
    impactTime = (delay + buildingBusterRunToControls + leverReachDuration +
                  buildingBusterScaleIn + buildingBusterDamageFrame / buildingBusterAnimFps)
    hammerAttack[hammerCameraPulloutDurationKey] = 0.0

    runToControls = Sequence(Func(toon.headsUp, battle, controlsPos),
                             Parallel(ActorInterval(toon, 'run', duration=buildingBusterRunToControls),
                                      LerpPosInterval(toon, buildingBusterRunToControls,
                                                      controlsPos, other=battle)),
                             Func(toon.setHpr, battle,
                                  VBase3(__headingTo(controlsPos, avgSuitPos), 0, 0)),
                             Func(__fitBuildingBusterControlsToToon,
                                  controls, controlModel, cc, bottom,
                                  stickHinge, toon))
    runBack = Sequence(Func(toon.headsUp, battle, origPos),
                       Parallel(ActorInterval(toon, 'run', duration=buildingBusterRunBack),
                                LerpPosInterval(toon, buildingBusterRunBack, origPos, other=battle)),
                       Func(toon.setHpr, battle, origHpr),
                       Func(toon.loop, 'neutral'))
    stickTrack = LerpFunc(__followBuildingBusterLever,
                          fromData=0.0, toData=1.0, duration=propDuration,
                          extraArgs=[stickHinge, toon])
    propAnim = ActorInterval(buster, buildingBusterActorName,
                             startFrame=buildingBusterStartFrame,
                             endFrame=buildingBusterEndFrame,
                             duration=propDuration)
    toonTrack = Sequence(Wait(delay),
                         Func(__showBuildingBusterControls, controls, battle,
                              controlsPos, avgSuitPos),
                         Parallel(LerpScaleInterval(controls, buildingBusterScaleIn,
                                                    controlsScale,
                                                    startScale=MovieUtil.PNT3_NEARZERO),
                                  runToControls),
                         leverReach,
                         Func(__showBuildingBusterProp, buster, battle,
                              busterPos, avgSuitPos),
                         Func(buster.setScale, MovieUtil.PNT3_NEARZERO),
                         LerpScaleInterval(buster, buildingBusterScaleIn,
                                           busterScale,
                                           startScale=MovieUtil.PNT3_NEARZERO),
                         Parallel(propAnim, leverPull, stickTrack),
                         Func(toon.loop, 'neutral'),
                         Parallel(LerpScaleInterval(buster, buildingBusterScaleOut,
                                                    MovieUtil.PNT3_NEARZERO,
                                                    startScale=busterScale),
                                  LerpScaleInterval(controls, buildingBusterScaleOut,
                                                    MovieUtil.PNT3_NEARZERO,
                                                    startScale=controlsScale)),
                         Func(__doHammerPropRemove, buster, battle),
                         Func(__removeBuildingBusterControls, controls),
                         runBack)

    didHitAnyone = any(target['hp'] > 0 for target in targets)
    soundTrack = __getSoundTrack(level, didHitAnyone, toon, impactTime,
                                 delay + buildingBusterRunToControls)
    suitTracks = Parallel()
    for target in targets:
        suit = target['suit']
        hp = target['hp']
        kbbonus = target['kbbonus']
        died = target['died']
        revived = target['revived']
        if hp > 0:
            response = Sequence(Wait(impactTime),
                                Func(suit.showHpText, -hp, openEnded=0,
                                     attackTrack=HAMMER_TRACK),
                                Func(suit.updateHealthBar, hp),
                                ActorInterval(suit, 'flatten'))
            bonus = Sequence(Wait(impactTime))
            if kbbonus > 0:
                bonus.append(Wait(0.75))
                bonus.append(Func(suit.showHpText, -kbbonus, 2, openEnded=0,
                                  attackTrack=HAMMER_TRACK))
                bonus.append(Func(suit.updateHealthBar, kbbonus))
            if hpbonus > 0:
                bonus.append(Wait(0.75))
                bonus.append(Func(suit.showHpText, -hpbonus, 1, openEnded=0,
                                  attackTrack=HAMMER_TRACK))
                bonus.append(Func(suit.updateHealthBar, hpbonus))
            if revived:
                response.append(MovieUtil.createSuitReviveTrack(suit, toon, battle))
            elif died:
                response.append(MovieUtil.createSuitDeathTrack(suit, toon, battle))
            else:
                response.append(Func(suit.loop, 'neutral'))
            suitTracks.append(Parallel(response, bonus))
        else:
            suitTracks.append(MovieUtil.createSuitDodgeMultitrack(
                impactTime, suit, target['leftSuits'], target['rightSuits']))
    tracks = [toonTrack, soundTrack, suitTracks]
    healTrack = __getHammerLuredHealTrack(hammerAttack, impactTime)
    if healTrack is not None:
        tracks.append(healTrack)
    return tracks


def __throwHammer(hammerAttack, delay, hitCount):
    toon = hammerAttack['toon']
    hpbonus = hammerAttack['hpbonus']
    target = hammerAttack['target']
    suit = target['suit']
    hp = target['hp']
    kbbonus = target['kbbonus']
    died = target['died']
    revived = target['revived']
    leftSuits = target['leftSuits']
    rightSuits = target['rightSuits']
    level = hammerAttack['level']
    battle = hammerAttack['battle']
    suitPos = suit.getPos(battle)
    origPos, origHpr = battle.getActorPosHpr(toon)
    notify.debug('toon: %s hammers suit: %d for hp: %d died: %d' % (toon.getName(), suit.doId, hp, died))
    hitSuit = hp > 0
    hammer = __getHammer(level)
    hammerScale = hammer.getScale()
    hands = toon.getRightHands()
    useTrack, customUse, animDuration, damageOffset = __getHammerUseIntervalInfo(toon)
    hammerShowOffset = __getHammerPropShowOffset(animDuration, customUse)
    propTrack = __getHammerPropTrack(hammer, hands, battle, hammerScale, hammerShowOffset, animDuration)
    # A lured Cog has already stepped into melee range.  Hammer should not run
    # forward into that occupied space; the Toon simply turns to the Cog and
    # swings from the normal battle position.
    targetWasLured = __hammerTargetWasLured(battle, target)
    approachTime = 0.0 if targetWasLured else tHammerRunToSuit
    # Use the full battle (group low) view for the whole hammer gag instead of
    # holding a close-up on the Toon: a zero-length pullout shot makes
    # MovieCamera.chooseHammerShot cut straight to the wide battle view.
    hammerAttack[hammerCameraPulloutDurationKey] = 0.0
    impactTime = delay + approachTime + damageOffset
    pulloutSoundTime = delay + approachTime + hammerShowOffset
    if targetWasLured:
        toonTrack = Sequence(Wait(delay),
                             Func(toon.headsUp, battle, suitPos),
                             Func(__beginHammerCustomAnim, toon),
                             Parallel(useTrack, propTrack),
                             Func(__resetHammerCustomAnimParts, toon),
                             Wait(tHammerReturnDelay),
                             Func(toon.setHpr, battle, origHpr),
                             Func(toon.loop, 'neutral'),
                             __getHammerPropShrinkOutTrack(hammer, battle, hammerScale))
    else:
        toonTrack = Sequence(Wait(delay),
                             Func(toon.headsUp, battle, suitPos),
                             __hammerRunToPoint(toon, battle, suitPos),
                             Func(toon.headsUp, battle, suitPos),
                             Func(__beginHammerCustomAnim, toon),
                             Parallel(useTrack, propTrack),
                             Func(__resetHammerCustomAnimParts, toon),
                             Wait(tHammerReturnDelay),
                             __hammerRunBack(toon, battle, origPos, origHpr),
                             __getHammerPropShrinkOutTrack(hammer, battle, hammerScale))
    soundTrack = __getSoundTrack(level, hitSuit, toon, impactTime, pulloutSoundTime)
    if hitSuit:
        suitResponseTrack = Sequence()
        showDamage = Func(suit.showHpText, -hp, openEnded=0, attackTrack=HAMMER_TRACK)
        updateHealthBar = Func(suit.updateHealthBar, hp)
        sival = __getHammerSuitReactInterval(suit, level)
        suitResponseTrack.append(Wait(impactTime))
        suitResponseTrack.append(showDamage)
        suitResponseTrack.append(updateHealthBar)
        suitResponseTrack.append(sival)
        bonusTrack = Sequence(Wait(impactTime))
        if kbbonus > 0:
            bonusTrack.append(Wait(0.75))
            bonusTrack.append(Func(suit.showHpText, -kbbonus, 2, openEnded=0, attackTrack=HAMMER_TRACK))
            bonusTrack.append(Func(suit.updateHealthBar, kbbonus))
        if hpbonus > 0:
            bonusTrack.append(Wait(0.75))
            bonusTrack.append(Func(suit.showHpText, -hpbonus, 1, openEnded=0, attackTrack=HAMMER_TRACK))
            bonusTrack.append(Func(suit.updateHealthBar, hpbonus))
        if revived != 0:
            suitResponseTrack.append(MovieUtil.createSuitReviveTrack(suit, toon, battle))
        elif died != 0:
            suitResponseTrack.append(MovieUtil.createSuitDeathTrack(suit, toon, battle))
        else:
            suitResponseTrack.append(Func(suit.loop, 'neutral'))
        suitResponseTrack = Parallel(suitResponseTrack, bonusTrack)
    else:
        suitResponseTrack = MovieUtil.createSuitDodgeMultitrack(impactTime, suit, leftSuits, rightSuits)
    if not hitSuit and delay > 0:
        return [toonTrack, soundTrack]
    tracks = [toonTrack, soundTrack, suitResponseTrack]
    healTrack = __getHammerLuredHealTrack(hammerAttack, impactTime)
    if healTrack is not None:
        tracks.append(healTrack)
    return tracks


def __throwGroupHammer(hammerAttack, delay, groupHitDict):
    toon = hammerAttack['toon']
    battle = hammerAttack['battle']
    level = hammerAttack['level']
    if AvProps[HAMMER_TRACK][level] == buildingBusterPropName:
        return __throwBuildingBuster(hammerAttack, delay)
    hpbonus = hammerAttack['hpbonus']
    numTargets = len(hammerAttack['target'])
    avgSuitPos = calcAvgSuitPos(hammerAttack)
    origPos, origHpr = battle.getActorPosHpr(toon)
    hammer = __getHammer(level)
    hammerScale = hammer.getScale()
    hands = toon.getRightHands()
    useTrack, customUse, animDuration, damageOffset = __getHammerUseIntervalInfo(toon)
    hammerShowOffset = __getHammerPropShowOffset(animDuration, customUse)
    propTrack = __getHammerPropTrack(hammer, hands, battle, hammerScale, hammerShowOffset, animDuration)
    # Use the full battle (group low) view for the whole hammer gag instead of
    # holding a close-up on the Toon: a zero-length pullout shot makes
    # MovieCamera.chooseHammerShot cut straight to the wide battle view.
    hammerAttack[hammerCameraPulloutDurationKey] = 0.0
    hitTargets = [target for target in hammerAttack['target'] if target.get('hp', 0) > 0]
    allHitTargetsLured = bool(hitTargets) and all(
        __hammerTargetWasLured(battle, target) for target in hitTargets)
    approachTime = 0.0 if allHitTargetsLured else tHammerRunToSuit
    impactTime = delay + approachTime + damageOffset
    pulloutSoundTime = delay + approachTime + hammerShowOffset
    if allHitTargetsLured:
        toonTrack = Sequence(Wait(delay),
                             Func(toon.headsUp, battle, avgSuitPos),
                             Func(__beginHammerCustomAnim, toon),
                             Parallel(useTrack, propTrack),
                             Func(__resetHammerCustomAnimParts, toon),
                             Wait(tHammerReturnDelay),
                             Func(toon.setHpr, battle, origHpr),
                             Func(toon.loop, 'neutral'),
                             __getHammerPropShrinkOutTrack(hammer, battle, hammerScale))
    else:
        toonTrack = Sequence(Wait(delay),
                             Func(toon.headsUp, battle, avgSuitPos),
                             __hammerRunToPoint(toon, battle, avgSuitPos),
                             Func(toon.headsUp, battle, avgSuitPos),
                             Func(__beginHammerCustomAnim, toon),
                             Parallel(useTrack, propTrack),
                             Func(__resetHammerCustomAnimParts, toon),
                             Wait(tHammerReturnDelay),
                             __hammerRunBack(toon, battle, origPos, origHpr),
                             __getHammerPropShrinkOutTrack(hammer, battle, hammerScale))
    didHitAnyone = False
    for i in range(numTargets):
        if hammerAttack['target'][i]['hp'] > 0:
            didHitAnyone = True
            break
    soundTrack = __getSoundTrack(level, didHitAnyone, toon, impactTime, pulloutSoundTime)
    groupSuitResponseTrack = Parallel()
    for i in range(numTargets):
        target = hammerAttack['target'][i]
        suit = target['suit']
        hitSuit = target['hp'] > 0
        leftSuits = target['leftSuits']
        rightSuits = target['rightSuits']
        hp = target['hp']
        kbbonus = target['kbbonus']
        died = target['died']
        revived = target['revived']
        if hitSuit:
            singleSuitResponseTrack = Sequence()
            showDamage = Func(suit.showHpText, -hp, openEnded=0, attackTrack=HAMMER_TRACK)
            updateHealthBar = Func(suit.updateHealthBar, hp)
            sival = __getHammerSuitReactInterval(suit, level)
            singleSuitResponseTrack.append(Wait(impactTime))
            singleSuitResponseTrack.append(showDamage)
            singleSuitResponseTrack.append(updateHealthBar)
            singleSuitResponseTrack.append(sival)
            bonusTrack = Sequence(Wait(impactTime))
            if kbbonus > 0:
                bonusTrack.append(Wait(0.75))
                bonusTrack.append(Func(suit.showHpText, -kbbonus, 2, openEnded=0, attackTrack=HAMMER_TRACK))
                bonusTrack.append(Func(suit.updateHealthBar, kbbonus))
            if hpbonus > 0:
                bonusTrack.append(Wait(0.75))
                bonusTrack.append(Func(suit.showHpText, -hpbonus, 1, openEnded=0, attackTrack=HAMMER_TRACK))
                bonusTrack.append(Func(suit.updateHealthBar, hpbonus))
            if revived != 0:
                singleSuitResponseTrack.append(MovieUtil.createSuitReviveTrack(suit, toon, battle))
            elif died != 0:
                singleSuitResponseTrack.append(MovieUtil.createSuitDeathTrack(suit, toon, battle))
            else:
                singleSuitResponseTrack.append(Func(suit.loop, 'neutral'))
            singleSuitResponseTrack = Parallel(singleSuitResponseTrack, bonusTrack)
        else:
            groupHitValues = list(groupHitDict.values())
            if groupHitValues.count(0) == len(groupHitValues):
                singleSuitResponseTrack = MovieUtil.createSuitDodgeMultitrack(impactTime, suit, leftSuits, rightSuits)
            else:
                singleSuitResponseTrack = Sequence(Wait(max(impactTime - 0.1, 0.0)), Func(MovieUtil.indicateMissed, suit, 1.0))
        groupSuitResponseTrack.append(singleSuitResponseTrack)
    tracks = [toonTrack, soundTrack, groupSuitResponseTrack]
    healTrack = __getHammerLuredHealTrack(hammerAttack, impactTime)
    if healTrack is not None:
        tracks.append(healTrack)
    return tracks
