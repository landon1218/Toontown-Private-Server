from direct.interval.IntervalGlobal import *
from panda3d.core import CardMaker, NodePath, Texture, TransparencyAttrib, Vec4
from .BattleProps import *
from .BattleSounds import *
from .BattleBase import *
from direct.directnotify import DirectNotifyGlobal
from . import MovieCamera
import random
from . import MovieUtil
from . import BattleParticles
from . import HealJokes
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase.ToontownBattleGlobals import AvPropDamage
from toontown.toon import NPCToons
from toontown.toon import TTEmote
from . import MovieNPCSOS
from toontown.effects import Splash
from direct.task import Task
notify = DirectNotifyGlobal.directNotify.newCategory('MovieHeal')
soundFiles = ('AA_heal_tickle.ogg', 'AA_heal_telljoke.ogg', 'AA_heal_smooch.ogg', 'AA_heal_happydance.ogg', 'AA_heal_pixiedust.ogg', 'AA_heal_juggle.ogg', 'AA_heal_High_Dive.ogg')
healPos = Point3(0, 0, 0)
healHpr = Vec3(180.0, 0, 0)
runHealTime = 1.0
LAUGHING_GAS_PROP = 'laughing-gas'
LAUGHING_GAS_CLOUD_TEXTURE = 'phase_5/maps/gas_clouds.png'
RAINBOW_TOONUP_PROP = 'rainbow-toonup'
RAINBOW_TOONUP_COLORS = (Vec4(1.0, 0.12, 0.08, 1.0),
 Vec4(1.0, 0.48, 0.05, 1.0),
 Vec4(1.0, 0.95, 0.12, 1.0),
 Vec4(0.18, 0.86, 0.22, 1.0),
 Vec4(0.15, 0.55, 1.0, 1.0),
 Vec4(0.35, 0.25, 1.0, 1.0),
 Vec4(0.78, 0.22, 1.0, 1.0))

def doHeals(heals, hasInteractivePropHealBonus):
    if len(heals) == 0:
        return (None, None)
    track = Sequence()
    for h in heals:
        ival = __doHealLevel(h, hasInteractivePropHealBonus)
        if ival:
            track.append(ival)

    camDuration = track.getDuration()
    camTrack = MovieCamera.chooseHealShot(heals, camDuration)
    return (track, camTrack)


def __doHealLevel(heal, hasInteractivePropHealBonus):
    finalLevel = heal['level']
    behavior = ToontownBattleGlobals.getGagMovieBehavior(HEAL, finalLevel, '')
    if behavior == 'rainbow_toonup':
        return __healRainbowToonup(heal, hasInteractivePropHealBonus)
    if behavior == 'laughing_gas' or ToontownBattleGlobals.gagHealsCaster(HEAL, finalLevel):
        return __healLaughingGas(heal, hasInteractivePropHealBonus)
    level = ToontownBattleGlobals.getSourceGagLevel(finalLevel)
    if level == 0:
        return __healTickle(heal, hasInteractivePropHealBonus)
    elif level == 1:
        return __healJoke(heal, hasInteractivePropHealBonus)
    elif level == 2:
        return __healSmooch(heal, hasInteractivePropHealBonus)
    elif level == 3:
        return __healDance(heal, hasInteractivePropHealBonus)
    elif level == 4:
        return __healSprinkle(heal, hasInteractivePropHealBonus)
    elif level == 5:
        return __healJuggle(heal, hasInteractivePropHealBonus)
    elif level == 6:
        return __healDive(heal, hasInteractivePropHealBonus)
    return None


def __runToHealSpot(heal):
    toon = heal['toon']
    battle = heal['battle']
    level = heal['level']
    origPos, origHpr = battle.getActorPosHpr(toon)
    runAnimI = ActorInterval(toon, 'run', duration=runHealTime)
    a = Func(toon.headsUp, battle, healPos)
    b = Parallel(runAnimI, LerpPosInterval(toon, runHealTime, healPos, other=battle))
    if levelAffectsGroup(HEAL, level):
        c = Func(toon.setHpr, battle, healHpr)
    else:
        target = heal['target']['toon']
        targetPos = target.getPos(battle)
        c = Func(toon.headsUp, battle, targetPos)
    return Sequence(a, b, c)


def __returnToBase(heal):
    toon = heal['toon']
    battle = heal['battle']
    origPos, origHpr = battle.getActorPosHpr(toon)
    runAnimI = ActorInterval(toon, 'run', duration=runHealTime)
    a = Func(toon.headsUp, battle, origPos)
    b = Parallel(runAnimI, LerpPosInterval(toon, runHealTime, origPos, other=battle))
    c = Func(toon.setHpr, battle, origHpr)
    d = Func(toon.loop, 'neutral')
    return Sequence(a, b, c, d)


def __healToon(toon, hp, ineffective, hasInteractivePropHealBonus):
    notify.debug('healToon() - toon: %d hp: %d ineffective: %d' % (toon.doId, hp, ineffective))
    if ineffective == 1:
        laughter = random.choice(TTLocalizer.MovieHealLaughterMisses)
    else:
        maxDam = AvPropDamage[0][1][0][1]
        if hp >= maxDam - 1:
            laughter = random.choice(TTLocalizer.MovieHealLaughterHits2)
        else:
            laughter = random.choice(TTLocalizer.MovieHealLaughterHits1)
    toon.setChatAbsolute(laughter, CFSpeech | CFTimeout)
    if hp > 0 and toon.hp != None:
        toon.toonUp(hp, hasInteractivePropHealBonus)
    else:
        notify.debug('__healToon() - toon: %d hp: %d' % (toon.doId, hp))
    return


