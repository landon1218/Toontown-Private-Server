from direct.directnotify import DirectNotifyGlobal
from direct.showbase.DirectObject import DirectObject
from direct.task import Task
from direct.distributed.PyDatagram import PyDatagram
from otp.ai.AIMsgTypes import STATESERVER_OBJECT_DELETE_DISK
from toontown.hood import ZoneUtil
from toontown.pets import PetDNA, PetMood, PetNameGenerator, PetTraits, PetTricks, PetUtil
import random
import time


class PetManagerAI(DirectObject):
    """Owns persistent doodle creation, estate activation, and deletion."""

    notify = DirectNotifyGlobal.directNotify.newCategory('PetManagerAI')
    SeedPoolSize = 256
    ActivationTimeout = 15.0

    def __init__(self, air):
        DirectObject.__init__(self)
        self.air = air
        self.nameGenerator = PetNameGenerator.PetNameGenerator()
        self.pendingActivations = {}
        self.pendingToonQueries = set()
        self.pendingCreations = {}
        self.retiredPetIds = set()
        self.seedCacheDay = None
        self.seedCache = {}

    def getAvailablePets(self, firstNumPets=5, secondNumPets=0):
        """Return a stable daily set of unique pet-shop DNA seeds."""
        try:
            total = int(firstNumPets) + int(secondNumPets)
        except (TypeError, ValueError):
            self.notify.warning('Invalid pet seed request: %r, %r' %
                                (firstNumPets, secondNumPets))
            return []

        total = max(0, min(self.SeedPoolSize, total))
        if not total:
            return []

        day = int(time.time() // (24 * 60 * 60))
        if day != self.seedCacheDay:
            self.seedCacheDay = day
            self.seedCache = {}
        if total not in self.seedCache:
            # A local RNG keeps every district's stock consistent for the day
            # without disturbing the AI's global gameplay random stream.
            stockRng = random.Random(day * (self.SeedPoolSize + 1) + total)
            self.seedCache[total] = stockRng.sample(range(self.SeedPoolSize), total)
        return list(self.seedCache[total])

    def createNewPetFromSeed(self, avId, petSeed, nameIndex, gender, safeZoneId):
        av = self.air.doId2do.get(avId)
        if av is None:
            self.notify.warning('Cannot create pet: Toon %s is not online.' % avId)
            return
        if av.getPetId():
            self.notify.warning('Cannot create pet: Toon %s already owns pet %s.' %
                                (avId, av.getPetId()))
            return
        if avId in self.pendingCreations:
            self.notify.warning('Ignoring duplicate pet creation request for Toon %s.' % avId)
            return
        if gender not in PetDNA.PetGenders:
            self.notify.warning('Cannot create pet for Toon %s: invalid gender %s.' % (avId, gender))
            return

        try:
            petSeed = int(petSeed)
            nameIndex = int(nameIndex)
        except (TypeError, ValueError):
            self.notify.warning('Cannot create pet for Toon %s: invalid seed/name selection.' % avId)
            return
        if petSeed not in range(self.SeedPoolSize) or nameIndex not in self.nameGenerator.nameDictionary:
            self.notify.warning('Cannot create pet for Toon %s: invalid seed/name selection.' % avId)
            return
        name = self.nameGenerator.getName(nameIndex)

        try:
            safeZoneId = ZoneUtil.getCanonicalSafeZoneId(safeZoneId)
        except (TypeError, ValueError):
            self.notify.warning('Cannot create pet for Toon %s: invalid safe zone %r.' %
                                (avId, safeZoneId))
            return
        if safeZoneId not in PetDNA.PetRarities['body']:
            self.notify.warning('Cannot create pet for Toon %s: invalid safe zone %s.' % (avId, safeZoneId))
            return

        unusedName, dna, traitSeed = PetUtil.getPetInfoFromSeed(petSeed, safeZoneId)
        dna = list(dna)
        PetDNA.setGender(dna, gender)
        fields = self._makePetFields(avId, name, traitSeed, safeZoneId, dna)
        token = object()
        self.pendingCreations[avId] = token

        def handleCreated(petId):
            if self.pendingCreations.get(avId) is not token:
                if petId:
                    self._deleteDatabasePet(petId)
                return
            del self.pendingCreations[avId]
            if not petId:
                self.notify.warning('Database failed to create a pet for Toon %s.' % avId)
                return

            currentAv = self.air.doId2do.get(avId)
            if currentAv is None:
                self.notify.warning('Toon %s left before pet %s was created; removing orphan.' % (avId, petId))
                self._deleteDatabasePet(petId)
                return
            if currentAv.getPetId() not in (0, petId):
                self.notify.warning('Toon %s obtained another pet before pet %s completed; removing orphan.' %
                                    (avId, petId))
                self._deleteDatabasePet(petId)
                return

            currentAv.b_setPetId(petId)
            self.retiredPetIds.discard(petId)
            self.air.writeServerEvent('purchased-pet', avId, 'petId=%s' % petId)

            if getattr(currentAv, 'isInEstate', lambda: False)():
                estateOwnerId = getattr(currentAv, 'estateOwnerId', avId)
                estateZone = self.air.estateMgr.av2zone.get(estateOwnerId)
                if estateZone:
                    self.activatePet(petId, avId, estateZone)

        dclass = self.air.dclassesByName.get('DistributedPetAI')
        if dclass is None:
            del self.pendingCreations[avId]
            self.notify.warning('Cannot create pet: DistributedPetAI dclass is missing.')
            return
        try:
            self.air.dbInterface.createObject(self.air.dbId, dclass, fields, handleCreated)
        except Exception as error:
            if self.pendingCreations.get(avId) is token:
                del self.pendingCreations[avId]
            self.notify.warning('Could not create pet for Toon %s: %s' % (avId, error))

    def deleteToonsPet(self, avId):
        av = self.air.doId2do.get(avId)
        if av is None:
            self.notify.warning('Cannot delete pet: Toon %s is not online.' % avId)
            return False

        petId = av.getPetId()
        if not petId:
            self.notify.warning("Toon %s doesn't have a pet to delete." % avId)
            return False

        av.b_setPetId(0)
        self.retiredPetIds.add(petId)
        self.pendingActivations.pop(petId, None)
        taskMgr.remove(self._activationTaskName(petId))

        pet = self.air.doId2do.get(petId)
        if pet is not None:
            try:
                pet.requestDelete()
            except Exception as error:
                self.notify.warning('Could not remove live pet %s: %s' % (petId, error))

        # Delete through the database state server so an active persistent
        # doodle is removed from RAM and disk as one authoritative operation.
        self._deleteDatabasePet(petId)
        self.air.writeServerEvent('returned-pet', avId, 'petId=%s' % petId)
        return True

    def activatePetsForEstate(self, ownerId, zoneId=None, toonIds=None):
        estateMgr = getattr(self.air, 'estateMgr', None)
        if estateMgr is None:
            return
        estateOwnerId = estateMgr.av2estateOwner.get(ownerId, ownerId)
        zoneId = estateMgr.av2zone.get(estateOwnerId, zoneId)
        if not zoneId:
            return
        if toonIds is None:
            toonIds = estateMgr._getEstateToonIds(estateOwnerId)

        for toonId in set(toonIds or []):
            av = self.air.doId2do.get(toonId)
            if av is not None:
                self.activatePet(av.getPetId(), toonId, zoneId)
            else:
                self._queryToonPetId(toonId, zoneId)

    def activatePet(self, petId, ownerId, zoneId):
        try:
            petId = int(petId)
            ownerId = int(ownerId)
            zoneId = int(zoneId)
        except (TypeError, ValueError):
            return None
        if petId <= 0 or petId in self.retiredPetIds:
            return None

        existing = self.air.doId2do.get(petId)
        if existing is not None:
            className = existing.__class__.__name__
            if className == 'DistributedPetAI':
                if existing.getOwnerId() != ownerId:
                    self.notify.warning('Live pet %s owner mismatch: expected %s, got %s.' %
                                        (petId, ownerId, existing.getOwnerId()))
                    return None
                return existing
            # A battle proxy temporarily owns the persistent pet ID. The next
            # estate-entry request will reactivate the normal doodle afterward.
            if className == 'DistributedPetProxyAI':
                return None
            self.notify.warning('Pet id %s is occupied by %s; refusing duplicate activation.' %
                                (petId, className))
            return None

        if petId in self.pendingActivations:
            return None

        dclass = self.air.dclassesByName.get('DistributedPetAI')
        if dclass is None:
            self.notify.warning('Cannot activate pet %s: DistributedPetAI dclass is missing.' % petId)
            return None

        request = (ownerId, zoneId)
        self.pendingActivations[petId] = request

        def handlePetRecord(dclassResult, fields):
            if self.pendingActivations.get(petId) != request:
                return
            if petId in self.retiredPetIds:
                self.pendingActivations.pop(petId, None)
                return
            if dclassResult != dclass:
                self.pendingActivations.pop(petId, None)
                self.notify.warning('Could not activate pet %s: database object is missing or has the wrong class.' % petId)
                return

            dbOwnerId = self._fieldScalar(fields.get('setOwnerId', 0), 0)
            if dbOwnerId != ownerId:
                self.pendingActivations.pop(petId, None)
                self.notify.warning('Pet %s owner mismatch: expected %s, database says %s.' %
                                    (petId, ownerId, dbOwnerId))
                return

            existingPet = self.air.doId2do.get(petId)
            if existingPet is not None:
                self.pendingActivations.pop(petId, None)
                return

            taskMgr.remove(self._activationTaskName(petId))
            taskMgr.doMethodLater(self.ActivationTimeout, self._activationTimedOut,
                                  self._activationTaskName(petId), extraArgs=[petId])
            try:
                # DBSS activation is required here: it loads the persistent
                # fields and writes future mood/trick updates back to the DB.
                self.air.sendActivate(petId, self.air.districtId, zoneId)
            except Exception as error:
                taskMgr.remove(self._activationTaskName(petId))
                self.pendingActivations.pop(petId, None)
                self.notify.warning('Failed to activate pet %s in estate zone %s: %s' %
                                    (petId, zoneId, error))
                return

        try:
            self.air.dbInterface.queryObject(self.air.dbId, petId, handlePetRecord,
                                             dclass, ('setOwnerId',))
        except Exception as error:
            self.pendingActivations.pop(petId, None)
            self.notify.warning('Could not query persistent pet %s: %s' % (petId, error))
        return None

    def handlePetGenerated(self, pet):
        """Called by DistributedPetAI after a DBSS activation completes."""
        petId = pet.doId
        request = self.pendingActivations.pop(petId, None)
        taskMgr.remove(self._activationTaskName(petId))

        shouldRemove = petId in self.retiredPetIds
        if request is not None and pet.getOwnerId() != request[0]:
            self.notify.warning('Activated pet %s has owner %s instead of %s; removing it from RAM.' %
                                (petId, pet.getOwnerId(), request[0]))
            shouldRemove = True

        if shouldRemove:
            taskMgr.doMethodLater(0.0, self._removeGeneratedPet,
                                  'remove-invalid-pet-%s' % petId, extraArgs=[pet])

    def _removeGeneratedPet(self, pet):
        if self.air.doId2do.get(getattr(pet, 'doId', 0)) is pet:
            pet.requestDelete()
        return Task.done

    def _activationTimedOut(self, petId):
        request = self.pendingActivations.pop(petId, None)
        if request is not None and petId not in self.air.doId2do:
            self.notify.warning('Pet %s did not activate in estate zone %s.' % (petId, request[1]))
        return Task.done

    def _queryToonPetId(self, toonId, zoneId):
        if toonId in self.pendingToonQueries:
            return
        dclass = self.air.dclassesByName.get('DistributedToonAI')
        if dclass is None:
            return
        self.pendingToonQueries.add(toonId)

        def handleToon(dclassResult, fields):
            self.pendingToonQueries.discard(toonId)
            if dclassResult != dclass:
                self.notify.warning('Could not query Toon %s while loading estate pets.' % toonId)
                return
            petId = self._fieldScalar(fields.get('setPetId', 0), 0)
            self.activatePet(petId, toonId, zoneId)

        try:
            self.air.dbInterface.queryObject(self.air.dbId, toonId, handleToon,
                                             dclass, ('setPetId',))
        except Exception as error:
            self.pendingToonQueries.discard(toonId)
            self.notify.warning('Could not query Toon %s pet id: %s' % (toonId, error))

    def _makePetFields(self, avId, name, traitSeed, safeZoneId, dna):
        dclass = self.air.dclassesByName.get('DistributedPetAI')
        traits = PetTraits.PetTraits(traitSeed=traitSeed, safeZoneId=safeZoneId)
        fields = {}

        values = {
            'setOwnerId': avId,
            'setPetName': name,
            'setName': name,
            'setTraitSeed': traitSeed,
            'setSafeZone': safeZoneId,
            'setHead': dna[PetDNA.Fields['head']],
            'setEars': dna[PetDNA.Fields['ears']],
            'setNose': dna[PetDNA.Fields['nose']],
            'setTail': dna[PetDNA.Fields['tail']],
            'setBodyTexture': dna[PetDNA.Fields['body']],
            'setColor': dna[PetDNA.Fields['color']],
            'setColorScale': dna[PetDNA.Fields['colorScale']],
            'setEyeColor': dna[PetDNA.Fields['eyes']],
            'setGender': dna[PetDNA.Fields['gender']],
            'setLastSeenTimestamp': int(time.time()),
            'setTrickAptitudes': [0.0] * (len(PetTricks.Tricks) - 1),
        }
        for traitName in PetTraits.getTraitNames():
            values[self._setterName(traitName)] = traits.getTraitValue(traitName)
        for component in PetMood.PetMood.Components:
            values[self._setterName(component)] = 0.0

        for fieldName, value in values.items():
            if self._isDatabaseField(dclass, fieldName):
                fields[fieldName] = (value,)
        return fields

    @staticmethod
    def _setterName(valueName):
        return 'set%s%s' % (valueName[0].upper(), valueName[1:])

    @staticmethod
    def _fieldScalar(value, default=None):
        if isinstance(value, (tuple, list)):
            return value[0] if value else default
        return value if value is not None else default

    @staticmethod
    def _isDatabaseField(dclass, fieldName):
        if dclass is None:
            return False
        field = dclass.getFieldByName(fieldName)
        if field is None:
            return False
        atomic = field.asAtomicField()
        return atomic is not None and atomic.isDb()

    @staticmethod
    def _activationTaskName(petId):
        return 'pet-activation-timeout-%s' % petId

    def _deleteDatabasePet(self, petId):
        try:
            dg = PyDatagram()
            dg.addServerHeader(petId, self.air.ourChannel,
                               STATESERVER_OBJECT_DELETE_DISK)
            dg.addUint32(petId)
            self.air.send(dg)
        except Exception as error:
            self.notify.warning('Failed to delete persistent pet %s: %s' % (petId, error))
