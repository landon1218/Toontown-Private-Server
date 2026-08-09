from direct.particles.ParticleEffect import *
from direct.particles import Particles, ForceGroup
from panda3d.core import *
from panda3d.physics import *
import os
from direct.directnotify import DirectNotifyGlobal
from toontown.effects import ParticleTransparencyFix
notify = DirectNotifyGlobal.directNotify.newCategory('BattleParticles')
ParticleTransparencyFix.install()

SuitParticleModelName = 'phase_3.5/models/props/suit-particles'
SuitParticleTextureNames = (
    'phase_3.5/maps/tutorial_suits_palette_1amlc_1.png',
    'phase_3.5/maps/tutorial_suits_palette_2tmlc_1.png',
    'phase_3.5/maps/tutorial_suits_palette_4amlc_1.png')
TutorialParticleEffects = ('gearExplosionBig.ptf', 'gearExplosionSmall.ptf', 'gearExplosion.ptf')
ParticleNames = ('audit-div', 'audit-five', 'audit-four', 'audit-minus', 'audit-mult', 'audit-one', 'audit-plus', 'audit-six', 'audit-three', 'audit-two', 'blah', 'brainstorm-box', 'brainstorm-env', 'brainstorm-track', 'buzzwords-crash', 'buzzwords-inc', 'buzzwords-main', 'buzzwords-over', 'buzzwords-syn', 'confetti', 'doubletalk-double', 'doubletalk-dup', 'doubletalk-good', 'filibuster-cut', 'filibuster-fiscal', 'filibuster-impeach', 'filibuster-inc', 'jargon-brow', 'jargon-deep', 'jargon-hoop', 'jargon-ipo', 'legalese-hc', 'legalese-qpq', 'legalese-vd', 'mumbojumbo-boiler', 'mumbojumbo-creative', 'mumbojumbo-deben', 'mumbojumbo-high', 'mumbojumbo-iron', 'poundsign', 'schmooze-genius', 'schmooze-instant', 'schmooze-master', 'schmooze-viz', 'roll-o-dex', 'rollodex-card', 'dagger', 'fire', 'snow-particle', 'raindrop', 'gear', 'checkmark', 'dollar-sign', 'spark')
particleModel = None
particleSearchPath = None

def loadParticles():
    global particleModel
    if particleModel == None:
        ParticleTransparencyFix.release_texture_cache(
            SuitParticleTextureNames, (SuitParticleModelName,))
        particleModel = loader.loadModel(SuitParticleModelName)
        _forceSpriteTransparency(particleModel, recursive=True)
    return


def unloadParticles():
    global particleModel
    if particleModel != None:
        particleModel.removeNode()
    del particleModel
    particleModel = None
    return


def getParticle(name):
    if name in ParticleNames:
        particle = particleModel.find('**/' + str(name))
        return _forceSpriteTransparency(particle)
    else:
        notify.warning('getParticle() - no name: %s' % name)
        return None
    return None




def _forceSpriteTransparency(node_path, recursive=False):
    """Make old battle FX cards respect real PNG alpha.

    The shared suit-particles model was authored around old matte/card sprite
    atlases.  Once those atlases have real transparent pixels, this must be
    forced at the render-state level or the transparent pixels still draw as
    black cards in-game.
    """
    return ParticleTransparencyFix.force_node_alpha(node_path, recursive=recursive)


def _prepareParticleEffect(effect):
    if effect:
        # Battle FX are mostly old card atlases.  Force normal alpha blending on
        # their SpriteParticleRenderer objects so edited RGBA PNGs do not show
        # the old black/white matte rectangle.
        ParticleTransparencyFix.prepare_effect(effect, force_normal_alpha_blend=True)
        ParticleTransparencyFix.wrap_effect_start(effect, force_normal_alpha_blend=True)
    return effect

def loadParticleFile(name):
    global particleSearchPath
    if particleSearchPath == None:
        particleSearchPath = DSearchPath()
        if __debug__:
            particleSearchPath.appendDirectory(Filename('resources/phase_3.5/etc'))
            particleSearchPath.appendDirectory(Filename('resources/phase_4/etc'))
            particleSearchPath.appendDirectory(Filename('resources/phase_5/etc'))
            particleSearchPath.appendDirectory(Filename('resources/phase_8/etc'))
            particleSearchPath.appendDirectory(Filename('resources/phase_9/etc'))

    pfile = Filename(name)
    found = vfs.resolveFilename(pfile, particleSearchPath)
    if not found:
        notify.warning('loadParticleFile() - no path: %s' % name)
        return
    notify.debug('Loading particle file: %s' % pfile)
    effect = ParticleEffect()
    effect.loadConfig(pfile)
    return _prepareParticleEffect(effect)


