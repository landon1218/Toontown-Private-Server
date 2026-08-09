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


# --- Teleport Hole Trap gag override ---
# The real MovieTrap implementation is preserved as Python 3.9 bytecode above.
# Keep using it for stock traps and only override the new inserted Trap slot.
from panda3d.core import Point3, Vec3, Vec4, TransparencyAttrib

TELEPORT_HOLE_TRAP_LEVEL = 5
TELEPORT_HOLE_TRAP_NAME = 'teleporthole'
TELEPORT_HOLE_PLACED_SOUND = 'teleport_hole_placed_sound.ogg'
TELEPORT_HOLE_FALL_SOUND = 'teleport_hole_fall.ogg'
# Make the fully grown hole exactly 1.25 times larger than its previous
# 0.82-scale presentation.
TELEPORT_HOLE_VISUAL_SCALE = Point3(1.025, 1.025, 1.025)
TELEPORT_HOLE_START_SCALE = 0.05
# Smaller values place the hole back toward the Cog in the suit's local battle
# coordinates.  Keep it close to the Cog while the lure movie targets its
# visual center independently.
TELEPORT_HOLE_TRAP_DISTANCE_FACTOR = 0.25
TELEPORT_HOLE_CENTER_TAG = 'teleportHoleLocalCenter'
_ORIGINAL_DO_TRAPS = _preserved_module.__dict__.get('doTraps')


def _isTeleportHoleTrap(trap):
    try:
        if int(trap.get('level', -1)) == TELEPORT_HOLE_TRAP_LEVEL:
            return True
        trapTrackNames = ToontownBattleGlobals.AvProps[ToontownBattleGlobals.TRAP_TRACK]
        return trapTrackNames[int(trap.get('level', -1))] == TELEPORT_HOLE_TRAP_NAME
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


def _poseTeleportHoleOpen(prop):
    if prop is None or prop.isEmpty():
        return
    try:
        # portal-chan's last frame is the closed/invisible teleport state.
        # The stock teleport-in code opens from time 3.4 to 3.1 and holds there,
        # so convert that 3.1-second open pose into a frame instead of posing
        # the final closed frame.
        frameCount = prop.getNumFrames(TELEPORT_HOLE_TRAP_NAME)
        openFrame = int(max(0, frameCount - 1) * (3.1 / 3.4))
        prop.pose(TELEPORT_HOLE_TRAP_NAME, min(max(0, openFrame), max(0, frameCount - 1)))
    except Exception:
        pass


def _getTeleportHoleLocalCenter(prop):
    """Return the open hole's visual center in the prop's local coordinates."""
    try:
        bounds = prop.getTightBounds()
        if bounds and bounds[0] is not None and bounds[1] is not None:
            return Point3((bounds[0].getX() + bounds[1].getX()) * 0.5,
                          (bounds[0].getY() + bounds[1].getY()) * 0.5,
                          0)
    except Exception:
        pass
    return Point3(0, 0, 0)


def _setupTeleportHoleCenteredGrow(prop, growPivot, suit, trapPoint, fullScale):
    """Center the scale pivot on the visible hole before showing the prop."""
    prop.hide()
    _prepareTeleportHoleProp(prop)

    growPivot.reparentTo(suit)
    growPivot.setPos(trapPoint)
    growPivot.setHpr(0, 0, 0)
    growPivot.setScale(1)

    prop.reparentTo(growPivot)
    prop.setPos(0, 0, 0)
    prop.setHpr(0, 0, 0)
    prop.setScale(1)
    _poseTeleportHoleOpen(prop)

    localCenter = _getTeleportHoleLocalCenter(prop)
    try:
        prop.setPythonTag(TELEPORT_HOLE_CENTER_TAG, Point3(localCenter))
    except Exception:
        prop._teleportHoleLocalCenter = Point3(localCenter)

    scaledCenter = Vec3(localCenter.getX() * fullScale.getX(),
                        localCenter.getY() * fullScale.getY(),
                        0)
    # Offset the prop inside a pivot located at its final visual center.  Since
    # the pivot scales both the geometry and this offset, the visible center
    # remains stationary throughout the entire grow.
    growPivot.setPos(trapPoint + scaledCenter)
    prop.setPos(-scaledCenter)
    prop.setScale(fullScale)

    startRatio = TELEPORT_HOLE_START_SCALE / fullScale.getX()
    growPivot.setScale(startRatio)


def _finishTeleportHoleCenteredGrow(prop, growPivot, suit):
    # Flatten the temporary centered-pivot hierarchy while preserving the
    # prop's final world transform for the later lure movie.
    try:
        prop.wrtReparentTo(suit)
    finally:
        if growPivot is not None and not growPivot.isEmpty():
            growPivot.removeNode()


def _teleportHoleCloseInterval(prop, duration=0.8):
    try:
        return ActorInterval(prop, TELEPORT_HOLE_TRAP_NAME, startTime=3.1, endTime=3.4, duration=duration)
    except Exception:
        return Wait(duration)


def _removeTeleportHoleTrap(battle, suit, trapProp):
    try:
        battle.removeTrap(suit)
    except Exception:
        pass
    try:
        MovieUtil.removeProp(trapProp)
    except Exception:
        pass


