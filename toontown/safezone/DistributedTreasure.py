from panda3d.core import *
from panda3d.direct import ShowInterval, HideInterval
from direct.interval.IntervalGlobal import *
from toontown.toonbase.ToontownGlobals import *
from direct.distributed import DistributedObject
from direct.directnotify import DirectNotifyGlobal
from toontown.safezone import SnackCartGlobals
from toontown.hood import ZoneUtil


_snackCartVisuals = {}
_pendingSnackItems = {}  # zoneId -> treasures waiting for their cart anchor


class _SnackCartVisual:
    """Client-only popcorn cart shared by its invisible anchor and three treats."""

    def __init__(self, anchor, key, center, heading):
        self.anchor = anchor
        self.key = key
        self.center = tuple(center)
        self.heading = float(heading)
        self.root = render.attachNewNode(anchor.uniqueName('snackCartRoot'))
        self.root.setPos(*self.center)
        self.root.setH(self.heading)
        self.model = loader.loadModel(SnackCartGlobals.CART_MODEL)
        self.model.reparentTo(self.root)
        self.model.setScale(SnackCartGlobals.CART_SCALE)
        self.popupSfx = base.loader.loadSfx(SnackCartGlobals.DISPENSE_SOUND)
        self.queue = []
        self.currentItem = None
        self.dispenseTrack = None

    def cleanup(self):
        if self.dispenseTrack:
            self.dispenseTrack.pause()
            self.dispenseTrack = None
        self.queue = []
        self.currentItem = None
        if self.root and not self.root.isEmpty():
            self.root.removeNode()
        self.root = None
        self.model = None
        self.popupSfx = None

    def matchItem(self, item):
        if not item or not item.nodePath or item.nodePath.isEmpty():
            return None, None
        return SnackCartGlobals.findTreatSlot(
            self.center, self.heading, item.nodePath.getPos(render))

    def enqueueItem(self, item, slot=None):
        if item is self.currentItem or item in self.queue:
            return True
        if slot is None:
            slot, distanceSquared = self.matchItem(item)
        if slot is None:
            return False
        item._snackCartRole = 'item'
        item._snackCartSlot = int(slot)
        item._snackCartKey = self.key
        item._snackCartVisual = self
        item.nodePath.hide()
        item.collNodePath.stash()
        self.queue.append(item)
        if self.dispenseTrack is None:
            self._startNext()
        return True

    def removeItem(self, item):
        if item in self.queue:
            self.queue.remove(item)
        if self.currentItem is item:
            if self.dispenseTrack:
                self.dispenseTrack.pause()
            self.dispenseTrack = None
            self.currentItem = None
            self._startNext()
        item._snackCartVisual = None

    def _itemIsUsable(self, item):
        return item and item.nodePath and not item.nodePath.isEmpty() and not item.isDisabled()

    def _startNext(self):
        while self.queue and not self._itemIsUsable(self.queue[0]):
            staleItem = self.queue.pop(0)
            staleItem._snackCartVisual = None
        if not self.queue or not self.model or self.model.isEmpty():
            self.dispenseTrack = None
            return

        item = self.queue.pop(0)
        self.currentItem = item
        slot = int(item._snackCartSlot)
        destination = Point3(*SnackCartGlobals.getTreatPosition(self.center, self.heading, slot))
        dispensePos = Point3(*SnackCartGlobals.getDispensePosition(self.center, self.heading))
        item._snackCartDestination = destination

        # The cart gives a short squash-and-rattle windup, then the normal
        # playground treasure pops out in a small spinning arc to its slot.
        rattle = Parallel(
            Sequence(
                LerpScaleInterval(self.model, 0.12, Point3(1.08, 1.08, 1.12) * SnackCartGlobals.CART_SCALE,
                                  blendType='easeOut'),
                LerpScaleInterval(self.model, 0.10, Point3(0.97, 0.97, 0.94) * SnackCartGlobals.CART_SCALE,
                                  blendType='easeInOut'),
                LerpScaleInterval(self.model, 0.13, Point3(1, 1, 1) * SnackCartGlobals.CART_SCALE,
                                  blendType='easeInOut')),
            Sequence(
                LerpHprInterval(self.model, 0.06, Point3(4, 0, 2)),
                LerpHprInterval(self.model, 0.06, Point3(-4, 0, -2)),
                LerpHprInterval(self.model, 0.06, Point3(3, 0, 1)),
                LerpHprInterval(self.model, 0.06, Point3(-3, 0, -1)),
                LerpHprInterval(self.model, 0.08, Point3(0, 0, 0))))

        throw = Parallel(
            SoundInterval(self.popupSfx, node=self.root),
            ProjectileInterval(item.nodePath, startPos=dispensePos, endPos=destination,
                               duration=0.72, gravityMult=0.55),
            LerpHprInterval(item.nodePath, 0.72, Point3(720, 360, 180)))

        self.dispenseTrack = Sequence(
            Func(item.nodePath.hide),
            Func(item.collNodePath.stash),
            rattle,
            Func(item.nodePath.setPos, dispensePos),
            Func(item.nodePath.setHpr, 0, 0, 0),
            Func(item.nodePath.show),
            Func(item.dropShadow.hide) if item.shadow and item.dropShadow else Wait(0),
            throw,
            Func(item.nodePath.setPos, destination),
            Func(item.nodePath.setHpr, 0, 0, 0),
            Func(item.dropShadow.show) if item.shadow and item.dropShadow else Wait(0),
            Func(item.collNodePath.unstash),
            Func(self._finishCurrent),
            name=item.uniqueName('snackCartDispense'))
        self.dispenseTrack.start()

    def _finishCurrent(self):
        if self.currentItem:
            self.currentItem._snackCartVisual = self
        self.currentItem = None
        self.dispenseTrack = None
        self._startNext()


