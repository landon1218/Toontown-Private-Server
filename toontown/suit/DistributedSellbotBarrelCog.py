from panda3d.core import *
from direct.distributed import DistributedNode
from direct.distributed.ClockDelta import globalClockDelta
from direct.interval.IntervalGlobal import *
from direct.directnotify import DirectNotifyGlobal
from toontown.battle import BattleProps
from toontown.toonbase import ToontownGlobals
from toontown.suit import Suit
from toontown.suit import SellbotBossGlobals
from toontown.suit import SuitTimings


class DistributedSellbotBarrelCog(DistributedNode.DistributedNode):
    """Client half of the VP side-ledge barrel cog. Builds a plain Suit actor,
    flies in from the side of the arena, throws laugh barrels at toons with a
    telegraphed drop shadow, takes pie hits (green->red chest meter) and blows
    up when destroyed."""
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedSellbotBarrelCog')

    def __init__(self, cr):
        DistributedNode.DistributedNode.__init__(self, cr)
        NodePath.__init__(self)
        self.bossCogId = None
        self.dnaString = None
        self.slot = 0
        self.maxHits = 1
        self.suit = None
        self.chestMeter = None
        self.pieCollNode = None
        self.exploding = 0
        self.flyInTrack = None
        self.propeller = None
        self.propellerSound = None
        self.barrelTracks = []
        self.reactTrack = None
        self.tossing = 0

    # --- distributed field setters ----------------------------------------
    def setBossCogId(self, bossCogId):
        self.bossCogId = bossCogId

    def setDNAString(self, dnaString):
        self.dnaString = dnaString

    def setSlot(self, slot):
        self.slot = slot

    def setMaxHits(self, maxHits):
        self.maxHits = maxHits

    # --- generation --------------------------------------------------------
    def generate(self):
        self.assign(render.attachNewNode(self.uniqueName('SellbotBarrelCog')))
        DistributedNode.DistributedNode.generate(self)

    def announceGenerate(self):
        DistributedNode.DistributedNode.announceGenerate(self)
        self.__makeSuit()
        self.__makePieCollision()
        self.__makeChestMeter()
        self.__flyIn()
        self.accept('localPieSplat', self.__localPieSplat)

    def __makeSuit(self):
        self.suit = Suit.Suit()
        self.suit.setDNAString(self.dnaString)
        # These VP-only hazard Cogs use the chest attachment for their custom
        # hit meter, so hide the normal department medallion underneath it.
        if getattr(self.suit, 'corpMedallion', None):
            self.suit.corpMedallion.hide()
        # Body C has no throw-object asset, so give it the stock throw-paper
        # motion as a compatible fallback. Both motions use the same custom
        # name below, guaranteeing that every randomly selected Sellbot can
        # visibly toss its barrel.
        try:
            filePrefix, bodyPhase = Suit.ModelDict[self.suit.style.body]
            if self.suit.style.body == 'c':
                tossAnim = 'phase_' + str(bodyPhase) + filePrefix + 'throw-paper'
            else:
                tossAnim = 'phase_5' + filePrefix + 'throw-object'
            self.suit.loadAnims({'barrel-toss': tossAnim})
        except Exception:
            self.notify.warning('could not load barrel toss animation for %s' % self.dnaString)
        self.suit.reparentTo(self)
        self.suit.loop('neutral')

    def __makePieCollision(self):
        # A tangible sphere the toons' pies can splat against. Tagged so the
        # local-toon pie handler can report the hit to us.
        collSphere = CollisionSphere(0, 0, self.suit.getHeight() * 0.5, self.suit.getHeight() * 0.6)
        collSphere.setTangible(1)
        collNode = CollisionNode(self.uniqueName('barrelCogColl'))
        collNode.addSolid(collSphere)
        collNode.setCollideMask(ToontownGlobals.PieBitmask)
        self.pieCollNode = self.suit.attachNewNode(collNode)
        self.pieCollNode.setTag('pieCode', str(ToontownGlobals.PieCodeSellbotCog))
        self.pieCollNode.setTag('barrelCogId', str(self.doId))

    def __makeChestMeter(self):
        model = loader.loadModel('phase_3.5/models/gui/matching_game_gui')
        button = model.find('**/minnieCircle')
        button.setScale(3.0)
        button.setH(180.0)
        button.setColor(Vec4(0, 1, 0, 1))
        chestNull = self.suit.find('**/def_joint_attachMeter')
        if chestNull.isEmpty():
            chestNull = self.suit.find('**/joint_attachMeter')
        if not chestNull.isEmpty():
            button.reparentTo(chestNull)
            self.chestMeter = button
        model.removeNode()

    def __flyIn(self):
        landingPos, startPos = SellbotBossGlobals.BarrelCogSlots[self.slot % len(SellbotBossGlobals.BarrelCogSlots)]
        landingPos = Point3(*landingPos)
        startPos = Point3(*startPos)
        facePos = Point3(*SellbotBossGlobals.BarrelCogFacePos)

        # Match the established Cog fly-in timing: fly under a propeller, start
        # the landing animation before reaching the deck, and finish with the
        # impact portion of that animation after touching down.
        landingDuration = self.suit.getDuration('landing')
        landingFrameRate = self.suit.getFrameRate('landing')
        animTimeInAir = 28.0 / landingFrameRate
        impactDuration = landingDuration - animTimeInAir
        flyDuration = SuitTimings.fromSky - impactDuration
        landingAnimDelay = flyDuration - animTimeInAir

        self.setPos(startPos)
        self.headsUp(facePos)

        shadow = self.suit.dropShadow
        shadowScale = shadow.getScale()
        shadowTrack = Sequence(
            Func(shadow.reparentTo, render),
            Func(shadow.setPos, landingPos),
            LerpScaleInterval(
                shadow,
                flyDuration,
                shadowScale,
                startScale=Vec3(0.01, 0.01, 1.0)),
            Func(shadow.reparentTo, self.suit.getShadowJoint()),
            Func(shadow.setPos, 0, 0, 0),
            Func(shadow.setScale, shadowScale))

        self.__attachPropeller()
        propDuration = self.propeller.getDuration('propeller')
        propFrameRate = self.propeller.getFrameRate('propeller')
        spinTime = 8.0 / propFrameRate
        openTime = 9.0 / propFrameRate
        propellerTrack = Parallel(
            SoundInterval(
                self.propellerSound,
                duration=landingAnimDelay + landingDuration,
                node=self.suit),
            Sequence(
                ActorInterval(
                    self.propeller,
                    'propeller',
                    constrainedLoop=1,
                    duration=landingAnimDelay + spinTime,
                    startTime=0.0,
                    endTime=spinTime),
                ActorInterval(
                    self.propeller,
                    'propeller',
                    duration=propDuration - openTime,
                    startTime=openTime),
                Func(self.__detachPropeller)))

        self.flyInTrack = Parallel(
            Sequence(
                self.posInterval(
                    flyDuration,
                    landingPos,
                    startPos=startPos,
                    blendType='easeInOut'),
                Wait(impactDuration)),
            shadowTrack,
            Sequence(
                Func(self.suit.setTransparency, 1),
                self.suit.colorScaleInterval(
                    1.0,
                    colorScale=VBase4(1, 1, 1, 1),
                    startColorScale=VBase4(1, 1, 1, 0)),
                Func(self.suit.clearColorScale),
                Func(self.suit.clearTransparency)),
            Sequence(
                Func(self.suit.pose, 'landing', 0),
                Wait(landingAnimDelay),
                ActorInterval(self.suit, 'landing', duration=landingDuration),
                Func(self.suit.loop, 'neutral'),
                Func(self.headsUp, facePos)),
            propellerTrack,
            name=self.uniqueName('barrelCogFlyIn'))
        self.flyInTrack.start()

    def __attachPropeller(self):
        if self.propeller is None:
            self.propeller = BattleProps.globalPropPool.getProp('propeller')
        if self.propellerSound is None:
            self.propellerSound = loader.loadSfx('phase_5/audio/sfx/ENC_propeller_in.ogg')
        head = self.suit.find('**/to_head')
        if head.isEmpty():
            head = self.suit.find('**/joint_head')
        self.propeller.reparentTo(head)

    def __detachPropeller(self):
        if self.propeller:
            self.propeller.cleanup()
            self.propeller.removeNode()
            self.propeller = None
        self.propellerSound = None

    # --- taking damage from pies ------------------------------------------
    def __localPieSplat(self, pieCode, entry):
        if self.exploding:
            return
        if pieCode != ToontownGlobals.PieCodeSellbotCog:
            return
        intoNP = entry.getIntoNodePath()
        if intoNP.getNetTag('barrelCogId') != str(self.doId):
            return
        self.sendUpdate('hitCog', [])

    def setHits(self, hits):
        if self.exploding:
            return
        # Chest medallion lerps green -> red as the cog is worn down.
        if self.chestMeter:
            frac = min(1.0, float(hits) / float(max(1, self.maxHits)))
            self.chestMeter.setColor(Vec4(frac, 1.0 - frac, 0, 1))
        # Take-the-hit reaction.
        if self.suit and not self.tossing:
            if self.reactTrack:
                self.reactTrack.finish()
            self.reactTrack = Sequence(
                ActorInterval(self.suit, 'pie-small-react'),
                Func(self.suit.loop, 'neutral'),
                name=self.uniqueName('barrelCogReact'))
            self.reactTrack.start()

    # --- throwing barrels --------------------------------------------------
    def throwBarrel(self, x, y, z, timestamp):
        if self.exploding or not self.suit:
            return
        target = Point3(x, y, z)
        reactTime = SellbotBossGlobals.BarrelReactTime
        if self.reactTrack:
            self.reactTrack.finish()
            self.reactTrack = None
        # Pie reactions must not take control of the Actor while this motion is
        # playing, or the throw animation visibly snaps to the hit reaction.
        self.tossing = 1

        # Telegraph shadow the toons must run out of.
        shadow = loader.loadModel('phase_3/models/props/drop_shadow')
        shadow.reparentTo(render)
        shadow.setPos(target + Point3(0, 0, 0.03))
        shadow.setColor(0, 0, 0, 0.5)
        shadow.setScale(SellbotBossGlobals.BarrelShadowStartScale)

        # Hold the barrel in the throwing hand until the stock animation's
        # release beat, then preserve its world transform and send it through
        # a short arc. This keeps the prop and the Cog's hands synchronized.
        barrel = loader.loadModel(SellbotBossGlobals.BarrelCogModel)
        rightHand = self.suit.getRightHand()
        barrel.reparentTo(rightHand)
        barrel.setPos(render, rightHand.getPos(render) + Point3(0, 0, -1.5))
        barrel.setHpr(render, 0, 0, 0)

        self.suit.headsUp(target)
        tossDuration = self.suit.getDuration('barrel-toss')
        tossPlayRate = tossDuration / reactTime
        releaseDelay = reactTime * SellbotBossGlobals.BarrelCogTossReleaseFraction
        flightDuration = reactTime
        warningDuration = releaseDelay + flightDuration
        throwAnim = Sequence(
            ActorInterval(self.suit, 'barrel-toss', playRate=tossPlayRate),
            Func(self.suit.loop, 'neutral'))
        shadowIval = LerpScaleInterval(
            shadow,
            warningDuration,
            SellbotBossGlobals.BarrelShadowScale,
            startScale=SellbotBossGlobals.BarrelShadowStartScale)
        projIval = Sequence(
            Wait(releaseDelay),
            Func(barrel.wrtReparentTo, render),
            Parallel(
                ProjectileInterval(
                    barrel,
                    endPos=target,
                    duration=flightDuration),
                LerpHprInterval(
                    barrel,
                    flightDuration,
                    Vec3(0, -540, 0),
                    other=render)))

        track = Sequence(
            Parallel(throwAnim, shadowIval, projIval),
            Func(self.__finishBarrelToss),
            Func(self.__barrelImpact, target),
            Func(barrel.removeNode),
            Func(shadow.removeNode),
            name=self.uniqueName('barrelToss'))
        self.barrelTracks.append((track, barrel, shadow))
        track.start(globalClockDelta.localElapsedTime(timestamp))

    def __finishBarrelToss(self):
        self.tossing = 0

    def __barrelImpact(self, target):
        if self.exploding:
            return
        try:
            base.playSfx(loader.loadSfx('phase_4/audio/sfx/MG_cannon_hit_dirt.ogg'))
        except Exception:
            pass
        # Only the local toon decides (and reports) whether it got clipped.
        toon = base.localAvatar
        if toon.ghostMode or getattr(toon, 'isStunned', 0):
            return
        dist = toon.getPos(render).getXy() - target.getXy()
        if dist.length() > SellbotBossGlobals.BarrelHitRadius:
            return
        place = self.cr.playGame.getPlace()
        currentState = place and place.fsm.getCurrentState().getName()
        if currentState not in ('walk', 'finalBattle'):
            return
        # Knock the toon down using the boss's existing zap sequence.
        boss = self.cr.doId2do.get(self.bossCogId)
        if boss and hasattr(boss, 'doZapToon'):
            messenger.send('interrupt-pie')
            boss.doZapToon(toon, fling=1)
        self.sendUpdate('hitByBarrel', [])

    # --- destruction -------------------------------------------------------
    def setExploding(self):
        if self.exploding:
            return
        self.exploding = 1
        self.__stopThrows()
        self.__cleanupPieCollision()
        if self.chestMeter:
            self.chestMeter.setColor(Vec4(1, 0, 0, 1))
        if not self.suit:
            return
        gearTrack = Sequence()
        try:
            from toontown.battle import BattleParticles
            gears = BattleParticles.createParticleEffect('BigGearExplosion', numParticles=20)
            gearTrack = ParticleInterval(gears, self.suit, worldRelative=0, duration=1.0, cleanup=True)
        except Exception:
            gearTrack = Wait(0.4)
        soundTrack = Sequence()
        try:
            soundTrack = SoundInterval(loader.loadSfx('phase_3.5/audio/sfx/ENC_cogfall_apart.ogg'), node=self.suit)
        except Exception:
            pass
        self.suit.setTransparency(1)
        self.explodeTrack = Sequence(
            ActorInterval(self.suit, 'flail', duration=0.4),
            Parallel(gearTrack, soundTrack, self.suit.colorScaleInterval(0.6, colorScale=VBase4(1, 1, 1, 0))),
            Func(self.suit.hide),
            name=self.uniqueName('barrelCogExplode'))
        self.explodeTrack.start()

    # --- cleanup -----------------------------------------------------------
    def __stopThrows(self):
        self.tossing = 0
        for track, barrel, shadow in self.barrelTracks:
            track.pause()
            if not barrel.isEmpty():
                barrel.removeNode()
            if not shadow.isEmpty():
                shadow.removeNode()
        self.barrelTracks = []

    def __cleanupPieCollision(self):
        if self.pieCollNode:
            self.pieCollNode.removeNode()
            self.pieCollNode = None

    def __cleanup(self):
        self.ignore('localPieSplat')
        if self.flyInTrack:
            self.flyInTrack.finish()
            self.flyInTrack = None
        if self.reactTrack:
            self.reactTrack.finish()
            self.reactTrack = None
        if getattr(self, 'explodeTrack', None):
            self.explodeTrack.finish()
            self.explodeTrack = None
        self.__detachPropeller()
        self.__stopThrows()
        self.__cleanupPieCollision()
        if self.chestMeter:
            self.chestMeter.removeNode()
            self.chestMeter = None
        if self.suit:
            self.suit.cleanupLoseActor()
            self.suit.delete()
            self.suit = None

    def disable(self):
        self.__cleanup()
        DistributedNode.DistributedNode.disable(self)

    def delete(self):
        self.__cleanup()
        DistributedNode.DistributedNode.delete(self)
