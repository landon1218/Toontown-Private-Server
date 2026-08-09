from direct.interval.IntervalGlobal import *
from .BattleBase import *
from .BattleProps import *
from .BattleSounds import *
from . import MovieCamera
from direct.directnotify import DirectNotifyGlobal
from . import MovieUtil
from . import MovieNPCSOS
from .MovieUtil import calcAvgSuitPos
from toontown.toonbase import ToontownBattleGlobals
from direct.showutil import Effects
import functools
notify = DirectNotifyGlobal.directNotify.newCategory('MovieDrop')
hitSoundFiles = ('AA_drop_flowerpot.ogg', 'AA_drop_sandbag.ogg', 'AA_drop_anvil.ogg', 'AA_drop_bigweight.ogg', 'AA_drop_safe.ogg', 'AA_drop_piano.ogg', 'AA_drop_boat.ogg', 'gag_shop_hit.ogg')
missSoundFiles = ('AA_drop_flowerpot_miss.ogg', 'AA_drop_sandbag_miss.ogg', 'AA_drop_anvil_miss.ogg', 'AA_drop_bigweight_miss.ogg', 'AA_drop_safe_miss.ogg', 'AA_drop_piano_miss.ogg', 'AA_drop_boat_miss.ogg', 'AA_drop_piano_miss.ogg')
tDropShadow = 1.3
tSuitDodges = 2.45 + tDropShadow
tObjectAppears = 3.0 + tDropShadow
tButtonPressed = 2.44
dShrink = 0.3
dShrinkOnMiss = 0.1
dPropFall = 0.6
objects = ('flowerpot', 'sandbag', 'anvil', 'weight', 'safe', 'piano', 'ship', 'gagshop-sign')
objZOffsets = (0.75, 0.75, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
objStartingScales = (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)
landFrames = (12, 4, 1, 11, 11, 11, 2, 11)
shoulderHeights = {'a': 13.28 / 4.0,
 'b': 13.74 / 4.0,
 'c': 10.02 / 4.0}
# The gag-shop sign is a heavy prop: it starts high, accelerates straight down,
# slams flat with no bounce, holds briefly on the flattened cog, then despawns.
SIGN_DROP_NAME = 'gagshop-sign'
SIGN_DROP_HEIGHT = 22.0
SIGN_FALL_TIME = 0.2
SIGN_LAND_HOLD = 1.2
SIGN_SHRINK_TIME = 0.2

# The Shipping Container is a heavy capped group drop that behaves like the
# gag-shop sign: it falls fast, stops swiftly on the Cogs, then shrinks away.
BELL_DROP_NAME = 'shipping-container'
BELL_DROP_CENTERED_PROP = 'shipping-container'
BELL_DROP_HIT_SOUND = 'AA_drop_bigweight.ogg'
BELL_DROP_HEIGHT = 30.0
BELL_FALL_TIME = 0.22
BELL_LAND_HOLD = 1.9
BELL_SHRINK_TIME = 0.25
# Shadow tuning (estimates -- tune in-game to match the container footprint).
BELL_SHADOW_SCALE_2COG = 3.6
BELL_SHADOW_SCALE_1COG = 1.9
BELL_SHADOW_X_OFFSET = 0.0


def __getDropMovieSpec(level, baseSpec = None):
    try:
        from toontown.toonbase import GagBattleRegistry
        return GagBattleRegistry.getMovieLevelSpec('DROP', level, baseSpec or {})
    except Exception:
        return dict(baseSpec or {})


def __movieSpecNumber(spec, key, default):
    try:
        if isinstance(spec, dict) and key in spec and spec.get(key) not in (None, ''):
            return float(spec.get(key))
    except Exception:
        pass
    return float(default)


def __movieSpecString(spec, key, default):
    try:
        if isinstance(spec, dict) and spec.get(key):
            return str(spec.get(key))
    except Exception:
        pass
    return default


def __movieSpecHasValue(spec, key):
    try:
        return isinstance(spec, dict) and key in spec and spec.get(key) not in (None, '')
    except Exception:
        return False


def __movieSpecFrameTime(spec, key, defaultSeconds, fps=24.0):
    if __movieSpecHasValue(spec, key):
        try:
            return max(float(spec.get(key)) / float(fps or 24.0), 0.0)
        except Exception:
            pass
    return max(float(defaultSeconds), 0.0)


def __movieSpecDuration(spec, key, default=None):
    if __movieSpecHasValue(spec, key):
        try:
            value = float(spec.get(key))
            if value > 0.0:
                return value
        except Exception:
            pass
    return default


def __safeSound(filename):
    if not filename:
        return None
    try:
        return globalBattleSoundCache.getSound(filename)
    except Exception as error:
        notify.warning('Could not load drop sound %s: %s' % (filename, error))
        return None


def __timedSound(filename, startTime, node=None, duration=None):
    sound = __safeSound(filename)
    if not sound:
        return Wait(0.0)
    if duration is not None and duration > 0.0:
        return Sequence(Wait(max(startTime, 0.0)), SoundInterval(sound, duration=duration, node=node))
    return Sequence(Wait(max(startTime, 0.0)), SoundInterval(sound, node=node))


def __appendTimedSound(track, filename, startTime, node=None, duration=None):
    soundTrack = __timedSound(filename, startTime, node, duration)
    if soundTrack:
        track.append(soundTrack)


def __defaultDropShadowScale(propIndex, objName, useCenteredBell):
    if objName == BELL_DROP_NAME:
        return BELL_SHADOW_SCALE_1COG if useCenteredBell else BELL_SHADOW_SCALE_2COG
    if propIndex == 0:
        return 0.5
    if propIndex <= 2:
        return 0.8
    if propIndex == 3:
        return 2.0
    if propIndex == 4:
        return 2.3
    return 3.6


def __dropShadowScale(spec, propIndex, objName, useCenteredBell):
    default = __defaultDropShadowScale(propIndex, objName, useCenteredBell)
    if objName == BELL_DROP_NAME and useCenteredBell:
        default = __movieSpecNumber(spec, 'drop_shadow_scale_single', default)
    elif objName == BELL_DROP_NAME:
        default = __movieSpecNumber(spec, 'drop_shadow_scale_group', default)
    return __movieSpecNumber(spec, 'drop_shadow_scale', default)


def __makeSignDropSequence(object, endingPos, endH, startingScale):
    startPos = Point3(endingPos[0], endingPos[1], endingPos[2] + SIGN_DROP_HEIGHT)
    animProp = LerpPosInterval(object, SIGN_FALL_TIME, endingPos, startPos=startPos, blendType='easeIn')
    shrinkProp = LerpScaleInterval(object, SIGN_SHRINK_TIME, Point3(0.01, 0.01, 0.01), startScale=startingScale)
    return Sequence(Func(object.setScale, startingScale), Func(object.setH, endH), animProp, Wait(SIGN_LAND_HOLD), shrinkProp)


def __bellDropUsesCentered(battle):
    # Use the centered bam only when the bell is the lone cog's whole world --
    # i.e. there are no other cogs on the battlefield.
    try:
        return len(battle.activeSuits) <= 1
    except Exception:
        return False


def __makeBellDropSequence(object, endingPos, endH, startingScale):
    startPos = Point3(endingPos[0], endingPos[1], endingPos[2] + BELL_DROP_HEIGHT)
    animProp = LerpPosInterval(object, BELL_FALL_TIME, endingPos, startPos=startPos, blendType='easeIn')
    shrinkProp = LerpScaleInterval(object, BELL_SHRINK_TIME, Point3(0.01, 0.01, 0.01), startScale=startingScale)
    return Sequence(Func(object.setScale, startingScale), Func(object.setH, endH), animProp, Wait(BELL_LAND_HOLD), shrinkProp)

def __getDropObjectName(level):
    try:
        if level >= 0 and level < len(ToontownBattleGlobals.AvProps[DROP_TRACK]):
            return ToontownBattleGlobals.AvProps[DROP_TRACK][level]
    except Exception:
        pass
    sourceLevel = ToontownBattleGlobals.getSourceGagLevel(level)
    if sourceLevel < 0:
        sourceLevel = 0
    if sourceLevel >= len(objects):
        sourceLevel = len(objects) - 1
    return objects[sourceLevel]


def __getDropPropIndex(level, objName = None):
    if objName is None:
        objName = __getDropObjectName(level)
    if objName in objects:
        return objects.index(objName)
    sourceLevel = ToontownBattleGlobals.getSourceGagLevel(level)
    if sourceLevel < 0:
        return 0
    if sourceLevel >= len(objects):
        return len(objects) - 1
    return sourceLevel

def doDrops(drops):
    if len(drops) == 0:
        return (None, None)
    npcArrivals, npcDepartures, npcs = MovieNPCSOS.doNPCTeleports(drops)
    suitDropsDict = {}
    groupDrops = []
    for drop in drops:
        track = drop['track']
        level = drop['level']
        targets = drop['target']
        if len(targets) == 1:
            suitId = targets[0]['suit'].doId
            if suitId in suitDropsDict:
                suitDropsDict[suitId].append((drop, targets[0]))
            else:
                suitDropsDict[suitId] = [(drop, targets[0])]
        elif level <= MAX_LEVEL_INDEX and attackAffectsGroup(track, level):
            groupDrops.append(drop)
        else:
            for target in targets:
                suitId = target['suit'].doId
                if suitId in suitDropsDict:
                    otherDrops = suitDropsDict[suitId]
                    alreadyInList = 0
                    for oDrop in otherDrops:
                        if oDrop[0]['toon'] == drop['toon']:
                            alreadyInList = 1

                    if alreadyInList == 0:
                        suitDropsDict[suitId].append((drop, target))
                else:
                    suitDropsDict[suitId] = [(drop, target)]

    suitDrops = list(suitDropsDict.values())

    def compFunc(a, b):
        if len(a) > len(b):
            return 1
        elif len(a) < len(b):
            return -1
        return 0

    suitDrops.sort(key=functools.cmp_to_key(compFunc))
    delay = 0.0
    mtrack = Parallel(name='toplevel-drop')
    npcDrops = {}
    for st in suitDrops:
        if len(st) > 0:
            ival = __doSuitDrops(st, npcs, npcDrops)
            if ival:
                mtrack.append(Sequence(Wait(delay), ival))
            delay = delay + TOON_DROP_SUIT_DELAY

    dropTrack = Sequence(npcArrivals, mtrack, npcDepartures)
    camDuration = mtrack.getDuration()
    if groupDrops:
        ival = __doGroupDrops(groupDrops)
        dropTrack.append(ival)
        camDuration += ival.getDuration()
    enterDuration = npcArrivals.getDuration()
    exitDuration = npcDepartures.getDuration()
    camTrack = MovieCamera.chooseDropShot(drops, suitDropsDict, camDuration, enterDuration, exitDuration)
    return (dropTrack, camTrack)


def __getSoundTrack(level, hitSuit, node = None, spec = None):
    spec = __getDropMovieSpec(level, spec or {})
    propIndex = __getDropPropIndex(level)
    if hitSuit:
        defaultEffect = hitSoundFiles[propIndex]
        effectKey = 'impact_sound'
        frameKey = 'impact_sound_frame'
        durationKey = 'impact_sound_duration'
    else:
        defaultEffect = missSoundFiles[propIndex]
        effectKey = 'miss_sound'
        frameKey = 'miss_sound_frame'
        durationKey = 'miss_sound_duration'

    buttonSoundName = __movieSpecString(spec, 'pre_sound', 'AA_drop_trigger_box.ogg')
    fallingSoundName = '' if level == UBER_GAG_LEVEL_INDEX else __movieSpecString(spec, 'launch_sound', 'incoming_whistleALT.ogg')
    effectSoundName = __movieSpecString(spec, effectKey, defaultEffect)

    buttonStart = tButtonPressed - 0.3
    fallingStart = buttonStart + __movieSpecDuration(spec, 'pre_sound_duration', 0.67)
    effectStart = tObjectAppears
    if level == UBER_GAG_LEVEL_INDEX:
        effectStart = tButtonPressed if hitSuit else tButtonPressed - 0.1

    buttonStart = __movieSpecFrameTime(spec, 'pre_sound_frame', buttonStart)
    fallingStart = __movieSpecFrameTime(spec, 'launch_sound_frame', fallingStart)
    effectStart = __movieSpecFrameTime(spec, frameKey, effectStart)

    soundTrack = Parallel()
    __appendTimedSound(soundTrack, buttonSoundName, buttonStart, node, __movieSpecDuration(spec, 'pre_sound_duration', 0.67))
    if fallingSoundName:
        __appendTimedSound(soundTrack, fallingSoundName, fallingStart, node, __movieSpecDuration(spec, 'launch_sound_duration', 1.5))
    __appendTimedSound(soundTrack, effectSoundName, effectStart, node, __movieSpecDuration(spec, durationKey, None))
    if len(soundTrack) == 0:
        return Sequence(Wait(0.1))
    return soundTrack


def __makeCustomDropSoundTrack(spec, hitSuit, node, impactSoundName, impactTime):
    buttonStart = tButtonPressed - 0.3
    buttonDuration = __movieSpecDuration(spec, 'pre_sound_duration', 0.67)
    fallingStart = buttonStart + buttonDuration
    fallingDuration = max(impactTime - fallingStart, 0.0)

    buttonSoundName = __movieSpecString(spec, 'pre_sound', 'AA_drop_trigger_box.ogg')
    fallingSoundName = __movieSpecString(spec, 'launch_sound', 'incoming_whistleALT.ogg')
    hitSoundName = __movieSpecString(spec, 'impact_sound' if hitSuit else 'miss_sound', impactSoundName)
    hitFrameKey = 'impact_sound_frame' if hitSuit else 'miss_sound_frame'
    hitDurationKey = 'impact_sound_duration' if hitSuit else 'miss_sound_duration'

    buttonStart = __movieSpecFrameTime(spec, 'pre_sound_frame', buttonStart)
    fallingStart = __movieSpecFrameTime(spec, 'launch_sound_frame', fallingStart)
    hitStart = __movieSpecFrameTime(spec, hitFrameKey, impactTime)

    soundTrack = Parallel()
    __appendTimedSound(soundTrack, buttonSoundName, buttonStart, node, buttonDuration)
    __appendTimedSound(soundTrack, fallingSoundName, fallingStart, node, __movieSpecDuration(spec, 'launch_sound_duration', fallingDuration))
    __appendTimedSound(soundTrack, hitSoundName, hitStart, node, __movieSpecDuration(spec, hitDurationKey, None))
    if len(soundTrack) == 0:
        return Sequence(Wait(0.1))
    return soundTrack


def __doSuitDrops(dropTargetPairs, npcs, npcDrops):
    toonTracks = Parallel()
    delay = 0.0
    alreadyDodged = 0
    alreadyTeased = 0
    for dropTargetPair in dropTargetPairs:
        drop = dropTargetPair[0]
        level = drop['level']
        objName = __getDropObjectName(level)
        propIndex = __getDropPropIndex(level, objName)
        target = dropTargetPair[1]
        track = __dropObjectForSingle(drop, delay, objName, level, alreadyDodged, alreadyTeased, npcs, target, npcDrops)
        if track:
            toonTracks.append(track)
            delay += TOON_DROP_DELAY
        hp = target['hp']
        if hp <= 0:
            if propIndex >= 3:
                alreadyTeased = 1
            else:
                alreadyDodged = 1

    return toonTracks


def __doGroupDrops(groupDrops):
    toonTracks = Parallel()
    delay = 0.0
    alreadyDodged = 0
    alreadyTeased = 0
    for drop in groupDrops:
        battle = drop['battle']
        level = drop['level']
        targets = drop['target']
        numTargets = len(targets)
        if numTargets == 0:
            # A group drop (e.g. the gag-shop sign) that fully missed its
            # accuracy roll produces no movie targets; skip it instead of
            # indexing an empty target list and crashing the client.
            continue
        centerPos = calcAvgSuitPos(drop)
        closestTarget = -1
        nearestDistance = 100000.0
        for i in range(numTargets):
            suit = drop['target'][i]['suit']
            suitPos = suit.getPos(battle)
            displacement = Vec3(centerPos)
            displacement -= suitPos
            distance = displacement.lengthSquared()
            if distance < nearestDistance:
                closestTarget = i
                nearestDistance = distance

        if closestTarget < 0:
            continue
        track = __dropGroupObject(drop, delay, closestTarget, alreadyDodged, alreadyTeased)
        if track:
            toonTracks.append(track)
            delay = delay + TOON_DROP_SUIT_DELAY
        hp = drop['target'][closestTarget]['hp']
        if hp <= 0:
            if __getDropPropIndex(level) >= 3:
                alreadyTeased = 1
            else:
                alreadyDodged = 1

    return toonTracks


def __dropGroupObject(drop, delay, closestTarget, alreadyDodged, alreadyTeased):
    level = drop['level']
    objName = __getDropObjectName(level)
    target = drop['target'][closestTarget]
    suit = drop['target'][closestTarget]['suit']
    npcDrops = {}
    npcs = []
    returnedParallel = __dropObject(drop, delay, objName, level, alreadyDodged, alreadyTeased, npcs, target, npcDrops)
    for i in range(len(drop['target'])):
        target = drop['target'][i]
        suitTrack = __createSuitTrack(drop, delay, level, alreadyDodged, alreadyTeased, target, npcs)
        if suitTrack:
            returnedParallel.append(suitTrack)

    return returnedParallel


def __dropObjectForSingle(drop, delay, objName, level, alreadyDodged, alreadyTeased, npcs, target, npcDrops):
    singleDropParallel = __dropObject(drop, delay, objName, level, alreadyDodged, alreadyTeased, npcs, target, npcDrops)
    suitTrack = __createSuitTrack(drop, delay, level, alreadyDodged, alreadyTeased, target, npcs)
    if suitTrack:
        singleDropParallel.append(suitTrack)
    return singleDropParallel


def __dropObject(drop, delay, objName, level, alreadyDodged, alreadyTeased, npcs, target, npcDrops):
    propIndex = __getDropPropIndex(level, objName)
    spec = __getDropMovieSpec(level)
    # Most drop props are authored facing the toons and get spun 90 degrees as
    # they fall.  The gag-shop sign is modeled to span the cog row as-is, so it
    # must land at the orientation it was built in (no spin).
    dropHRotate = __movieSpecNumber(spec, 'drop_h_rotate', 0 if objName in ('gagshop-sign', BELL_DROP_NAME) else 90)
    toon = drop['toon']
    repeatNPC = 0
    battle = drop['battle']
    # The Shipping Container uses the same prop when it is the only cog left.
    useCenteredBell = objName == BELL_DROP_NAME and __bellDropUsesCentered(battle)
    if 'npc' in drop:
        toon = drop['npc']
        if toon in npcDrops:
            repeatNPC = 1
        else:
            npcDrops[toon] = 1
        origHpr = Vec3(0, 0, 0)
    else:
        origHpr = toon.getHpr(battle)
    hpbonus = drop['hpbonus']
    suit = target['suit']
    hp = target['hp']
    hitSuit = hp > 0
    died = target['died']
    leftSuits = target['leftSuits']
    rightSuits = target['rightSuits']
    kbbonus = target['kbbonus']
    suitPos = suit.getPos(battle)
    majorObject = level >= 3
    if repeatNPC == 0:
        button = globalPropPool.getProp('button')
        buttonType = globalPropPool.getPropType('button')
        button2 = MovieUtil.copyProp(button)
        buttons = [button, button2]
        hands = toon.getLeftHands()
    centeredBellProp = __movieSpecString(spec, 'drop_centered_prop', BELL_DROP_CENTERED_PROP)
    loadName = centeredBellProp if useCenteredBell else objName
    object = globalPropPool.getProp(loadName)
    objectType = globalPropPool.getPropType(loadName)
    if objName == 'weight':
        object.setScale(object.getScale() * 0.75)
    elif objName == 'safe':
        object.setScale(object.getScale() * 0.85)
    node = object.node()
    node.setBounds(OmniBoundingVolume())
    node.setFinal(1)
    soundTrack = __getSoundTrack(level, hitSuit, toon, spec)
    if objName == SIGN_DROP_NAME and hitSuit:
        # Custom sign timing is still exact, but the editor/registry can now
        # override the button, falling whistle, and hit cue start frames.
        impactTime = delay + tObjectAppears + SIGN_FALL_TIME
        soundTrack = __makeCustomDropSoundTrack(spec, hitSuit, toon, hitSoundFiles[propIndex], impactTime)
    if objName == BELL_DROP_NAME and hitSuit:
        # Bell ring timing can now be moved from the editor.
        impactTime = delay + tObjectAppears + BELL_FALL_TIME
        soundTrack = __makeCustomDropSoundTrack(spec, hitSuit, toon, BELL_DROP_HIT_SOUND, impactTime)
    toonTrack = Sequence()
    if repeatNPC == 0:
        toonFace = Func(toon.headsUp, battle, suitPos)
        toonTrack.append(Wait(delay))
        toonTrack.append(toonFace)
        toonTrack.append(ActorInterval(toon, 'pushbutton'))
        toonTrack.append(Func(toon.loop, 'neutral'))
        toonTrack.append(Func(toon.setHpr, battle, origHpr))
    buttonTrack = Sequence()
    if repeatNPC == 0:
        buttonShow = Func(MovieUtil.showProps, buttons, hands)
        buttonScaleUp = LerpScaleInterval(button, 1.0, button.getScale(), startScale=Point3(0.01, 0.01, 0.01))
        buttonScaleDown = LerpScaleInterval(button, 1.0, Point3(0.01, 0.01, 0.01), startScale=button.getScale())
        buttonHide = Func(MovieUtil.removeProps, buttons)
        buttonTrack.append(Wait(delay))
        buttonTrack.append(buttonShow)
        buttonTrack.append(buttonScaleUp)
        buttonTrack.append(Wait(2.5))
        buttonTrack.append(buttonScaleDown)
        buttonTrack.append(buttonHide)
    objectTrack = Sequence()

    def posObject(object, suit, level, majorObject, miss, battle = battle):
        object.reparentTo(battle)
        if battle.isSuitLured(suit):
            suitPos, suitHpr = battle.getActorPosHpr(suit)
            object.setPos(suitPos)
            object.setHpr(suitHpr)
            if propIndex >= 3:
                object.setY(object.getY() + 2)
        else:
            object.setPos(suit.getPos(battle))
            object.setHpr(suit.getHpr(battle))
            if miss and propIndex >= 3:
                object.setY(object.getY(battle) + 5)
        if not majorObject:
            if not miss:
                shoulderHeight = shoulderHeights[suit.style.body] * suit.scale
                object.setZ(object.getPos(battle)[2] + shoulderHeight)
        object.setZ(object.getPos(battle)[2] + objZOffsets[propIndex])
        object.setX(object.getX() + __movieSpecNumber(spec, 'drop_object_x_offset', 0.0))
        object.setY(object.getY() + __movieSpecNumber(spec, 'drop_object_y_offset', 0.0))
        object.setZ(object.getZ() + __movieSpecNumber(spec, 'drop_object_z_offset', 0.0))

    objectTrack.append(Func(battle.movie.needRestoreRenderProp, object))
    objInit = Func(posObject, object, suit, level, majorObject, hp <= 0)
    objectTrack.append(Wait(delay + tObjectAppears))
    objectTrack.append(objInit)
    if hp > 0 or propIndex == 1 or propIndex == 2:
        if hasattr(object, 'getAnimControls'):
            animProp = ActorInterval(object, objName)
            shrinkProp = LerpScaleInterval(object, dShrink, Point3(0.01, 0.01, 0.01), startScale=object.getScale())
            objAnimShrink = ParallelEndTogether(animProp, shrinkProp)
            objectTrack.append(objAnimShrink)
        else:
            startingScale = objStartingScales[propIndex]
            object2 = MovieUtil.copyProp(object)
            posObject(object2, suit, level, majorObject, hp <= 0)
            endingPos = object2.getPos()
            startHpr = object2.getHpr()
            endH = startHpr[0] + dropHRotate
            if objName == SIGN_DROP_NAME:
                objAnimShrink = __makeSignDropSequence(object, endingPos, endH, startingScale)
            elif objName == BELL_DROP_NAME:
                objAnimShrink = __makeBellDropSequence(object, endingPos, endH, startingScale)
            else:
                startPos = Point3(endingPos[0], endingPos[1], endingPos[2] + 5)
                animProp = LerpPosInterval(object, landFrames[propIndex] / 24.0, endingPos, startPos=startPos)
                shrinkProp = LerpScaleInterval(object, dShrink, Point3(0.01, 0.01, 0.01), startScale=startingScale)
                bounceProp = Effects.createZBounce(object, 2, endingPos, 0.5, 1.5)
                objAnimShrink = Sequence(Func(object.setScale, startingScale), Func(object.setH, endH), animProp, bounceProp, Wait(1.5), shrinkProp)
            objectTrack.append(objAnimShrink)
            MovieUtil.removeProp(object2)
    elif hasattr(object, 'getAnimControls'):
        animProp = ActorInterval(object, objName, duration=landFrames[propIndex] / 24.0)

        def poseProp(prop, animName, level):
            prop.pose(animName, landFrames[propIndex])

        poseProp = Func(poseProp, object, objName, level)
        wait = Wait(1.0)
        shrinkProp = LerpScaleInterval(object, dShrinkOnMiss, Point3(0.01, 0.01, 0.01), startScale=object.getScale())
        objectTrack.append(animProp)
        objectTrack.append(poseProp)
        objectTrack.append(wait)
        objectTrack.append(shrinkProp)
    else:
        startingScale = objStartingScales[propIndex]
        object2 = MovieUtil.copyProp(object)
        posObject(object2, suit, level, majorObject, hp <= 0)
        endingPos = object2.getPos()
        startHpr = object2.getHpr()
        endH = startHpr[0] + dropHRotate
        if objName == SIGN_DROP_NAME:
            objAnimShrink = __makeSignDropSequence(object, endingPos, endH, startingScale)
        elif objName == BELL_DROP_NAME:
            objAnimShrink = __makeBellDropSequence(object, endingPos, endH, startingScale)
        else:
            startPos = Point3(endingPos[0], endingPos[1], endingPos[2] + 5)
            animProp = LerpPosInterval(object, landFrames[propIndex] / 24.0, endingPos, startPos=startPos)
            shrinkProp = LerpScaleInterval(object, dShrinkOnMiss, Point3(0.01, 0.01, 0.01), startScale=startingScale)
            bounceProp = Effects.createZBounce(object, 2, endingPos, 0.5, 1.5)
            objAnimShrink = Sequence(Func(object.setScale, startingScale), Func(object.setH, endH), animProp, bounceProp, Wait(1.5), shrinkProp)
        objectTrack.append(objAnimShrink)
        MovieUtil.removeProp(object2)
    objectTrack.append(Func(MovieUtil.removeProp, object))
    objectTrack.append(Func(battle.movie.clearRenderProp, object))
    dropShadow = MovieUtil.copyProp(suit.getShadowJoint())
    dropShadow.setScale(__dropShadowScale(spec, propIndex, objName, useCenteredBell))

    def posShadow(dropShadow = dropShadow, suit = suit, battle = battle, hp = hp, level = level, objName = objName, useCenteredBell = useCenteredBell):
        dropShadow.reparentTo(battle)
        if battle.isSuitLured(suit):
            suitPos, suitHpr = battle.getActorPosHpr(suit)
            dropShadow.setPos(suitPos)
            dropShadow.setHpr(suitHpr)
            if propIndex >= 3:
                dropShadow.setY(dropShadow.getY() + __movieSpecNumber(spec, 'drop_shadow_lured_y_offset', 2.0))
        else:
            dropShadow.setPos(suit.getPos(battle))
            dropShadow.setHpr(suit.getHpr(battle))
            if hp <= 0 and propIndex >= 3:
                dropShadow.setY(dropShadow.getY(battle) + __movieSpecNumber(spec, 'drop_shadow_miss_y_offset', 5.0))
        defaultXOffset = BELL_SHADOW_X_OFFSET if objName == BELL_DROP_NAME and not useCenteredBell else 0.0
        dropShadow.setX(dropShadow.getX() + __movieSpecNumber(spec, 'drop_shadow_x_offset', defaultXOffset))
        dropShadow.setY(dropShadow.getY() + __movieSpecNumber(spec, 'drop_shadow_y_offset', 0.0))
        dropShadow.setZ(dropShadow.getZ() + __movieSpecNumber(spec, 'drop_shadow_z_offset', 0.5))

    shadowTrack = Sequence(Wait(delay + tButtonPressed), Func(battle.movie.needRestoreRenderProp, dropShadow), Func(posShadow), LerpScaleInterval(dropShadow, tObjectAppears - tButtonPressed, dropShadow.getScale(), startScale=Point3(0.01, 0.01, 0.01)), Wait(0.3), Func(MovieUtil.removeProp, dropShadow), Func(battle.movie.clearRenderProp, dropShadow))
    return Parallel(toonTrack, soundTrack, buttonTrack, objectTrack, shadowTrack)


def __createSuitTrack(drop, delay, level, alreadyDodged, alreadyTeased, target, npcs):
    propIndex = __getDropPropIndex(level)
    toon = drop['toon']
    if 'npc' in drop:
        toon = drop['npc']
    battle = drop['battle']
    majorObject = propIndex >= 3
    suit = target['suit']
    hp = target['hp']
    hitSuit = hp > 0
    died = target['died']
    revived = target['revived']
    leftSuits = target['leftSuits']
    rightSuits = target['rightSuits']
    kbbonus = target['kbbonus']
    hpbonus = drop['hpbonus']
    if hp > 0:
        suitTrack = Sequence()
        showDamage = Func(suit.showHpText, -hp, openEnded=0)
        updateHealthBar = Func(suit.updateHealthBar, hp)
        if majorObject:
            anim = 'flatten'
        else:
            anim = 'drop-react'
        suitReact = ActorInterval(suit, anim)
        suitTrack.append(Wait(delay + tObjectAppears))
        suitTrack.append(showDamage)
        suitTrack.append(updateHealthBar)
        suitGettingHit = Parallel(suitReact)
        if level == UBER_GAG_LEVEL_INDEX:
            gotHitSound = globalBattleSoundCache.getSound('AA_drop_boat_cog.ogg')
            suitGettingHit.append(SoundInterval(gotHitSound, node=toon))
        suitTrack.append(suitGettingHit)
        bonusTrack = None
        if hpbonus > 0:
            bonusTrack = Sequence(Wait(delay + tObjectAppears + 0.75), Func(suit.showHpText, -hpbonus, 1, openEnded=0), Func(suit.updateHealthBar, hpbonus))
        if revived != 0:
            suitTrack.append(MovieUtil.createSuitReviveTrack(suit, toon, battle, npcs))
        elif died != 0:
            suitTrack.append(MovieUtil.createSuitDeathTrack(suit, toon, battle, npcs))
        else:
            suitTrack.append(Func(suit.loop, 'neutral'))
        if bonusTrack != None:
            suitTrack = Parallel(suitTrack, bonusTrack)
    elif kbbonus == 0:
        suitTrack = Sequence(Wait(delay + tObjectAppears), Func(MovieUtil.indicateMissed, suit, 0.6), Func(suit.loop, 'neutral'))
    else:
        if alreadyDodged > 0:
            return
        if propIndex >= 3:
            if alreadyTeased > 0:
                return
            else:
                suitTrack = MovieUtil.createSuitTeaseMultiTrack(suit, delay=delay + tObjectAppears)
        else:
            suitTrack = MovieUtil.createSuitDodgeMultitrack(delay + tSuitDodges, suit, leftSuits, rightSuits)
    return suitTrack