def __getPartTrack(particleEffect, startDelay, durationDelay, partExtraArgs):
    pEffect = partExtraArgs[0]
    parent = partExtraArgs[1]
    if len(partExtraArgs) == 3:
        worldRelative = partExtraArgs[2]
    else:
        worldRelative = 1
    return Sequence(Wait(startDelay), ParticleInterval(pEffect, parent, worldRelative, duration=durationDelay, cleanup=True))


def __getSoundTrack(level, delay, duration = None, node = None):
    soundEffect = globalBattleSoundCache.getSound(soundFiles[ToontownBattleGlobals.getSourceGagLevel(level)])
    soundIntervals = Sequence()
    if soundEffect:
        if duration:
            playSound = SoundInterval(soundEffect, duration=duration, node=node)
        else:
            playSound = SoundInterval(soundEffect, node=node)
        soundIntervals.append(Wait(delay))
        soundIntervals.append(playSound)
    return soundIntervals


def __getHealMovieSpec(level, baseSpec = None):
    try:
        from toontown.toonbase import GagBattleRegistry
        return GagBattleRegistry.getMovieLevelSpec('HEAL', level, baseSpec or {})
    except Exception:
        return dict(baseSpec or {})


def __movieSpecNumber(spec, key, default):
    try:
        if isinstance(spec, dict) and key in spec and spec.get(key) not in (None, ''):
            return float(spec.get(key))
    except Exception:
        pass
    return float(default)


def __movieSpecInt(spec, key, default):
    try:
        return max(int(round(__movieSpecNumber(spec, key, default))), 0)
    except Exception:
        return int(default)


def __movieSpecString(spec, key, default):
    try:
        if isinstance(spec, dict) and spec.get(key):
            return str(spec.get(key))
    except Exception:
        pass
    return default


def __timedLaughingGasSound(filename, startTime, node):
    if not filename:
        return Wait(0.0)
    try:
        sound = globalBattleSoundCache.getSound(filename)
    except Exception as error:
        notify.warning('Could not load Laughing Gas sound %s: %s' % (filename, error))
        return Wait(0.0)
    if not sound:
        return Wait(0.0)
    return Sequence(Wait(max(startTime, 0.0)), SoundInterval(sound, node=node))


def __makeLaughingGasSoundTrack(spec, openingStart, releaseStart, canister):
    openingSfx = __movieSpecString(spec, 'opening_sfx', 'valve_opening_gas.ogg')
    releaseSfx = __movieSpecString(spec, 'release_sfx', 'laughing_gas_release.ogg')
    return Parallel(__timedLaughingGasSound(openingSfx, openingStart, canister),
                    __timedLaughingGasSound(releaseSfx, releaseStart, canister))


def __makeGasCloudCard(texture, index):
    maker = CardMaker('laughingGasCloudCard-%s' % index)
    maker.setFrame(-0.5, 0.5, -0.5, 0.5)
    maker.setHasUvs(True)
    cloud = NodePath(maker.generate())
    cloud.setName('laughingGasCloud-%s' % index)
    cloud.setTexture(texture, 1)
    cloud.setTransparency(TransparencyAttrib.MAlpha)
    cloud.setDepthWrite(0)
    cloud.setTwoSided(1)
    cloud.setLightOff(1)
    cloud.setBillboardPointWorld()
    cloud.setBin('transparent', 30 + index)
    cloud.hide()
    return cloud


def __makeGasCloudMotion(cloud, startPos, endPos, delay, duration, scale, opacity):
    startScale = Point3(scale * 0.15, scale * 0.15, scale * 0.15)
    endScale = Point3(scale * 1.25, scale * 1.25, scale * 1.25)
    fadeIn = min(0.25, duration)
    fadeOut = min(0.6, max(duration - fadeIn, 0.0))
    hold = max(duration - fadeIn - fadeOut, 0.0)
    return Sequence(Wait(max(delay, 0.0)),
                    Func(cloud.show),
                    Parallel(LerpPosInterval(cloud, duration, endPos,
                                             startPos=startPos, blendType='easeOut'),
                             LerpScaleInterval(cloud, duration, endScale,
                                               startScale=startScale, blendType='easeOut'),
                             Sequence(LerpColorScaleInterval(cloud, fadeIn,
                                                             Vec4(1, 1, 1, opacity),
                                                             startColorScale=Vec4(1, 1, 1, 0)),
                                      Wait(hold),
                                      LerpColorScaleInterval(cloud, fadeOut,
                                                             Vec4(1, 1, 1, 0)))),
                    Func(cloud.hide))