class DistributedTreasure(DistributedObject.DistributedObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedTreasure')

    def __init__(self, cr):
        DistributedObject.DistributedObject.__init__(self, cr)
        self.av = None
        self.treasureFlyTrack = None
        self.modelPath = None
        self.nodePath = None
        self.dropShadow = None
        self.modelFindString = None
        self.grabSoundPath = None
        self.rejectSoundPath = 'phase_4/audio/sfx/ring_miss.ogg'
        self.playSoundForRemoteToons = 1
        self.scale = 1.0
        self.shadow = 1
        self.fly = 1
        self.zOffset = 0.0
        self.billboard = 0
        self._snackCartRole = None
        self._snackCartCenter = None
        self._snackCartHeading = None
        self._snackCartSlot = None
        self._snackCartKey = None
        self._snackCartVisual = None
        self._snackCartDestination = None
        return

    def disable(self):
        self.ignoreAll()
        self._cleanupSnackCartLink()
        self.nodePath.detachNode()
        DistributedObject.DistributedObject.disable(self)

    def delete(self):
        self._cleanupSnackCartLink()
        if self.treasureFlyTrack:
            self.treasureFlyTrack.finish()
            self.treasureFlyTrack = None
        DistributedObject.DistributedObject.delete(self)
        self.nodePath.removeNode()
        return

    def _cleanupSnackCartLink(self):
        global _snackCartVisuals
        if self._snackCartRole == 'anchor' and self._snackCartKey:
            visual = _snackCartVisuals.get(self._snackCartKey)
            if visual and visual.anchor is self:
                visual.cleanup()
                del _snackCartVisuals[self._snackCartKey]
        elif self._snackCartRole == 'item':
            if self._snackCartVisual:
                self._snackCartVisual.removeItem(self)

        # zoneId can already be None here: a quiet-zone transition (e.g. walking
        # into a street tunnel) deletes every object in the playground at once,
        # and int(None) would raise.  Fall back to scanning the queues so the
        # item is still removed and no stale pending entry is left behind.
        zoneId = getattr(self, 'zoneId', None)
        try:
            zoneId = int(zoneId) if zoneId is not None else None
        except (TypeError, ValueError):
            zoneId = None
        if zoneId is not None:
            pending = _pendingSnackItems.get(zoneId, [])
            if self in pending:
                pending.remove(self)
            if not pending and zoneId in _pendingSnackItems:
                del _pendingSnackItems[zoneId]
        else:
            for key in list(_pendingSnackItems.keys()):
                queue = _pendingSnackItems[key]
                if self in queue:
                    queue.remove(self)
                    if not queue:
                        del _pendingSnackItems[key]

    def announceGenerate(self):
        DistributedObject.DistributedObject.announceGenerate(self)
        if self._snackCartRole == 'anchor':
            self.nodePath.wrtReparentTo(render)
            self.nodePath.hide()
            self.collNodePath.stash()
            # Safe-zone treasure subclasses listen for Valentine's model swaps;
            # an invisible cart anchor must never participate in those.
            self.ignore('ValentinesDayStart')
            self.ignore('ValentinesDayStop')
            self._setupSnackCartVisual()
            return

        self.loadModel(self.modelPath, self.modelFindString)
        self.startAnimation()
        self.nodePath.wrtReparentTo(render)
        self.accept(self.uniqueName('entertreasureSphere'), self.handleEnterSphere)
        if self._snackCartRole != 'anchor':
            self._registerSnackCartItem()

    def _setupSnackCartVisual(self):
        global _snackCartVisuals
        oldVisual = _snackCartVisuals.get(self._snackCartKey)
        if oldVisual:
            oldVisual.cleanup()
        visual = _SnackCartVisual(self, self._snackCartKey, self._snackCartCenter, self._snackCartHeading)
        _snackCartVisuals[self._snackCartKey] = visual
        zoneId = int(self.zoneId)
        stillPending = []
        for item in _pendingSnackItems.pop(zoneId, []):
            if item and item.nodePath and not item.nodePath.isEmpty():
                if not visual.enqueueItem(item):
                    stillPending.append(item)
        if stillPending:
            _pendingSnackItems[zoneId] = stillPending

    def _isSnackCartStreetZone(self):
        try:
            canonicalZone = ZoneUtil.getCanonicalZoneId(int(self.zoneId))
            return ZoneUtil.getWhereName(canonicalZone, True) == 'street'
        except Exception:
            return False

    def _registerSnackCartItem(self):
        if not self._isSnackCartStreetZone():
            return False

        bestVisual = None
        bestSlot = None
        bestDistanceSquared = None
        for key, visual in list(_snackCartVisuals.items()):
            if int(key[0]) != int(self.zoneId):
                continue
            slot, distanceSquared = visual.matchItem(self)
            if slot is not None and (bestDistanceSquared is None or
                                     distanceSquared < bestDistanceSquared):
                bestVisual = visual
                bestSlot = slot
                bestDistanceSquared = distanceSquared

        if bestVisual:
            bestVisual.enqueueItem(self, bestSlot)
            return True

        # The server generates the invisible anchor before its items, but a
        # client can still receive those objects in a different order. Keep the
        # item normal and collectible until the matching anchor arrives, then
        # the anchor will take ownership and play the dispense animation.
        pending = _pendingSnackItems.setdefault(int(self.zoneId), [])
        if self not in pending:
            pending.append(self)
        return False

    def handleEnterSphere(self, collEntry=None):
        localAvId = base.localAvatar.getDoId()
        if not self.fly:
            self.handleGrab(localAvId)
        self.d_requestGrab()

    def d_requestGrab(self):
        self.sendUpdate('requestGrab', [])

    def getSphereRadius(self):
        return 2.0

    def loadModel(self, modelPath, modelFindString=None):
        self.grabSound = base.loader.loadSfx(self.grabSoundPath)
        self.rejectSound = base.loader.loadSfx(self.rejectSoundPath)
        if self.nodePath == None:
            self.makeNodePath()
        else:
            self.treasure.getChildren().detach()
        model = loader.loadModel(modelPath)
        if modelFindString != None:
            model = model.find('**/' + modelFindString)
        model.instanceTo(self.treasure)
        return

    def makeNodePath(self):
        self.nodePath = NodePath(self.uniqueName('treasure'))
        if self.billboard:
            self.nodePath.setBillboardPointEye()
        self.nodePath.setScale(0.9 * self.scale)
        self.treasure = self.nodePath.attachNewNode('treasure')
        if self.shadow:
            if not self.dropShadow:
                self.dropShadow = loader.loadModel('phase_3/models/props/drop_shadow')
                self.dropShadow.setColor(0, 0, 0, 0.5)
                self.dropShadow.setPos(0, 0, 0.025)
                self.dropShadow.setScale(0.4 * self.scale)
                self.dropShadow.flattenLight()
            self.dropShadow.reparentTo(self.nodePath)
        collSphere = CollisionSphere(0, 0, 0, self.getSphereRadius())
        collSphere.setTangible(0)
        collNode = CollisionNode(self.uniqueName('treasureSphere'))
        collNode.setIntoCollideMask(WallBitmask)
        collNode.addSolid(collSphere)
        self.collNodePath = self.nodePath.attachNewNode(collNode)
        self.collNodePath.stash()

    def getParentNodePath(self):
        return render

    def setPosition(self, x, y, z):
        special = SnackCartGlobals.decodeSpecialPosition(x, y, z)
        if special:
            self._snackCartRole = 'anchor'
            self._snackCartCenter = special['center']
            self._snackCartHeading = special['heading']
            self._snackCartSlot = None
            self._snackCartKey = SnackCartGlobals.getCartKey(self.zoneId, self._snackCartCenter)
            if not self.nodePath:
                self.makeNodePath()
            self.nodePath.reparentTo(self.getParentNodePath())
            self.nodePath.setPos(*self._snackCartCenter)
            self.nodePath.setH(self._snackCartHeading)
            self.nodePath.hide()
            self.collNodePath.stash()
            return

        if not self.nodePath:
            self.makeNodePath()
        self.nodePath.reparentTo(self.getParentNodePath())
        self.nodePath.setPos(x, y, z + self.zOffset)
        self.collNodePath.unstash()

    def setGrab(self, avId):
        if avId == 0:
            return
        if self.fly or avId != base.localAvatar.getDoId():
            self.handleGrab(avId)

    def setReject(self):
        if self.treasureFlyTrack:
            self.treasureFlyTrack.finish()
            self.treasureFlyTrack = None
        base.playSfx(self.rejectSound, node=self.nodePath)
        self.treasureFlyTrack = Sequence(LerpColorScaleInterval(self.nodePath, 0.8, colorScale=VBase4(0, 0, 0, 0), startColorScale=VBase4(1, 1, 1, 1), blendType='easeIn'), LerpColorScaleInterval(self.nodePath, 0.2, colorScale=VBase4(1, 1, 1, 1), startColorScale=VBase4(0, 0, 0, 0), blendType='easeOut'), name=self.uniqueName('treasureFlyTrack'))
        self.treasureFlyTrack.start()
        return

    def handleGrab(self, avId):
        if self._snackCartVisual:
            self._snackCartVisual.removeItem(self)
        self.collNodePath.stash()
        self.avId = avId
        if avId in self.cr.doId2do:
            av = self.cr.doId2do[avId]
            self.av = av
        else:
            self.nodePath.detachNode()
            return
        if self.playSoundForRemoteToons or self.avId == base.localAvatar.getDoId():
            base.playSfx(self.grabSound, node=self.nodePath)
        if not self.fly:
            self.nodePath.detachNode()
            return
        self.nodePath.wrtReparentTo(av)
        if self.treasureFlyTrack:
            self.treasureFlyTrack.finish()
            self.treasureFlyTrack = None
        avatarGoneName = self.av.uniqueName('disable')
        self.accept(avatarGoneName, self.handleUnexpectedExit)
        flytime = 1.0
        track = Sequence(LerpPosInterval(self.nodePath, flytime, pos=Point3(0, 0, 3), startPos=self.nodePath.getPos(), blendType='easeInOut'), Func(self.nodePath.detachNode), Func(self.ignore, avatarGoneName))
        if self.shadow:
            self.treasureFlyTrack = Sequence(HideInterval(self.dropShadow), track, ShowInterval(self.dropShadow), name=self.uniqueName('treasureFlyTrack'))
        else:
            self.treasureFlyTrack = Sequence(track, name=self.uniqueName('treasureFlyTrack'))
        self.treasureFlyTrack.start()
        return

    def handleUnexpectedExit(self):
        self.notify.warning('While getting treasure, ' + str(self.avId) + ' disconnected.')
        if self.treasureFlyTrack:
            self.treasureFlyTrack.finish()
            self.treasureFlyTrack = None
        return

    def getStareAtNodeAndOffset(self):
        return (self.nodePath, Point3())

    def startAnimation(self):
        pass