def createParticleEffect(name = None, file = None, numParticles = None, color = None):
    if not name:
        fileName = file + '.ptf'
        return loadParticleFile(fileName)
    if name == 'GearExplosion':
        return __makeGearExplosion(numParticles)
    elif name == 'BigGearExplosion':
        return __makeGearExplosion(numParticles, 'Big')
    elif name == 'WideGearExplosion':
        return __makeGearExplosion(numParticles, 'Wide')
    elif name == 'BrainStorm':
        return loadParticleFile('brainStorm.ptf')
    elif name == 'BuzzWord':
        return loadParticleFile('buzzWord.ptf')
    elif name == 'Calculate':
        return loadParticleFile('calculate.ptf')
    elif name == 'Confetti':
        return loadParticleFile('confetti.ptf')
    elif name == 'DemotionFreeze':
        return loadParticleFile('demotionFreeze.ptf')
    elif name == 'DemotionSpray':
        return loadParticleFile('demotionSpray.ptf')
    elif name == 'DoubleTalkLeft':
        return loadParticleFile('doubleTalkLeft.ptf')
    elif name == 'DoubleTalkRight':
        return loadParticleFile('doubleTalkRight.ptf')
    elif name == 'FingerWag':
        return loadParticleFile('fingerwag.ptf')
    elif name == 'FiredFlame':
        return loadParticleFile('firedFlame.ptf')
    elif name == 'FreezeAssets':
        return loadParticleFile('freezeAssets.ptf')
    elif name == 'GlowerPower':
        return loadParticleFile('glowerPowerKnives.ptf')
    elif name == 'HotAir':
        return loadParticleFile('hotAirSpray.ptf')
    elif name == 'CigarSmoke':
        return __makeCigarSmoke(color)
    elif name == 'PoundKey':
        return loadParticleFile('poundkey.ptf')
    elif name == 'ShiftSpray':
        return loadParticleFile('shiftSpray.ptf')
    elif name == 'ShiftLift':
        return __makeShiftLift()
    elif name == 'Shred':
        return loadParticleFile('shred.ptf')
    elif name == 'Smile':
        return loadParticleFile('smile.ptf')
    elif name == 'SpriteFiredFlecks':
        return loadParticleFile('spriteFiredFlecks.ptf')
    elif name == 'Synergy':
        return loadParticleFile('synergy.ptf')
    elif name == 'Waterfall':
        return loadParticleFile('waterfall.ptf')
    elif name == 'SodaCanWaterBurst':
        return __makeSodaCanWaterBurst(numParticles)
    elif name == 'SprinklerWaterSpray':
        return __makeSprinklerWaterSpray(numParticles)
    elif name == 'StarWandHexDrip':
        return __makeStarWandHexDrip(numParticles, color)
    elif name == 'StarWandCastTrail':
        return __makeStarWandCastTrail(numParticles, color)
    elif name == 'FuseSpark':
        return __makeFuseSpark(numParticles)
    elif name == 'BoomFire':
        return __makeBoomFire(numParticles)
    elif name == 'PoundKey':
        return loadParticleFile('poundkey.ptf')
    elif name == 'RubOut':
        return __makeRubOut(color)
    elif name == 'SplashLines':
        return loadParticleFile('splashlines.ptf')
    elif name == 'Withdrawal':
        return loadParticleFile('withdrawal.ptf')
    else:
        notify.warning('createParticleEffect() - no name: %s' % name)
    return None


def setEffectTexture(effect, name, color = None):
    particles = effect.getParticlesNamed('particles-1')
    np = getParticle(name)
    if color:
        particles.renderer.setColor(color)
    particles.renderer.setFromNode(np)
    ParticleTransparencyFix.prepare_particle_system(
        particles, force_normal_alpha_blend=True)
    _prepareParticleEffect(effect)


def __makeGearExplosion(numParticles = None, style = 'Normal'):
    if style == 'Normal':
        effect = loadParticleFile('gearExplosion.ptf')
    elif style == 'Big':
        effect = loadParticleFile('gearExplosionBig.ptf')
    elif style == 'Wide':
        effect = loadParticleFile('gearExplosionWide.ptf')
    if numParticles:
        particles = effect.getParticlesNamed('particles-1')
        particles.setPoolSize(numParticles)
    return effect


