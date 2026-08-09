from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from toontown.toonbase import ToontownGlobals
from toontown.building import DoorTypes
from toontown.catalog import CatalogFlooringItem
from toontown.catalog import CatalogFurnitureItem
from toontown.catalog import CatalogItem
from toontown.catalog import CatalogItemList
from toontown.catalog import CatalogMouldingItem
from toontown.catalog import CatalogWainscotingItem
from toontown.catalog import CatalogWallpaperItem
from toontown.catalog import CatalogWindowItem
from toontown.estate import DistributedBankAI
from toontown.estate import DistributedClosetAI
from toontown.estate import DistributedEstateAI
from toontown.estate import DistributedFurnitureItemAI
from toontown.estate import DistributedFurnitureManagerAI
from toontown.estate import DistributedGardenBoxAI
from toontown.estate import DistributedGardenPlotAI
from toontown.estate import DistributedHouseAI
from toontown.estate import DistributedHouseDoorAI
from toontown.estate import DistributedHouseInteriorAI
from toontown.estate import DistributedMailboxAI
from toontown.estate import DistributedPhoneAI
from toontown.estate import EstateTreasurePlannerAI
from toontown.estate import GardenGlobals
from toontown.estate import HouseGlobals
from toontown.fishing import DistributedFishingPondAI
from toontown.safezone import DistributedFishingSpotAI
import math


ESTATE_FISHERMAN_NPC_ID = 2012
ESTATE_FISHING_SPOTS = (
    (49.1029, -124.805, 0.344704, 90, 0, 0),
    (46.5222, -134.739, 0.390713, 75, 0, 0),
    (41.31, -144.559, 0.375978, 45, 0, 0),
    (46.8254, -113.682, 0.46015, 135, 0, 0),
)

# Flower plots in GardenGlobals.estatePlots are stored as
# (flowerBoxIndex, slotIndex, heading, FLOWER_TYPE).  The box itself owns the
# real estate position, so the server must resolve those slot coordinates
# before creating the invisible planting trigger / eventual flower object.
FLOWER_BOX_SLOT_OFFSETS = {
    GardenGlobals.BOX_ONE: ((0.0, 0.0),),
    GardenGlobals.BOX_TWO: ((-1.15, 0.0), (1.15, 0.0)),
    GardenGlobals.BOX_THREE: ((-1.35, 0.0), (0.0, 0.0), (1.35, 0.0)),
}

# Default estate house interior layout.
# The estate house interior (tt_m_ara_int_estateHouseA) has two rooms:
#   main room ("group2"): x in [-19, 16], y in [-33, 3], front door at (-12, -33)
#   bedroom   ("group1"): x in [-24, -1], y in [2, 26]
# All positions below were verified against the model's tight bounds so
# nothing spawns inside a wall or outside the rooms.
DEFAULT_FURNITURE_LAYOUT = (
    ('generic', 1000, None, (2.0, -15.0, 0.025, 0.0, 0.0, 0.0)),   # rug, center of main room
    # The coffee table sits on the rug; it is raised slightly because its
    # baked-in shadow decal (z=0.025) z-fights with the rug surface plane.
    ('generic', 1220, None, (2.0, -15.0, 0.1, 0.0, 0.0, 0.0)),     # coffee table, on the rug
    # NOTE: the area west of the front-door vestibule (x < -15.5, y < -24)
    # is walled off; keep the bank north of y=-24 or it ends up in a wall.
    ('bank', 1300, None, (-16.5, -19.0, 0.0, 90.0, 0.0, 0.0)),     # jellybean bank, against west wall
    ('phone', 1399, None, (-18.9, -6.0, 0.0, 90.0, 0.0, 0.0)),     # phone stand, against main room west wall (mount model includes its own height)
    ('generic', 200, None, (-21.0, 22.0, 0.0, 45.0, 0.0, 0.0)),    # bed, bedroom corner
    ('closet', 500, None, (-22.1, 10.0, 0.0, 90.0, 0.0, 0.0)),     # closet, bedroom west wall
)

