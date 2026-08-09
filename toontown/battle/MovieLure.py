"""Compatibility loader for a battle module whose source file was lost.

The previous startup patch tried to load the preserved bytecode from
``__pycache__``.  That is unsafe because importing this source file can cause
Python to overwrite that same cache entry with the loader itself.  Keep the
real preserved bytecode in ``_preserved_pyc`` instead and load it from there.
"""

import importlib.machinery
import importlib.util
import os
import sys


_MODULE_NAME = os.path.splitext(os.path.basename(__file__))[0]
_PRESERVED_DIR = os.path.join(os.path.dirname(__file__), '_preserved_pyc')
_PRESERVED_FILE = os.path.join(_PRESERVED_DIR, _MODULE_NAME + '.cpython-39.pyc')


def _load_preserved_module():
    if not os.path.exists(_PRESERVED_FILE):
        raise ModuleNotFoundError(
            'Missing preserved bytecode for %s at %s' % (_MODULE_NAME, _PRESERVED_FILE)
        )

    cache_tag = getattr(sys.implementation, 'cache_tag', '')
    if cache_tag and cache_tag != 'cpython-39':
        raise RuntimeError(
            '%s requires the preserved Python 3.9 bytecode, but this runtime is %s. '
            'Run the game with the Panda3D Python 3.9 runtime used by Open Toontown.'
            % (_MODULE_NAME, cache_tag)
        )

    preserved_name = (__package__ or 'toontown.battle') + '._preserved_' + _MODULE_NAME
    loader = importlib.machinery.SourcelessFileLoader(preserved_name, _PRESERVED_FILE)
    spec = importlib.util.spec_from_file_location(preserved_name, _PRESERVED_FILE, loader=loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[preserved_name] = module
    loader.exec_module(module)
    return module


_preserved_module = _load_preserved_module()

for _key, _value in _preserved_module.__dict__.items():
    if _key in ('__name__', '__package__', '__loader__', '__spec__', '__file__', '__cached__'):
        continue
    globals()[_key] = _value

__all__ = [name for name in globals() if not name.startswith('_')]


# --- Teleport Hole Trap lure activation override ---
# Preserve every stock lure/trap reaction and only replace the reaction for the
# inserted level-6 Teleport Hole Trap gag.
from panda3d.core import Point3, Vec4, TransparencyAttrib

TELEPORT_HOLE_TRAP_LEVEL = 5
TELEPORT_HOLE_TRAP_NAME = 'teleporthole'
TELEPORT_HOLE_FALL_SOUND = 'teleport_hole_fall.ogg'
TELEPORT_HOLE_VISUAL_SCALE = Point3(1.025, 1.025, 1.025)
TELEPORT_HOLE_TRAP_DISTANCE_FACTOR = 1.15
TELEPORT_HOLE_CENTER_TAG = 'teleportHoleLocalCenter'
_ORIGINAL_CREATE_SUIT_DAMAGE_TRACK = _preserved_module.__dict__.get('__createSuitDamageTrack')


def _isTeleportHoleTrapOnSuit(suit, trapProp):
    try:
        trapLevel = int(suit.battleTrap)
        trapTrackNames = ToontownBattleGlobals.AvProps[ToontownBattleGlobals.TRAP_TRACK]
        if 0 <= trapLevel < len(trapTrackNames) and trapTrackNames[trapLevel] == TELEPORT_HOLE_TRAP_NAME:
            return True
        if trapLevel == TELEPORT_HOLE_TRAP_LEVEL:
            return True
    except Exception:
        pass
    try:
        return trapProp is not None and not trapProp.isEmpty() and trapProp.getName() == TELEPORT_HOLE_TRAP_NAME
    except Exception:
        return False


def _prepareTeleportHoleProp(prop):
    if prop is None or prop.isEmpty():
        return
    prop.setName(TELEPORT_HOLE_TRAP_NAME)
    prop.setBin('shadow', 0)
    prop.setDepthTest(0)
    prop.setDepthWrite(0)
    prop.setTwoSided(1)
    try:
        prop.setTransparency(TransparencyAttrib.MAlpha)
    except Exception:
        pass


def _teleportHoleCloseInterval(prop, duration=0.8):
    try:
        return ActorInterval(prop, TELEPORT_HOLE_TRAP_NAME, startTime=3.1, endTime=3.4, duration=duration)
    except Exception:
        return Wait(duration)


def _poseTeleportHoleOpen(prop):
    if prop is None or prop.isEmpty():
        return
    try:
        frameCount = prop.getNumFrames(TELEPORT_HOLE_TRAP_NAME)
        openFrame = int(max(0, frameCount - 1) * (3.1 / 3.4))
        prop.pose(TELEPORT_HOLE_TRAP_NAME, min(max(0, openFrame), max(0, frameCount - 1)))
    except Exception:
        pass


def _getTeleportHoleVisualCenter(prop, other):
    """Return the open hole's visual center in ``other`` coordinates."""
    localCenter = None
    try:
        if prop.hasPythonTag(TELEPORT_HOLE_CENTER_TAG):
            localCenter = prop.getPythonTag(TELEPORT_HOLE_CENTER_TAG)
    except Exception:
        pass
    if localCenter is None:
        localCenter = getattr(prop, '_teleportHoleLocalCenter', None)
    if localCenter is None:
        return prop.getPos(other)

    centerNode = prop.attachNewNode('TeleportHoleVisualCenter')
    try:
        centerNode.setPos(localCenter)
        return Point3(centerNode.getPos(other))
    finally:
        centerNode.removeNode()


def _removeTeleportHoleTrapFromBattle(battle, suit, trapProp):
    # The stock trap removal path can briefly show/restore the prop as it clears
    # trap state.  For Teleport Hole we hide first and remove it after clearing
    # the battle trap so it cannot pop back in after the Cog falls.
    try:
        if trapProp is not None and not trapProp.isEmpty():
            trapProp.hide()
    except Exception:
        pass
    try:
        battle.removeTrap(suit)
    except Exception:
        pass
    try:
        suit.battleTrap = NO_TRAP
        suit.battleTrapProp = None
        suit.battleTrapIsFresh = 0
    except Exception:
        pass
    try:
        MovieUtil.removeProp(trapProp)
    except Exception:
        pass


def __createTeleportHoleSuitDamageTrack(battle, suit, hp, lure, trapProp):
    if trapProp is None or trapProp.isEmpty():
        return Func(suit.loop, 'neutral')

    trapProp.wrtReparentTo(battle)
    result = Sequence()

    def reparentTrap(trapProp=trapProp, battle=battle):
        if trapProp and not trapProp.isEmpty():
            trapProp.wrtReparentTo(battle)
            _prepareTeleportHoleProp(trapProp)

    result.append(Func(reparentTrap))

    if suit.battleTrapIsFresh == 1:
        # The placement movie already put the prop in the right spot.  Do not
        # hide/reparent/re-show it here; doing that caused the hole to jump and
        # pop back in when the lure movie started.
        _poseTeleportHoleOpen(trapProp)
        trapProp.setScale(TELEPORT_HOLE_VISUAL_SCALE)

    # The portal model's origin sits at its rear edge.  Targeting that origin
    # left the Cog standing at the front of the visible hole.  Drive every
    # vertical move through the actual visual center instead.
    holeCenter = _getTeleportHoleVisualCenter(trapProp, battle)
    sinkPos = Point3(holeCenter)
    dropPos = Point3(holeCenter)
    landPos = Point3(holeCenter)
    sinkPos.setZ(sinkPos.getZ() - 9.1)
    dropPos.setZ(dropPos.getZ() + 15)

    trapTrack = Sequence(Wait(2.4), Parallel(LerpScaleInterval(trapProp, 0.8, Point3(0.01, 0.01, 0.01)), _teleportHoleCloseInterval(trapProp, 0.8)))
    moveTrack = Sequence(Wait(2.2),
                         LerpPosInterval(suit, 0.4, sinkPos, other=battle),
                         Func(suit.setPos, battle, dropPos),
                         Func(suit.wrtReparentTo, hidden),
                         Wait(1.6),
                         Func(suit.wrtReparentTo, battle),
                         LerpPosInterval(suit, 0.3, landPos, other=battle))
    animTrack = Sequence(getSplicedLerpAnimsTrack(suit, 'flail', 0.7, 0.25),
                         Func(trapProp.setColor, Vec4(0, 0, 0, 1)),
                         ActorInterval(suit, 'flail', startTime=0.7, endTime=0),
                         ActorInterval(suit, 'neutral', duration=0.5),
                         ActorInterval(suit, 'flail', startTime=1.1),
                         Wait(1.1),
                         ActorInterval(suit, 'slip-forward', duration=2.1))
    damageTrack = Sequence(Wait(3.5), Func(suit.showHpText, -hp, openEnded=0), Func(suit.updateHealthBar, hp))
    soundTrack = Sequence(Wait(2.2),
                          SoundInterval(globalBattleSoundCache.getSound(TELEPORT_HOLE_FALL_SOUND), node=suit))
    result.append(Parallel(trapTrack, moveTrack, animTrack, damageTrack, soundTrack))
    suit.battleTrapProp = trapProp
    result.append(Func(_removeTeleportHoleTrapFromBattle, battle, suit, trapProp))
    result.append(Func(battle.unlureSuit, suit))
    result.append(__createSuitResetPosTrack(suit, battle))
    result.append(Func(suit.loop, 'neutral'))
    return result


def __createSuitDamageTrack(battle, suit, hp, lure, trapProp):
    if _isTeleportHoleTrapOnSuit(suit, trapProp):
        return __createTeleportHoleSuitDamageTrack(battle, suit, hp, lure, trapProp)
    return _ORIGINAL_CREATE_SUIT_DAMAGE_TRACK(battle, suit, hp, lure, trapProp)


# Patch the preserved module's globals so its existing lure functions call this.
globals()['__createSuitDamageTrack'] = __createSuitDamageTrack
if _preserved_module is not None:
    _preserved_module.__dict__['__createSuitDamageTrack'] = __createSuitDamageTrack


# --- Counterfeit Promotion lure (LURE track inserted slot, expanded index 3) ---
# Battle movie data carries the expanded nine-level indexes (0-8).  The
# patched dispatcher below routes expanded levels 3 and 5 to the custom
# Counterfeit Promotion and Flunky Lure movies and passes every stock lure
# through UNCHANGED: the preserved bytecode's __doLureLevel already calls
# getSourceGagLevel itself (it was recompiled with the translation baked in),
# so translating here too double-shifted the level and sent group lures into
# single-target movies (Hypno-Goggles crashed in __lureTenDollar with
# "list indices must be integers or slices, not str").
from toontown.toonbase import TTLocalizer
from toontown.toonbase import GagBattleRegistry

PROMOTION_LETTER_LURE_LEVEL = ToontownBattleGlobals.PROMOTION_LETTER_LURE_LEVEL
PROMOTION_LETTER_TOSS_ANIM = 'promotionletter-toss'
PROMOTION_LETTER_FALLBACK_TOSS_ANIM = 'toss'
PROMOTION_LETTER_REACH_ANIM_DURATION = 3.5
PROMOTION_LETTER_DEMOTED_TEXT_TIME = 1.1
# The animated letter launches like the Bottle Rocket: it mounts in the
# Toon's hand at the swap frame, then immediately breaks off into a world
# (battle) space "flight root" aimed at the Cog so the -chan plays out in the
# world instead of following the hand.
PROMOTION_LETTER_FLIGHT_TAG = 'promotionLetterFlightRoot'
PROMOTION_LETTER_FLOOR_CORRECTION_TAG = 'promotionLetterFloorCorrection'
PROMOTION_LETTER_FLOOR_CLEARANCE = 0.02

_PROMOTION_LETTER_SPEC_DEFAULTS = {
    'static_prop': 'fakepromotionletter-static',
    'animated_prop': 'fakepromotionletter',
    'prop_anim': 'fakepromotionletter',
    'wave_prop_spawn_frame': 2,
    'prop_swap_frame': 64,
    'fps': 24,
}

_ORIGINAL_DO_LURE_LEVEL = _preserved_module.__dict__.get('__doLureLevel')

FLUNKY_LURE_LEVEL = ToontownBattleGlobals.FLUNKY_LURE_LEVEL
FLUNKY_LURE_PROP = 'flunky-lure'
FLUNKY_LURE_HEARTS_MODEL = 'phase_4/models/props/tt_m_ara_ext_heart'
_FLUNKY_LURE_SPEC_DEFAULTS = {
    'prop_spawn_time': 1.0,
    'prop_grow_time': 0.6,
    'prop_shrink_time': 0.5,
    'prop_scale': 0.75,
    'prop_distance_from_suit': 7.0,
    'prop_heading_offset': 0.0,
    'suit_start_time': 2.0,
    'suit_anim_duration': 3.1,
    'suit_move_delay': 1.7,
    'suit_move_duration': 0.7,
    'hearts_scale': 0.36,
    'hearts_radius': 0.85,
    'hearts_height': 0.7,
    'hearts_spin_period': 1.4,
}


def _promotionLetterSpec():
    spec = dict(_PROMOTION_LETTER_SPEC_DEFAULTS)
    try:
        registrySpec = GagBattleRegistry.getMovieLevelSpec('LURE', PROMOTION_LETTER_LURE_LEVEL)
        if isinstance(registrySpec, dict):
            spec.update(registrySpec)
    except Exception as error:
        notify.warning('Counterfeit Promotion: could not read registry movie spec: %s' % error)
    return spec


def _specInt(spec, key, default):
    try:
        return int(round(float(spec.get(key, default))))
    except Exception:
        return int(default)


def _specFloat(spec, key, default):
    try:
        return float(spec.get(key, default))
    except Exception:
        return float(default)


def _toonHasAnim(toon, animName):
    try:
        return bool(toon.getAnimControls(animName))
    except Exception:
        return False


def _getLureDemotionFromMovieHp(hp):
    # The AI encodes the demotion in the lure target's hp column: a plain
    # successful lure is -1, a demoting Counterfeit Promotion is -(1 + levels).
    try:
        hp = int(hp)
    except Exception:
        return 0
    if hp <= -2:
        return -hp - 1
    return 0


def _releasePromotionLetterToWorld(letterActor, toon, suit, battle, propAnimName):
    if letterActor is None or letterActor.isEmpty():
        return
    # Mount at the hand so the animated letter starts exactly where the
    # static one was held...
    hands = toon.getRightHands()
    letterActor.reparentTo(hands[0] if hands else toon)
    letterActor.setPosHpr(0, 0, 0, 0, 0, 0)
    letterActor.show()
    if propAnimName:
        try:
            letterActor.pose(propAnimName, 0)
        except Exception:
            pass
    # ...then break it off into battle space: freeze the launch position and
    # aim it at the Cog, so the -chan flies through the world instead of
    # riding along with the rest of the toss animation.
    launchPos = letterActor.getPos(battle)
    try:
        aimPos = MovieUtil.avatarFacePoint(suit, other=battle)
    except Exception:
        aimPos = suit.getPos(battle)
    flatAim = Point3(aimPos)
    flatAim.setZ(launchPos.getZ())
    flightRoot = battle.attachNewNode(PROMOTION_LETTER_FLIGHT_TAG)
    flightRoot.setPos(battle, launchPos)
    if (flatAim - launchPos).lengthSquared() > 0.0001:
        flightRoot.lookAt(battle, flatAim)
    else:
        flightRoot.setHpr(battle, letterActor.getHpr(battle))
    # Keep floor correction separate from the Actor channel.  The exported
    # channel is relative to the release hand, whose height changes with Toon
    # body/animation.  This child raises only the world-space flight result and
    # therefore preserves exact hand alignment at frame zero.
    floorCorrection = flightRoot.attachNewNode(PROMOTION_LETTER_FLOOR_CORRECTION_TAG)
    letterActor.reparentTo(floorCorrection)
    letterActor.setPosHpr(0, 0, 0, 0, 0, 0)
    letterActor.setPythonTag(PROMOTION_LETTER_FLIGHT_TAG, flightRoot)
    letterActor.setPythonTag(PROMOTION_LETTER_FLOOR_CORRECTION_TAG, floorCorrection)


def _updatePromotionLetterFloor(_value, letterActor, battle):
    """Keep evaluated letter geometry above battle-local Z=0.

    Subtracting the existing correction from the measured bound gives the raw
    animated minimum, so the correction may move back down when the tumbling
    letter rotates away from the floor instead of accumulating every frame.
    """
    if letterActor is None or letterActor.isEmpty():
        return
    try:
        if not letterActor.hasPythonTag(PROMOTION_LETTER_FLOOR_CORRECTION_TAG):
            return
        correction = letterActor.getPythonTag(PROMOTION_LETTER_FLOOR_CORRECTION_TAG)
        if correction is None or correction.isEmpty():
            return
        # Character bounds are cached and otherwise still describe frame zero.
        # Force the one-joint Actor bundle to evaluate the frame selected by
        # ActorInterval before measuring its visible result.
        if hasattr(letterActor, 'getPartNames'):
            for partName in letterActor.getPartNames():
                letterActor.getPartBundle(partName).forceUpdate()
        if hasattr(letterActor, 'forceRecomputeBounds'):
            letterActor.forceRecomputeBounds()
        bounds = letterActor.getTightBounds(battle)
        if not bounds:
            return
        current = correction.getZ()
        rawMinimum = bounds[0].getZ() - current
        correction.setZ(max(0.0, PROMOTION_LETTER_FLOOR_CLEARANCE - rawMinimum))
    except Exception as error:
        notify.warning('Counterfeit Promotion: could not update floor contact: %s' % error)


def _cleanupPromotionLetter(letterActor):
    if letterActor is None:
        return
    flightRoot = None
    try:
        if letterActor.hasPythonTag(PROMOTION_LETTER_FLOOR_CORRECTION_TAG):
            letterActor.clearPythonTag(PROMOTION_LETTER_FLOOR_CORRECTION_TAG)
        if letterActor.hasPythonTag(PROMOTION_LETTER_FLIGHT_TAG):
            flightRoot = letterActor.getPythonTag(PROMOTION_LETTER_FLIGHT_TAG)
            letterActor.clearPythonTag(PROMOTION_LETTER_FLIGHT_TAG)
    except Exception:
        flightRoot = None
    MovieUtil.removeProp(letterActor)
    if flightRoot is not None and not flightRoot.isEmpty():
        flightRoot.removeNode()


def _applyLocalSuitDemotion(suit, demotion):
    # Client-side preview during the movie; the AI broadcasts the
    # authoritative setLevelDist once every client reports the movie done.
    try:
        if suit.isEmpty():
            return
        newLevel = max(0, suit.getLevel() - demotion)
        if newLevel == suit.getLevel():
            return
        suit.setLevel(newLevel)
        suit.updateHealthBar(0, forceUpdate=1)
    except Exception as error:
        notify.warning('Counterfeit Promotion: could not preview demotion: %s' % error)


def __lurePromotionLetter(lure):
    toon = lure['toon']
    target = lure['target']
    battle = lure['battle']
    sidestep = lure['sidestep']
    hp = target['hp']
    kbbonus = target['kbbonus']
    suit = target['suit']
    died = target['died']
    revived = target['revived']
    targetPos = suit.getPos(battle)
    trapProp = suit.battleTrapProp
    spec = _promotionLetterSpec()
    demotion = _getLureDemotionFromMovieHp(hp)

    staticProp = globalPropPool.getProp(spec.get('static_prop') or 'fakepromotionletter-static')
    staticProp2 = MovieUtil.copyProp(staticProp)
    staticProps = [staticProp, staticProp2]
    hands = toon.getRightHands()
    letterActor = None
    propAnimName = spec.get('prop_anim') or ''
    try:
        letterActor = globalPropPool.getProp(spec.get('animated_prop') or 'fakepromotionletter')
    except Exception as error:
        notify.warning('Counterfeit Promotion: could not load animated letter: %s' % error)
    if letterActor is not None and not hasattr(letterActor, 'getNumFrames'):
        # Registered as a plain model (missing -chan); treat as no flight anim.
        propAnimName = ''

    waveName = 'wave'
    waveFrames = max(int(toon.getNumFrames(waveName) or 1), 1)
    waveRate = float(toon.getFrameRate(waveName) or spec.get('fps') or 24.0)
    spawnFrame = min(max(_specInt(spec, 'wave_prop_spawn_frame', 2), 0), waveFrames - 1)

    if _toonHasAnim(toon, PROMOTION_LETTER_TOSS_ANIM):
        tossName = PROMOTION_LETTER_TOSS_ANIM
        tossFrames = max(int(toon.getNumFrames(tossName) or 1), 1)
        swapFrame = min(max(_specInt(spec, 'prop_swap_frame', 64), 0), tossFrames - 1)
    else:
        # This Toon body type has no exported promotionletter-toss yet; play
        # the stock toss so the battle still reads correctly.
        tossName = PROMOTION_LETTER_FALLBACK_TOSS_ANIM
        tossFrames = max(int(toon.getNumFrames(tossName) or 1), 1)
        swapFrame = min(max(int(tossFrames * 0.6), 0), tossFrames - 1)
        notify.warning('Counterfeit Promotion: %s missing on this toon, using %s' % (PROMOTION_LETTER_TOSS_ANIM, tossName))
    tossRate = float(toon.getFrameRate(tossName) or spec.get('fps') or 24.0)

    waveDuration = waveFrames / waveRate
    swapTime = waveDuration + swapFrame / tossRate
    letterFlightDuration = 0.0
    if letterActor is not None and propAnimName:
        try:
            letterFlightDuration = max(float(letterActor.getDuration(propAnimName)), 0.0)
        except Exception:
            letterFlightDuration = 0.0
    suitDelay = swapTime + letterFlightDuration

    def swapToAnimatedLetter(staticProps=staticProps, letterActor=letterActor, toon=toon, suit=suit, battle=battle, propAnimName=propAnimName):
        if letterActor is not None and not letterActor.isEmpty():
            MovieUtil.removeProps(staticProps)
            _releasePromotionLetterToWorld(letterActor, toon, suit, battle, propAnimName)

    toonTrack = Sequence(Func(toon.headsUp, battle, targetPos))
    if spawnFrame > 0:
        toonTrack.append(ActorInterval(toon, waveName, startFrame=0, endFrame=spawnFrame - 1))
    handPos = spec.get('hand_pos')
    handHpr = spec.get('hand_hpr')
    if handPos or handHpr:
        toonTrack.append(Func(MovieUtil.showProps, staticProps, hands,
                              Point3(*(handPos or (0, 0, 0))), Point3(*(handHpr or (0, 0, 0)))))
    else:
        toonTrack.append(Func(MovieUtil.showProps, staticProps, hands))
    toonTrack.append(ActorInterval(toon, waveName, startFrame=spawnFrame, endFrame=waveFrames - 1))
    if swapFrame > 0:
        toonTrack.append(ActorInterval(toon, tossName, startFrame=0, endFrame=swapFrame - 1))
    toonTrack.append(Func(swapToAnimatedLetter))
    toonTrack.append(ActorInterval(toon, tossName, startFrame=swapFrame, endFrame=tossFrames - 1))
    toonTrack.append(Func(toon.loop, 'neutral'))

    # The letter flies out on its own -chan, then lies in front of the Toon
    # until the Cog has walked up to grab it.
    letterTrack = Sequence(Wait(swapTime))
    if letterActor is not None and propAnimName and letterFlightDuration > 0:
        letterTrack.append(Parallel(
            ActorInterval(letterActor, propAnimName),
            LerpFunctionInterval(
                _updatePromotionLetterFloor,
                fromData=0.0,
                toData=1.0,
                duration=letterFlightDuration,
                extraArgs=[letterActor, battle],
            ),
        ))
        letterTrack.append(Func(_updatePromotionLetterFloor, 1.0, letterActor, battle))
    letterTrack.append(Wait(PROMOTION_LETTER_REACH_ANIM_DURATION + 0.5))
    if letterActor is not None:
        letterTrack.append(Func(_cleanupPromotionLetter, letterActor))
    letterTrack.append(Func(MovieUtil.removeProps, staticProps))

    tracks = Parallel(toonTrack, letterTrack)
    if spec.get('launch_sound'):
        tracks.append(getSoundTrack(spec.get('launch_sound'), delay=swapTime, node=toon))
    if spec.get('land_sound'):
        tracks.append(getSoundTrack(spec.get('land_sound'), delay=suitDelay, node=toon))

    if sidestep == 0 and (kbbonus == 1 or hp > 0):
        suitTrack = Sequence()
        opos, ohpr = battle.getActorPosHpr(suit)
        reachDist = MovieUtil.SUIT_LURE_DISTANCE
        reachPos = Point3(opos[0], opos[1] - reachDist, opos[2])
        suitTrack.append(Func(suit.loop, 'neutral'))
        suitTrack.append(Wait(suitDelay))
        suitName = suit.getStyleName()
        luredPos, luredHpr = battle.getActorPosHpr(suit)
        luredPos.setY(luredPos.getY() + MovieUtil.SUIT_EXTRA_REACH_DISTANCE)
        if suitName in MovieUtil.largeSuits:
            moveTrack = lerpSuit(suit, 0.0, PROMOTION_LETTER_REACH_ANIM_DURATION / 2.5, luredPos, battle, trapProp)
            reachTrack = ActorInterval(suit, 'reach', duration=PROMOTION_LETTER_REACH_ANIM_DURATION)
            suitTrack.append(Parallel(moveTrack, reachTrack))
        else:
            suitTrack.append(ActorInterval(suit, 'reach', duration=PROMOTION_LETTER_REACH_ANIM_DURATION))
        if trapProp:
            suitTrack.append(Func(trapProp.wrtReparentTo, battle))
        suitTrack.append(Func(suit.setPos, battle, reachPos))
        if trapProp:
            suitTrack.append(Func(trapProp.wrtReparentTo, suit))
            suit.battleTrapProp = trapProp
        suitTrack.append(Func(suit.loop, 'neutral'))
        suitTrack.append(Func(battle.lureSuit, suit))
        if hp > 0:
            suitTrack.append(__createSuitDamageTrack(battle, suit, hp, lure, trapProp))
        if demotion > 0 and died == 0:
            suitTrack.append(Func(suit.showHpString, TTLocalizer.SuitDemoted, PROMOTION_LETTER_DEMOTED_TEXT_TIME, 1.0))
            suitTrack.append(Wait(PROMOTION_LETTER_DEMOTED_TEXT_TIME))
            suitTrack.append(Func(_applyLocalSuitDemotion, suit, demotion))
        if revived != 0:
            suitTrack.append(MovieUtil.createSuitReviveTrack(suit, toon, battle))
        elif died != 0:
            suitTrack.append(MovieUtil.createSuitDeathTrack(suit, toon, battle))
        tracks.append(suitTrack)
    else:
        tracks.append(Sequence(Wait(suitDelay + 0.2), Func(MovieUtil.indicateMissed, suit)))
    return tracks


def _flunkyLureSpec():
    spec = dict(_FLUNKY_LURE_SPEC_DEFAULTS)
    try:
        registrySpec = GagBattleRegistry.getMovieLevelSpec('LURE', FLUNKY_LURE_LEVEL)
        if isinstance(registrySpec, dict):
            spec.update(registrySpec)
    except Exception as error:
        notify.warning('Flunky Lure: could not read registry movie spec: %s' % error)
    return spec


def _getFlunkyLureTargets(lure):
    targets = list(lure.get('target') or [])
    battle = lure['battle']
    activeSuits = list(getattr(battle, 'activeSuits', ()))
    try:
        selectedIndex = int(lure.get('selectedTargetIndex', -1))
    except Exception:
        selectedIndex = -1
    if selectedIndex < 0 or selectedIndex >= len(activeSuits):
        return targets[:2]

    desiredSuits = [activeSuits[selectedIndex]]
    if selectedIndex + 1 < len(activeSuits):
        desiredSuits.append(activeSuits[selectedIndex + 1])
    elif selectedIndex - 1 >= 0:
        desiredSuits.append(activeSuits[selectedIndex - 1])

    bySuit = {}
    for target in targets:
        suit = target.get('suit')
        if suit is not None:
            bySuit[suit] = target
    return [bySuit[suit] for suit in desiredSuits if suit in bySuit]


def _placeFlunkyLureProp(prop, battle, toon, selectedSuit, distance, headingOffset):
    toonPos = toon.getPos(battle)
    suitPos = selectedSuit.getPos(battle)
    towardToon = Vec3(toonPos - suitPos)
    towardToon.setZ(0)
    if towardToon.lengthSquared() < 0.0001:
        towardToon = Vec3(0, -1, 0)
    else:
        towardToon.normalize()
    propPos = Point3(suitPos + towardToon * distance)
    propPos.setZ(suitPos.getZ())
    prop.reparentTo(battle)
    prop.setPos(battle, propPos)
    prop.lookAt(battle, suitPos)
    prop.setH(prop.getH() + headingOffset)
    prop.show()


def _getFlunkySuitDestination(suit, battle):
    # Every lured suit steps forward from its OWN battle position by the
    # stock lure distance (same math as the dollar-bill/hypno movies).  This
    # keeps multiple lured suits spaced apart and leaves them exactly where
    # the rest of the battle system expects lured suits to stand.
    opos, ohpr = battle.getActorPosHpr(suit)
    return Point3(opos[0], opos[1] - MovieUtil.SUIT_LURE_DISTANCE, opos[2])


def _makeFlunkyLureHearts(scale, radius):
    root = NodePath('flunkyLureHearts')
    heartModel = loader.loadModel(FLUNKY_LURE_HEARTS_MODEL)
    for angle in (0, 120, 240):
        pivot = root.attachNewNode('heartPivot')
        pivot.setH(angle)
        heart = heartModel.copyTo(pivot)
        heart.setPos(radius, 0, 0)
        heart.setScale(scale)
        heart.setBillboardPointEye()
    heartModel.removeNode()
    root.setBin('fixed', 90)
    root.setDepthTest(0)
    root.setDepthWrite(0)
    return root


def _attachFlunkyHearts(heartsRoot, suit, heightOffset):
    # Keep the orbit in the Cog's coordinate system instead of parenting it
    # to head geometry.  Head nodes have model-specific offsets, rotations,
    # and inherited scales (especially the Name Dropper/Number Cruncher head),
    # which can throw the whole effect off-center or distort its apparent size.
    try:
        if heartsRoot.isEmpty() or suit.isEmpty():
            return
        heartsRoot.reparentTo(suit)
        heartsRoot.setPos(0, 0, max(0.0, suit.getHeight()) + heightOffset)
        heartsRoot.setHpr(0, 0, 0)
    except Exception as error:
        notify.warning('Flunky Lure: could not attach hearts: %s' % error)


def _removeFlunkyHearts(heartsRoot):
    if heartsRoot is not None and not heartsRoot.isEmpty():
        heartsRoot.removeNode()


def _createFlunkyHeartsTrack(suit, delay, duration, spec):
    heartsScale = _specFloat(spec, 'hearts_scale', 0.36)
    heartsRadius = _specFloat(spec, 'hearts_radius', 0.85)
    heartsHeight = _specFloat(spec, 'hearts_height', 0.7)
    spinPeriod = max(_specFloat(spec, 'hearts_spin_period', 1.4), 0.1)
    heartsRoot = _makeFlunkyLureHearts(heartsScale, heartsRadius)
    laps = max(duration / spinPeriod, 1.0)
    return Sequence(Wait(delay),
                    Func(_attachFlunkyHearts, heartsRoot, suit, heartsHeight),
                    LerpHprInterval(heartsRoot, duration, Point3(360.0 * laps, 0, 0)),
                    Func(_removeFlunkyHearts, heartsRoot))


def __lureFlunky(lure, npcs):
    toon = lure['toon']
    battle = lure['battle']
    sidestep = lure['sidestep']
    targets = _getFlunkyLureTargets(lure)
    if not targets:
        return None

    spec = _flunkyLureSpec()
    selectedSuit = targets[0]['suit']
    propSpawnTime = _specFloat(spec, 'prop_spawn_time', 1.0)
    propGrowTime = _specFloat(spec, 'prop_grow_time', 0.6)
    propShrinkTime = _specFloat(spec, 'prop_shrink_time', 0.5)
    propDistance = _specFloat(spec, 'prop_distance_from_suit', 6.0)
    propHeadingOffset = _specFloat(spec, 'prop_heading_offset', 0.0)
    suitStartTime = _specFloat(spec, 'suit_start_time', 2.0)
    suitAnimDuration = _specFloat(spec, 'suit_anim_duration', 3.1)
    suitMoveDelay = _specFloat(spec, 'suit_move_delay', 1.7)
    suitMoveDuration = _specFloat(spec, 'suit_move_duration', 0.7)

    flunky = globalPropPool.getProp(FLUNKY_LURE_PROP)
    propScale = max(_specFloat(spec, 'prop_scale', 0.75), 0.01)
    fullScale = Point3(flunky.getScale() * propScale)
    tinyScale = Point3(0.01, 0.01, 0.01)

    button = globalPropPool.getProp('button')
    button2 = MovieUtil.copyProp(button)
    buttons = [button, button2]
    # The pushbutton anim presses with the right hand; the button sits in the
    # left (same as the stock TNT/goggles props).
    hands = toon.getLeftHands()
    targetPos = selectedSuit.getPos(battle)
    try:
        pushDuration = max(float(toon.getDuration('pushbutton')), 0.1)
    except Exception:
        pushDuration = 2.0
    buttonGrowTime = _specFloat(spec, 'button_grow_time', 0.25)
    buttonScale = Point3(button.getScale())
    buttonHold = max(pushDuration - 2.0 * buttonGrowTime, 0.0)

    toonTrack = Sequence(Func(toon.headsUp, battle, targetPos),
                         ActorInterval(toon, 'pushbutton'),
                         Func(toon.loop, 'neutral'))
    buttonTrack = Sequence(Func(MovieUtil.showProps, buttons, hands),
                           MovieUtil.getScaleIntervals(buttons, buttonGrowTime,
                                                       MovieUtil.PNT3_NEARZERO,
                                                       buttonScale),
                           Wait(buttonHold),
                           MovieUtil.getScaleIntervals(buttons, buttonGrowTime,
                                                       buttonScale,
                                                       MovieUtil.PNT3_NEARZERO),
                           Func(MovieUtil.removeProps, buttons))

    propVisibleDuration = max(suitStartTime + suitAnimDuration - propSpawnTime - propGrowTime, 0.0)
    propTrack = Sequence(Wait(propSpawnTime),
                         Func(_placeFlunkyLureProp, flunky, battle, toon,
                              selectedSuit, propDistance, propHeadingOffset),
                         Func(flunky.setScale, tinyScale),
                         LerpScaleInterval(flunky, propGrowTime, fullScale,
                                           startScale=tinyScale),
                         Wait(propVisibleDuration),
                         LerpScaleInterval(flunky, propShrinkTime, tinyScale,
                                           startScale=fullScale),
                         Func(MovieUtil.removeProp, flunky))

    tracks = Parallel(toonTrack, buttonTrack, propTrack)
    for target in targets:
        suit = target['suit']
        hp = target['hp']
        kbbonus = target['kbbonus']
        died = target['died']
        revived = target['revived']
        trapProp = suit.battleTrapProp
        if sidestep == 0 and (kbbonus == 1 or hp > 0):
            destination = _getFlunkySuitDestination(suit, battle)
            suitTrack = Sequence(Func(suit.loop, 'neutral'),
                                 Wait(suitStartTime),
                                 ActorInterval(suit, 'hypnotized', duration=suitAnimDuration),
                                 Func(suit.setPos, battle, destination),
                                 Func(suit.loop, 'neutral'),
                                 Func(battle.lureSuit, suit))
            if hp > 0:
                suitTrack.append(__createSuitDamageTrack(battle, suit, hp, lure, trapProp))
            if revived != 0:
                suitTrack.append(MovieUtil.createSuitReviveTrack(suit, toon, battle, npcs))
            elif died != 0:
                suitTrack.append(MovieUtil.createSuitDeathTrack(suit, toon, battle, npcs))
            tracks.append(suitTrack)
            tracks.append(lerpSuit(suit, suitStartTime + suitMoveDelay,
                                   suitMoveDuration, destination, battle, trapProp))
            tracks.append(_createFlunkyHeartsTrack(suit, suitStartTime, suitAnimDuration, spec))
        else:
            tracks.append(Sequence(Wait(suitStartTime + 0.3),
                                   Func(MovieUtil.indicateMissed, suit, 1.1)))

    tracks.append(getSoundTrack('TL_hypnotize.ogg', delay=suitStartTime - 0.2, node=toon))
    return tracks


def __doLureLevel(lure, npcs):
    level = lure.get('level')
    if level == PROMOTION_LETTER_LURE_LEVEL:
        return __lurePromotionLetter(lure)
    if level == FLUNKY_LURE_LEVEL:
        return __lureFlunky(lure, npcs)
    # Do NOT translate the level here: the preserved __doLureLevel already
    # runs getSourceGagLevel on lure['level'] internally.  Translating twice
    # shifted goggles (7->5->4) into the single-target $10 Bill movie, which
    # crashed on the group target list.
    return _ORIGINAL_DO_LURE_LEVEL(lure, npcs)


globals()['__doLureLevel'] = __doLureLevel
if _preserved_module is not None:
    _preserved_module.__dict__['__doLureLevel'] = __doLureLevel
__all__ = [name for name in globals() if not name.startswith('_')]