def __makeRubOut(color = None):
    effect = loadParticleFile('demotionUnFreeze.ptf')
    loadParticles()
    setEffectTexture(effect, 'snow-particle')
    particles = effect.getParticlesNamed('particles-1')
    particles.renderer.setInitialXScale(0.03)
    particles.renderer.setFinalXScale(0.0)
    particles.renderer.setInitialYScale(0.02)
    particles.renderer.setFinalYScale(0.0)
    if color:
        particles.renderer.setColor(color)
    else:
        particles.renderer.setColor(Vec4(0.54, 0.92, 0.32, 0.7))
    return effect



def __makeCigarSmoke(color = None):
    # Cartoon smoke rings for the CigarSmoke Cog attack.  Two systems in one
    # effect: 'particles-1' puffs a lazy train of grey rings straight out of the
    # Cog's mouth toward the Toon (the caller positions the effect at the mouth
    # and the suit faces the Toon, so +Y is the travel direction), while
    # 'particles-2' adds a soft exhale puff so the blow has some body.  The ring
    # sprite is the generated RGBA map phase_5/maps/cigar_smoke_ring.png.
    effect = ParticleEffect()
    rings = Particles.Particles('particles-1')
    rings.setFactory('PointParticleFactory')
    rings.setRenderer('SpriteParticleRenderer')
    rings.setEmitter('SphereVolumeEmitter')
    rings.setPoolSize(12)
    rings.setBirthRate(0.32)
    rings.setLitterSize(1)
    rings.setLitterSpread(0)
    rings.setSystemLifespan(0.0)
    rings.setLocalVelocityFlag(1)
    rings.setSystemGrowsOlderFlag(0)
    rings.factory.setLifespanBase(1.7)
    rings.factory.setLifespanSpread(0.2)
    rings.factory.setMassBase(1.0)
    rings.factory.setTerminalVelocityBase(400.0)
    rings.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAINOUT)
    rings.renderer.setUserAlpha(0.95)
    rings.renderer.setTextureFromFile('phase_5/maps/cigar_smoke_ring.png')
    rings.renderer.setColor(color or Vec4(0.78, 0.78, 0.82, 1.0))
    rings.renderer.setXScaleFlag(1)
    rings.renderer.setYScaleFlag(1)
    rings.renderer.setInitialXScale(0.5)
    rings.renderer.setFinalXScale(1.8)
    rings.renderer.setInitialYScale(0.5)
    rings.renderer.setFinalYScale(1.8)
    rings.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    rings.renderer.setAlphaDisable(0)
    rings.emitter.setEmissionType(BaseParticleEmitter.ETEXPLICIT)
    rings.emitter.setExplicitLaunchVector(Vec3(0.0, 1.0, 0.0))
    rings.emitter.setAmplitude(2.4)
    rings.emitter.setAmplitudeSpread(0.4)
    rings.emitter.setOffsetForce(Vec3(0.0, 0.0, 0.0))
    rings.emitter.setRadiateOrigin(Point3(0.0, 0.0, 0.0))
    rings.emitter.setRadius(0.05)
    ParticleTransparencyFix.prepare_particle_system(
        rings, force_normal_alpha_blend=True)
    effect.addParticles(rings)
    puff = Particles.Particles('particles-2')
    puff.setFactory('PointParticleFactory')
    puff.setRenderer('SpriteParticleRenderer')
    puff.setEmitter('SphereVolumeEmitter')
    puff.setPoolSize(10)
    puff.setBirthRate(0.16)
    puff.setLitterSize(1)
    puff.setLitterSpread(0)
    puff.setSystemLifespan(0.0)
    puff.setLocalVelocityFlag(1)
    puff.setSystemGrowsOlderFlag(0)
    puff.factory.setLifespanBase(1.1)
    puff.factory.setLifespanSpread(0.2)
    puff.factory.setMassBase(1.0)
    puff.factory.setTerminalVelocityBase(400.0)
    puff.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAOUT)
    puff.renderer.setUserAlpha(0.5)
    puff.renderer.setTextureFromFile('phase_6/maps/tt_t_efx_ext_smoke.png')
    puff.renderer.setColor(Vec4(0.62, 0.62, 0.66, 1.0))
    puff.renderer.setXScaleFlag(1)
    puff.renderer.setYScaleFlag(1)
    puff.renderer.setInitialXScale(0.45)
    puff.renderer.setFinalXScale(1.3)
    puff.renderer.setInitialYScale(0.45)
    puff.renderer.setFinalYScale(1.3)
    puff.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    puff.renderer.setAlphaDisable(0)
    puff.emitter.setEmissionType(BaseParticleEmitter.ETEXPLICIT)
    puff.emitter.setExplicitLaunchVector(Vec3(0.0, 1.0, 0.0))
    puff.emitter.setAmplitude(1.5)
    puff.emitter.setAmplitudeSpread(0.3)
    puff.emitter.setOffsetForce(Vec3(0.0, 0.0, 0.0))
    puff.emitter.setRadiateOrigin(Point3(0.0, 0.0, 0.0))
    puff.emitter.setRadius(0.08)
    ParticleTransparencyFix.prepare_particle_system(
        puff, force_normal_alpha_blend=True)
    effect.addParticles(puff)
    drift = ForceGroup.ForceGroup('cigar-smoke-drift')
    driftForce = LinearVectorForce(Vec3(0.0, 0.0, 0.4), 1.0, 0)
    driftForce.setVectorMasks(1, 1, 1)
    driftForce.setActive(1)
    drift.addForce(driftForce)
    effect.addForceGroup(drift)
    return _prepareParticleEffect(effect)


