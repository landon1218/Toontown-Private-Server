from panda3d.core import *
from direct.actor import Actor
from direct.directnotify import DirectNotifyGlobal
from otp.otpbase import OTPGlobals
import random
Props = ((5, 'partyBall', 'partyBall'),
 (5, 'feather', 'feather-mod', 'feather-chan'),
 (5, 'lips', 'lips'),
 (5, 'lipstick', 'lipstick'),
 (5, 'hat', 'hat'),
 (5, 'cane', 'cane'),
 (5, 'cubes', 'cubes-mod', 'cubes-chan'),
 (5, 'ladder', 'ladder2'),
 (4, 'fishing-pole', 'fishing-pole-mod', 'fishing-pole-chan'),
 (5, '1dollar', '1dollar-bill-mod', '1dollar-bill-chan'),
 (5, 'big-magnet', 'magnet'),
 (5, 'hypno-goggles', 'hypnotize-mod', 'hypnotize-chan'),
 (5, 'slideshow', 'av_screen'),
 (5, 'banana', 'banana-peel-mod', 'banana-peel-chan'),
 (5, 'rake', 'rake-mod', 'rake-chan'),
 (5, 'marbles', 'marbles-mod', 'marbles-chan'),
 (5, 'tnt', 'tnt-mod', 'tnt-chan'),
 (5, 'trapdoor', 'trapdoor'),
 (5, 'quicksand', 'quicksand'),
 (5, 'traintrack', 'traintrack2'),
 (5, 'train', 'train'),
 (5, 'megaphone', 'megaphone'),
 (5, 'aoogah', 'aoogah'),
 (5, 'bikehorn', 'bikehorn'),
 (5, 'bugle', 'bugle'),
 (5, 'elephant', 'elephant'),
 (5, 'fog_horn', 'fog_horn'),
 (5, 'whistle', 'whistle'),
 (5, 'singing', 'singing'),
 (3.5, 'creampie', 'tart'),
 (5, 'bananacreampie', 'bananacreampie'),
 (5, 'fruitpie-slice', 'fruit-pie-slice'),
 (5, 'creampie-slice', 'cream-pie-slice'),
 (5, 'birthday-cake', 'birthday-cake-mod', 'birthday-cake-chan'),
 (5, 'wedding-cake', 'wedding_cake'),
 (3.5, 'squirting-flower', 'squirting-flower'),
 (5, 'glass', 'glass-mod', 'glass-chan'),
 (4, 'water-gun', 'water-gun'),
 (3.5, 'bottle', 'bottle'),
 (5, 'firehose', 'firehose-mod', 'firehose-chan'),
 (5, 'hydrant', 'battle_hydrant'),
 (4, 'stormcloud', 'stormcloud-mod', 'stormcloud-chan'),
 (5, 'geyser', 'geyser'),
 (5, 'building-buster', 'building_buster-mod', 'building_buster-chan'),
 (3.5, 'button', 'button'),
 (5, 'flowerpot', 'flowerpot-mod', 'flowerpot-chan'),
 (5, 'sandbag', 'sandbag-mod', 'sandbag-chan'),
 (4, 'anvil', 'anvil-mod', 'anvil-chan'),
 (5, 'weight', 'weight-mod', 'weight-chan'),
 (5, 'safe', 'safe-mod', 'safe-chan'),
 (5, 'piano', 'piano-mod', 'piano-chan'),
 (5, 'rake-react', 'rake-step-mod', 'rake-step-chan'),
 (5, 'pad', 'pad'),
 (4, 'propeller', 'propeller-mod', 'propeller-chan'),
 (5, 'calculator', 'calculator-mod', 'calculator-chan'),
 (5, 'rollodex', 'roll-o-dex'),
 (5, 'rubber-stamp', 'rubber-stamp'),
 (5, 'rubber-stamp-pad', 'rubber-stamp-pad-mod', 'rubber-stamp-pad-chan'),
 (5, 'bottlerocket', 'bottlerocket'),
 (5, 'smile', 'smile-mod', 'smile-chan'),
 (5, 'golf-club', 'golf-club'),
 (5, 'golf-ball', 'golf-ball'),
 (5, 'redtape', 'redtape'),
 (5, 'redtape-tube', 'redtape-tube'),
 (5, 'bounced-check', 'bounced-check'),
 (5, 'calculator', 'calculator-mod', 'calculator-chan'),
 (3.5, 'clip-on-tie', 'clip-on-tie-mod', 'clip-on-tie-chan'),
 (5, 'pen', 'pen'),
 (5, 'pencil', 'pencil'),
 (3.5, 'phone', 'phone'),
 (3.5, 'receiver', 'receiver'),
 (5, 'sharpener', 'sharpener'),
 (3.5, 'shredder', 'shredder'),
 (3.5, 'shredder-paper', 'shredder-paper-mod', 'shredder-paper-chan'),
 (5, 'watercooler', 'watercooler'),
 (5, 'dagger', 'dagger'),
 (5, 'card', 'card'),
 (5, 'baseball', 'baseball'),
 (5, 'bird', 'bird'),
 (5, 'can', 'can'),
 (5, 'cigar', 'cigar'),
 (5, 'evil-eye', 'evil-eye'),
 (5, 'gavel', 'gavel'),
 (5, 'half-windsor', 'half-windsor'),
 (5, 'lawbook', 'lawbook'),
 (5, 'newspaper', 'newspaper'),
 (5, 'pink-slip', 'pink-slip'),
 (5, 'teeth', 'teeth-mod', 'teeth-chan'),
 (5, 'power-tie', 'power-tie'),
 (3.5, 'spray', 'spray'),
 (3.5, 'splash', 'splash'),
 (3.5, 'splat', 'splat-mod', 'splat-chan'),
 (3.5, 'stun', 'stun-mod', 'stun-chan'),
 (3.5, 'glow', 'glow'),
 (3.5, 'suit_explosion', 'suit_explosion-mod', 'suit_explosion-chan'),
 (3.5, 'suit_explosion_dust', 'dust_cloud'),
 (4, 'ripples', 'ripples'),
 (4, 'wake', 'wake'),
 (4, 'splashdown', 'SZ_splashdown-mod', 'SZ_splashdown-chan'),
 (5, 'bentwand', 'bentwand'),
 (5, 'sodacan', 'sodacan'))