def _createTeleportHolePlacedTrack(trap, explode=0):
    toon = trap['toon']
    if 'npc' in trap:
        toon = trap['npc']
    level = trap['level']
    battle = trap['battle']
    targets = trap['target']
    target = targets[0]
    suit = target['suit']
    suitPos = suit.getPos(battle)
    origHpr = toon.getHpr(battle)
    hands = toon.getLeftHands()
    button = globalPropPool.getProp('button')
    button2 = MovieUtil.copyProp(button)
    buttons = [button, button2]
    trapProp = globalPropPool.getProp(TELEPORT_HOLE_TRAP_NAME)
    _prepareTeleportHoleProp(trapProp)
    growPivot = hidden.attachNewNode('TeleportHoleGrowPivot')

    trapDelay = 2.5
    trapPoint = Point3(0, MovieUtil.SUIT_TRAP_DISTANCE * TELEPORT_HOLE_TRAP_DISTANCE_FACTOR, 0.025)
    fullScale = TELEPORT_HOLE_VISUAL_SCALE
    startRatio = TELEPORT_HOLE_START_SCALE / fullScale.getX()

    trapTrack = Sequence(Wait(trapDelay))
    trapTrack.append(Func(_setupTeleportHoleCenteredGrow, trapProp, growPivot, suit, trapPoint, fullScale))
    trapTrack.append(Func(trapProp.show))
    trapTrack.append(LerpScaleInterval(growPivot, 1.2, Point3(1, 1, 1),
                                       startScale=Point3(startRatio, startRatio, startRatio)))
    trapTrack.append(Func(_finishTeleportHoleCenteredGrow, trapProp, growPivot, suit))

    if explode:
        dustNode = hidden.attachNewNode('TeleportHoleTrapDust')

        def placeDustExplosion(dustNode=dustNode, trapProp=trapProp, battle=battle):
            dustNode.reparentTo(battle)
            dustNode.setPos(trapProp.getPos(battle))

        trapTrack.append(Func(trapProp.wrtReparentTo, hidden))
        trapTrack.append(Func(placeDustExplosion))
        trapTrack.append(createCartoonExplosionTrack(dustNode, 'dust', explosionPoint=Point3(0, 0, 0)))
        trapTrack.append(Func(_removeTeleportHoleTrap, battle, suit, trapProp))
    else:
        def armTeleportTrap(suit=suit, battle=battle, trapProp=trapProp, level=level):
            if suit.battleTrap != NO_TRAP:
                notify.debug('teleportHoleTrap() - trap: %d destroyed existing trap: %d' % (level, suit.battleTrap))
                battle.removeTrap(suit)
            suit.battleTrapProp = trapProp
            suit.battleTrap = level
            suit.battleTrapIsFresh = 1

        trapTrack.append(Func(armTeleportTrap))

    toonTrack = Sequence()
    toonTrack.append(Func(MovieUtil.showProps, buttons, hands))
    toonTrack.append(Func(toon.headsUp, battle, suitPos))
    toonTrack.append(ActorInterval(toon, 'pushbutton'))
    toonTrack.append(Func(MovieUtil.removeProps, buttons))
    toonTrack.append(Func(toon.loop, 'neutral'))
    toonTrack.append(Func(toon.setHpr, battle, origHpr))

    buttonSound = globalBattleSoundCache.getSound('AA_drop_trigger_box.ogg')
    placedSound = globalBattleSoundCache.getSound(TELEPORT_HOLE_PLACED_SOUND)
    soundTrack = Sequence(Wait(2.3), SoundInterval(buttonSound, duration=0.67, node=toon), Wait(0.3), SoundInterval(placedSound, node=toon))
    return Parallel(trapTrack, toonTrack, soundTrack)


def _doTeleportHoleTraps(traps):
    if len(traps) == 0:
        return (None, None)
    npcArrivals, npcDepartures, npcs = MovieNPCSOS.doNPCTeleports(traps)
    mtrack = Parallel()
    seenSuits = set()
    for trap in traps:
        explode = 0
        try:
            targets = trap.get('target', [])
            if targets:
                suitId = targets[0]['suit'].doId
                if suitId in seenSuits:
                    explode = 1
                seenSuits.add(suitId)
        except Exception:
            pass
        mtrack.append(_createTeleportHolePlacedTrack(trap, explode=explode))
    trapTrack = Sequence(npcArrivals, mtrack, npcDepartures)
    camDuration = mtrack.getDuration()
    enterDuration = npcArrivals.getDuration()
    exitDuration = npcDepartures.getDuration()
    camTrack = MovieCamera.chooseTrapShot(traps, camDuration, enterDuration, exitDuration)
    return (trapTrack, camTrack)


def doTraps(traps):
    if len(traps) == 0:
        return (None, None)
    teleportTraps = [trap for trap in traps if _isTeleportHoleTrap(trap)]
    if not teleportTraps:
        return _ORIGINAL_DO_TRAPS(traps)
    otherTraps = [trap for trap in traps if not _isTeleportHoleTrap(trap)]
    teleportTrack, teleportCam = _doTeleportHoleTraps(teleportTraps)
    if not otherTraps:
        return (teleportTrack, teleportCam)
    otherTrack, otherCam = _ORIGINAL_DO_TRAPS(otherTraps)
    tracks = Parallel()
    if otherTrack:
        tracks.append(otherTrack)
    if teleportTrack:
        tracks.append(teleportTrack)
    return (tracks, otherCam or teleportCam)


# Make sure callers that imported this loader module see the overridden function.
globals()['doTraps'] = doTraps
if _preserved_module is not None:
    _preserved_module.__dict__['doTraps'] = doTraps
__all__ = [name for name in globals() if not name.startswith('_')]