def __makeLaughingGasCloudTrack(heal, targets, spec, releaseStart):
    battle = heal['battle']
    toon = heal['toon']
    texturePath = __movieSpecString(spec, 'cloud_texture', LAUGHING_GAS_CLOUD_TEXTURE)
    try:
        texture = loader.loadTexture(texturePath)
        texture.setMinfilter(Texture.FTLinearMipmapLinear)
        texture.setMagfilter(Texture.FTLinear)
    except Exception as error:
        notify.warning('Could not load Laughing Gas cloud texture %s: %s' % (texturePath, error))
        return Sequence(Wait(releaseStart))

    cloudRoot = NodePath('laughingGasCloudRoot')
    cloudTracks = Parallel()
    cloudIndex = 0
    seed = int(getattr(battle, 'doId', 0)) * 31 + int(getattr(toon, 'doId', 0)) * 17 + len(targets)
    rng = random.Random(seed)

    def addCloud(startPos, delay, scale):
        nonlocal cloudIndex
        cloud = __makeGasCloudCard(texture, cloudIndex)
        cloud.reparentTo(cloudRoot)
        cloud.setPos(startPos)
        drift = Point3(rng.uniform(-0.7, 0.7),
                       rng.uniform(-0.5, 0.5),
                       rng.uniform(1.0, 2.0))
        duration = rng.uniform(2.25, 2.9)
        opacity = rng.uniform(0.55, 0.72)
        cloudTracks.append(__makeGasCloudMotion(cloud, startPos,
                                                Point3(startPos + drift),
                                                delay, duration, scale, opacity))
        cloudIndex += 1

    canisterCount = __movieSpecInt(spec, 'cloud_count_canister', 5)
    for index in range(canisterCount):
        startPos = Point3(healPos[0] + rng.uniform(-0.9, 0.9),
                          healPos[1] + rng.uniform(-0.65, 0.65),
                          healPos[2] + rng.uniform(0.45, 1.5))
        addCloud(startPos, index * 0.12, rng.uniform(1.35, 2.0))

    perToonCount = __movieSpecInt(spec, 'cloud_count_per_toon', 3)
    for targetIndex, target in enumerate(targets):
        targetToon = target['toon']
        targetPos = Point3(targetToon.getPos(battle))
        try:
            targetHeight = max(float(targetToon.getHeight()), 2.0)
        except Exception:
            targetHeight = 4.0
        for index in range(perToonCount):
            startPos = Point3(targetPos[0] + rng.uniform(-1.05, 1.05),
                              targetPos[1] + rng.uniform(-0.8, 0.8),
                              targetPos[2] + rng.uniform(0.25 * targetHeight,
                                                        0.78 * targetHeight))
            delay = 0.28 + index * 0.16 + targetIndex * 0.05
            addCloud(startPos, delay, rng.uniform(1.25, 1.9))

    if cloudIndex == 0:
        cloudRoot.removeNode()
        return Sequence(Wait(releaseStart))
    return Sequence(Wait(releaseStart),
                    Func(battle.movie.needRestoreRenderProp, cloudRoot),
                    Func(cloudRoot.reparentTo, battle),
                    cloudTracks,
                    Func(MovieUtil.removeProp, cloudRoot),
                    Func(battle.movie.clearRenderProp, cloudRoot))


def __makeLaughingGasReaction(targetToon, hp, ineffective,
                               hasInteractivePropHealBonus, laughStart):
    try:
        laughTrack, laughDuration, laughExitTrack = TTEmote.doLaugh(targetToon)
    except Exception as error:
        notify.warning('Could not build Laughing Gas laugh for Toon %s: %s' %
                       (getattr(targetToon, 'doId', 0), error))
        laughTrack = ActorInterval(targetToon, 'neutral', duration=2.0)
        laughDuration = 0.0
        laughExitTrack = Sequence()
    return Sequence(Wait(laughStart),
                    Func(__healToon, targetToon, hp, ineffective,
                         hasInteractivePropHealBonus),
                    laughTrack,
                    Wait(laughDuration),
                    laughExitTrack,
                    Func(targetToon.clearChat),
                    Func(targetToon.loop, 'neutral'))


def __getRainbowToonupCenter(battle, targets):
    if not targets:
        return Point3(healPos)
    minX = minY = 999999.0
    maxX = maxY = -999999.0
    for target in targets:
        toon = target['toon']
        pos = Point3(toon.getPos(battle))
        minX = min(minX, pos[0])
        maxX = max(maxX, pos[0])
        minY = min(minY, pos[1])
        maxY = max(maxY, pos[1])
    return Point3((minX + maxX) * 0.5, (minY + maxY) * 0.5, 0.0)


def __scalePoint(point, scale):
    return Point3(point[0] * scale, point[1] * scale, point[2] * scale)


def __tintPixieEffect(effect, color):
    if not effect:
        return
    try:
        particles = effect.getParticlesNamed('particles-1')
        particles.renderer.setCenterColor(Vec4(1.0, 1.0, 1.0, color[3]))
        particles.renderer.setEdgeColor(color)
    except Exception as error:
        notify.warning('Could not tint Rainbow pixie effect: %s' % error)


def __makeRainbowPixieRainTrack(heal, targets, spec, startTime,
                                hasInteractivePropHealBonus):
    ineffective = heal['sidestep']
    rainDuration = __movieSpecNumber(spec, 'rain_duration', 2.6)
    healDelay = __movieSpecNumber(spec, 'heal_delay', 0.7)
    rainTrack = Parallel()
    healTrack = Sequence(Wait(startTime + healDelay))
    colorCount = len(RAINBOW_TOONUP_COLORS)
    middle = (colorCount - 1) * 0.5

    for targetIndex, target in enumerate(targets):
        targetToon = target['toon']
        hp = target['hp']
        for colorIndex, color in enumerate(RAINBOW_TOONUP_COLORS):
            effect = BattleParticles.createParticleEffect(file='pixieDrop')
            __tintPixieEffect(effect, color)
            xOffset = (colorIndex - middle) * 0.16
            yOffset = ((targetIndex % 2) * 2 - 1) * 0.08
            try:
                effect.setPos(xOffset, yOffset, 6.0)
                effect.setScale(2.15)
            except Exception:
                pass
            delay = startTime + colorIndex * 0.07 + targetIndex * 0.05
            rainTrack.append(__getPartTrack(effect, delay, rainDuration,
                                            [effect, targetToon, 0]))

        healTrack.append(Func(__healToon, targetToon, hp, ineffective,
                              hasInteractivePropHealBonus))

    healTrack.append(Wait(max(rainDuration - healDelay, 0.0)))
    for target in targets:
        healTrack.append(Func(target['toon'].clearChat))

    return Parallel(rainTrack, healTrack)