CreampieColor = VBase4(250.0 / 255.0, 241.0 / 255.0, 24.0 / 255.0, 1.0)
FruitpieColor = VBase4(55.0 / 255.0, 40.0 / 255.0, 148.0 / 255.0, 1.0)
BirthdayCakeColor = VBase4(253.0 / 255.0, 119.0 / 255.0, 220.0 / 255.0, 1.0)
Splats = {'tart': (0.3, FruitpieColor),
 'fruitpie-slice': (0.5, FruitpieColor),
 'creampie-slice': (0.5, CreampieColor),
 'fruitpie': (0.7, FruitpieColor),
 'creampie': (0.7, CreampieColor),
 'bananacreampie': (0.9, CreampieColor),
 'birthday_slice': (0.9, BirthdayCakeColor),
 'birthday-cake': (0.9, BirthdayCakeColor)}
Variants = ('tart',
 'fruitpie',
 'bananacreampie',
 'splat-tart',
 'dust',
 'kapow',
 'double-windsor',
 'splat-fruitpie-slice',
 'splat-creampie-slice',
 'splat-fruitpie',
 'splat-creampie',
 'splat-bananacreampie',
 'birthday_slice',
 'splat-birthday_slice',
 'splat-birthday-cake',
 'splash-from-splat',
 'clip-on-tie',
 'lips',
 'small-magnet',
 '5dollar',
 '10dollar',
 'bottlerocket',
 'bottlerocket-static',
 'sodacan',
 'sodacan-static',
 'gascan',
 'boom-match',
 'bomb',
 'boom-present',
 'guided-rocket',
 'boom-shotgun',
 'boom_crate',
 'toy-squeak-hammer',
 'wooden-mallet',
 'cheese-hammer',
 'sledge-hammer',
 'oblivion-hammer',
 'star-hammer',
 'mega-hammer',
 'christmas-cracker',
 'building-buster',
 'suit_explosion',
 'quicksand',
 'trapdoor',
 'geyser',
 'ship',
 'trolley',
 'traintrack',
 'teleporthole',
 'piano-tuna',
 'shipping-container',
 'beartrap',
 'beartrap-static',
 'laughing-gas',
 'rainbow-toonup',
 'fakepromotionletter',
 'fakepromotionletter-static',
 'wizardhat',
 'scroll',
 'woodenshield',
 'cauldron',
 'magic-mirror',
 'magic_lamp',
 'shrink_ray',
 'pufferfish',
 'grandfinale')

def applyPropFrameBlend(prop):
    """Give animated battle props the same low-FPS smoothing used by Avatars.

    Toons already call setBlend(frameBlend=True), which makes old 24 FPS actor
    animation look smooth at modern render rates.  Battle props are plain Actor
    instances, so their -chan animations need the same setting when they are
    loaded and again when Actor copies are made for battle/movie tracks.
    """
    if isinstance(prop, Actor.Actor):
        try:
            prop.setBlend(frameBlend=ConfigVariableBool('smooth-actor-frame-blend', 1).value)
        except Exception as e:
            PropPool.notify.warning('Could not enable frameBlend on prop %s: %s' % (prop.getName(), e))
    return prop