def __makeSodaCanWaterBurst(numParticles = None):
    """Code-made water burst for animated soda-can gag explosions.

    The effect is meant to be started on a detached world-space anchor.  It emits
    a short outward burst, then the raindrop sprites fall/fade/shrink before the
    caller cleans the ParticleEffect up.
    """
    loadParticles()
    pool_size = int(numParticles or 180)
    pool_size = max(8, min(pool_size, 400))
    effect = ParticleEffect()
    particles = Particles.Particles('particles-1')
    particles.setFactory('ZSpinParticleFactory')
    particles.setRenderer('SpriteParticleRenderer')
    particles.setEmitter('SphereSurfaceEmitter')
    particles.setPoolSize(pool_size)
    particles.setBirthRate(0.015)
    particles.setLitterSize(pool_size)
    particles.setLitterSpread(0)
    particles.setSystemLifespan(0.02)
    particles.setLocalVelocityFlag(1)
    particles.setSystemGrowsOlderFlag(1)
    particles.factory.setLifespanBase(1.85)
    particles.factory.setLifespanSpread(0.45)
    particles.factory.setMassBase(1.0)
    particles.factory.setMassSpread(0.0)
    particles.factory.setTerminalVelocityBase(400.0)
    particles.factory.setTerminalVelocitySpread(20.0)
    particles.factory.setInitialAngle(0.0)
    particles.factory.setInitialAngleSpread(360.0)
    particles.factory.enableAngularVelocity(1)
    particles.factory.setAngularVelocity(80.0)
    particles.factory.setAngularVelocitySpread(160.0)
    particles.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAOUT)
    particles.renderer.setUserAlpha(1.0)
    drop = getParticle('raindrop') or getParticle('spark')
    if drop:
        particles.renderer.setFromNode(drop)
    ParticleTransparencyFix.prepare_particle_system(
        particles, force_normal_alpha_blend=True)
    particles.renderer.setColor(Vec4(0.55, 0.86, 1.0, 0.95))
    particles.renderer.setXScaleFlag(1)
    particles.renderer.setYScaleFlag(1)
    particles.renderer.setInitialXScale(0.20)
    particles.renderer.setFinalXScale(0.0)
    particles.renderer.setInitialYScale(0.20)
    particles.renderer.setFinalYScale(0.0)
    particles.renderer.setAnimAngleFlag(1)
    particles.renderer.setNonanimatedTheta(0.0)
    particles.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    particles.renderer.setAlphaDisable(0)
    particles.emitter.setEmissionType(BaseParticleEmitter.ETRADIATE)
    particles.emitter.setAmplitude(9.75)
    particles.emitter.setAmplitudeSpread(3.25)
    particles.emitter.setOffsetForce(Vec3(0.0, 0.0, 1.2))
    particles.emitter.setExplicitLaunchVector(Vec3(1.0, 0.0, 0.0))
    particles.emitter.setRadiateOrigin(Point3(0.0, 0.0, 0.0))
    particles.emitter.setRadius(0.08)
    gravity = ForceGroup.ForceGroup('soda-can-water-gravity')
    gravity_force = LinearVectorForce(Vec3(0.0, 0.0, -10.5), 1.0, 0)
    gravity_force.setVectorMasks(1, 1, 1)
    gravity_force.setActive(1)
    gravity.addForce(gravity_force)
    effect.addForceGroup(gravity)
    effect.addParticles(particles)
    return _prepareParticleEffect(effect)