def __healRainbowToonup(heal, hasInteractivePropHealBonus):
    toon = heal['toon']
    battle = heal['battle']
    targets = list(heal.get('target', []))
    level = heal['level']
    spec = __getHealMovieSpec(level)
    origHpr = toon.getHpr(battle)

    try:
        pushDuration = max(float(toon.getDuration('pushbutton')), 0.1)
    except Exception:
        pushDuration = 3.0
    buttonGrowTime = __movieSpecNumber(spec, 'button_grow_time', 0.35)
    button = globalPropPool.getProp('button')
    button2 = MovieUtil.copyProp(button)
    buttons = [button, button2]
    hands = toon.getLeftHands()
    buttonScale = button.getScale()
    buttonHold = max(pushDuration - 2.0 * buttonGrowTime, 0.0)

    toonTrack = Sequence(Func(toon.headsUp, battle, healPos),
                         ActorInterval(toon, 'pushbutton'),
                         Func(toon.loop, 'neutral'),
                         Func(toon.setHpr, battle, origHpr))
    buttonTrack = Sequence(Func(MovieUtil.showProps, buttons, hands),
                           MovieUtil.getScaleIntervals(buttons, buttonGrowTime,
                                                       MovieUtil.PNT3_NEARZERO,
                                                       buttonScale),
                           Wait(buttonHold),
                           MovieUtil.getScaleIntervals(buttons, buttonGrowTime,
                                                       buttonScale,
                                                       MovieUtil.PNT3_NEARZERO),
                           Func(MovieUtil.removeProps, buttons))

    rainbow = globalPropPool.getProp(RAINBOW_TOONUP_PROP)
    rainbow.node().setBounds(OmniBoundingVolume())
    rainbow.node().setFinal(1)
    propScale = __scalePoint(Point3(rainbow.getScale()),
                             __movieSpecNumber(spec, 'rainbow_scale', 1.0))
    propPos = __getRainbowToonupCenter(battle, targets)
    propPos.setZ(__movieSpecNumber(spec, 'rainbow_z', propPos[2]))
    spawnTime = __movieSpecNumber(spec, 'spawn_time', 2.35)
    growTime = __movieSpecNumber(spec, 'grow_time', 0.85)
    shrinkTime = __movieSpecNumber(spec, 'shrink_time', 0.45)
    sprinkleStart = spawnTime + growTime
    rainStart = sprinkleStart + __movieSpecNumber(spec, 'rain_start_delay', 0.12)
    rainDuration = __movieSpecNumber(spec, 'rain_duration', 2.6)
    holdTime = max(rainStart + rainDuration - spawnTime - growTime, 0.0)
    rainbowTrack = Sequence(Wait(spawnTime),
                            Func(battle.movie.needRestoreRenderProp, rainbow),
                            Func(rainbow.reparentTo, battle),
                            Func(rainbow.setPos, propPos),
                            Func(rainbow.setHpr,
                                 __movieSpecNumber(spec, 'rainbow_h', 0.0),
                                 __movieSpecNumber(spec, 'rainbow_p', 0.0),
                                 __movieSpecNumber(spec, 'rainbow_r', 0.0)),
                            LerpScaleInterval(rainbow, growTime, propScale,
                                              startScale=MovieUtil.PNT3_NEARZERO,
                                              blendType='easeOut'),
                            Wait(holdTime),
                            LerpScaleInterval(rainbow, shrinkTime,
                                              MovieUtil.PNT3_NEARZERO,
                                              startScale=propScale,
                                              blendType='easeIn'),
                            Func(MovieUtil.removeProp, rainbow),
                            Func(battle.movie.clearRenderProp, rainbow))

    sprinkleSfx = __movieSpecString(spec, 'sprinkle_sfx',
                                    'rainbow_sprinkle.ogg')
    soundTrack = __timedLaughingGasSound(sprinkleSfx, sprinkleStart, rainbow)
    rainTrack = __makeRainbowPixieRainTrack(heal, targets, spec, rainStart,
                                            hasInteractivePropHealBonus)

    return Parallel(toonTrack, buttonTrack, rainbowTrack, soundTrack, rainTrack)


