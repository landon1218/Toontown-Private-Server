"""Ground snow accumulation effect.

Complements the ambient falling snow (snowdisk.ptf) by scattering small snow
"splat" decals flat on the ground across the WHOLE zone -- not just around the
local avatar -- so the effect is present everywhere and a sprinting toon can
never outrun it. Each splat pops in, sticks for a few seconds, then fades away
and is removed.

Placement samples the real ground height at each spot with a downward collision
ray against OTPGlobals.FloorBitmask, so splats sit correctly on uneven terrain.
Purely cosmetic and client side; it reuses the existing phase_8 snow particle
texture so no new art is required.

Usage:
    self.snowStick = SnowStick(self.geom)   # geom = the zone geometry
    self.snowStick.start()
    ...
    self.snowStick.stop()      # pause + clear active splats
    self.snowStick.destroy()   # tear down completely
"""
from panda3d.core import CardMaker, NodePath, TransparencyAttrib, Vec4, Point3
from panda3d.core import CollisionRay, CollisionNode, CollisionHandlerQueue, CollisionTraverser, BitMask32
from direct.interval.IntervalGlobal import Sequence, Wait, Func, LerpColorScaleInterval
from direct.directnotify import DirectNotifyGlobal
from otp.otpbase import OTPGlobals
import random
import math