class PropPool:
    notify = DirectNotifyGlobal.directNotify.newCategory('PropPool')

    def __init__(self):
        self.props = {}
        self.propCache = []
        self.propStrings = {}
        self.propTypes = {}
        self.maxPoolSize = ConfigVariableInt('prop-pool-size', 8).value
        for p in Props:
            phase = p[0]
            propName = p[1]
            modelName = p[2]
            if len(p) == 4:
                animName = p[3]
                propPath = self.getPath(phase, modelName)
                animPath = self.getPath(phase, animName)
                self.propTypes[propName] = 'actor'
                self.propStrings[propName] = (propPath, animPath)
            else:
                propPath = self.getPath(phase, modelName)
                self.propTypes[propName] = 'model'
                self.propStrings[propName] = (propPath,)

        propName = 'tart'
        self.propStrings[propName] = (self.getPath(3.5, 'tart'),)
        self.propTypes[propName] = 'model'
        propName = 'fruitpie'
        self.propStrings[propName] = (self.getPath(3.5, 'tart'),)
        self.propTypes[propName] = 'model'
        propName = 'double-windsor'
        self.propStrings[propName] = (self.getPath(5, 'half-windsor'),)
        self.propTypes[propName] = 'model'
        splatAnimFileName = self.getPath(3.5, 'splat-chan')
        for splat in list(Splats.keys()):
            propName = 'splat-' + splat
            self.propStrings[propName] = (self.getPath(3.5, 'splat-mod'), splatAnimFileName)
            self.propTypes[propName] = 'actor'

        propName = 'splash-from-splat'
        self.propStrings[propName] = (self.getPath(3.5, 'splat-mod'), splatAnimFileName)
        self.propTypes[propName] = 'actor'
        propName = 'small-magnet'
        self.propStrings[propName] = (self.getPath(5, 'magnet'),)
        self.propTypes[propName] = 'model'
        propName = '5dollar'
        self.propStrings[propName] = (self.getPath(5, '1dollar-bill-mod'), self.getPath(5, '1dollar-bill-chan'))
        self.propTypes[propName] = 'actor'
        propName = '10dollar'
        self.propStrings[propName] = (self.getPath(5, '1dollar-bill-mod'), self.getPath(5, '1dollar-bill-chan'))
        self.propTypes[propName] = 'actor'
        propName = 'dust'
        self.propStrings[propName] = (self.getPath(5, 'dust-mod'), self.getPath(5, 'dust-chan'))
        self.propTypes[propName] = 'actor'
        propName = 'kapow'
        self.propStrings[propName] = (self.getPath(5, 'kapow-mod'), self.getPath(5, 'kapow-chan'))
        self.propTypes[propName] = 'actor'
        propName = 'ship'
        self.propStrings[propName] = ('phase_5/models/props/ship.bam',)
        self.propTypes[propName] = 'model'
        self.__setModelProp('gagshop-sign',
                            'phase_5/models/props/gagshopsign.bam',
                            'phase_5/models/props/gag_shop_sign.bam')
        propName = 'trolley'
        self.propStrings[propName] = ('phase_4/models/modules/trolley_station_TT',)
        self.propTypes[propName] = 'model'
        propName = 'toy-squeak-hammer'
        self.propStrings[propName] = ('phase_5/models/props/toy_squeak_hammer.bam',)
        self.propTypes[propName] = 'model'
        propName = 'wooden-mallet'
        self.propStrings[propName] = ('phase_5/models/props/wooden_mallet.bam',)
        self.propTypes[propName] = 'model'
        propName = 'cheese-hammer'
        self.propStrings[propName] = ('phase_5/models/props/cheesehammer.bam',)
        self.propTypes[propName] = 'model'
        propName = 'sledge-hammer'
        self.propStrings[propName] = ('phase_5/models/props/sledge_hammer.bam',)
        self.propTypes[propName] = 'model'
        propName = 'oblivion-hammer'
        self.propStrings[propName] = ('phase_5/models/props/oblivion.bam',)
        self.propTypes[propName] = 'model'
        propName = 'star-hammer'
        self.propStrings[propName] = ('phase_5/models/props/starhammer.bam',)
        self.propTypes[propName] = 'model'
        propName = 'mega-hammer'
        self.propStrings[propName] = ('phase_5/models/props/megahammer.bam',)
        self.propTypes[propName] = 'model'
        propName = 'christmas-cracker'
        self.propStrings[propName] = ('phase_5/models/props/christmas_cracker.bam',)
        self.propTypes[propName] = 'model'
        # BOOM level 1 Bottle Rocket uses two separate props:
        #   bottlerocket-static -> the plain static BAM glued to the Toon's hand
        #   bottlerocket        -> the animated -mod/-chan Actor for the flight
        # Keeping these separate prevents the hand-held prop from inheriting the
        # animated Actor's root/joint state before the frame-104 swap.
        propName = 'bottlerocket-static'
        self.propStrings[propName] = (self.getPath(5, 'bottlerocket'),)
        self.propTypes[propName] = 'model'
        self.__useOptionalActorProp('bottlerocket', 5, 'bottlerocket-mod', 'bottlerocket-chan')
        propName = 'sodacan-static'
        self.propStrings[propName] = (self.getPath(5, 'sodacan'),)
        self.propTypes[propName] = 'model'
        self.__useOptionalActorProp('sodacan', 5, 'sodacan-mod', 'sodacan-chan')
        self.__setModelProp('gascan',
                            'phase_5/models/props/gascan.bam')
        self.__setModelProp('boom-match',
                            'phase_5/models/props/boom_match.bam')
        # BOOM level 4 Classic Bomb: a static model thrown into world space by
        # the movie (like the gas can).  It carries two locators --
        # joint_attachEmitter_fuse (top, lit-fuse spark) and
        # joint_attachEmitter_base (bottom, cog-death explosion).
        self.__setModelProp('bomb',
                            'phase_5/models/props/bomb.bam')
        # BOOM level 5 Exploding Present.  Its joint_attachEmitter locator is
        # the fuse tip; the model root sits at floor height for the blast.
        self.__setModelProp('boom-present',
                            'phase_5/models/props/boom_present.bam')
        # Guided Rocket is a static model animated entirely by MovieBoom.  Its
        # BAM contains UVs but no texture stage, so makeVariant binds the
        # supplied texture explicitly.
        self.__setModelProp('guided-rocket',
                            'phase_5/models/props/boom_rocket.bam')
        # Double Barrel Shotgun is a static prop driven by its custom Toon
        # animation.  The exported BAM retains UVs but not its texture stage,
        # so makeVariant restores the supplied painted texture.
        self.__setModelProp('boom-shotgun',
                            'phase_5/models/props/boom_shotgun.bam')
        # Crate of Explosives (BOOM level 8).  A static hand-off prop grown at the
        # battle centre by MovieBoom; carries three fuse-tip emitters
        # (joint_attachEmitter_fuse1/2/3) plus joint_attachEmitter_base for the
        # cog-death blast.  makeVariant binds its painted texture explicitly.
        self.__setModelProp('boom_crate',
                            'phase_5/models/props/boom_crate.bam')

        # Custom gag props from the expanded gag registry.  These are registered
        # here instead of in each movie module so the rest of battle code can keep
        # using the normal globalPropPool system.
        #
        # Star Wand (Magic level 1) replaces the old bent wand.  It is a plain
        # model prop that carries its own baked material colors -- do NOT apply a
        # texture to it, or the authored red/gold star tint is lost.  A
        # joint_attachEmitter locator at the star tip drives the cast pixie dust.
        self.__setModelProp('star_wand',
                            'phase_5/models/props/star_wand.bam')
        self.__setModelProp('electric-megaphone',
                            'phase_5/models/props/electric_megaphone.bam',
                            'phase_5/models/props/electric-megaphone.bam')
        self.__setModelProp('piano-tuna',
                            'phase_5/models/props/piano_tuna_gag.bam')
        self.__setModelProp('laughing-gas',
                            'phase_5/models/props/laughing_gas.bam',
                            'phase_5/models/props/laughing_gas_gag.bam',
                            'phase_5/models/props/laughing_gas_cylinder.bam',
                            'phase_5/models/props/laughing_gas_canister.bam',
                            'phase_5/models/props/laughinggas.bam',
                            'phase_5/models/props/laughinggas_gag.bam',
                            'phase_5/models/props/laughing-gas.bam')
        self.__setModelProp('rainbow-toonup',
                            'phase_5/models/props/rainbow_toonup.bam',
                            'phase_5/models/props/rainbow_toonup.egg',
                            'phase_5/models/props/rainbow-toonup.bam')
        self.__setModelProp('wizardhat',
                            'phase_5/models/props/wizard_hat.bam')
        self.__setModelProp('scroll',
                            'phase_5/models/props/scroll.bam')
        self.__setModelProp('woodenshield',
                            'phase_5/models/props/wooden_shield.bam')
        self.__setModelProp('cauldron',
                            'phase_5/models/props/magic_cauldron.bam')
        # Magic Lamp (Magic level 5, replaces the old Rabbit in a Hat).  A
        # static hand-held model colored by its baked material colors (see
        # makeVariant); the wish itself is all code-driven FX.  It carries a
        # joint_attachEmitter locator at the spout for the blue smoke clouds.
        self.__setModelProp('magic_lamp',
                            'phase_5/models/props/magic_lamp.bam')
        # Magic Mirror (Magic level 7).  The BAM's authored materials provide
        # every visible color; makeVariant explicitly disables texture stages
        # so no inventory/legacy trick-mirror texture can override them.
        self.__setModelProp('magic-mirror',
                            'phase_5/models/props/magic_mirror.bam')
        # Shrink Ray (Magic level 6).  A static hand-held ray with its own
        # painted texture (see makeVariant); the blue shrink beam is code-driven
        # FX fired from the muzzle tip (registry emitter_pos, no locator joint).
        self.__setModelProp('shrink_ray',
                            'phase_5/models/props/shrink_ray.bam')
        # Grand Finale (Magic level 9): a full stage with four authored Cog
        # footholds named joint_attachEmitter_foot1 through foot4.
        self.__setModelProp('grandfinale',
                            'phase_5/models/props/grand_finale.bam',
                            'phase_5/models/props/grand_finale.egg')
        self.__setModelProp('flunky-lure',
                            'phase_5/models/props/flunky_lure/flunky_lure.bam')
        self.__setModelProp('pufferfish',
                            'phase_5/models/props/pufferfish.bam',
                            'phase_5/models/props/puffer_fish.bam')
        self.__setActorOrModelProp('sprinkler',
                                   ('phase_5/models/props/sprinkler-mod.bam', 'phase_5/models/props/sprinkler-chan.bam'),
                                   ('phase_5/models/props/sprinkler_mod.bam', 'phase_5/models/props/sprinkler_chan.bam'),
                                   modelFallbacks=('phase_5/models/props/sprinkler.bam',))
        self.__setModelProp('birthday_slice',
                            'phase_5/models/props/bdayslice.bam')
        self.__setModelProp('shipping-container',
                            'phase_5/models/props/shipping_container.bam',
                            'phase_5/models/props/shipping_container.egg')
        self.__registerBearTrapStaticProp()
        self.__setActorOrModelProp('beartrap',
                                   ('phase_5/models/props/bear_trap-mod.bam', 'phase_5/models/props/bear_trap-chan.bam'),
                                   ('phase_5/models/props/beartrap-mod.bam', 'phase_5/models/props/beartrap-chan.bam'),
                                   modelFallbacks=('phase_5/models/props/bear_trap.bam',
                                                   'phase_5/models/props/beartrap.bam',
                                                   'phase_5/models/props/bear-trap.bam'))
        self.__setActorOrModelProp('teleporthole',
                                   ('phase_3.5/models/props/portal-mod.bam', 'phase_3.5/models/props/portal-chan.bam'),
                                   ('phase_3.5/models/props/portal-mod', 'phase_3.5/models/props/portal-chan'),
                                   modelFallbacks=('phase_3.5/models/props/portal-mod.bam',
                                                   'phase_3.5/models/props/portal-mod'))
        # LURE level 4 Counterfeit Promotion uses two separate props, like the
        # Bottle Rocket: a static letter glued to the Toon's hand until the
        # toss animation's swap frame, then the animated -mod/-chan Actor that
        # flies out into the battle.
        self.__setModelProp('fakepromotionletter-static',
                            'phase_5/models/props/fakepromotionletter.bam')
        self.__setActorOrModelProp('fakepromotionletter',
                                   ('phase_5/models/props/fakepromotionletter-mod.bam', 'phase_5/models/props/fakepromotionletter-chan.bam'),
                                   modelFallbacks=('phase_5/models/props/fakepromotionletter.bam',))

    def __fileExists(self, filePath):
        filename = Filename(filePath)
        return filename.resolveFilename(getModelPath().getValue())

    def __modelExists(self, modelPath):
        for extension in ('', '.bam', '.egg'):
            filename = Filename(modelPath + extension)
            if filename.resolveFilename(getModelPath().getValue()):
                return 1
        return 0

    def __useOptionalActorProp(self, propName, phase, modelName, animName):
        modelPath = self.getPath(phase, modelName)
        animPath = self.getPath(phase, animName)
        if self.__modelExists(modelPath) and self.__modelExists(animPath):
            self.propStrings[propName] = (modelPath, animPath)
            self.propTypes[propName] = 'actor'

    def __firstExistingModelPath(self, paths):
        for modelPath in paths:
            if self.__modelExists(modelPath):
                return modelPath
        return paths[0]

    def __setModelProp(self, propName, *modelPaths):
        self.propStrings[propName] = (self.__firstExistingModelPath(modelPaths),)
        self.propTypes[propName] = 'model'

    def __registerBearTrapStaticProp(self):
        self.__setModelProp('beartrap-static',
                            'phase_5/models/props/bear_trap.bam',
                            'phase_5/models/props/beartrap.bam',
                            'phase_5/models/props/bear-trap.bam',
                            'phase_5/models/props/bear_trap_static.bam',
                            'phase_5/models/props/beartrap-static.bam')

    def __ensureCustomPropRegistered(self, name):
        # The preserved Bear Trap movie requests this alias directly.  Keep a
        # lookup-time fallback as well as the normal startup registration so a
        # stale or partially initialized prop pool cannot raise a KeyError.
        if name == 'beartrap-static' and name not in self.propTypes:
            self.__registerBearTrapStaticProp()

    def __setActorOrModelProp(self, propName, *actorPairs, **kw):
        for modelPath, animPath in actorPairs:
            if self.__modelExists(modelPath) and self.__modelExists(animPath):
                self.propStrings[propName] = (modelPath, animPath)
                self.propTypes[propName] = 'actor'
                return

        modelFallbacks = kw.get('modelFallbacks', ())
        for modelPath in modelFallbacks:
            if self.__modelExists(modelPath):
                self.propStrings[propName] = (modelPath,)
                self.propTypes[propName] = 'model'
                return

        if actorPairs:
            self.propStrings[propName] = (actorPairs[0][0], actorPairs[0][1])
            self.propTypes[propName] = 'actor'
        elif modelFallbacks:
            self.propStrings[propName] = (modelFallbacks[0],)
            self.propTypes[propName] = 'model'

    def __applyTextureIfExists(self, propName, *texturePaths):
        prop = self.props.get(propName)
        if prop is None:
            return
        for texturePath in texturePaths:
            if not self.__fileExists(texturePath):
                continue
            try:
                tex = loader.loadTexture(texturePath)
                tex.setMinfilter(Texture.FTLinearMipmapLinear)
                tex.setMagfilter(Texture.FTLinear)
                prop.setTexture(tex, 1)
            except Exception as e:
                self.notify.warning('Could not apply texture %s to %s: %s' % (texturePath, propName, e))
            return

    def __applyNormalMapIfExists(self, propName, textureStageName, *texturePaths):
        prop = self.props.get(propName)
        if prop is None:
            return
        for texturePath in texturePaths:
            if not self.__fileExists(texturePath):
                continue
            try:
                normal = loader.loadTexture(texturePath)
                normal.setMinfilter(Texture.FTLinearMipmapLinear)
                normal.setMagfilter(Texture.FTLinear)
                normalStage = TextureStage(textureStageName)
                normalStage.setMode(TextureStage.MNormal)
                prop.setTexture(normalStage, normal, 1)
                prop.setShaderAuto()
            except Exception as e:
                self.notify.warning('Could not apply normal map %s to %s: %s' % (texturePath, propName, e))
            return

    def getPath(self, phase, model):
        return 'phase_%s/models/props/%s' % (phase, model)

    def makeVariant(self, name):
        if name == 'tart':
            self.props[name].setScale(0.5)
        elif name == 'fruitpie':
            self.props[name].setScale(0.75)
        elif name == 'bananacreampie':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/banana_tart_texture.png')
        elif name == 'double-windsor':
            self.props[name].setScale(1.5)
        elif name[:6] == 'splat-':
            prop = self.props[name]
            scale = prop.getScale() * Splats[name[6:]][0]
            prop.setScale(scale)
            prop.setColor(Splats[name[6:]][1])
        elif name == 'splash-from-splat':
            self.props[name].setColor(0.75, 0.75, 1.0, 1.0)
        elif name == 'clip-on-tie':
            tie = self.props[name]
            tie.getChild(0).setHpr(23.86, -16.03, 9.18)
        elif name == 'small-magnet':
            self.props[name].setScale(0.5)
        elif name == 'shredder-paper':
            paper = self.props[name]
            paper.setPosHpr(2.22, -0.95, 1.16, -48.61, 26.57, -111.51)
            paper.flattenMedium()
        elif name == 'lips':
            lips = self.props[name]
            lips.setPos(0, 0, -3.04)
            lips.flattenMedium()
        elif name == '5dollar':
            tex = loader.loadTexture('phase_5/maps/dollar_5.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name == '10dollar':
            tex = loader.loadTexture('phase_5/maps/dollar_10.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name == 'wizardhat':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/wizard_hat_texture.png')
        elif name == 'scroll':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/scroll_texture.png')
        elif name == 'woodenshield':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/shield_texture.png')
        elif name == 'cauldron':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/cauldron_texture.png')
        elif name == 'magic_lamp':
            # The lamp has its own painted texture; re-apply it here because
            # the BAM exporter can strip texture bindings.
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/magic_lamp_texture.png')
        elif name == 'shrink_ray':
            # The ray has its own painted texture; re-apply it here because the
            # BAM exporter can strip texture bindings.
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/shrink_ray_texture.png')
        elif name == 'grandfinale':
            # Override the absolute Blender source path baked into the model.
            self.__applyTextureIfExists(name, 'phase_5/maps/oldstage.png')
            try:
                normal = loader.loadTexture('phase_5/maps/oldstageNormal.png')
                normal.setMinfilter(Texture.FTLinearMipmapLinear)
                normal.setMagfilter(Texture.FTLinear)
                normalStage = TextureStage('grandFinaleNormal')
                normalStage.setMode(TextureStage.MNormal)
                self.props[name].setTexture(normalStage, normal, 1)
                self.props[name].setShaderAuto()
            except Exception as e:
                self.notify.warning('Could not apply Grand Finale normal map: %s' % e)
        elif name == 'magic-mirror':
            # Keep lighting/material evaluation, but categorically ignore any
            # texture stage inherited from an old prop-pool variant.
            self.props[name].setTextureOff(1)
        elif name == 'toy-squeak-hammer':
            tex = loader.loadTexture('phase_5/maps/toy_squeak_hammer.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name == 'wooden-mallet':
            tex = loader.loadTexture('phase_5/maps/wooden_mallet_texture.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name == 'cheese-hammer':
            tex = loader.loadTexture('phase_5/maps/cheesehammer_texture.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name == 'sledge-hammer':
            tex = loader.loadTexture('phase_5/maps/sledge_hammer_texture.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name == 'oblivion-hammer':
            # The exported BAM has UVs but no reliable texture stages. Bind the
            # source-relative color and normal textures every time the pooled
            # prop is first loaded so no Blender absolute paths are required.
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/oblivion/Oblivion_color.png')
            self.__applyNormalMapIfExists(name, 'oblivionNormal',
                                          'phase_5/maps/oblivion/Oblivion_normal.png')
        elif name == 'mega-hammer':
            # M.E.G.A Mallet is colored by its exported Panda material and
            # vertex colors.  Strip inherited texture stages without disabling
            # battle lighting, so the authored material remains visible.
            self.props[name].setTextureOff(1)
        elif name in ('star-hammer', 'christmas-cracker'):
            # Like the Rainbow Toon-Up prop, this model gets its colors from
            # exported materials rather than a texture image.
            self.props[name].setTextureOff(1)
            self.props[name].setLightOff(1)
        elif name in ('bottlerocket', 'bottlerocket-static'):
            tex = loader.loadTexture('phase_5/maps/rocket_gag_texture.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name in ('sodacan', 'sodacan-static'):
            tex = loader.loadTexture('phase_5/maps/sodacan_texture.png')
            tex.setMinfilter(Texture.FTLinearMipmapLinear)
            tex.setMagfilter(Texture.FTLinear)
            self.props[name].setTexture(tex, 1)
        elif name == 'gascan':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/gascan_texture.png')
        elif name == 'boom-match':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/match_texture.png')
        elif name == 'bomb':
            self.__applyTextureIfExists(name,
                                         'phase_5/maps/bomb_texture.png')
        elif name == 'boom-present':
            self.__applyTextureIfExists(name,
                                         'phase_5/maps/present_texture.png')
        elif name == 'guided-rocket':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/boom_rocket_texture.png')
        elif name == 'boom-shotgun':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/shotgun_texture.png')
        elif name == 'boom_crate':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/boom_crate_texture.png')
        elif name == 'electric-megaphone':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/electric_megaphone_texture.png',
                                        'phase_5/maps/electric_megaphone.png')
        elif name == 'piano-tuna':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/PianoTuna.png',
                                        'phase_5/maps/piano_tuna.png')
        elif name == 'laughing-gas':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/laughing_gas_texture.png',
                                        'phase_5/maps/laughing_gas.png',
                                        'phase_5/maps/laughing-gas.png')
        elif name == 'pufferfish':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/pufferfish_texture.png',
                                        'phase_5/maps/pufferfish.png')
        elif name == 'sprinkler':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/sprinkler_texture.png',
                                        'phase_5/maps/garden_sprinkler_texture.png',
                                        'phase_5/maps/sprinkler.png')
        elif name == 'birthday_slice':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/bday_slice_texture.png')
        elif name == 'shipping-container':
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/shipping_container_texture.png')
        elif name in ('beartrap', 'beartrap-static'):
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/bear_trap_texture.png',
                                        'phase_5/maps/beartrap_texture.png')
        elif name in ('fakepromotionletter', 'fakepromotionletter-static'):
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/letter_texture.jpg')
        elif name == 'teleporthole':
            p = self.props[name]
            p.setBin('shadow', 0)
            p.setDepthTest(0)
            p.setDepthWrite(0)
            p.setTwoSided(1)
        elif name == 'rainbow-toonup':
            # This model is colored by its exported material colors, which
            # egg2bam preserves as per-geom ColorAttribs.
            self.props[name].setTextureOff(1)
            self.props[name].setLightOff(1)
        elif name == 'dust':
            bin = 110
            for cloudNum in range(1, 12):
                cloudName = '**/cloud' + str(cloudNum)
                cloud = self.props[name].find(cloudName)
                cloud.setBin('fixed', bin)
                bin -= 10

        elif name == 'kapow':
            l = self.props[name].find('**/letters')
            l.setBin('fixed', 20)
            e = self.props[name].find('**/explosion')
            e.setBin('fixed', 10)
        elif name == 'suit_explosion':
            joints = ['**/joint_scale_POW', '**/joint_scale_BLAM', '**/joint_scale_BOOM']
            joint = random.choice(joints)
            self.props[name].find(joint).hide()
            joints.remove(joint)
            joint = random.choice(joints)
            self.props[name].find(joint).hide()
        elif name == 'quicksand' or name == 'trapdoor':
            p = self.props[name]
            p.setBin('shadow', -5)
            p.setDepthWrite(0)
            p.getChild(0).setPos(0, 0, OTPGlobals.FloorOffset)
        elif name == 'traintrack' or name == 'traintrack2':
            prop = self.props[name]
            prop.find('**/tunnel3').hide()
            prop.find('**/tunnel2').hide()
            prop.find('**/tracksA').setPos(0, 0, OTPGlobals.FloorOffset)
        elif name == 'geyser':
            p = self.props[name]
            s = SequenceNode('geyser')
            p.findAllMatches('**/Splash*').reparentTo(NodePath(s))
            s.loop(0)
            s.setFrameRate(12)
            p.attachNewNode(s)
        elif name == 'ship':
            self.props[name] = self.props[name].find('**/ship_gag')
        elif name == 'gagshop-sign':
            # This BAM is already the standalone drop prop.  Do not search for
            # a sign node inside a complete gag-shop building, which could pick
            # the building root and drop the entire shop into battle.
            self.__applyTextureIfExists(name,
                                        'phase_5/maps/gag_shop_sign_texture.png',
                                        'phase_5/maps/gagshopsign_texture.png')
        elif name == 'trolley':
            self.props[name] = self.props[name].find('**/trolley_car')

    def unloadProps(self):
        for p in list(self.props.values()):
            if type(p) != type(()):
                self.__delProp(p)

        self.props = {}
        self.propCache = []

    def getProp(self, name):
        self.__ensureCustomPropRegistered(name)
        return self.__getPropCopy(name)

    def preloadProp(self, name):
        """Warm a large prop's model, textures, shader and prop-pool variant.

        Grand Finale's two 3000x3000 textures otherwise decode on the first
        frame of its movie, which produces a visible client hitch.  Preloading
        during the normal BattleProps startup moves that one-time work to the
        existing loading phase and leaves getProp() as a cheap cached copy.
        """
        try:
            prop = self.getProp(name)
            try:
                win = getattr(base, 'win', None)
                if win is not None:
                    prop.prepareScene(win.getGsg())
            finally:
                prop.removeNode()
        except Exception as e:
            self.notify.warning('Could not preload prop %s: %s' % (name, e))

    def __getPropCopy(self, name):
        if self.propTypes[name] == 'actor':
            if name not in self.props:
                prop = Actor.Actor()
                prop.loadModel(self.propStrings[name][0])
                animDict = {}
                animDict[name] = self.propStrings[name][1]
                prop.loadAnims(animDict)
                prop.setName(name)
                applyPropFrameBlend(prop)
                self.storeProp(name, prop)
                if name in Variants:
                    self.makeVariant(name)
            propCopy = Actor.Actor(other=self.props[name])
            applyPropFrameBlend(propCopy)
            return propCopy
        else:
            if name not in self.props:
                prop = loader.loadModel(self.propStrings[name][0])
                prop.setName(name)
                self.storeProp(name, prop)
                if name in Variants:
                    self.makeVariant(name)
            return self.props[name].copyTo(hidden)

    def storeProp(self, name, prop):
        self.props[name] = prop
        self.propCache.append(prop)
        if len(self.props) > self.maxPoolSize:
            oldest = self.propCache.pop(0)
            del self.props[oldest.getName()]
            self.__delProp(oldest)
        self.notify.debug('props = %s' % self.props)
        self.notify.debug('propCache = %s' % self.propCache)

    def getPropType(self, name):
        self.__ensureCustomPropRegistered(name)
        return self.propTypes[name]

    def __delProp(self, prop):
        if prop == None:
            self.notify.warning('tried to delete null prop!')
            return
        if isinstance(prop, Actor.Actor):
            prop.cleanup()
        else:
            prop.removeNode()
        return


globalPropPool = PropPool()
if ConfigVariableBool('preload-grand-finale-stage', 1).value:
    globalPropPool.preloadProp('grandfinale')