def __makeFuseSpark(numParticles = None):
    """Code-made lit-fuse spark for BOOM gags (bottle rocket / TNT-style fuse).

    Keeps the character of the stock ``tnt.ptf`` spark -- small white/gold sparks
    that radiate and drip -- but builds the sprite with ``getParticle('spark')`` +
    ``setFromNode`` so the spark card's UV is isolated correctly on this build's
    modified suit-particles atlas.  (``tnt.ptf`` uses ``setTextureFromNode`` which
    draws the whole 256x256 palette on every particle here.)  It also emits
    continuously and densely enough to read as a burning fuse for the whole burn
    instead of a one-frame flash.  Meant to be attached locally to the
    ``joint_attachEmitter`` locator (worldRelative=0) so it stays on the fuse tip.
    """
    loadParticles()
    pool_size = int(numParticles or 60)
    pool_size = max(16, min(pool_size, 200))
    effect = ParticleEffect()
    particles = Particles.Particles('particles-1')
    particles.setFactory('PointParticleFactory')
    particles.setRenderer('SpriteParticleRenderer')
    particles.setEmitter('SphereVolumeEmitter')
    particles.setPoolSize(pool_size)
    particles.setBirthRate(0.02)
    particles.setLitterSize(2)
    particles.setLitterSpread(0)
    particles.setSystemLifespan(0.0)
    particles.setLocalVelocityFlag(1)
    particles.setSystemGrowsOlderFlag(0)
    particles.factory.setLifespanBase(0.5)
    particles.factory.setLifespanSpread(0.15)
    particles.factory.setMassBase(1.0)
    particles.factory.setMassSpread(0.0)
    particles.factory.setTerminalVelocityBase(400.0)
    particles.factory.setTerminalVelocitySpread(0.0)
    particles.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAUSER)
    particles.renderer.setUserAlpha(1.0)
    spark = getParticle('spark')
    if spark:
        particles.renderer.setFromNode(spark)
    ParticleTransparencyFix.prepare_particle_system(
        particles, force_normal_alpha_blend=True)
    particles.renderer.setColor(Vec4(1.0, 0.95, 0.55, 1.0))
    particles.renderer.setXScaleFlag(1)
    particles.renderer.setYScaleFlag(1)
    particles.renderer.setInitialXScale(0.14)
    particles.renderer.setFinalXScale(0.02)
    particles.renderer.setInitialYScale(0.22)
    particles.renderer.setFinalYScale(0.02)
    particles.renderer.setAnimAngleFlag(0)
    particles.renderer.setNonanimatedTheta(20.0)
    particles.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    particles.renderer.setAlphaDisable(0)
    particles.emitter.setEmissionType(BaseParticleEmitter.ETRADIATE)
    particles.emitter.setAmplitude(1.5)
    particles.emitter.setAmplitudeSpread(0.4)
    particles.emitter.setOffsetForce(Vec3(0.0, 0.0, 0.0))
    particles.emitter.setExplicitLaunchVector(Vec3(1.0, 0.0, 0.0))
    particles.emitter.setRadiateOrigin(Point3(0.0, 0.0, -2.0))
    particles.emitter.setRadius(0.1)
    gravity = ForceGroup.ForceGroup('fuse-spark-gravity')
    gravity_force = LinearVectorForce(Vec3(0.0, 0.0, -6.0), 1.0, 0)
    gravity_force.setVectorMasks(1, 1, 1)
    gravity_force.setActive(1)
    gravity.addForce(gravity_force)
    effect.addForceGroup(gravity)
    effect.addParticles(particles)
    # Battle props like the bottle rocket repaint themselves with
    # setTexture(tex, 1) on the prop root (BattleProps.__loadPropTextures).  The
    # fuse renders locally under the prop's joint_attachEmitter, so that
    # priority-1 override would repaint every spark card with the prop texture
    # (red/white/blue rocket mosaic instead of sparks).  Re-assert the spark
    # atlas on the effect at a higher priority so the sparks keep their sprite.
    spark_tex = None
    if spark:
        try:
            spark_tex = spark.findTexture('*')
        except Exception:
            spark_tex = None
    if spark_tex:
        try:
            effect.setTexture(spark_tex, ParticleTransparencyFix.TRANSPARENCY_PRIORITY)
        except Exception:
            pass
    return _prepareParticleEffect(effect)