class SnowStick:
    notify = DirectNotifyGlobal.directNotify.newCategory('SnowStick')

    TASK_NAME = 'snowStick-spawn'

    def __init__(self, boundsNode, texture='phase_8/maps/snow_particle.png', holdTime=3.0, fadeInTime=0.4, fadeOutTime=1.5, spacing=14.0, maxSplats=250, scaleRange=(0.6, 1.4), groundOffset=0.06):
        # boundsNode  - the zone geometry; its XY extent defines the snowfall area
        # spacing     - approx distance between simultaneous splats (smaller = denser)
        # holdTime    - seconds a splat stays fully opaque before fading (jittered per splat)
        # maxSplats   - hard cap on simultaneous splats (perf guard)
        self.boundsNode = boundsNode
        self.holdTime = holdTime
        self.fadeInTime = fadeInTime
        self.fadeOutTime = fadeOutTime
        self.spacing = spacing
        self.maxSplats = maxSplats
        self.scaleRange = scaleRange
        self.groundOffset = groundOffset
        self.running = False
        self._splats = {}
        self._serial = 0
        self._accum = 0.0
        self._lastTime = 0.0
        self._bounds = None
        self._steadyCount = 0
        self._spawnRate = 0.0
        # Decals live in world space so they stay put as the toon moves.
        self.root = render.attachNewNode('snowStickRoot')
        self.root.setTransparency(TransparencyAttrib.MAlpha)
        self.root.setDepthWrite(0)
        self.root.setDepthOffset(1)
        self.root.setBin('fixed', 0)
        self.root.setLightOff(1)
        cm = CardMaker('snowSplat')
        cm.setFrame(-0.5, 0.5, -0.5, 0.5)
        cm.setHasUvs(True)
        self._card = NodePath(cm.generate())
        self._card.setP(-90.0)
        self._card.flattenLight()
        self._texture = None
        try:
            self._texture = loader.loadTexture(texture)
        except Exception as e:
            self.notify.warning('could not load snow texture %s: %s' % (texture, e))
        # One reusable downward ray for sampling ground height.
        self._rayNP = NodePath('snowStickRay')
        cRay = CollisionRay(0.0, 0.0, 40000.0, 0.0, 0.0, -1.0)
        cNode = CollisionNode('snowStickFloorRay')
        cNode.addSolid(cRay)
        cNode.setFromCollideMask(OTPGlobals.FloorBitmask)
        cNode.setIntoCollideMask(BitMask32.allOff())
        self._rayCollider = self._rayNP.attachNewNode(cNode)
        self._queue = CollisionHandlerQueue()
        self._trav = CollisionTraverser('snowStickTrav')
        self._trav.addCollider(self._rayCollider, self._queue)

    def start(self):
        if self.running:
            return
        if not self._computeBounds():
            self.notify.warning('no bounds for snow area; effect not started')
            return
        self.running = True
        self._lastTime = globalClock.getFrameTime()
        # Pre-seed the whole zone so coverage is immediate (no ramp-up), each
        # with a randomized age so they do not all fade in unison.
        for i in range(self._steadyCount):
            self._spawnSplat(preseed=True)
        taskMgr.add(self._spawnTask, self.TASK_NAME)

    def stop(self):
        self.running = False
        taskMgr.remove(self.TASK_NAME)
        self._clearSplats()

    def destroy(self):
        self.stop()
        if self._rayNP is not None and not self._rayNP.isEmpty():
            self._rayNP.removeNode()
        self._rayNP = None
        self._trav = None
        self._queue = None
        if self._card is not None and not self._card.isEmpty():
            self._card.removeNode()
        self._card = None
        if self.root is not None and not self.root.isEmpty():
            self.root.removeNode()
        self.root = None
        self._texture = None

    def _computeBounds(self):
        if self.boundsNode is None or self.boundsNode.isEmpty():
            return False
        # getTightBounds() (no arg) returns the box in the node's OWN space; the
        # codebase convention. Convert its corners to render space so placement
        # and the ground ray agree regardless of the geom's world transform.
        bounds = self.boundsNode.getTightBounds()
        if not bounds:
            return False
        mn, mx = bounds
        corners = ((mn[0], mn[1], mn[2]), (mx[0], mn[1], mn[2]),
                   (mn[0], mx[1], mn[2]), (mx[0], mx[1], mn[2]),
                   (mn[0], mn[1], mx[2]), (mx[0], mn[1], mx[2]),
                   (mn[0], mx[1], mx[2]), (mx[0], mx[1], mx[2]))
        minX = minY = 1e18
        maxX = maxY = maxZ = -1e18
        for cx, cy, cz in corners:
            p = render.getRelativePoint(self.boundsNode, Point3(cx, cy, cz))
            minX = min(minX, p[0]); maxX = max(maxX, p[0])
            minY = min(minY, p[1]); maxY = max(maxY, p[1])
            maxZ = max(maxZ, p[2])
        dx = maxX - minX
        dy = maxY - minY
        if dx <= 0 or dy <= 0:
            return False
        self._bounds = (minX, minY, maxX, maxY, maxZ + 100.0)
        area = dx * dy
        # Target uniform density: one splat per spacing^2 of ground.
        self._steadyCount = int(max(8, min(self.maxSplats, area / (self.spacing * self.spacing))))
        lifespan = self.fadeInTime + self.holdTime + self.fadeOutTime
        self._spawnRate = self._steadyCount / max(0.1, lifespan)
        return True

    def _spawnTask(self, task):
        if not self.running:
            return task.done
        now = globalClock.getFrameTime()
        dt = now - self._lastTime
        self._lastTime = now
        self._accum += self._spawnRate * dt
        while self._accum >= 1.0:
            self._accum -= 1.0
            self._spawnSplat()
        return task.cont

    def _sampleGround(self, x, y):
        # Cast the reusable ray straight down at (x, y); return ground Z or None.
        self._rayNP.setPos(render, x, y, 0.0)
        self._queue.clearEntries()
        self._trav.traverse(render)
        if self._queue.getNumEntries() == 0:
            return None
        self._queue.sortEntries()
        return self._queue.getEntry(0).getSurfacePoint(render)[2]

    def _spawnSplat(self, preseed=False):
        if self.root is None or self.root.isEmpty() or self._bounds is None:
            return
        if len(self._splats) >= self.maxSplats:
            return
        minX, minY, maxX, maxY, topZ = self._bounds
        x = random.uniform(minX, maxX)
        y = random.uniform(minY, maxY)
        z = self._sampleGround(x, y)
        if z is None:
            return  # not walkable ground (gap, water, off the mesh)
        np = self._card.copyTo(self.root)
        np.setPos(Point3(x, y, z + self.groundOffset))
        np.setH(random.random() * 360.0)
        np.setScale(random.uniform(self.scaleRange[0], self.scaleRange[1]))
        if self._texture is not None:
            np.setTexture(self._texture, 1)
        np.setColorScale(Vec4(1, 1, 1, 0))
        self._serial += 1
        key = self._serial
        # Per-splat hold jitter so they desync (also breaks up the pre-seed batch).
        hold = self.holdTime * random.uniform(0.55, 1.45)
        if preseed:
            # Start somewhere in the middle of the lifecycle for instant coverage.
            np.setColorScale(Vec4(1, 1, 1, 1))
            seq = Sequence(
                Wait(hold * random.random()),
                LerpColorScaleInterval(np, self.fadeOutTime, Vec4(1, 1, 1, 0)),
                Func(self._removeSplat, key),
                name='snowSplat-%d' % key)
        else:
            seq = Sequence(
                LerpColorScaleInterval(np, self.fadeInTime, Vec4(1, 1, 1, 1), startColorScale=Vec4(1, 1, 1, 0)),
                Wait(hold),
                LerpColorScaleInterval(np, self.fadeOutTime, Vec4(1, 1, 1, 0)),
                Func(self._removeSplat, key),
                name='snowSplat-%d' % key)
        self._splats[key] = (np, seq)
        seq.start()

    def _removeSplat(self, key):
        entry = self._splats.pop(key, None)
        if entry is None:
            return
        np, seq = entry
        if np is not None and not np.isEmpty():
            np.removeNode()

    def _clearSplats(self):
        for key in list(self._splats.keys()):
            np, seq = self._splats.pop(key)
            if seq is not None:
                seq.finish()
            if np is not None and not np.isEmpty():
                np.removeNode()
        self._splats = {}