def __healLaughingGas(heal, hasInteractivePropHealBonus):
    toon = heal['toon']
    battle = heal['battle']
    targets = list(heal.get('target', []))
    ineffective = heal['sidestep']
    level = heal['level']
    spec = __getHealMovieSpec(level)
    origHpr = toon.getHpr(battle)

    try:
        pushDuration = max(float(toon.getDuration('pushbutton')), 0.1)
    except Exception:
        pushDuration = 3.0
    buttonGrowTime = __movieSpecNumber(spec, 'button_grow_time', 0.35)
    button = globalPropPool.getProp('button')
    button2 = MovieUtil.copyProp(button)
    buttons = [button, button2]
    hands = toon.getLeftHands()
    buttonScale = button.getScale()
    buttonHold = max(pushDuration - 2.0 * buttonGrowTime, 0.0)

    toonTrack = Sequence(Func(toon.headsUp, battle, healPos),
                         ActorInterval(toon, 'pushbutton'),
                         Func(toon.loop, 'neutral'),
                         Func(toon.setHpr, battle, origHpr))
    buttonTrack = Sequence(Func(MovieUtil.showProps, buttons, hands),
                           MovieUtil.getScaleIntervals(buttons, buttonGrowTime,
                                                       MovieUtil.PNT3_NEARZERO,
                                                       buttonScale),
                           Wait(buttonHold),
                           MovieUtil.getScaleIntervals(buttons, buttonGrowTime,
                                                       buttonScale,
                                                       MovieUtil.PNT3_NEARZERO),
                           Func(MovieUtil.removeProps, buttons))

    canister = globalPropPool.getProp(LAUGHING_GAS_PROP)
    canister.node().setBounds(OmniBoundingVolume())
    canister.node().setFinal(1)
    canisterScale = Point3(canister.getScale())
    spawnTime = __movieSpecNumber(spec, 'spawn_time', 2.44)
    growTime = __movieSpecNumber(spec, 'grow_time', 0.75)
    openingStart = spawnTime + growTime
    releaseStart = openingStart + __movieSpecNumber(spec, 'release_delay', 1.0)
    laughStart = releaseStart + __movieSpecNumber(spec, 'laugh_delay', 1.6)
    canisterShrinkTime = __movieSpecNumber(spec, 'canister_shrink_time', 0.35)
    canisterH = __movieSpecNumber(spec, 'canister_h', 180.0)
    laughDuration = 2.0
    canisterHold = max(laughStart + laughDuration - spawnTime - growTime, 0.0)

    canisterTrack = Sequence(Wait(spawnTime),
                             Func(battle.movie.needRestoreRenderProp, canister),
                             Func(canister.reparentTo, battle),
                             Func(canister.setPos, healPos),
                             Func(canister.setHpr, canisterH, 0, 0),
                             LerpScaleInterval(canister, growTime, canisterScale,
                                               startScale=MovieUtil.PNT3_NEARZERO,
                                               blendType='easeOut'),
                             Wait(canisterHold),
                             LerpScaleInterval(canister, canisterShrinkTime,
                                               MovieUtil.PNT3_NEARZERO,
                                               startScale=canisterScale,
                                               blendType='easeIn'),
                             Func(MovieUtil.removeProp, canister),
                             Func(battle.movie.clearRenderProp, canister))
    soundTrack = __makeLaughingGasSoundTrack(spec, openingStart,
                                             releaseStart, canister)
    cloudTrack = __makeLaughingGasCloudTrack(heal, targets, spec, releaseStart)

    reactionTracks = Parallel()
    for target in targets:
        reactionTracks.append(__makeLaughingGasReaction(target['toon'],
                                                        target['hp'],
                                                        ineffective,
                                                        hasInteractivePropHealBonus,
                                                        laughStart))

    return Parallel(toonTrack, buttonTrack, canisterTrack, soundTrack,
                    cloudTrack, reactionTracks)


def __healTickle(heal, hasInteractivePropHealBonus):
    toon = heal['toon']
    target = heal['target']['toon']
    hp = heal['target']['hp']
    ineffective = heal['sidestep']
    level = heal['level']
    track = Sequence(__runToHealSpot(heal))
    feather = globalPropPool.getProp('feather')
    feather2 = MovieUtil.copyProp(feather)
    feathers = [feather, feather2]
    hands = toon.getRightHands()

    def scaleFeathers(feathers, toon = toon, target = target):
        toon.pose('tickle', 63)
        toon.update(0)
        hand = toon.getRightHands()[0]
        horizDistance = Vec3(hand.getPos(render) - target.getPos(render))
        horizDistance.setZ(0)
        distance = horizDistance.length()
        if target.style.torso[0] == 's':
            distance -= 0.5
        else:
            distance -= 0.3
        featherLen = 2.4
        scale = distance / (featherLen * hand.getScale(render)[0])
        for feather in feathers:
            feather.setScale(scale)

    tFeatherScaleUp = 0.5
    dFeatherScaleUp = 0.5
    dFeatherScaleDown = 0.5
    featherTrack = Parallel(MovieUtil.getActorIntervals(feathers, 'feather'), Sequence(Wait(tFeatherScaleUp), Func(MovieUtil.showProps, feathers, hands), Func(scaleFeathers, feathers), MovieUtil.getScaleIntervals(feathers, dFeatherScaleUp, MovieUtil.PNT3_NEARZERO, feathers[0].getScale)), Sequence(Wait(toon.getDuration('tickle') - dFeatherScaleDown), MovieUtil.getScaleIntervals(feathers, dFeatherScaleDown, None, MovieUtil.PNT3_NEARZERO)))
    tHeal = 3.0
    mtrack = Parallel(featherTrack, ActorInterval(toon, 'tickle'), __getSoundTrack(level, 1, node=toon), Sequence(Wait(tHeal), Func(__healToon, target, hp, ineffective, hasInteractivePropHealBonus), ActorInterval(target, 'cringe', startTime=20.0 / target.getFrameRate('cringe'))))
    track.append(mtrack)
    track.append(Func(MovieUtil.removeProps, feathers))
    track.append(__returnToBase(heal))
    track.append(Func(target.clearChat))
    return track