def __makeBoomFire(numParticles = None):
    """Warm flame sprites for the gas-can match and burning Cogs.

    The stock firedFlame.ptf samples ``**/fire`` with setTextureFromNode, which
    resolves to the full shared particle atlas on this client and produces a
    black card.  Isolating the fire card with setFromNode preserves its UVs and
    forcing that same atlas above prop texture overrides keeps it colored.
    """
    loadParticles()
    pool_size = int(numParticles or 90)
    pool_size = max(24, min(pool_size, 240))
    effect = ParticleEffect()
    particles = Particles.Particles('particles-1')
    particles.setFactory('PointParticleFactory')
    particles.setRenderer('SpriteParticleRenderer')
    particles.setEmitter('SphereVolumeEmitter')
    particles.setPoolSize(pool_size)
    particles.setBirthRate(0.022)
    particles.setLitterSize(2)
    particles.setLitterSpread(1)
    particles.setSystemLifespan(0.0)
    particles.setLocalVelocityFlag(0)
    particles.setSystemGrowsOlderFlag(0)
    particles.factory.setLifespanBase(0.55)
    particles.factory.setLifespanSpread(0.15)
    particles.factory.setMassBase(1.0)
    particles.factory.setMassSpread(0.0)
    particles.factory.setTerminalVelocityBase(400.0)
    particles.factory.setTerminalVelocitySpread(0.0)
    particles.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAOUT)
    particles.renderer.setUserAlpha(1.0)
    fire = getParticle('fire')
    if fire:
        particles.renderer.setFromNode(fire)
    ParticleTransparencyFix.prepare_particle_system(
        particles, force_normal_alpha_blend=True)
    particles.renderer.setColor(Vec4(1.0, 0.78, 0.28, 1.0))
    particles.renderer.setXScaleFlag(1)
    particles.renderer.setYScaleFlag(1)
    particles.renderer.setInitialXScale(0.24)
    particles.renderer.setFinalXScale(0.04)
    particles.renderer.setInitialYScale(0.38)
    particles.renderer.setFinalYScale(0.06)
    particles.renderer.setAnimAngleFlag(0)
    particles.renderer.setNonanimatedTheta(0.0)
    particles.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    particles.renderer.setAlphaDisable(0)
    particles.emitter.setEmissionType(BaseParticleEmitter.ETRADIATE)
    particles.emitter.setAmplitude(0.45)
    particles.emitter.setAmplitudeSpread(0.2)
    particles.emitter.setOffsetForce(Vec3(0.0, 0.0, 1.6))
    particles.emitter.setExplicitLaunchVector(Vec3(0.0, 0.0, 1.0))
    particles.emitter.setRadiateOrigin(Point3(0.0, 0.0, -2.0))
    particles.emitter.setRadius(0.08)
    effect.addParticles(particles)

    fire_tex = None
    if fire:
        try:
            fire_tex = fire.findTexture('*')
        except Exception:
            fire_tex = None
    if fire_tex:
        try:
            effect.setTexture(fire_tex, ParticleTransparencyFix.TRANSPARENCY_PRIORITY)
        except Exception:
            pass
    return _prepareParticleEffect(effect)


def __makeSprinklerWaterSpray(numParticles = None):
    """Continuous droplet spray for the animated sprinkler gag.

    This effect is intentionally code-made so the movie can attach one copy to
    each joint_attachEmitter_* node on the moving sprinkler head.  The emitter
    uses local velocity, so the water follows the animated emitter orientation
    instead of acting like a static rain cloud.
    """
    loadParticles()
    pool_size = int(numParticles or 90)
    pool_size = max(16, min(pool_size, 220))
    effect = ParticleEffect()
    particles = Particles.Particles('particles-1')
    particles.setFactory('ZSpinParticleFactory')
    particles.setRenderer('SpriteParticleRenderer')
    particles.setEmitter('SphereSurfaceEmitter')
    particles.setPoolSize(pool_size)
    particles.setBirthRate(0.018)
    particles.setLitterSize(3)
    particles.setLitterSpread(1)
    particles.setSystemLifespan(0.0)
    particles.setLocalVelocityFlag(1)
    particles.setSystemGrowsOlderFlag(0)
    particles.factory.setLifespanBase(0.95)
    particles.factory.setLifespanSpread(0.25)
    particles.factory.setMassBase(1.0)
    particles.factory.setMassSpread(0.0)
    particles.factory.setTerminalVelocityBase(400.0)
    particles.factory.setTerminalVelocitySpread(20.0)
    particles.factory.setInitialAngle(0.0)
    particles.factory.setInitialAngleSpread(360.0)
    particles.factory.enableAngularVelocity(1)
    particles.factory.setAngularVelocity(100.0)
    particles.factory.setAngularVelocitySpread(180.0)
    particles.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAOUT)
    particles.renderer.setUserAlpha(1.0)
    drop = getParticle('raindrop') or getParticle('spark')
    if drop:
        particles.renderer.setFromNode(drop)
    ParticleTransparencyFix.prepare_particle_system(
        particles, force_normal_alpha_blend=True)
    particles.renderer.setColor(Vec4(0.55, 0.86, 1.0, 0.95))
    particles.renderer.setXScaleFlag(1)
    particles.renderer.setYScaleFlag(1)
    particles.renderer.setInitialXScale(0.12)
    particles.renderer.setFinalXScale(0.0)
    particles.renderer.setInitialYScale(0.12)
    particles.renderer.setFinalYScale(0.0)
    particles.renderer.setAnimAngleFlag(1)
    particles.renderer.setNonanimatedTheta(0.0)
    particles.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    particles.renderer.setAlphaDisable(0)
    particles.emitter.setEmissionType(BaseParticleEmitter.ETRADIATE)
    particles.emitter.setAmplitude(13.0)
    particles.emitter.setAmplitudeSpread(3.5)
    particles.emitter.setOffsetForce(Vec3(0.0, 0.0, 1.0))
    particles.emitter.setExplicitLaunchVector(Vec3(1.0, 0.0, 0.0))
    particles.emitter.setRadiateOrigin(Point3(0.0, 0.0, 0.0))
    particles.emitter.setRadius(0.045)
    gravity = ForceGroup.ForceGroup('sprinkler-water-gravity')
    gravity_force = LinearVectorForce(Vec3(0.0, 0.0, -9.0), 1.0, 0)
    gravity_force.setVectorMasks(1, 1, 1)
    gravity_force.setActive(1)
    gravity.addForce(gravity_force)
    effect.addForceGroup(gravity)
    effect.addParticles(particles)
    return _prepareParticleEffect(effect)

