"""Server-side persistent street snack carts.

The manager is local to each AI district, while the small JSON placement file is
shared by all districts.  A lightweight poll keeps cart edits made in one
running district synchronized to the others without adding a new UberDOG or DC
class.
"""

import json
import math
import os

from direct.directnotify import DirectNotifyGlobal
from direct.task import Task
from otp.ai.AIBaseGlobal import *

from toontown.hood import ZoneUtil
from toontown.safezone import SnackCartGlobals
from toontown.safezone import DistributedBRTreasureAI
from toontown.safezone import DistributedDDTreasureAI
from toontown.safezone import DistributedDGTreasureAI
from toontown.safezone import DistributedDLTreasureAI
from toontown.safezone import DistributedMMTreasureAI
from toontown.safezone import DistributedTTTreasureAI
from toontown.toonbase import ToontownGlobals


_THEME_CLASSES = {
    ToontownGlobals.ToontownCentral: DistributedTTTreasureAI.DistributedTTTreasureAI,
    ToontownGlobals.DonaldsDock: DistributedDDTreasureAI.DistributedDDTreasureAI,
    ToontownGlobals.DaisyGardens: DistributedDGTreasureAI.DistributedDGTreasureAI,
    ToontownGlobals.MinniesMelodyland: DistributedMMTreasureAI.DistributedMMTreasureAI,
    ToontownGlobals.TheBrrrgh: DistributedBRTreasureAI.DistributedBRTreasureAI,
    ToontownGlobals.DonaldsDreamland: DistributedDLTreasureAI.DistributedDLTreasureAI,
}


class SnackCartRuntimeAI:
    """One live cart and its three independently respawning treasure slots."""

    notify = DirectNotifyGlobal.directNotify.newCategory('SnackCartRuntimeAI')
    MAX_GRAB_DISTANCE = 8.0

    def __init__(self, manager, definition):
        self.manager = manager
        self.air = manager.air
        self.definition = dict(definition)
        self.cartId = int(definition['id'])
        self.zoneId = int(definition['zoneId'])
        self.center = tuple(float(value) for value in definition['pos'])
        self.heading = SnackCartGlobals.quantizeHeading(definition.get('h', 0.0))
        self.hoodId = ZoneUtil.getCanonicalHoodId(self.zoneId)
        self.treasureConstructor = _THEME_CLASSES[self.hoodId]
        self.healAmount = SnackCartGlobals.HEAL_AMOUNTS[self.hoodId]
        self.anchor = None
        self.items = [None] * SnackCartGlobals.MAX_TREATS
        self.slotByDoId = {}
        self.pendingDeletes = set()
        self.taskNames = set()
        self.active = False

    def _taskName(self, suffix):
        return 'snackCart-%s-%s-%s' % (self.air.districtId or self.air.ourChannel, self.cartId, suffix)

    def start(self):
        if self.active:
            return
        self.active = True
        x, y, z = self.center
        encodedZ = SnackCartGlobals.encodeAnchorZ(z, self.heading)
        self.anchor = self.treasureConstructor(self.air, self, x, y, encodedZ)
        self.anchor.generateWithRequired(self.zoneId)

        # A newly placed cart visibly stocks all three spaces one at a time.
        for slot in range(SnackCartGlobals.MAX_TREATS):
            taskName = self._taskName('initial-%s' % slot)
            delay = SnackCartGlobals.INITIAL_SPAWN_DELAY + slot * SnackCartGlobals.INITIAL_SPAWN_SPACING
            taskMgr.doMethodLater(delay, self._initialSpawn, taskName, extraArgs=[slot])
            self.taskNames.add(taskName)

    def stop(self):
        if not self.active:
            return
        self.active = False
        for taskName in list(self.taskNames):
            taskMgr.remove(taskName)
        self.taskNames.clear()

        if self.anchor:
            self._safeDelete(self.anchor)
            self.anchor = None

        for treasure in self.items:
            if treasure:
                self._safeDelete(treasure)
        self.items = [None] * SnackCartGlobals.MAX_TREATS
        self.slotByDoId.clear()

        for treasure in list(self.pendingDeletes):
            self._safeDelete(treasure)
        self.pendingDeletes.clear()

    def _initialSpawn(self, slot):
        self.taskNames.discard(self._taskName('initial-%s' % slot))
        if self.active:
            self._spawnSlot(slot)

    def _spawnSlot(self, slot):
        slot = int(slot)
        if not self.active or self.items[slot] is not None:
            return
        x, y, z = SnackCartGlobals.getTreatPosition(self.center, self.heading, slot)
        treasure = self.treasureConstructor(self.air, self, x, y, z)
        treasure.generateWithRequired(self.zoneId)
        self.items[slot] = treasure
        self.slotByDoId[treasure.getDoId()] = slot

    def _scheduleRespawn(self, slot):
        taskName = self._taskName('respawn-%s' % slot)
        taskMgr.remove(taskName)
        taskMgr.doMethodLater(SnackCartGlobals.RESPAWN_SECONDS, self._respawnSlot, taskName, extraArgs=[slot])
        self.taskNames.add(taskName)

    def _respawnSlot(self, slot):
        self.taskNames.discard(self._taskName('respawn-%s' % slot))
        if self.active:
            self._spawnSlot(slot)

    def _deleteSoon(self, treasure):
        taskName = treasure.uniqueName('deleteSnackCartTreasure')
        self.pendingDeletes.add(treasure)
        self.taskNames.add(taskName)
        taskMgr.doMethodLater(5.0, self._deleteNow, taskName, extraArgs=[treasure, taskName])

    def _deleteNow(self, treasure, taskName):
        self.taskNames.discard(taskName)
        self.pendingDeletes.discard(treasure)
        self._safeDelete(treasure)

    @staticmethod
    def _safeDelete(distributedObject):
        try:
            distributedObject.requestDelete()
        except Exception:
            pass

    def _avatarIsCloseEnough(self, avatar, slot):
        try:
            avatarPos = avatar.getPos()
            target = SnackCartGlobals.getTreatPosition(self.center, self.heading, slot)
            dx = float(avatarPos[0]) - target[0]
            dy = float(avatarPos[1]) - target[1]
            dz = float(avatarPos[2]) - target[2]
            return dx * dx + dy * dy + dz * dz <= self.MAX_GRAB_DISTANCE * self.MAX_GRAB_DISTANCE
        except Exception:
            return False

    def grabAttempt(self, avId, treasureId):
        """TreasurePlanner-compatible callback used by the reused treasure AI."""
        slot = self.slotByDoId.get(treasureId)
        if slot is None:
            # This is normally a forged request aimed at the invisible anchor.
            return

        treasure = self.items[slot]
        if not treasure or treasure.getDoId() != treasureId:
            return

        avatar = self.air.doId2do.get(avId)
        if avatar is None:
            self.air.writeServerEvent('suspicious', avId, 'SnackCart grab from unknown avatar')
            return

        if ZoneUtil.getBranchZone(int(getattr(avatar, 'zoneId', 0))) != ZoneUtil.getBranchZone(self.zoneId):
            self.air.writeServerEvent('suspicious', avId, 'SnackCart grab from wrong zone')
            treasure.d_setReject()
            return

        try:
            inBattle = avatar.getBattleId() != 0
        except Exception:
            inBattle = False

        if inBattle or not self._avatarIsCloseEnough(avatar, slot):
            self.air.writeServerEvent('suspicious', avId, 'SnackCart grab too far away or while battling')
            treasure.d_setReject()
            return

        if not treasure.validAvatar(avatar):
            treasure.d_setReject()
            return

        self.items[slot] = None
        self.slotByDoId.pop(treasureId, None)
        treasure.d_setGrab(avId)
        self._deleteSoon(treasure)
        self._scheduleRespawn(slot)


class SnackCartManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('SnackCartManagerAI')
    EDIT_DISTANCE = 40.0
    MIN_CART_SPACING = 8.0

    def __init__(self, air):
        self.air = air
        self.configPath = config.GetString('snack-cart-config-file', SnackCartGlobals.CONFIG_FILE)
        self.definitions = []
        self.serializedDefinitions = None
        self.runtimes = {}
        self.active = False
        self.pollTaskName = 'snackCartConfigPoll-%s' % (air.districtName.replace(' ', '-'))

    def start(self):
        self._ensureConfigExists()
        self.refreshFromDisk(force=True)
        taskMgr.remove(self.pollTaskName)
        taskMgr.doMethodLater(SnackCartGlobals.CONFIG_POLL_SECONDS, self._pollConfig, self.pollTaskName)

    def stop(self):
        taskMgr.remove(self.pollTaskName)
        self.deactivate()

    def activate(self):
        self.active = True
        self.refreshFromDisk(force=True)

    def deactivate(self):
        self.active = False
        for runtime in list(self.runtimes.values()):
            runtime.stop()
        self.runtimes.clear()

    def _pollConfig(self, task):
        self.refreshFromDisk()
        return Task.again

    def _ensureConfigExists(self):
        if os.path.isfile(self.configPath):
            return
        directory = os.path.dirname(self.configPath)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)
        self._writeData({'version': SnackCartGlobals.CONFIG_VERSION, 'carts': []})

    def _readData(self):
        with open(self.configPath, 'r') as configFile:
            return json.load(configFile)

    def _writeData(self, data):
        directory = os.path.dirname(self.configPath)
        if directory and not os.path.isdir(directory):
            os.makedirs(directory)
        temporaryPath = '%s.tmp.%s' % (self.configPath, os.getpid())
        with open(temporaryPath, 'w') as configFile:
            json.dump(data, configFile, indent=2, sort_keys=True)
            configFile.write('\n')
        os.replace(temporaryPath, self.configPath)

    def _isSupportedStreet(self, zoneId):
        try:
            canonicalZone = ZoneUtil.getCanonicalZoneId(int(zoneId))
            hoodId = ZoneUtil.getCanonicalHoodId(canonicalZone)
            return (not ZoneUtil.isDynamicZone(int(zoneId)) and
                    hoodId in SnackCartGlobals.SUPPORTED_HOODS and
                    ZoneUtil.getWhereName(canonicalZone, True) == 'street')
        except Exception:
            return False

    def _normalizeDefinitions(self, rawDefinitions):
        definitions = []
        seenIds = set()
        for raw in rawDefinitions:
            try:
                cartId = int(raw['id'])
                zoneId = int(raw['zoneId'])
                pos = raw['pos']
                if cartId <= 0 or cartId in seenIds or len(pos) != 3 or not self._isSupportedStreet(zoneId):
                    continue
                groundZ = round(float(pos[2]), 1)
                if not SnackCartGlobals.groundZIsSupported(groundZ):
                    self.notify.warning(
                        'Ignoring snack cart %s because its Z value %.1f is outside %.1f..%.1f.' %
                        (cartId, groundZ, SnackCartGlobals.MIN_GROUND_Z, SnackCartGlobals.MAX_GROUND_Z))
                    continue
                definition = {
                    'id': cartId,
                    'zoneId': zoneId,
                    'pos': [round(float(pos[0]), 3), round(float(pos[1]), 3), groundZ],
                    'h': SnackCartGlobals.quantizeHeading(raw.get('h', 0.0)),
                }
            except (KeyError, TypeError, ValueError):
                continue
            seenIds.add(cartId)
            definitions.append(definition)
        definitions.sort(key=lambda entry: entry['id'])
        return definitions

    def refreshFromDisk(self, force=False):
        try:
            data = self._readData()
            definitions = self._normalizeDefinitions(data.get('carts', []))
        except Exception as error:
            self.notify.warning('Could not read snack cart config %s: %s' % (self.configPath, error))
            return False

        serialized = json.dumps(definitions, sort_keys=True, separators=(',', ':'))
        if not force and serialized == self.serializedDefinitions:
            return False

        self.serializedDefinitions = serialized
        self.definitions = definitions
        if self.active:
            self._applyDefinitions(definitions)
        return True

    def _applyDefinitions(self, definitions):
        desired = {entry['id']: entry for entry in definitions}

        for cartId, runtime in list(self.runtimes.items()):
            definition = desired.get(cartId)
            if definition is None or runtime.definition != definition:
                runtime.stop()
                del self.runtimes[cartId]

        if not self.active:
            return

        for cartId, definition in desired.items():
            if cartId not in self.runtimes:
                runtime = SnackCartRuntimeAI(self, definition)
                try:
                    runtime.start()
                except Exception as error:
                    # A bad optional cart must never take down the entire AI
                    # district or delete every Toon session in that district.
                    self.notify.warning('Could not start snack cart %s: %s' % (cartId, error))
                    runtime.stop()
                    continue
                self.runtimes[cartId] = runtime

    def _saveDefinitions(self, definitions):
        definitions = self._normalizeDefinitions(definitions)
        data = {'version': SnackCartGlobals.CONFIG_VERSION, 'carts': definitions}
        try:
            self._writeData(data)
        except Exception as error:
            self.notify.warning('Could not save snack cart config %s: %s' % (self.configPath, error))
            return False
        self.serializedDefinitions = None
        self.refreshFromDisk(force=True)
        return True

    @staticmethod
    def _distance(first, second):
        dx = float(first[0]) - float(second[0])
        dy = float(first[1]) - float(second[1])
        dz = float(first[2]) - float(second[2])
        return math.sqrt(dx * dx + dy * dy + dz * dz)

    def _nearestDefinition(self, zoneId, pos, maximumDistance=None):
        nearest = None
        nearestDistance = None
        branchZone = ZoneUtil.getBranchZone(int(zoneId))
        for definition in self.definitions:
            if ZoneUtil.getBranchZone(definition['zoneId']) != branchZone:
                continue
            distance = self._distance(pos, definition['pos'])
            if nearestDistance is None or distance < nearestDistance:
                nearest = definition
                nearestDistance = distance
        if nearest is None:
            return None, None
        if maximumDistance is not None and nearestDistance > maximumDistance:
            return None, nearestDistance
        return nearest, nearestDistance

    def _hasNearbyCart(self, zoneId, pos, ignoredId=None):
        branchZone = ZoneUtil.getBranchZone(int(zoneId))
        for definition in self.definitions:
            if (ZoneUtil.getBranchZone(definition['zoneId']) == branchZone and
                    definition['id'] != ignoredId):
                if self._distance(pos, definition['pos']) < self.MIN_CART_SPACING:
                    return True
        return False

    def addCart(self, zoneId, pos, heading):
        zoneId = int(zoneId)
        if not SnackCartGlobals.groundZIsSupported(pos[2]):
            return ('Snack carts require a street height between %.1f and %.1f.' %
                    (SnackCartGlobals.MIN_GROUND_Z, SnackCartGlobals.MAX_GROUND_Z))
        if not self._isSupportedStreet(zoneId):
            return 'Snack carts can only be placed on the regular Toontown streets.'
        if self._hasNearbyCart(zoneId, pos):
            return 'There is already a snack cart within %.0f feet of that spot.' % self.MIN_CART_SPACING
        nextId = max([entry['id'] for entry in self.definitions] or [0]) + 1
        definitions = list(self.definitions)
        definitions.append({
            'id': nextId,
            'zoneId': zoneId,
            'pos': [round(float(pos[0]), 3), round(float(pos[1]), 3), round(float(pos[2]), 1)],
            'h': SnackCartGlobals.quantizeHeading(heading),
        })
        if not self._saveDefinitions(definitions):
            return 'The snack cart could not be saved. Check the AI log.'
        return 'Spawned snack cart #%s. It will stock three treats and refill each used slot after 1:15.' % nextId

    def moveNearestCart(self, zoneId, searchPos, newPos, heading):
        if not SnackCartGlobals.groundZIsSupported(newPos[2]):
            return ('Snack carts require a street height between %.1f and %.1f.' %
                    (SnackCartGlobals.MIN_GROUND_Z, SnackCartGlobals.MAX_GROUND_Z))
        definition, distance = self._nearestDefinition(zoneId, searchPos, self.EDIT_DISTANCE)
        if definition is None:
            return 'No snack cart was found within %.0f feet.' % self.EDIT_DISTANCE
        if self._hasNearbyCart(zoneId, newPos, ignoredId=definition['id']):
            return 'That destination is too close to another snack cart.'
        definitions = [dict(entry) for entry in self.definitions]
        for entry in definitions:
            if entry['id'] == definition['id']:
                entry['zoneId'] = int(zoneId)
                entry['pos'] = [round(float(newPos[0]), 3), round(float(newPos[1]), 3), round(float(newPos[2]), 1)]
                entry['h'] = SnackCartGlobals.quantizeHeading(heading)
                break
        if not self._saveDefinitions(definitions):
            return 'The snack cart move could not be saved. Check the AI log.'
        return 'Moved snack cart #%s to your position.' % definition['id']

    def rotateNearestCart(self, zoneId, pos, amount, absolute=False):
        definition, distance = self._nearestDefinition(zoneId, pos, self.EDIT_DISTANCE)
        if definition is None:
            return 'No snack cart was found within %.0f feet.' % self.EDIT_DISTANCE
        definitions = [dict(entry) for entry in self.definitions]
        newHeading = amount if absolute else definition['h'] + amount
        newHeading = SnackCartGlobals.quantizeHeading(newHeading)
        for entry in definitions:
            if entry['id'] == definition['id']:
                entry['h'] = newHeading
                break
        if not self._saveDefinitions(definitions):
            return 'The snack cart rotation could not be saved. Check the AI log.'
        return 'Snack cart #%s now faces heading %.0f.' % (definition['id'], newHeading)

    def removeNearestCart(self, zoneId, pos):
        definition, distance = self._nearestDefinition(zoneId, pos, self.EDIT_DISTANCE)
        if definition is None:
            return 'No snack cart was found within %.0f feet.' % self.EDIT_DISTANCE
        definitions = [entry for entry in self.definitions if entry['id'] != definition['id']]
        if not self._saveDefinitions(definitions):
            return 'The snack cart could not be removed. Check the AI log.'
        return 'Removed snack cart #%s.' % definition['id']

    def describeNearestCart(self, zoneId, pos):
        definition, distance = self._nearestDefinition(zoneId, pos, self.EDIT_DISTANCE)
        if definition is None:
            return 'No snack cart was found within %.0f feet.' % self.EDIT_DISTANCE
        hoodId = ZoneUtil.getCanonicalHoodId(definition['zoneId'])
        return ('Snack cart #%s is %.1f feet away at %s, heading %.0f. '
                'Its treat heals %s laff and each slot respawns in 1:15.' %
                (definition['id'], distance, tuple(definition['pos']), definition['h'],
                 SnackCartGlobals.HEAL_AMOUNTS[hoodId]))