def __healJoke(heal, hasInteractivePropHealBonus):
    npcId = 0
    if 'npcId' in heal:
        npcId = heal['npcId']
        toon = NPCToons.createLocalNPC(npcId)
        if toon == None:
            return
    else:
        toon = heal['toon']
    targets = heal['target']
    ineffective = heal['sidestep']
    level = heal['level']
    jokeIndex = heal['hpbonus'] % len(HealJokes.toonHealJokes)
    if npcId != 0:
        track = Sequence(MovieNPCSOS.teleportIn(heal, toon))
    else:
        track = Sequence(__runToHealSpot(heal))
    tracks = Parallel()
    fSpeakPunchline = 58
    tSpeakSetup = 0.0
    tSpeakPunchline = 3.0
    dPunchLine = 3.0
    tTargetReact = tSpeakPunchline + 1.0
    dTargetLaugh = 1.5
    tRunBack = tSpeakPunchline + dPunchLine
    tDoSoundAnimation = tSpeakPunchline - float(fSpeakPunchline) / toon.getFrameRate('sound')
    megaphone = globalPropPool.getProp('megaphone')
    megaphone2 = MovieUtil.copyProp(megaphone)
    megaphones = [megaphone, megaphone2]
    hands = toon.getRightHands()
    dMegaphoneScale = 0.5
    tracks.append(Sequence(Wait(tDoSoundAnimation), Func(MovieUtil.showProps, megaphones, hands), MovieUtil.getScaleIntervals(megaphones, dMegaphoneScale, MovieUtil.PNT3_NEARZERO, MovieUtil.PNT3_ONE), Wait(toon.getDuration('sound') - 2.0 * dMegaphoneScale), MovieUtil.getScaleIntervals(megaphones, dMegaphoneScale, MovieUtil.PNT3_ONE, MovieUtil.PNT3_NEARZERO), Func(MovieUtil.removeProps, megaphones)))
    tracks.append(Sequence(Wait(tDoSoundAnimation), ActorInterval(toon, 'sound')))
    soundTrack = __getSoundTrack(level, 2.0, node=toon)
    tracks.append(soundTrack)
    joke = HealJokes.toonHealJokes[jokeIndex]
    tracks.append(Sequence(Wait(tSpeakSetup), Func(toon.setChatAbsolute, joke[0], CFSpeech | CFTimeout)))
    tracks.append(Sequence(Wait(tSpeakPunchline), Func(toon.setChatAbsolute, joke[1], CFSpeech | CFTimeout)))
    reactTrack = Sequence(Wait(tTargetReact))
    for target in targets:
        targetToon = target['toon']
        hp = target['hp']
        reactTrack.append(Func(__healToon, targetToon, hp, ineffective, hasInteractivePropHealBonus))

    reactTrack.append(Wait(dTargetLaugh))
    for target in targets:
        targetToon = target['toon']
        reactTrack.append(Func(targetToon.clearChat))

    tracks.append(reactTrack)
    if npcId != 0:
        track.append(Sequence(Wait(tRunBack), Func(toon.clearChat), *MovieNPCSOS.teleportOut(heal, toon)))
    else:
        tracks.append(Sequence(Wait(tRunBack), Func(toon.clearChat), *__returnToBase(heal)))
    track.append(tracks)
    return track


def __healSmooch(heal, hasInteractivePropHealBonus):
    toon = heal['toon']
    target = heal['target']['toon']
    level = heal['level']
    hp = heal['target']['hp']
    ineffective = heal['sidestep']
    track = Sequence(__runToHealSpot(heal))
    lipstick = globalPropPool.getProp('lipstick')
    lipstick2 = MovieUtil.copyProp(lipstick)
    lipsticks = [lipstick, lipstick2]
    rightHands = toon.getRightHands()
    dScale = 0.5
    lipstickTrack = Sequence(Func(MovieUtil.showProps, lipsticks, rightHands, Point3(-0.27, -0.24, -0.95), Point3(-118, -10.6, -25.9)), MovieUtil.getScaleIntervals(lipsticks, dScale, MovieUtil.PNT3_NEARZERO, MovieUtil.PNT3_ONE), Wait(toon.getDuration('smooch') - 2.0 * dScale), MovieUtil.getScaleIntervals(lipsticks, dScale, MovieUtil.PNT3_ONE, MovieUtil.PNT3_NEARZERO), Func(MovieUtil.removeProps, lipsticks))
    lips = globalPropPool.getProp('lips')
    dScale = 0.5
    tLips = 2.5
    tThrow = 115.0 / toon.getFrameRate('smooch')
    dThrow = 0.5

    def getLipPos(toon = toon):
        toon.pose('smooch', 57)
        toon.update(0)
        hand = toon.getRightHands()[0]
        return hand.getPos(render)

    lipsTrack = Sequence(Wait(tLips), Func(MovieUtil.showProp, lips, render, getLipPos), Func(lips.setBillboardPointWorld), LerpScaleInterval(lips, dScale, Point3(3, 3, 3), startScale=MovieUtil.PNT3_NEARZERO), Wait(tThrow - tLips - dScale), LerpPosInterval(lips, dThrow, Point3(target.getPos() + Point3(0, 0, target.getHeight()))), Func(MovieUtil.removeProp, lips))
    delay = tThrow + dThrow
    mtrack = Parallel(lipstickTrack, lipsTrack, __getSoundTrack(level, 2, node=toon), Sequence(ActorInterval(toon, 'smooch'), *__returnToBase(heal)), Sequence(Wait(delay), ActorInterval(target, 'conked')), Sequence(Wait(delay), Func(__healToon, target, hp, ineffective, hasInteractivePropHealBonus)))
    track.append(mtrack)
    track.append(Func(target.clearChat))
    return track