def __makeStarWandHexDrip(numParticles = None, color = None):
    """A few large sparkles that bleed out over a hexed Cog and float down.

    Deliberately sparse and big (the stock pixieDrop read as a small, dense
    fountain).  Meant to be started with an anchor parented to the Cog and
    renderParent=render so the sparkles keep falling to the floor while the
    emitter rides the Cog through its animations.
    """
    loadParticles()
    pool_size = int(numParticles or 4)
    pool_size = max(2, min(pool_size, 16))
    effect = ParticleEffect()
    particles = Particles.Particles('particles-1')
    particles.setFactory('ZSpinParticleFactory')
    particles.setRenderer('SpriteParticleRenderer')
    particles.setEmitter('SphereVolumeEmitter')
    particles.setPoolSize(pool_size)
    particles.setBirthRate(0.5)
    particles.setLitterSize(1)
    particles.setLitterSpread(0)
    particles.setSystemLifespan(0.0)
    particles.setLocalVelocityFlag(0)
    particles.setSystemGrowsOlderFlag(0)
    particles.factory.setLifespanBase(2.2)
    particles.factory.setLifespanSpread(0.5)
    particles.factory.setMassBase(1.0)
    particles.factory.setMassSpread(0.0)
    particles.factory.setTerminalVelocityBase(40.0)
    particles.factory.setTerminalVelocitySpread(6.0)
    particles.factory.setInitialAngle(0.0)
    particles.factory.setInitialAngleSpread(360.0)
    particles.factory.enableAngularVelocity(1)
    particles.factory.setAngularVelocity(40.0)
    particles.factory.setAngularVelocitySpread(90.0)
    particles.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAOUT)
    particles.renderer.setUserAlpha(1.0)
    spark = getParticle('spark')
    if spark:
        particles.renderer.setFromNode(spark)
    ParticleTransparencyFix.prepare_particle_system(
        particles, force_normal_alpha_blend=True)
    particles.renderer.setColor(color or Vec4(1.0, 0.5, 0.05, 1.0))
    particles.renderer.setXScaleFlag(1)
    particles.renderer.setYScaleFlag(1)
    particles.renderer.setInitialXScale(0.5)
    particles.renderer.setFinalXScale(0.14)
    particles.renderer.setInitialYScale(0.5)
    particles.renderer.setFinalYScale(0.14)
    particles.renderer.setAnimAngleFlag(1)
    particles.renderer.setNonanimatedTheta(0.0)
    particles.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    particles.renderer.setAlphaDisable(0)
    # Spawn from a small volume over the Cog and drift gently downward.
    particles.emitter.setEmissionType(BaseParticleEmitter.ETEXPLICIT)
    particles.emitter.setAmplitude(0.35)
    particles.emitter.setAmplitudeSpread(0.15)
    particles.emitter.setOffsetForce(Vec3(0.0, 0.0, 0.0))
    particles.emitter.setExplicitLaunchVector(Vec3(0.0, 0.0, -1.0))
    particles.emitter.setRadius(0.6)
    gravity = ForceGroup.ForceGroup('star-wand-hex-gravity')
    gravity_force = LinearVectorForce(Vec3(0.0, 0.0, -1.8), 1.0, 0)
    gravity_force.setVectorMasks(1, 1, 1)
    gravity_force.setActive(1)
    gravity.addForce(gravity_force)
    effect.addForceGroup(gravity)
    effect.addParticles(particles)
    spark_tex = None
    if spark:
        try:
            spark_tex = spark.findTexture('*')
        except Exception:
            spark_tex = None
    if spark_tex:
        try:
            effect.setTexture(spark_tex, ParticleTransparencyFix.TRANSPARENCY_PRIORITY)
        except Exception:
            pass
    return _prepareParticleEffect(effect)