STARTER_BANK_MONEY = 1000
STARTER_CLOSET_ITEMS = 10


class EstateManagerAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('EstateManagerAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.av2zone = {}
        self.zone2owner = {}
        self.estate = {}
        self.owner2estateZones = {}
        self.owner2houseZones = {}
        self.owner2houseIds = {}
        self.owner2houseIdsBySlot = {}
        self.owner2houseIdByAvId = {}
        self.av2estateOwner = {}
        self.owner2objects = {}
        self.zone2treasurePlanner = {}
        self.pendingEstateRequests = {}

    def getEstateZone(self, avId, name=''):
        sender = self.air.getAvatarIdFromSender()
        if avId <= 0:
            avId = sender
        if not avId:
            self.notify.warning('getEstateZone called without a valid owner avId')
            return
        zoneId = self.av2zone.get(avId)
        if zoneId is not None:
            self._refreshOwnerHouseId(avId)
            self._sendEstateZone(sender, avId, zoneId)
            return zoneId
        self._ensureEstateForSender(avId, name, sender)

    def exitEstate(self):
        avId = self.air.getAvatarIdFromSender()
        av = self.air.doId2do.get(avId)
        if av and hasattr(av, 'isInEstate') and av.isInEstate() and hasattr(av, 'exitEstate'):
            av.exitEstate()

    def removeFriend(self, ownerId, avId):
        self.notify.debug('removeFriend ownerId = %s, avId = %s' % (ownerId, avId))

    def getOwnerFromZone(self, zoneId):
        return self.zone2owner.get(zoneId)

    def getEstateZones(self, ownerId):
        self._ensureEstate(ownerId)
        estateOwnerId = self.av2estateOwner.get(ownerId, ownerId)
        return list(self.owner2estateZones.get(estateOwnerId, []))

    def getEstateHouseZones(self, ownerId):
        self._ensureEstate(ownerId)
        estateOwnerId = self.av2estateOwner.get(ownerId, ownerId)
        return list(self.owner2houseZones.get(estateOwnerId, []))

    def getHouseIds(self, ownerId):
        self._ensureEstate(ownerId)
        estateOwnerId = self.av2estateOwner.get(ownerId, ownerId)
        return list(self.owner2houseIds.get(estateOwnerId, []))

    def ensureSharedEstate(self, toons):
        """Create or return one estate shared by up to six Toon records.

        ``toons`` is a list of ``(slotIndex, avId, name)`` tuples.  The bot
        service uses this public helper to give each stable group of six AI
        Toons real houses without creating one full six-house estate per bot.
        """
        cleanToons = []
        for slotIndex, avId, name in list(toons or [])[:6]:
            try:
                slotIndex = int(slotIndex)
                avId = int(avId)
            except (TypeError, ValueError):
                continue
            if not avId or not 0 <= slotIndex < 6:
                continue
            cleanToons.append((slotIndex, avId, name or 'Toon'))
        if not cleanToons:
            return 0
        cleanToons.sort(key=lambda toonInfo: toonInfo[0])
        ownerId = cleanToons[0][1]
        return self._ensureEstateFromToons(ownerId, cleanToons)

    def getTreasurePlannerForZone(self, zoneId):
        return self.zone2treasurePlanner.get(zoneId)

    def _sendEstateZone(self, sender, ownerId, zoneId):
        if not sender:
            return
        self._refreshOwnerHouseId(ownerId)
        senderAv = self.air.doId2do.get(sender)
        if senderAv and hasattr(senderAv, 'enterEstate'):
            senderAv.enterEstate(ownerId, zoneId)
        estateOwnerId = self.av2estateOwner.get(ownerId, ownerId)
        if senderAv and sender in self._getEstateToonIds(estateOwnerId) and hasattr(senderAv, 'b_setGardenStarted'):
            senderAv.b_setGardenStarted(1)
        petMgr = getattr(self.air, 'petMgr', None)
        if petMgr is not None:
            petMgr.activatePetsForEstate(estateOwnerId, zoneId, self._getEstateToonIds(estateOwnerId))
        self.sendUpdateToAvatarId(sender, 'setEstateZone', [ownerId, zoneId])

    def _ensureEstateForSender(self, ownerId, ownerName, sender):
        if ownerId in self.pendingEstateRequests:
            self.pendingEstateRequests[ownerId].append((sender, ownerName))
            return

        self.pendingEstateRequests[ownerId] = [(sender, ownerName)]
        if sender == ownerId:
            accountId = self.air.getAccountIdFromSender()
        else:
            # A visitor (e.g. a friend) is requesting someone else's estate.
            # Resolve the owner's account from their online toon so the
            # estate is still built with all of the account's houses.
            ownerAv = self.air.doId2do.get(ownerId)
            accountId = int(getattr(ownerAv, 'DISLid', 0) or 0) if ownerAv else 0
        if not accountId or not hasattr(self.air, 'dbInterface'):
            self._finishPendingEstate(ownerId, self._ensureEstate(ownerId, ownerName))
            return

        accountDclass = self.air.dclassesByName.get('AstronAccountAI')
        if not accountDclass:
            self.notify.warning('Unable to query account %s for estate: AstronAccountAI dclass missing' % accountId)
            self._finishPendingEstate(ownerId, self._ensureEstate(ownerId, ownerName))
            return

        def handleAccount(dclass, fields):
            if dclass != accountDclass:
                self.notify.warning('Unable to build full estate for %s: account %s returned dclass %s' % (ownerId, accountId, dclass))
                self._finishPendingEstate(ownerId, self._ensureEstate(ownerId, ownerName))
                return

            avList = list(fields.get('ACCOUNT_AV_SET', []))
            avList = avList[:6]
            avList += [0] * (6 - len(avList))
            if ownerId not in avList:
                avList[0] = ownerId
            self._queryEstateToonNames(ownerId, avList, ownerName)

        self.air.dbInterface.queryObject(
            self.air.dbId,
            accountId,
            handleAccount,
            accountDclass,
            ('ACCOUNT_AV_SET',))

    def _queryEstateToonNames(self, ownerId, avList, ownerName):
        toonDclass = self.air.dclassesByName.get('DistributedToonAI')
        toonData = {}
        pendingToons = set()

        for slotIndex, avId in enumerate(avList):
            if not avId:
                continue
            onlineAv = self.air.doId2do.get(avId)
            if onlineAv and hasattr(onlineAv, 'getName'):
                toonData[slotIndex] = (
                    avId,
                    onlineAv.getName(),
                    self._getAvatarHouseType(onlineAv))
            else:
                pendingToons.add(avId)

        if not toonDclass or not pendingToons:
            self._finishEstateToonQuery(ownerId, avList, ownerName, toonData)
            return

        def makeResponse(slotIndex, avId):
            def response(dclass, fields):
                name = ''
                houseType = HouseGlobals.HOUSE_DEFAULT
                if dclass == toonDclass:
                    name = self._getNameFromAvatarFields(fields)
                    houseType = self._getHouseTypeFromAvatarFields(fields)
                toonData[slotIndex] = (
                    avId,
                    name or self._getFallbackToonName(avId, ownerId, ownerName),
                    houseType)
                pendingToons.discard(avId)
                if not pendingToons:
                    self._finishEstateToonQuery(ownerId, avList, ownerName, toonData)
            return response

        for slotIndex, avId in enumerate(avList):
            if avId in pendingToons:
                self.air.dbInterface.queryObject(
                    self.air.dbId,
                    avId,
                    makeResponse(slotIndex, avId),
                    toonDclass,
                    ('setName', 'WishName', 'WishNameState', 'setHouseType'))

    def _finishEstateToonQuery(self, ownerId, avList, ownerName, toonData):
        toons = []
        houseTypesByAvId = {}
        for slotIndex, avId in enumerate(avList):
            if not avId:
                continue
            if slotIndex in toonData:
                toonAvId, toonName, houseType = toonData[slotIndex]
            else:
                toonAvId = avId
                toonName = self._getFallbackToonName(avId, ownerId, ownerName)
                houseType = HouseGlobals.HOUSE_DEFAULT
            toons.append((slotIndex, toonAvId, toonName or 'Toon'))
            houseTypesByAvId[toonAvId] = houseType

        if not toons:
            toons = [(0, ownerId, ownerName or self._getAvatarName(ownerId) or 'Toon')]
            houseTypesByAvId[ownerId] = self._getAvatarHouseType(
                self.air.doId2do.get(ownerId))

        estateOwnerId = self._getCanonicalEstateOwner(avList, ownerId)
        zoneId = self._ensureEstateFromToons(
            estateOwnerId, toons, houseTypesByAvId)
        self._finishPendingEstate(ownerId, zoneId)

    def _getCanonicalEstateOwner(self, avList, fallbackOwnerId):
        for avId in avList:
            if avId:
                return avId
        return fallbackOwnerId

    def _finishPendingEstate(self, ownerId, zoneId):
        pending = self.pendingEstateRequests.pop(ownerId, [])
        for sender, unusedName in pending:
            self._sendEstateZone(sender, ownerId, zoneId)

    def _getNameFromAvatarFields(self, fields):
        name = ''
        if 'setName' in fields and fields['setName']:
            name = fields['setName'][0]
        wishNameState = fields.get('WishNameState', [''])[0]
        if wishNameState == 'APPROVED' and fields.get('WishName', [''])[0]:
            name = fields['WishName'][0]
        return name

    def _sanitizeHouseType(self, houseType):
        try:
            houseType = int(houseType)
        except (TypeError, ValueError):
            return HouseGlobals.HOUSE_DEFAULT
        if houseType < 0 or houseType >= HouseGlobals.NUM_HOUSE_TYPES:
            return HouseGlobals.HOUSE_DEFAULT
        return houseType

    def _getHouseTypeFromAvatarFields(self, fields):
        value = fields.get('setHouseType', [HouseGlobals.HOUSE_DEFAULT])
        if value:
            return self._sanitizeHouseType(value[0])
        return HouseGlobals.HOUSE_DEFAULT

    def _getAvatarHouseType(self, avatar):
        if avatar and hasattr(avatar, 'getHouseType'):
            return self._sanitizeHouseType(avatar.getHouseType())
        return HouseGlobals.HOUSE_DEFAULT

    def _getFallbackToonName(self, avId, ownerId, ownerName):
        if avId == ownerId and ownerName:
            return ownerName
        onlineAv = self.air.doId2do.get(avId)
        if onlineAv and hasattr(onlineAv, 'getName'):
            return onlineAv.getName()
        return 'Toon'

    def _ensureEstate(self, ownerId, ownerName=''):
        if ownerId in self.av2zone:
            self._refreshOwnerHouseId(ownerId)
            return self.av2zone[ownerId]

        ownerName = ownerName or self._getAvatarName(ownerId)
        if not ownerName:
            ownerName = 'Toon'

        houseTypesByAvId = {
            ownerId: self._getAvatarHouseType(self.air.doId2do.get(ownerId)),
        }
        return self._ensureEstateFromToons(
            ownerId, [(0, ownerId, ownerName)], houseTypesByAvId)

    def _ensureEstateFromToons(self, ownerId, toons, houseTypesByAvId=None):
        if ownerId in self.av2zone:
            self._refreshOwnerHouseId(ownerId)
            return self.av2zone[ownerId]

        estateZone = self.air.allocateZone(ownerId)
        houseZones = []
        estateZones = [estateZone]
        objects = []
        houseIds = []
        houseIdsBySlot = [0] * 6
        houseIdByAvId = {}

        toons = sorted(toons, key=lambda toonInfo: toonInfo[0])[:6]
        if houseTypesByAvId is None:
            houseTypesByAvId = {}
        housePositions = [slotIndex for slotIndex, avId, name in toons]
        houseTypes = [
            self._sanitizeHouseType(houseTypesByAvId.get(
                avId, HouseGlobals.HOUSE_DEFAULT))
            for slotIndex, avId, name in toons
        ]

        estateObj = DistributedEstateAI.DistributedEstateAI(
            self.air,
            estateType=0,
            houseTypes=houseTypes,
            housePositions=housePositions,
            ownerId=ownerId)
        estateObj.idList = [0] * 6
        estateObj.slotToonIds = [0] * 6
        for slotIndex, avId, unusedName in toons:
            if 0 <= slotIndex < len(estateObj.idList):
                estateObj.idList[slotIndex] = avId
                estateObj.slotToonIds[slotIndex] = avId
        estateObj.generateWithRequired(estateZone)
        # setIdList is a broadcast ram field; it must actually be sent once
        # after generation or clients will always see an empty idList (which
        # breaks owner checks such as gardening and flower selling).
        estateObj.setIdList(estateObj.idList)
        objects.append(estateObj)
        self.estate[ownerId] = estateObj

        self.zone2owner[estateZone] = ownerId

        for slotIndex, avId, toonName in toons:
            houseType = self._sanitizeHouseType(houseTypesByAvId.get(
                avId, HouseGlobals.HOUSE_DEFAULT))
            houseZone = self.air.allocateZone(ownerId)
            houseZones.append(houseZone)
            estateZones.append(houseZone)
            self.zone2owner[houseZone] = ownerId

            house = DistributedHouseAI.DistributedHouseAI(
                self.air,
                avatarId=avId,
                name=toonName,
                housePos=slotIndex,
                houseType=houseType,
                color=slotIndex,
                favoriteNum=0,
                gardenPos=slotIndex)
            wallpaper = self._makeDefaultWallpaperBlob(slotIndex)
            windows = self._makeDefaultWindowsBlob(slotIndex)
            house.setInteriorWallpaper(wallpaper)
            house.setInteriorWindows(windows)
            house.generateWithRequired(estateZone)
            house.setHouseReady()
            objects.append(house)

            mailbox = DistributedMailboxAI.DistributedMailboxAI(
                self.air,
                houseId=house.doId,
                housePos=slotIndex,
                name=toonName,
                ownerId=avId,
                fullIndicator=self._toonHasReadyMailboxItems(avId))
            mailbox.generateWithRequired(estateZone)
            house.mailbox = mailbox
            objects.append(mailbox)

            houseIds.append(house.doId)
            if 0 <= slotIndex < len(houseIdsBySlot):
                houseIdsBySlot[slotIndex] = house.doId
            houseIdByAvId[avId] = house.doId

            interior = DistributedHouseInteriorAI.DistributedHouseInteriorAI(
                self.air,
                houseId=house.doId,
                houseIndex=slotIndex,
                wallpaper=wallpaper,
                windows=windows)
            interior.generateWithRequired(houseZone)
            objects.append(interior)

            furnitureManager = DistributedFurnitureManagerAI.DistributedFurnitureManagerAI(
                self.air,
                ownerId=avId,
                ownerName=toonName,
                interior=interior,
                house=house)
            furnitureManager.generateWithRequired(houseZone)
            house.furnitureManager = furnitureManager
            objects.append(furnitureManager)
            for catalogItem, posHpr in self._makeDefaultFurnitureItems(slotIndex):
                itemKind = catalogItem[0]
                item = catalogItem[1]
                furnitureItem = self._makeFurnitureItemAI(
                    self.air,
                    furnitureManager,
                    item,
                    posHpr,
                    avId,
                    itemKind)
                furnitureItem.generateWithRequired(houseZone)
                furnitureManager.addInteriorItem(furnitureItem)
                objects.append(furnitureItem)

            outsideDoor = DistributedHouseDoorAI.DistributedHouseDoorAI(self.air, house.doId, DoorTypes.EXT_STANDARD)
            insideDoor = DistributedHouseDoorAI.DistributedHouseDoorAI(self.air, house.doId, DoorTypes.INT_STANDARD)
            outsideDoor.setOtherDoor(insideDoor)
            insideDoor.setOtherDoor(outsideDoor)
            outsideDoor.zoneId = estateZone
            insideDoor.zoneId = houseZone
            outsideDoor.generateWithRequired(estateZone)
            insideDoor.generateWithRequired(houseZone)
            objects.append(outsideDoor)
            objects.append(insideDoor)

        self._createEstateFishing(estateZone, objects)
        self._createEstateGardening(estateZone, toons, estateObj, objects)
        treasurePlanner = EstateTreasurePlannerAI.EstateTreasurePlannerAI(
            estateZone, self._makeEstateTreasureSpawnPoints(toons))
        treasurePlanner.start()
        self.zone2treasurePlanner[estateZone] = treasurePlanner
        estateToonIds = [avId for unusedSlotIndex, avId, unusedName in toons]
        if ownerId not in estateToonIds:
            estateToonIds.append(ownerId)
        for avId in estateToonIds:
            self.av2zone[avId] = estateZone
            self.av2estateOwner[avId] = ownerId
            self.estate[avId] = estateObj
            self.owner2estateZones[avId] = estateZones
            self.owner2houseZones[avId] = houseZones
            self.owner2houseIds[avId] = houseIds
            self.owner2houseIdsBySlot[avId] = houseIdsBySlot
            self.owner2houseIdByAvId[avId] = houseIdByAvId
        self.owner2objects[ownerId] = objects
        self._refreshOwnerHouseId(ownerId)
        self._enableGardeningForEstateToons(ownerId)
        self.notify.info('Created estate for %s in zone %s with houses %s' % (ownerId, estateZone, houseIds))
        return estateZone

    def _makeEstateTreasureSpawnPoints(self, toons):
        """Two outdoor ice-cream positions beside every occupied house.

        HouseGlobals.gardenDrops are existing verified estate-floor points,
        so the cones stay near each Toon's house without landing inside house
        geometry or a flower box.  The paired offsets keep two recovering
        Toons from stacking on the exact same cone.
        """
        points = []
        for slotIndex, unusedAvId, unusedName in toons:
            if not 0 <= slotIndex < len(HouseGlobals.gardenDrops):
                continue
            x, y, z = HouseGlobals.gardenDrops[slotIndex]
            points.append((x + 3.0, y + 1.5, z + 0.05))
            points.append((x - 3.0, y - 1.5, z + 0.05))
        if not points:
            entry = HouseGlobals.defaultEntryPoint
            points = [(entry[0] + 5.0, entry[1], entry[2]),
                      (entry[0] - 5.0, entry[1], entry[2])]
        return points

    def _makeDefaultWallpaperBlob(self, slotIndex):
        # Classic starter interior: beige flat wallpaper with wood moulding,
        # flooring, and wainscoting (color index 0 of each palette).
        room = [
            CatalogWallpaperItem.CatalogWallpaperItem(1000, 0, 0, 0),
            CatalogMouldingItem.CatalogMouldingItem(1000, 0),
            CatalogFlooringItem.CatalogFlooringItem(1000, 0),
            CatalogWainscotingItem.CatalogWainscotingItem(1020, 0),
        ]
        return CatalogItemList.CatalogItemList(room + room, store=CatalogItem.Customization).getBlob()

    def _makeDefaultWindowsBlob(self, slotIndex):
        # Houses start with no window views (vanilla behavior; window views
        # are catalog purchases).  With an empty list the window cutouts stay
        # plugged and painted with the room's wallpaper.  The big garden-view
        # models otherwise leak through the interior walls.
        return CatalogItemList.CatalogItemList(
            [],
            store=CatalogItem.Customization | CatalogItem.WindowPlacement).getBlob()

    def _makeDefaultFurnitureItems(self, slotIndex):
        colorIndex = slotIndex % 6
        items = []
        hasPhone = False
        for itemKind, furnitureType, colorOption, posHpr in DEFAULT_FURNITURE_LAYOUT:
            if colorOption == 'slotColor':
                colorOption = colorIndex
            hasPhone = hasPhone or itemKind == 'phone'
            items.append(((itemKind, CatalogFurnitureItem.CatalogFurnitureItem(furnitureType, colorOption)), posHpr))
        if not hasPhone:
            items.append((('phone', CatalogFurnitureItem.CatalogFurnitureItem(1399, None)), (-18.9, -6.0, 0.0, 90.0, 0.0, 0.0)))
        return items

    def _toonHasReadyMailboxItems(self, avId):
        av = self.air.doId2do.get(avId)
        if not av:
            return 0
        return int(len(getattr(av, 'mailboxContents', [])) != 0 or
                   len(getattr(av, 'awardMailboxContents', [])) != 0 or
                   getattr(av, 'numMailItems', 0) != 0 or
                   getattr(av, 'getNumInvitesToShowInMailbox', lambda: 0)() != 0)

    def _makeFurnitureItemAI(self, air, furnitureManager, item, posHpr, ownerId, itemKind):
        if itemKind == 'bank':
            return DistributedBankAI.DistributedBankAI(air, furnitureManager, item, posHpr)
        if itemKind == 'phone':
            return DistributedPhoneAI.DistributedPhoneAI(air, furnitureManager, item, posHpr)
        if itemKind == 'closet':
            return DistributedClosetAI.DistributedClosetAI(air, furnitureManager, item, posHpr, ownerId)
        return DistributedFurnitureItemAI.DistributedFurnitureItemAI(air, furnitureManager, item, posHpr)

    def _createEstateFishing(self, estateZone, objects):
        from toontown.toon import NPCToons
        pond = DistributedFishingPondAI.DistributedFishingPondAI(self.air)
        pond.setArea(ToontownGlobals.MyEstate)
        pond.generateWithRequired(estateZone)
        objects.append(pond)
        pond.createTargets(estateZone)
        objects.extend(pond.targets)
        for index, posHpr in enumerate(ESTATE_FISHING_SPOTS):
            spot = DistributedFishingSpotAI.DistributedFishingSpotAI(self.air, pond, *posHpr, index=index)
            spot.generateWithRequired(estateZone)
            pond.addFishingSpot(spot)
            objects.append(spot)
        npcDesc = NPCToons.NPCToonDict.get(ESTATE_FISHERMAN_NPC_ID)
        if npcDesc:
            objects.append(NPCToons.createNPC(self.air, ESTATE_FISHERMAN_NPC_ID, npcDesc, estateZone, posIndex=0))

    def _createEstateGardening(self, estateZone, toons, estateObj, objects):
        for slotIndex, avId, unusedName in toons:
            if not 0 <= slotIndex < len(GardenGlobals.estatePlots):
                continue
            for boxIndex, boxData in enumerate(GardenGlobals.estateBoxes[slotIndex]):
                x, y, heading, boxType = boxData
                box = DistributedGardenBoxAI.DistributedGardenBoxAI(
                    self.air,
                    estateObj,
                    avId,
                    slotIndex,
                    boxIndex,
                    x,
                    y,
                    0,
                    heading,
                    boxType)
                box.generateWithRequired(estateZone)
                objects.append(box)
            for plotIndex, plotData in enumerate(GardenGlobals.estatePlots[slotIndex]):
                x, y, heading, plantType = plotData
                if plantType == GardenGlobals.FLOWER_TYPE:
                    x, y, heading = self._getFlowerPlotPosition(slotIndex, int(x), int(y))
                plot = DistributedGardenPlotAI.DistributedGardenPlotAI(
                    self.air,
                    estateObj,
                    avId,
                    slotIndex,
                    plotIndex,
                    x,
                    y,
                    0,
                    heading)
                plot.generateWithRequired(estateZone)
                estateObj.registerGardenPlot(plot)
                objects.append(plot)
        estateObj.loadPersistedGardenObjects(estateZone, objects)

    def _getFlowerPlotPosition(self, slotIndex, boxIndex, flowerIndex):
        if (slotIndex < 0 or slotIndex >= len(GardenGlobals.estateBoxes) or
                boxIndex < 0 or boxIndex >= len(GardenGlobals.estateBoxes[slotIndex])):
            return (0.0, 0.0, 0.0)

        boxX, boxY, boxHeading, boxType = GardenGlobals.estateBoxes[slotIndex][boxIndex]
        slotOffsets = FLOWER_BOX_SLOT_OFFSETS.get(boxType, ((0.0, 0.0),))
        if flowerIndex < 0 or flowerIndex >= len(slotOffsets):
            flowerIndex = 0
        localX, localY = slotOffsets[flowerIndex]
        headingRadians = math.radians(boxHeading)
        worldX = localX * math.cos(headingRadians) - localY * math.sin(headingRadians)
        worldY = localX * math.sin(headingRadians) + localY * math.cos(headingRadians)
        return (boxX + worldX, boxY + worldY, boxHeading)

    def _getEstateToonIds(self, ownerId):
        estateOwnerId = self.av2estateOwner.get(ownerId, ownerId)
        estateObj = self.estate.get(estateOwnerId)
        if not estateObj:
            return [ownerId]
        return [avId for avId in estateObj.idList if avId]

    def _enableGardeningForEstateToons(self, ownerId):
        for avId in self._getEstateToonIds(ownerId):
            av = self.air.doId2do.get(avId)
            if av and hasattr(av, 'b_setGardenStarted'):
                av.b_setGardenStarted(1)
            if av and hasattr(av, 'b_setMaxBankMoney') and av.getMaxBankMoney() <= 0:
                av.b_setMaxBankMoney(STARTER_BANK_MONEY)
            if av and hasattr(av, 'b_setMaxClothes') and av.getMaxClothes() < STARTER_CLOSET_ITEMS:
                av.b_setMaxClothes(STARTER_CLOSET_ITEMS)

    def _refreshOwnerHouseId(self, ownerId):
        estateOwnerId = self.av2estateOwner.get(ownerId, ownerId)
        houseIdByAvId = self.owner2houseIdByAvId.get(estateOwnerId, {})
        for avId, houseId in list(houseIdByAvId.items()):
            av = self.air.doId2do.get(avId)
            if av and houseId and hasattr(av, 'b_setHouseId'):
                av.b_setHouseId(houseId)
        if not houseIdByAvId:
            houseIds = self.owner2houseIds.get(estateOwnerId)
            if houseIds:
                av = self.air.doId2do.get(ownerId)
                if av and hasattr(av, 'b_setHouseId'):
                    av.b_setHouseId(houseIds[0])
        houseIdsBySlot = self.owner2houseIdsBySlot.get(estateOwnerId)
        if houseIdsBySlot:
            self.sendUpdate('setAvHouseId', [ownerId, houseIdsBySlot])
        self._enableGardeningForEstateToons(estateOwnerId)

    def _getAvatarName(self, avId):
        av = self.air.doId2do.get(avId)
        if av and hasattr(av, 'getName'):
            return av.getName()
        return ''
