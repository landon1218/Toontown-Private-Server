from direct.directnotify import DirectNotifyGlobal
from panda3d.core import *
from panda3d.toontown import *
from direct.task import Task

from otp.ai.AIZoneData import AIZoneDataStore
from otp.ai.TimeManagerAI import TimeManagerAI
from otp.ai.BanManagerAI import BanManagerAI
from otp.distributed.OtpDoGlobals import *
from otp.friends.FriendManagerAI import FriendManagerAI
from toontown.ai.HolidayManagerAI import HolidayManagerAI
from toontown.ai.NewsManagerAI import NewsManagerAI
from toontown.ai.MultiplierEventManagerAI import MultiplierEventManagerAI
from toontown.ai.WelcomeValleyManagerAI import WelcomeValleyManagerAI
from toontown.building.DistributedTrophyMgrAI import DistributedTrophyMgrAI
from toontown.catalog.CatalogManagerAI import CatalogManagerAI
from toontown.coghq.CogSuitManagerAI import CogSuitManagerAI
from toontown.coghq.CountryClubManagerAI import CountryClubManagerAI
from toontown.coghq.FactoryManagerAI import FactoryManagerAI
from toontown.coghq.LawOfficeManagerAI import LawOfficeManagerAI
from toontown.coghq.MintManagerAI import MintManagerAI
from toontown.coghq.PromotionManagerAI import PromotionManagerAI
from toontown.distributed.ToontownDistrictAI import ToontownDistrictAI
from toontown.distributed.ToontownDistrictStatsAI import ToontownDistrictStatsAI
from toontown.distributed.ToontownInternalRepository import ToontownInternalRepository
from toontown.hood import ZoneUtil
from toontown.hood.BRHoodDataAI import BRHoodDataAI
from toontown.hood.BossbotHQDataAI import BossbotHQDataAI
from toontown.hood.CSHoodDataAI import CSHoodDataAI
from toontown.hood.CashbotHQDataAI import CashbotHQDataAI
from toontown.hood.DDHoodDataAI import DDHoodDataAI
from toontown.hood.DGHoodDataAI import DGHoodDataAI
from toontown.hood.DLHoodDataAI import DLHoodDataAI
from toontown.hood.GSHoodDataAI import GSHoodDataAI
from toontown.hood.GZHoodDataAI import GZHoodDataAI
from toontown.hood.LawbotHQDataAI import LawbotHQDataAI
from toontown.hood.MMHoodDataAI import MMHoodDataAI
from toontown.hood.OZHoodDataAI import OZHoodDataAI
from toontown.hood.TTHoodDataAI import TTHoodDataAI
from toontown.pets.PetManagerAI import PetManagerAI
from toontown.quest.QuestManagerAI import QuestManagerAI
from toontown.spectate.SpectateManagerAI import SpectateManagerAI
from toontown.racing import RaceGlobals
from toontown.fishing.DistributedFishingPondAI import DistributedFishingPondAI
from toontown.fishing.FishingEventManagerAI import FishingEventManagerAI
from toontown.fishing.FishManagerAI import FishManagerAI
from toontown.groupfinder.GroupFinderManagerAI import GroupFinderManagerAI
from toontown.racing.DistributedLeaderBoardAI import DistributedLeaderBoardAI
from toontown.racing.DistributedRacePadAI import DistributedRacePadAI
from toontown.racing.DistributedStartingBlockAI import DistributedStartingBlockAI
from toontown.racing.DistributedStartingBlockAI import DistributedViewingBlockAI
from toontown.racing.DistributedViewPadAI import DistributedViewPadAI
from toontown.racing.RaceManagerAI import RaceManagerAI
from toontown.uberdog.DistributedPartyManagerAI import DistributedPartyManagerAI
from toontown.safezone.SafeZoneManagerAI import SafeZoneManagerAI
from toontown.safezone.SnackCartManagerAI import SnackCartManagerAI
from toontown.estate.EstateManagerAI import EstateManagerAI
from toontown.safezone.DistributedFishingSpotAI import DistributedFishingSpotAI
from toontown.shtiker.CogPageManagerAI import CogPageManagerAI
from toontown.spellbook.ToontownMagicWordManagerAI import ToontownMagicWordManagerAI
from toontown.suit.SuitInvasionManagerAI import SuitInvasionManagerAI
from toontown.toon import NPCToons
from toontown.toon.PlaygroundServiceNpcPositionManagerAI import PlaygroundServiceNpcPositionManagerAI
from toontown.toonbase import ToontownGlobals
from toontown.tutorial.TutorialManagerAI import TutorialManagerAI
from toontown.uberdog.DistributedInGameNewsMgrAI import DistributedInGameNewsMgrAI
import os
import json
import time