def __healDance(heal, hasInteractivePropHealBonus):
    npcId = 0
    if 'npcId' in heal:
        npcId = heal['npcId']
        toon = NPCToons.createLocalNPC(npcId)
        if toon == None:
            return
    else:
        toon = heal['toon']
    targets = heal['target']
    ineffective = heal['sidestep']
    level = heal['level']
    if npcId != 0:
        track = Sequence(MovieNPCSOS.teleportIn(heal, toon))
    else:
        track = Sequence(__runToHealSpot(heal))
    delay = 3.0
    first = 1
    targetTrack = Sequence()
    for target in targets:
        targetToon = target['toon']
        hp = target['hp']
        reactIval = Func(__healToon, targetToon, hp, ineffective, hasInteractivePropHealBonus)
        if first:
            targetTrack.append(Wait(delay))
            first = 0
        targetTrack.append(reactIval)

    hat = globalPropPool.getProp('hat')
    hat2 = MovieUtil.copyProp(hat)
    hats = [hat, hat2]
    cane = globalPropPool.getProp('cane')
    cane2 = MovieUtil.copyProp(cane)
    canes = [cane, cane2]
    leftHands = toon.getLeftHands()
    rightHands = toon.getRightHands()
    dScale = 0.5
    propTrack = Sequence(Func(MovieUtil.showProps, hats, rightHands, Point3(0.23, 0.09, 0.69), Point3(180, 0, 0)), Func(MovieUtil.showProps, canes, leftHands, Point3(-0.28, 0.0, 0.14), Point3(0.0, 0.0, -150.0)), MovieUtil.getScaleIntervals(hats + canes, dScale, MovieUtil.PNT3_NEARZERO, MovieUtil.PNT3_ONE), Wait(toon.getDuration('happy-dance') - 2.0 * dScale), MovieUtil.getScaleIntervals(hats + canes, dScale, MovieUtil.PNT3_ONE, MovieUtil.PNT3_NEARZERO), Func(MovieUtil.removeProps, hats + canes))
    mtrack = Parallel(propTrack, ActorInterval(toon, 'happy-dance'), __getSoundTrack(level, 0.2, duration=6.4, node=toon), targetTrack)
    track.append(Func(toon.loop, 'neutral'))
    track.append(Wait(0.1))
    track.append(mtrack)
    if npcId != 0:
        track.append(MovieNPCSOS.teleportOut(heal, toon))
    else:
        track.append(__returnToBase(heal))
    for target in targets:
        targetToon = target['toon']
        track.append(Func(targetToon.clearChat))

    return track


def __healSprinkle(heal, hasInteractivePropHealBonus):
    toon = heal['toon']
    target = heal['target']['toon']
    hp = heal['target']['hp']
    ineffective = heal['sidestep']
    level = heal['level']
    track = Sequence(__runToHealSpot(heal))
    sprayEffect = BattleParticles.createParticleEffect(file='pixieSpray')
    dropEffect = BattleParticles.createParticleEffect(file='pixieDrop')
    explodeEffect = BattleParticles.createParticleEffect(file='pixieExplode')
    poofEffect = BattleParticles.createParticleEffect(file='pixiePoof')
    wallEffect = BattleParticles.createParticleEffect(file='pixieWall')

    def face90(toon = toon, target = target):
        vec = Point3(target.getPos() - toon.getPos())
        vec.setZ(0)
        temp = vec[0]
        vec.setX(-vec[1])
        vec.setY(temp)
        targetPoint = Point3(toon.getPos() + vec)
        toon.headsUp(render, targetPoint)

    delay = 2.5
    mtrack = Parallel(__getPartTrack(sprayEffect, 1.5, 0.5, [sprayEffect, toon, 0]), __getPartTrack(dropEffect, 1.9, 2.0, [dropEffect, target, 0]), __getPartTrack(explodeEffect, 2.7, 1.0, [explodeEffect, toon, 0]), __getPartTrack(poofEffect, 3.4, 1.0, [poofEffect, target, 0]), __getPartTrack(wallEffect, 4.05, 1.2, [wallEffect, toon, 0]), __getSoundTrack(level, 2, duration=4.1, node=toon), Sequence(Func(face90), ActorInterval(toon, 'sprinkle-dust')), Sequence(Wait(delay), Func(__healToon, target, hp, ineffective, hasInteractivePropHealBonus)))
    track.append(mtrack)
    track.append(__returnToBase(heal))
    track.append(Func(target.clearChat))
    return track


def __healJuggle(heal, hasInteractivePropHealBonus):
    npcId = 0
    if 'npcId' in heal:
        npcId = heal['npcId']
        toon = NPCToons.createLocalNPC(npcId)
        if toon == None:
            return
    else:
        toon = heal['toon']
    targets = heal['target']
    ineffective = heal['sidestep']
    level = heal['level']
    if npcId != 0:
        track = Sequence(MovieNPCSOS.teleportIn(heal, toon))
    else:
        track = Sequence(__runToHealSpot(heal))
    delay = 4.0
    first = 1
    targetTrack = Sequence()
    for target in targets:
        targetToon = target['toon']
        hp = target['hp']
        reactIval = Func(__healToon, targetToon, hp, ineffective, hasInteractivePropHealBonus)
        if first == 1:
            targetTrack.append(Wait(delay))
            first = 0
        targetTrack.append(reactIval)

    cube = globalPropPool.getProp('cubes')
    cube2 = MovieUtil.copyProp(cube)
    cubes = [cube, cube2]
    hips = [toon.getLOD(toon.getLODNames()[0]).find('**/joint_hips'), toon.getLOD(toon.getLODNames()[1]).find('**/joint_hips')]
    cubeTrack = Sequence(Func(MovieUtil.showProps, cubes, hips), MovieUtil.getActorIntervals(cubes, 'cubes'), Func(MovieUtil.removeProps, cubes))
    mtrack = Parallel(cubeTrack, __getSoundTrack(level, 0.7, duration=7.7, node=toon), ActorInterval(toon, 'juggle'), targetTrack)
    track.append(mtrack)
    if npcId != 0:
        track.append(MovieNPCSOS.teleportOut(heal, toon))
    else:
        track.append(__returnToBase(heal))
    for target in targets:
        targetToon = target['toon']
        track.append(Func(targetToon.clearChat))

    return track