def __makeStarWandCastTrail(numParticles = None, color = None):
    """A light sparkle trail off the star wand tip for the whole cast.

    Attached locally to the wand's joint_attachEmitter (worldRelative=0) so it
    rides the wand from pull-out to put-away.
    """
    loadParticles()
    pool_size = int(numParticles or 12)
    pool_size = max(4, min(pool_size, 40))
    effect = ParticleEffect()
    particles = Particles.Particles('particles-1')
    particles.setFactory('ZSpinParticleFactory')
    particles.setRenderer('SpriteParticleRenderer')
    particles.setEmitter('SphereVolumeEmitter')
    particles.setPoolSize(pool_size)
    particles.setBirthRate(0.08)
    particles.setLitterSize(1)
    particles.setLitterSpread(0)
    particles.setSystemLifespan(0.0)
    particles.setLocalVelocityFlag(0)
    particles.setSystemGrowsOlderFlag(0)
    particles.factory.setLifespanBase(0.7)
    particles.factory.setLifespanSpread(0.2)
    particles.factory.setMassBase(1.0)
    particles.factory.setMassSpread(0.0)
    particles.factory.setTerminalVelocityBase(40.0)
    particles.factory.setTerminalVelocitySpread(4.0)
    particles.factory.setInitialAngle(0.0)
    particles.factory.setInitialAngleSpread(360.0)
    particles.factory.enableAngularVelocity(1)
    particles.factory.setAngularVelocity(60.0)
    particles.factory.setAngularVelocitySpread(120.0)
    particles.renderer.setAlphaMode(BaseParticleRenderer.PRALPHAOUT)
    particles.renderer.setUserAlpha(1.0)
    spark = getParticle('spark')
    if spark:
        particles.renderer.setFromNode(spark)
    ParticleTransparencyFix.prepare_particle_system(
        particles, force_normal_alpha_blend=True)
    particles.renderer.setColor(color or Vec4(1.0, 0.5, 0.05, 1.0))
    particles.renderer.setXScaleFlag(1)
    particles.renderer.setYScaleFlag(1)
    particles.renderer.setInitialXScale(0.32)
    particles.renderer.setFinalXScale(0.05)
    particles.renderer.setInitialYScale(0.32)
    particles.renderer.setFinalYScale(0.05)
    particles.renderer.setAnimAngleFlag(1)
    particles.renderer.setNonanimatedTheta(0.0)
    particles.renderer.setAlphaBlendMethod(BaseParticleRenderer.PPBLENDLINEAR)
    particles.renderer.setAlphaDisable(0)
    particles.emitter.setEmissionType(BaseParticleEmitter.ETRADIATE)
    particles.emitter.setAmplitude(0.4)
    particles.emitter.setAmplitudeSpread(0.2)
    particles.emitter.setOffsetForce(Vec3(0.0, 0.0, 0.25))
    particles.emitter.setExplicitLaunchVector(Vec3(0.0, 0.0, 1.0))
    particles.emitter.setRadiateOrigin(Point3(0.0, 0.0, 0.0))
    particles.emitter.setRadius(0.12)
    effect.addParticles(particles)
    spark_tex = None
    if spark:
        try:
            spark_tex = spark.findTexture('*')
        except Exception:
            spark_tex = None
    if spark_tex:
        try:
            effect.setTexture(spark_tex, ParticleTransparencyFix.TRANSPARENCY_PRIORITY)
        except Exception:
            pass
    return _prepareParticleEffect(effect)


def __makeShiftLift():
    effect = loadParticleFile('pixieDrop.ptf')
    particles = effect.getParticlesNamed('particles-1')
    particles.renderer.setCenterColor(Vec4(1, 1, 0, 0.9))
    particles.renderer.setEdgeColor(Vec4(1, 1, 0, 0.6))
    particles.emitter.setRadius(0.01)
    effect.setHpr(0, 180, 0)
    effect.setPos(0, 0, 0)
    return effect