class ToontownAIRepository(ToontownInternalRepository):
    notify = DirectNotifyGlobal.directNotify.newCategory('ToontownAIRepository')

    def __init__(self, baseChannel, serverId, districtName):
        ToontownInternalRepository.__init__(self, baseChannel, serverId, dcSuffix='AI')
        self.districtName = districtName
        self.doLiveUpdates = config.GetBool('want-live-updates', True)
        self.wantCogdominiums = config.GetBool('want-cogdominiums', True)
        self.useAllMinigames = config.GetBool('want-all-minigames', True)
        self.dataFolder = config.GetString('server-data-folder', '')
        if self.dataFolder:
            self.dataFolder = self.dataFolder + '/'
        self.districtId = None
        self.district = None
        self.districtStats = None
        self.lazyDistrictZones = config.GetBool('district-lazy-zones', True)
        self.districtSleepDelay = config.GetFloat('district-sleep-delay', 60.0)
        self.zonesCreated = False
        self.districtSleepTaskName = 'districtSleep'
        self.districtHealthTaskName = 'districtHealthReporter'
        self.districtHealthFile = None
        self.districtHealthWriteFailed = False
        self.districtHealthUpdating = False
        self.holidayManager = None
        self.zoneDataStore = None
        self.petMgr = None
        self.fishManager = None
        self.fishingEventManager = None
        self.multiplierEventManager = None
        self.snackCartManager = None
        self.playgroundServiceNpcPositionManager = None
        self.suitInvasionManager = None
        self.zoneAllocator = None
        self.zoneId2owner = {}
        self.questManager = None
        self.promotionMgr = None
        self.cogPageManager = None
        self.raceMgr = None
        self.countryClubMgr = None
        self.factoryMgr = None
        self.mintMgr = None
        self.lawMgr = None
        self.cogSuitMgr = None
        self.timeManager = None
        self.newsManager = None
        self.welcomeValleyManager = None
        self.inGameNewsMgr = None
        self.catalogManager = None
        self.trophyMgr = None
        self.safeZoneManager = None
        self.magicWordManager = None
        self.partyManager = None
        self.estateMgr = None
        self.friendManager = None
        self.botManager = None
        self.groupFinderManager = None
        self.spectateManager = None
        self.wantBots = config.GetBool('want-bots', False)
        self.zoneTable = {}
        self.dnaStoreMap = {}
        self.dnaDataMap = {}
        self.hoods = []
        self.buildingManagers = {}
        self.suitPlanners = {}

        self.banManager = None
        self.wantBan = config.GetBool('want-ban', True)

    def handleConnected(self):
        ToontownInternalRepository.handleConnected(self)

        # Generate our district...
        self.notify.info('Generating district...')
        self.districtId = self.allocateChannel()
        self.district = ToontownDistrictAI(self)
        self.district.setName(self.districtName)
        self.district.generateWithRequiredAndId(self.districtId, self.getGameDoId(), OTP_ZONE_ID_DISTRICTS)

        # Claim ownership of that district...
        self.notify.info('Declaring ownership...')
        self.district.setAI(self.ourChannel)

        # Setup necessary files and things.
        self.setupFiles()

        # Create our local objects.
        self.notify.info('Creating local objects...')
        self.createLocals()

        # Create our global objects.
        self.notify.info('Creating global objects...')
        self.createGlobals()

        if self.lazyDistrictZones:
            self.notify.info('District zones are sleeping until the first toon arrives.')
        else:
            self.wakeDistrict()

        # Make our district available, and we're done.
        self.district.b_setAvailable(True)
        self.startDistrictHealthReporter()

        # Start the Toon Bot service (AI players), if enabled.
        if self.wantBots:
            from toontown.bots.BotManagerAI import BotManagerAI
            self.botManager = BotManagerAI(self)
            self.botManager.start()

        # Initialize the Ban Manager
        if self.wantBan:
            self.banManager = BanManagerAI()

        # Start the optional Group Finder only after every required district
        # object exists and the district is visible to clients.
        self.groupFinderManager = GroupFinderManagerAI(self)
        self.groupFinderManager.start()

        # Opt-in (want-memory-probe); a district that does not ask for it pays
        # nothing.  Started last so its first sample sees a fully built shard.
        from toontown.ai.AIMemoryProbe import startMemoryProbe
        self.memoryProbe = startMemoryProbe(self)

        self.notify.info('Done.')

    def lostConnection(self):
        # Cleanup first to prevent "Unable to send datagram after connection is closed" warnings
        self.cleanupLostConnection()
        
        self.notify.warning('Lost connection to gameserver. Retrying...')
        retryInterval = config.GetFloat('air-reconnect-delay', 5.0)
        taskMgr.doMethodLater(retryInterval, self.connect, 'Reconnect delay',
                              extraArgs=[config.GetString('air-connect', '127.0.0.1:7199')])

    def cleanupLostConnection(self):
        """
        Cleanup operations performed when connection is lost to prevent
        errors from being sent after the connection is closed.
        
        This prevents "Unable to send datagram after connection is closed" warnings
        and server crashes by ensuring all network operations are halted
        before attempting reconnection.
        """
        # Clear any pending datagram operations
        if hasattr(self, 'netMessenger'):
            self.netMessenger.cleanup()

        # Clear callbacks to prevent them from being called after reconnect
        if hasattr(self, '_AstronInternalRepository__callbacks'):
            self._AstronInternalRepository__callbacks.clear()

        # Clear post-remove datagrams to prevent them from being sent after reconnect
        # This prevents duplicate cleanup operations
        self.clearPostRemove()

    def _isValidPlayerLocation(self, parentId, zoneId):
        if parentId == self.districtId and zoneId >= 1000:
            self.wakeDistrict()
        return ToontownInternalRepository._isValidPlayerLocation(self, parentId, zoneId)

    def createLocals(self):
        """
        Creates "local" (non-distributed) objects.
        """

        # Create our holiday manager...
        self.holidayManager = HolidayManagerAI(self)

        # Create our zone data store...
        self.zoneDataStore = AIZoneDataStore()

        # The Group Finder is started only after this district has generated
        # its globals and has been marked available.  Keeping it out of the
        # core local-object bootstrap prevents optional social systems from
        # interfering with district startup.

        # Create our pet manager...
        self.petMgr = PetManagerAI(self)

        # Create our suit invasion manager...
        self.suitInvasionManager = SuitInvasionManagerAI(self)

        # Create our zone allocator...
        self.zoneAllocator = UniqueIdAllocator(ToontownGlobals.DynamicZonesBegin, ToontownGlobals.DynamicZonesEnd)

        # Create our quest manager...
        self.questManager = QuestManagerAI(self)

        # Create our spectate manager...
        self.spectateManager = SpectateManagerAI(self)

        # Create our fishing manager...
        self.fishManager = FishManagerAI(self)

        # Create our fishing event manager...
        self.fishingEventManager = FishingEventManagerAI(self)

        # Create our persistent admin multiplier event manager...
        self.multiplierEventManager = MultiplierEventManagerAI(self)

        # Load and watch the shared street snack-cart placement file.  Live
        # distributed objects are created only while this district's zones are awake.
        self.snackCartManager = SnackCartManagerAI(self)
        self.snackCartManager.start()

        # Keep Mitts Malone and Rosie Hopscotch placement overrides shared by
        # all running districts.  Their distributed setSpot field remains the
        # single authoritative client placement path.
        self.playgroundServiceNpcPositionManager = PlaygroundServiceNpcPositionManagerAI(self)
        self.playgroundServiceNpcPositionManager.start()

        # Create our promotion manager...
        self.promotionMgr = PromotionManagerAI(self)

        # Create our Cog page manager...
        self.cogPageManager = CogPageManagerAI(self)

        # Create our race manager...
        self.raceMgr = RaceManagerAI(self)

        # Create our country club manager...
        self.countryClubMgr = CountryClubManagerAI(self)

        # Create our factory manager...
        self.factoryMgr = FactoryManagerAI(self)

        # Create our mint manager...
        self.mintMgr = MintManagerAI(self)

        # Create our law office manager...
        self.lawMgr = LawOfficeManagerAI(self)

        # Create our Cog suit manager...
        self.cogSuitMgr = CogSuitManagerAI(self)

    def createGlobals(self):
        """
        Creates "global" (distributed) objects.
        """

        # Generate our district stats...
        # The stats object must live under the game root: the client's shard
        # page opens interest on (OTP_DO_ID_TOONTOWN, OTP_ZONE_ID_DISTRICTS_STATS)
        # (see ToontownDistrictStats.refresh), so parenting these stats to the
        # district object made them invisible and every population read 0.
        self.districtStats = ToontownDistrictStatsAI(self)
        self.districtStats.settoontownDistrictId(self.districtId)
        self.districtStats.generateWithRequiredAndId(self.allocateChannel(), self.getGameDoId(),
                                                     OTP_ZONE_ID_DISTRICTS_STATS)

        # Generate our time manager...
        self.timeManager = TimeManagerAI(self)
        self.timeManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our news manager...
        self.newsManager = NewsManagerAI(self)
        self.newsManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Start the shared calendar-driven fishing event schedule.
        self.fishingEventManager.start()
        self.multiplierEventManager.start()

        # Generate our Welcome Valley manager...
        self.welcomeValleyManager = WelcomeValleyManagerAI(self)
        self.welcomeValleyManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our in-game news manager...
        self.inGameNewsMgr = DistributedInGameNewsMgrAI(self)
        self.inGameNewsMgr.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our catalog manager...
        self.catalogManager = CatalogManagerAI(self)
        self.catalogManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our trophy manager...
        self.trophyMgr = DistributedTrophyMgrAI(self)
        self.trophyMgr.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our safezone manager...
        self.safeZoneManager = SafeZoneManagerAI(self)
        self.safeZoneManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our magic word manager...
        self.magicWordManager = ToontownMagicWordManagerAI(self)
        self.magicWordManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our Tutorial manager...
        self.tutorialManager = TutorialManagerAI(self)
        self.tutorialManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our estate manager...
        self.estateMgr = EstateManagerAI(self)
        self.estateMgr.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our party manager...
        self.partyManager = DistributedPartyManagerAI(self)
        self.partyManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

        # Generate our friend manager...
        self.friendManager = FriendManagerAI(self)
        self.friendManager.generateWithRequired(OTP_ZONE_ID_MANAGEMENT)

    def generateHood(self, hoodConstructor, zoneId):
        # Bossbot HQ doesn't use DNA, so we skip over that.
        if zoneId != ToontownGlobals.BossbotHQ:
            self.dnaStoreMap[zoneId] = DNAStorage()
            self.dnaDataMap[zoneId] = loadDNAFileAI(self.dnaStoreMap[zoneId], self.genDNAFileName(zoneId))
            if zoneId in ToontownGlobals.HoodHierarchy:
                for streetId in ToontownGlobals.HoodHierarchy[zoneId]:
                    self.dnaStoreMap[streetId] = DNAStorage()
                    self.dnaDataMap[streetId] = loadDNAFileAI(self.dnaStoreMap[streetId], self.genDNAFileName(streetId))

        hood = hoodConstructor(self, zoneId)
        hood.startup()
        self.hoods.append(hood)

    def createZones(self):
        if self.zonesCreated:
            return
        self.zonesCreated = True

        # First, generate our zone2NpcDict...
        NPCToons.generateZone2NpcDict()

        # Donald's Dock
        self.zoneTable[ToontownGlobals.DonaldsDock] = (
            (ToontownGlobals.DonaldsDock, 1, 0), (ToontownGlobals.BarnacleBoulevard, 1, 1),
            (ToontownGlobals.SeaweedStreet, 1, 1), (ToontownGlobals.LighthouseLane, 1, 1)
        )
        self.generateHood(DDHoodDataAI, ToontownGlobals.DonaldsDock)

        # Toontown Central
        self.zoneTable[ToontownGlobals.ToontownCentral] = (
            (ToontownGlobals.ToontownCentral, 1, 0), (ToontownGlobals.SillyStreet, 1, 1),
            (ToontownGlobals.LoopyLane, 1, 1), (ToontownGlobals.PunchlinePlace, 1, 1)
        )
        self.generateHood(TTHoodDataAI, ToontownGlobals.ToontownCentral)

        # The Brrrgh
        self.zoneTable[ToontownGlobals.TheBrrrgh] = (
            (ToontownGlobals.TheBrrrgh, 1, 0), (ToontownGlobals.WalrusWay, 1, 1),
            (ToontownGlobals.SleetStreet, 1, 1), (ToontownGlobals.PolarPlace, 1, 1)
        )
        self.generateHood(BRHoodDataAI, ToontownGlobals.TheBrrrgh)

        # Minnie's Melodyland
        self.zoneTable[ToontownGlobals.MinniesMelodyland] = (
            (ToontownGlobals.MinniesMelodyland, 1, 0), (ToontownGlobals.AltoAvenue, 1, 1),
            (ToontownGlobals.BaritoneBoulevard, 1, 1), (ToontownGlobals.TenorTerrace, 1, 1)
        )
        self.generateHood(MMHoodDataAI, ToontownGlobals.MinniesMelodyland)

        # Daisy Gardens
        self.zoneTable[ToontownGlobals.DaisyGardens] = (
            (ToontownGlobals.DaisyGardens, 1, 0), (ToontownGlobals.ElmStreet, 1, 1),
            (ToontownGlobals.MapleStreet, 1, 1), (ToontownGlobals.OakStreet, 1, 1)
        )
        self.generateHood(DGHoodDataAI, ToontownGlobals.DaisyGardens)

        # Chip 'n Dale's Acorn Acres
        self.zoneTable[ToontownGlobals.OutdoorZone] = (
            (ToontownGlobals.OutdoorZone, 1, 0),
        )
        self.generateHood(OZHoodDataAI, ToontownGlobals.OutdoorZone)

        # Goofy Speedway
        self.zoneTable[ToontownGlobals.GoofySpeedway] = (
            (ToontownGlobals.GoofySpeedway, 1, 0),
        )
        self.generateHood(GSHoodDataAI, ToontownGlobals.GoofySpeedway)

        # Donald's Dreamland
        self.zoneTable[ToontownGlobals.DonaldsDreamland] = (
            (ToontownGlobals.DonaldsDreamland, 1, 0), (ToontownGlobals.LullabyLane, 1, 1),
            (ToontownGlobals.PajamaPlace, 1, 1)
        )
        self.generateHood(DLHoodDataAI, ToontownGlobals.DonaldsDreamland)

        # Bossbot HQ
        self.zoneTable[ToontownGlobals.BossbotHQ] = (
            (ToontownGlobals.BossbotHQ, 0, 0),
        )
        self.generateHood(BossbotHQDataAI, ToontownGlobals.BossbotHQ)

        # Sellbot HQ
        self.zoneTable[ToontownGlobals.SellbotHQ] = (
            (ToontownGlobals.SellbotHQ, 0, 1), (ToontownGlobals.SellbotFactoryExt, 0, 1)
        )
        self.generateHood(CSHoodDataAI, ToontownGlobals.SellbotHQ)

        # Cashbot HQ
        self.zoneTable[ToontownGlobals.CashbotHQ] = (
            (ToontownGlobals.CashbotHQ, 0, 1),
        )
        self.generateHood(CashbotHQDataAI, ToontownGlobals.CashbotHQ)

        # Lawbot HQ
        self.zoneTable[ToontownGlobals.LawbotHQ] = (
            (ToontownGlobals.LawbotHQ, 0, 1),
        )
        self.generateHood(LawbotHQDataAI, ToontownGlobals.LawbotHQ)

        # Chip 'n Dale's MiniGolf
        self.zoneTable[ToontownGlobals.GolfZone] = (
            (ToontownGlobals.GolfZone, 1, 0),
        )
        self.generateHood(GZHoodDataAI, ToontownGlobals.GolfZone)

        # Welcome Valley zones
        self.welcomeValleyManager.createWelcomeValleyZones()

        # Assign the initial suit buildings.
        for suitPlanner in list(self.suitPlanners.values()):
            suitPlanner.assignInitialSuitBuildings()

    def wakeDistrict(self):
        taskMgr.remove(self.districtSleepTaskName)
        if not self.zonesCreated:
            self.notify.info('Waking district %s...' % self.districtName)
            self.createZones()
            if self.snackCartManager:
                self.snackCartManager.activate()

    def scheduleDistrictSleep(self):
        if not self.lazyDistrictZones or not self.zonesCreated:
            return
        if self.districtStats.getAvatarCount() > 0:
            return
        taskMgr.remove(self.districtSleepTaskName)
        taskMgr.doMethodLater(self.districtSleepDelay, self.__districtSleepTask, self.districtSleepTaskName)

    def __districtSleepTask(self, task):
        if self.districtStats.getAvatarCount() == 0:
            self.sleepDistrict()
        return Task.done

    def sleepDistrict(self):
        if not self.zonesCreated:
            return
        self.notify.info('Putting district %s to sleep.' % self.districtName)
        if self.snackCartManager:
            self.snackCartManager.deactivate()
        for hood in reversed(self.hoods[:]):
            hood.shutdown()

        self.hoods = []
        self.buildingManagers = {}
        self.suitPlanners = {}
        self.zoneTable = {}
        self.dnaStoreMap = {}
        self.dnaDataMap = {}
        self.zonesCreated = False

    def genDNAFileName(self, zoneId):
        canonicalZoneId = ZoneUtil.getCanonicalZoneId(zoneId)
        canonicalHoodId = ZoneUtil.getCanonicalHoodId(canonicalZoneId)
        hood = ToontownGlobals.dnaMap[canonicalHoodId]
        if canonicalHoodId == canonicalZoneId:
            canonicalZoneId = 'sz'
            phase = ToontownGlobals.phaseMap[canonicalHoodId]
        else:
            phase = ToontownGlobals.streetPhaseMap[canonicalHoodId]

        if 'outdoor_zone' in hood or 'golf_zone' in hood:
            phase = '6'

        return 'phase_%s/dna/%s_%s.dna' % (phase, hood, canonicalZoneId)

    def lookupDNAFileName(self, dnaFileName):
        searchPath = DSearchPath()
        searchPath.appendDirectory(Filename('resources/phase_3.5/dna'))
        searchPath.appendDirectory(Filename('resources/phase_4/dna'))
        searchPath.appendDirectory(Filename('resources/phase_5/dna'))
        searchPath.appendDirectory(Filename('resources/phase_5.5/dna'))
        searchPath.appendDirectory(Filename('resources/phase_6/dna'))
        searchPath.appendDirectory(Filename('resources/phase_8/dna'))
        searchPath.appendDirectory(Filename('resources/phase_9/dna'))
        searchPath.appendDirectory(Filename('resources/phase_10/dna'))
        searchPath.appendDirectory(Filename('resources/phase_11/dna'))
        searchPath.appendDirectory(Filename('resources/phase_12/dna'))
        searchPath.appendDirectory(Filename('resources/phase_13/dna'))
        filename = Filename(dnaFileName)
        found = vfs.resolveFilename(filename, searchPath)
        if not found:
            self.notify.warning('lookupDNAFileName - %s not found on:' % dnaFileName)
            print(searchPath)
        else:
            return filename.getFullpath()

    def loadDNAFileAI(self, dnaStore, dnaFileName):
        return loadDNAFileAI(dnaStore, dnaFileName)

    def findFishingPonds(self, dnaData, zoneId, area):
        fishingPonds, fishingPondGroups = [], []

        if "fishing_pond" in dnaData.getName():
            fishingPondGroups.append(dnaData)
            pond = DistributedFishingPondAI(self)
            pond.setArea(area)
            pond.generateWithRequired(zoneId)
            pond.createTargets(zoneId)
            fishingPonds.append(pond)
        else:
            if isinstance(dnaData, DNAVisGroup):
                name = dnaData.getName()
                visId = int(name.split(":", 1)[0]) % 1000
                zoneId = ZoneUtil.getHoodId(zoneId) + visId

            for i in range(dnaData.getNumChildren()):
                foundFishingPonds, foundFishingPondGroups = self.findFishingPonds(dnaData.at(i), zoneId, area)
                fishingPonds.extend(foundFishingPonds)
                fishingPondGroups.extend(foundFishingPondGroups)

        return fishingPonds, fishingPondGroups

    def findFishingSpots(self, dnaData, pond):
        fishingSpots = []

        name = dnaData.getName()
        normalizedName = name.lower().replace('-', '_')
        if 'fishing_spot' in normalizedName or 'fishingspot' in normalizedName:
            x, y, z = dnaData.getPos()
            h, p, r = dnaData.getHpr()
            fishingSpot = DistributedFishingSpotAI(self, pond, x, y, z, h, p, r, len(fishingSpots))
            fishingSpot.generateWithRequired(pond.zoneId)
            pond.addFishingSpot(fishingSpot)
            fishingSpots.append(fishingSpot)

        for i in range(dnaData.getNumChildren()):
            foundFishingSpots = self.findFishingSpots(dnaData.at(i), pond)
            fishingSpots.extend(foundFishingSpots)

        return fishingSpots

    def findPartyHats(self, dnaData, zoneId):
        return []  # TODO

    def findRacingPads(self, dnaData, zoneId, area, type='racing_pad', overrideDNAZone=False):
        kartPads, kartPadGroups = [], []
        if type in dnaData.getName():
            if type == 'racing_pad':
                nameSplit = dnaData.getName().split('_')
                racePad = DistributedRacePadAI(self)
                racePad.setArea(area)
                racePad.index = int(nameSplit[2])
                racePad.genre = nameSplit[3]
                trackInfo = RaceGlobals.getNextRaceInfo(-1, racePad.genre, racePad.index)
                racePad.setTrackInfo([trackInfo[0], trackInfo[1]])
                racePad.laps = trackInfo[2]
                racePad.generateWithRequired(zoneId)
                kartPads.append(racePad)
                kartPadGroups.append(dnaData)
            elif type == 'viewing_pad':
                viewPad = DistributedViewPadAI(self)
                viewPad.setArea(area)
                viewPad.generateWithRequired(zoneId)
                kartPads.append(viewPad)
                kartPadGroups.append(dnaData)

        for i in range(dnaData.getNumChildren()):
            foundKartPads, foundKartPadGroups = self.findRacingPads(dnaData.at(i), zoneId, area, type, overrideDNAZone)
            kartPads.extend(foundKartPads)
            kartPadGroups.extend(foundKartPadGroups)

        return kartPads, kartPadGroups

    def findStartingBlocks(self, dnaData, kartPad):
        startingBlocks = []
        for i in range(dnaData.getNumChildren()):
            groupName = dnaData.getName()
            block = dnaData.at(i)
            blockName = block.getName()
            if 'starting_block' in blockName:
                cls = DistributedStartingBlockAI if 'racing_pad' in groupName else DistributedViewingBlockAI
                x, y, z = block.getPos()
                h, p, r = block.getHpr()
                padLocationId = int(blockName[-1])
                startingBlock = cls(self, kartPad, x, y, z, h, p, r, padLocationId)
                startingBlock.generateWithRequired(kartPad.zoneId)
                startingBlocks.append(startingBlock)

        return startingBlocks

    def findLeaderBoards(self, dnaData, zoneId):
        leaderBoards = []
        if 'leaderBoard' in dnaData.getName():
            x, y, z = dnaData.getPos()
            h, p, r = dnaData.getHpr()
            leaderBoard = DistributedLeaderBoardAI(self, dnaData.getName(), x, y, z, h, p, r)
            leaderBoard.generateWithRequired(zoneId)
            leaderBoards.append(leaderBoard)

        for i in range(dnaData.getNumChildren()):
            foundLeaderBoards = self.findLeaderBoards(dnaData.at(i), zoneId)
            leaderBoards.extend(foundLeaderBoards)

        return leaderBoards

    def getTrackClsends(self):
        return False

    def getAvatarExitEvent(self, avId):
        return 'distObjDelete-%d' % avId

    def getAvatarDisconnectReason(self, avId):
        return self.timeManager.avId2disconnectcode.get(avId, ToontownGlobals.DisconnectUnknown)

    def getZoneDataStore(self):
        return self.zoneDataStore

    def _countLivePlayerAvatars(self):
        count = 0
        for obj in list(getattr(self, 'doId2do', {}).values()):
            try:
                isPlayerControlled = getattr(obj, 'isPlayerControlled', None)
                if isPlayerControlled and isPlayerControlled():
                    count += 1
            except Exception:
                pass
        return count

    def _setDistrictAvatarCount(self, avatarCount, writeHealth=True):
        if not self.districtStats:
            return
        avatarCount = max(0, int(avatarCount))
        if self.districtStats.getAvatarCount() != avatarCount:
            self.districtStats.avatarCount = avatarCount
            self.districtStats.d_setAvatarCount(avatarCount)
            if writeHealth and not self.districtHealthUpdating:
                self.updateDistrictHealthFile()

    def syncDistrictPopulationFromObjects(self, writeHealth=True):
        if not self.districtStats:
            return
        self._setDistrictAvatarCount(self._countLivePlayerAvatars(), writeHealth=writeHealth)

    def incrementPopulation(self):
        self.wakeDistrict()
        if not self.districtStats:
            return
        liveCount = self._countLivePlayerAvatars()
        nextCount = max(self.districtStats.getAvatarCount() + 1, liveCount)
        self._setDistrictAvatarCount(nextCount)

    def decrementPopulation(self):
        if not self.districtStats:
            return
        liveCount = self._countLivePlayerAvatars()
        nextCount = min(max(0, self.districtStats.getAvatarCount() - 1), liveCount)
        self._setDistrictAvatarCount(nextCount)
        self.scheduleDistrictSleep()

    def allocateZone(self, owner=None):
        zoneId = self.zoneAllocator.allocate()
        if owner:
            self.zoneId2owner[zoneId] = owner

        return zoneId

    def deallocateZone(self, zone):
        if self.zoneId2owner.get(zone):
            del self.zoneId2owner[zone]

        self.zoneAllocator.free(zone)

    def trueUniqueName(self, idString):
        return self.uniqueName(idString)

    def setupFiles(self):
        if self.dataFolder and not os.path.exists(self.dataFolder):
            os.mkdir(self.dataFolder)

    def _getDistrictHealthPath(self):
        folder = os.path.join('logs', 'district_status')
        if not os.path.exists(folder):
            try:
                os.makedirs(folder)
            except OSError:
                if not os.path.exists(folder):
                    raise
        safeName = ''.join((c if c.isalnum() or c in '._-' else '_') for c in self.districtName)
        if not safeName:
            safeName = 'district'
        return os.path.join(folder, safeName + '.json')

    def startDistrictHealthReporter(self):
        if not config.GetBool('write-district-health-files', True):
            return
        self.updateDistrictHealthFile()
        taskMgr.remove(self.districtHealthTaskName)
        taskMgr.doMethodLater(5.0, self.__districtHealthTask, self.districtHealthTaskName)

    def __districtHealthTask(self, task):
        self.updateDistrictHealthFile()
        return Task.again

    def updateDistrictHealthFile(self):
        if not config.GetBool('write-district-health-files', True):
            return
        if not self.districtHealthUpdating:
            self.syncDistrictPopulationFromObjects(writeHealth=False)
        self.districtHealthUpdating = True
        try:
            if not self.districtHealthFile:
                self.districtHealthFile = self._getDistrictHealthPath()
            stats = self.districtStats
            invasionStatus = (0, '', 0, 0)
            avatarCount = 0
            newAvatarCount = 0
            if stats:
                avatarCount = stats.getAvatarCount()
                newAvatarCount = stats.getNewAvatarCount()
                invasionStatus = stats.getInvasionStatus()
            payload = {
                'districtName': self.districtName,
                'districtId': self.districtId or 0,
                'baseChannel': self.ourChannel,
                'avatarCount': int(avatarCount),
                'newAvatarCount': int(newAvatarCount),
                'invasionStatus': list(invasionStatus),
                'zonesAwake': bool(self.zonesCreated),
                'available': True,
                'pid': os.getpid(),
                'epoch': int(time.time()),
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S')
            }
            tmpPath = self.districtHealthFile + '.tmp'
            with open(tmpPath, 'w') as f:
                json.dump(payload, f, sort_keys=True)
            try:
                os.replace(tmpPath, self.districtHealthFile)
            except AttributeError:
                if os.path.exists(self.districtHealthFile):
                    os.remove(self.districtHealthFile)
                os.rename(tmpPath, self.districtHealthFile)
            self.districtHealthWriteFailed = False
        except Exception as e:
            if not self.districtHealthWriteFailed:
                self.notify.warning('Could not write district health file: %s' % e)
                self.districtHealthWriteFailed = True
        finally:
            self.districtHealthUpdating = False