def __healDive(heal, hasInteractivePropHealBonus):
    splash = Splash.Splash(render)
    splash.reparentTo(render)
    npcId = 0
    if 'npcId' in heal:
        npcId = heal['npcId']
        toon = NPCToons.createLocalNPC(npcId)
        if toon == None:
            return
    else:
        toon = heal['toon']
    targets = heal['target']
    ineffective = heal['sidestep']
    level = heal['level']
    if npcId != 0:
        track = Sequence(MovieNPCSOS.teleportIn(heal, toon))
    else:
        track = Sequence(__runToHealSpot(heal))
    delay = 7.0
    first = 1
    targetTrack = Sequence()
    for target in targets:
        targetToon = target['toon']
        hp = target['hp']
        reactIval = Func(__healToon, targetToon, hp, ineffective, hasInteractivePropHealBonus)
        if first == 1:
            targetTrack.append(Wait(delay))
            first = 0
        targetTrack.append(reactIval)

    thisBattle = heal['battle']
    toonsInBattle = thisBattle.toons
    glass = globalPropPool.getProp('glass')
    glass.setScale(4.0)
    glass.setHpr(0.0, 90.0, 0.0)
    ladder = globalPropPool.getProp('ladder')
    placeNode = NodePath('lookNode')
    diveProps = [glass, ladder]
    ladderScale = toon.getBodyScale() / 0.66
    scaleUpPoint = Point3(0.5, 0.5, 0.45) * ladderScale
    basePos = toon.getPos()
    glassOffset = Point3(0, 1.1, 0.2)
    glassToonOffset = Point3(0, 1.2, 0.2)
    splashOffset = Point3(0, 1.0, 0.4)
    ladderOffset = Point3(0, 4, 0)
    ladderToonSep = Point3(0, 1, 0) * ladderScale
    diveOffset = Point3(0, 0, 10)
    divePos = add3(add3(ladderOffset, diveOffset), ladderToonSep)
    ladder.setH(toon.getH())
    glassPos = render.getRelativePoint(toon, glassOffset)
    glassToonPos = render.getRelativePoint(toon, glassToonOffset)
    ladderPos = render.getRelativePoint(toon, ladderOffset)
    climbladderPos = render.getRelativePoint(toon, add3(ladderOffset, ladderToonSep))
    divePos = render.getRelativePoint(toon, divePos)
    topDivePos = render.getRelativePoint(toon, diveOffset)
    lookBase = render.getRelativePoint(toon, ladderOffset)
    lookTop = render.getRelativePoint(toon, add3(ladderOffset, diveOffset))
    LookGlass = render.getRelativePoint(toon, glassOffset)
    splash.setPos(splashOffset)
    walkToLadderTime = 1.0
    climbTime = 5.0
    diveTime = 1.0
    ladderGrowTime = 1.5
    splash.setPos(glassPos)
    toonNode = toon.getGeomNode()
    placeNode.reparentTo(render)
    placeNode.setScale(5.0)
    placeNode.setPos(toon.getPos(render))
    placeNode.setHpr(toon.getHpr(render))
    toonscale = toonNode.getScale()
    toonFacing = toon.getHpr()
    propTrack = Sequence(Func(MovieUtil.showProp, glass, render, glassPos), Func(MovieUtil.showProp, ladder, render, ladderPos), Func(toonsLook, toonsInBattle, placeNode, Point3(0, 0, 0)), Func(placeNode.setPos, lookBase), LerpScaleInterval(ladder, ladderGrowTime, scaleUpPoint, startScale=MovieUtil.PNT3_NEARZERO), Func(placeNode.setPos, lookTop), Wait(2.1), MovieCamera.toonGroupHighShot(None, 0), Wait(2.1), Func(placeNode.setPos, LookGlass), Wait(0.4), MovieCamera.allGroupLowShot(None, 0), Wait(1.8), LerpScaleInterval(ladder, ladderGrowTime, MovieUtil.PNT3_NEARZERO, startScale=scaleUpPoint), Func(MovieUtil.removeProps, diveProps))
    mtrack = Parallel(propTrack, __getSoundTrack(level, 0.6, duration=9.0, node=toon), Sequence(Parallel(Sequence(ActorInterval(toon, 'walk', loop=0, duration=walkToLadderTime), ActorInterval(toon, 'neutral', loop=0, duration=0.1)), LerpPosInterval(toon, walkToLadderTime, climbladderPos), Wait(ladderGrowTime)), Parallel(ActorInterval(toon, 'climb', loop=0, endFrame=116), Sequence(Wait(4.6), Func(toonNode.setTransparency, 1), LerpColorScaleInterval(toonNode, 0.25, VBase4(1, 1.0, 1, 0.0), blendType='easeInOut'), LerpScaleInterval(toonNode, 0.01, 0.1, startScale=toonscale), LerpHprInterval(toon, 0.01, toonFacing), LerpPosInterval(toon, 0.0, glassToonPos), Func(toonNode.clearTransparency), Func(toonNode.clearColorScale), Parallel(ActorInterval(toon, 'swim', loop=1, startTime=0.0, endTime=1.0), Wait(1.0))), Sequence(Wait(4.6), Func(splash.play), Wait(1.0), Func(splash.destroy))), Wait(0.5), Parallel(ActorInterval(toon, 'jump', loop=0, startTime=0.2), LerpScaleInterval(toonNode, 0.5, toonscale, startScale=0.1), Func(stopLook, toonsInBattle))), targetTrack)
    track.append(mtrack)
    if npcId != 0:
        track.append(MovieNPCSOS.teleportOut(heal, toon))
    else:
        track.append(__returnToBase(heal))
    for target in targets:
        targetToon = target['toon']
        track.append(Func(targetToon.clearChat))

    return track


def add3(t1, t2):
    returnThree = Point3(t1[0] + t2[0], t1[1] + t2[1], t1[2] + t2[2])
    return returnThree


def stopLook(toonsInBattle):
    for someToon in toonsInBattle:
        someToon.stopStareAt()


def toonsLook(toons, someNode, offset):
    for someToon in toons:
        someToon.startStareAt(someNode, offset)
