from direct.directnotify import DirectNotifyGlobal
from direct.task import Task

import json
import os
import random
import time

from toontown.battle import SuitBattleGlobals
from toontown.suit import SuitDNA
from toontown.suit import SuitTimings
from toontown.toonbase import ToontownGlobals


class SuitInvasionManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('SuitInvasionManagerAI')

    AdminInvasionOrderFile = os.path.join('config', 'admin_invasion_orders.json')
    AdminInvasionOrderTaskName = 'suit-invasion-admin-order-task'
    AutomaticInvasionRegistryFile = os.path.join('config', 'automatic_invasion_registry.json')
    AutomaticInvasionRegistryLock = os.path.join('config', 'automatic_invasion_registry.lock')

    # Annual/event holiday ids are converted into real invasion starts here.
    # The NewsManagerAI calendar owns WHEN a holiday is active; this manager owns
    # WHAT Cog that holiday invasion should spawn and how the active count behaves.
    HolidayInvasionInfo = {
        ToontownGlobals.SKELECOG_INVASION: ('cc', 1, 1000),
        ToontownGlobals.MR_HOLLYWOOD_INVASION: ('mh', 0, 1000),
        ToontownGlobals.BOSSCOG_INVASION: ('tbc', 0, 1000),
        ToontownGlobals.MARCH_INVASION: ('le', 0, 1000),
        ToontownGlobals.DECEMBER_INVASION: ('nc', 0, 1000),
        ToontownGlobals.SELLBOT_SURPRISE_1: ('cc', 0, 1000),
        ToontownGlobals.SELLBOT_SURPRISE_2: ('tm', 0, 1000),
        ToontownGlobals.SELLBOT_SURPRISE_3: ('ms', 0, 1000),
        ToontownGlobals.SELLBOT_SURPRISE_4: ('mh', 0, 1000),
        ToontownGlobals.CASHBOT_CONUNDRUM_1: ('bc', 0, 1000),
        ToontownGlobals.CASHBOT_CONUNDRUM_2: ('mb', 0, 1000),
        ToontownGlobals.CASHBOT_CONUNDRUM_3: ('ls', 0, 1000),
        ToontownGlobals.CASHBOT_CONUNDRUM_4: ('rb', 0, 1000),
        ToontownGlobals.LAWBOT_GAMBIT_1: ('dt', 0, 1000),
        ToontownGlobals.LAWBOT_GAMBIT_2: ('ac', 0, 1000),
        ToontownGlobals.LAWBOT_GAMBIT_3: ('le', 0, 1000),
        ToontownGlobals.LAWBOT_GAMBIT_4: ('bw', 0, 1000),
        ToontownGlobals.TROUBLE_BOSSBOTS_1: ('f', 0, 1000),
        ToontownGlobals.TROUBLE_BOSSBOTS_2: ('ym', 0, 1000),
        ToontownGlobals.TROUBLE_BOSSBOTS_3: ('cr', 0, 1000),
        ToontownGlobals.TROUBLE_BOSSBOTS_4: ('tbc', 0, 1000),
        ToontownGlobals.DOUBLE_TALKER_INVASION: ('dt', 0, 1000),
        ToontownGlobals.DOWNSIZER_INVASION: ('ds', 0, 1000),
        ToontownGlobals.YES_MAN_INVASION: ('ym', 0, 1000),
        ToontownGlobals.TIGHTWAD_INVASION: ('tw', 0, 1000),
        ToontownGlobals.TELEMARKETER_INVASION: ('tm', 0, 1000),
        ToontownGlobals.HEADHUNTER_INVASION: ('hh', 0, 1000),
        ToontownGlobals.SPINDOCTOR_INVASION: ('sd', 0, 1000),
        ToontownGlobals.MONEYBAGS_INVASION: ('mb', 0, 1000),
        ToontownGlobals.TWOFACES_INVASION: ('tf', 0, 1000),
        ToontownGlobals.MINGLER_INVASION: ('m', 0, 1000),
        ToontownGlobals.LOANSHARK_INVASION: ('ls', 0, 1000),
        ToontownGlobals.CORPORATE_RAIDER_INVASION: ('cr', 0, 1000),
        ToontownGlobals.ROBBER_BARON_INVASION: ('rb', 0, 1000),
        ToontownGlobals.LEGAL_EAGLE_INVASION: ('le', 0, 1000),
        ToontownGlobals.BIG_WIG_INVASION: ('bw', 0, 1000),
        ToontownGlobals.BIG_CHEESE_INVASION: ('tbc', 0, 1000),
        ToontownGlobals.DOWN_SIZER_INVASION: ('ds', 0, 1000),
        ToontownGlobals.MOVER_AND_SHAKER_INVASION: ('ms', 0, 1000),
        ToontownGlobals.DOUBLETALKER_INVASION: ('dt', 0, 1000),
        ToontownGlobals.PENNY_PINCHER_INVASION: ('pp', 0, 1000),
        ToontownGlobals.NAME_DROPPER_INVASION: ('nd', 0, 1000),
        ToontownGlobals.AMBULANCE_CHASER_INVASION: ('ac', 0, 1000),
        ToontownGlobals.MICROMANAGER_INVASION: ('mm', 0, 1000),
        ToontownGlobals.NUMBER_CRUNCHER_INVASION: ('nc', 0, 1000),
        ToontownGlobals.SELLBOT_INVASION: ('ms', 0, 1000),
        ToontownGlobals.SELLBOT_INVASION_MOVER_AND_SHAKER: ('ms', 0, 1000),
        ToontownGlobals.IDES_OF_MARCH: ('le', 0, 1000),
        ToontownGlobals.TAX_DAY_INVASION: ('bc', 0, 1000),
        ToontownGlobals.PRE_JULY_4_DOWNSIZER_INVASION: ('ds', 0, 1000),
        ToontownGlobals.PRE_JULY_4_BIGWIG_INVASION: ('bw', 0, 1000),
    }

    RandomInvasionCogs = (
        'f', 'p', 'ym', 'mm', 'ds', 'hh', 'cr', 'tbc',
        'cc', 'tm', 'nd', 'gh', 'ms', 'tf', 'm', 'mh',
        'sc', 'pp', 'tw', 'bc', 'nc', 'mb', 'ls', 'rb',
        'bf', 'b', 'dt', 'ac', 'bs', 'sd', 'le', 'bw')

    def __init__(self, air):
        self.air = air
        self.invadingCog = None
        self.invadingSkeleton = 0
        self.invading = 0
        self.numCogs = 0
        self.totalCogs = 0
        self.invasionStartTime = 0
        self.invasionSource = None
        self.activeEventHolidayId = None
        self.activeHolidayIds = set()
        self.nextUpdateRemaining = 0
        self.randomTaskName = 'suit-invasion-random-task'
        self.endTaskName = 'suit-invasion-end-task'
        self.bulletinTaskName = 'suit-invasion-bulletin-task'
        self.streetRepopulateTaskName = 'suit-invasion-street-repopulate-task'
        self.automaticInvasionHeartbeatTaskName = 'suit-invasion-registry-heartbeat-task'
        self.automaticInvasionToken = '%s-%s-%s' % (
            getattr(self.air, 'districtId', 0), int(time.time() * 1000), random.randint(1000, 9999))
        self.automaticInvasionSlotHeld = False
        self.lastAutomaticInvasionBlockReason = None
        self.adminInvasionHandledOrders = set()
        self._rememberExistingAdminInvasionOrders()
        self._scheduleAdminInvasionOrderPoll()
        self.scheduleNextRandomInvasion(initial=True)

    def delete(self):
        if self.automaticInvasionSlotHeld:
            self._releaseAutomaticInvasionSlot()
        self._removeTasks()

    def _removeTasks(self):
        taskMgr.remove(self.randomTaskName)
        taskMgr.remove(self.endTaskName)
        taskMgr.remove(self.bulletinTaskName)
        taskMgr.remove(self.streetRepopulateTaskName)
        taskMgr.remove(self.automaticInvasionHeartbeatTaskName)
        taskMgr.remove(self.AdminInvasionOrderTaskName)

    def _getConfigBool(self, name, default):
        try:
            return simbase.config.GetBool(name, default)
        except Exception:
            try:
                return config.GetBool(name, default)
            except Exception:
                return default

    def _getConfigFloat(self, name, default):
        try:
            return simbase.config.GetFloat(name, default)
        except Exception:
            try:
                return config.GetFloat(name, default)
            except Exception:
                return default

    def _getConfigInt(self, name, default):
        try:
            return simbase.config.GetInt(name, default)
        except Exception:
            try:
                return config.GetInt(name, default)
            except Exception:
                return default

    def _isAutomaticInvasionSource(self, source):
        # Cog Summons are explicitly marked as player invasions and are the one
        # invasion source allowed to exceed the shared automatic-invasion cap.
        return source != 'player'

    def _ensureAutomaticInvasionRegistryDirectory(self):
        directory = os.path.dirname(self.AutomaticInvasionRegistryFile)
        if directory and not os.path.exists(directory):
            try:
                os.makedirs(directory)
            except Exception:
                pass

    def _acquireAutomaticInvasionRegistryLock(self):
        self._ensureAutomaticInvasionRegistryDirectory()
        staleLockSeconds = max(2.0, self._getConfigFloat('automatic-cog-invasion-lock-stale-seconds', 10.0))

        # This runs on Panda's single AI task thread.  The old implementation
        # retried twenty times with time.sleep(0.05), freezing every player in
        # the district for up to a full second whenever another district held
        # the shared registry lock.  Make the attempt non-blocking; heartbeat
        # and random-invasion tasks already retry naturally on their next run.
        try:
            os.mkdir(self.AutomaticInvasionRegistryLock)
            return True
        except Exception:
            pass

        try:
            isStale = (time.time() -
                       os.path.getmtime(self.AutomaticInvasionRegistryLock) >
                       staleLockSeconds)
        except Exception:
            isStale = False
        if not isStale:
            return False

        try:
            os.rmdir(self.AutomaticInvasionRegistryLock)
        except Exception:
            return False
        try:
            os.mkdir(self.AutomaticInvasionRegistryLock)
            return True
        except Exception:
            return False

    def _releaseAutomaticInvasionRegistryLock(self):
        try:
            os.rmdir(self.AutomaticInvasionRegistryLock)
        except Exception:
            pass

    def _readAutomaticInvasionRegistry(self):
        if not os.path.exists(self.AutomaticInvasionRegistryFile):
            return {'active': {}, 'lastRandomStart': 0}
        try:
            with open(self.AutomaticInvasionRegistryFile, 'r') as registryFile:
                data = json.load(registryFile)
        except Exception:
            self.notify.warning('Could not read the automatic invasion registry; blocking a new automatic invasion for safety.')
            return None
        if not isinstance(data, dict):
            return None
        if not isinstance(data.get('active'), dict):
            data['active'] = {}
        try:
            data['lastRandomStart'] = float(data.get('lastRandomStart', 0))
        except Exception:
            data['lastRandomStart'] = 0
        return data

    def _writeAutomaticInvasionRegistry(self, data):
        self._ensureAutomaticInvasionRegistryDirectory()
        tempPath = self.AutomaticInvasionRegistryFile + '.tmp.%s' % self.automaticInvasionToken
        try:
            with open(tempPath, 'w') as registryFile:
                json.dump(data, registryFile, indent=2, sort_keys=True)
            # os.replace is atomic on the supported Python 3 runtime, so the
            # registry is never briefly missing while districts are running.
            os.replace(tempPath, self.AutomaticInvasionRegistryFile)
            return True
        except Exception:
            self.notify.warning('Could not write the automatic invasion registry.')
            try:
                if os.path.exists(tempPath):
                    os.remove(tempPath)
            except Exception:
                pass
            return False

    def _cleanAutomaticInvasionRegistry(self, data, now):
        staleSeconds = max(60.0, self._getConfigFloat('automatic-cog-invasion-registry-stale-seconds', 180.0))
        active = data.get('active', {})
        for districtId, entry in list(active.items()):
            try:
                heartbeat = float(entry.get('heartbeat', entry.get('started', 0)))
            except Exception:
                heartbeat = 0
            if not heartbeat or now - heartbeat > staleSeconds:
                del active[districtId]
        data['active'] = active

    def _reserveAutomaticInvasionSlot(self, source, cogType):
        self.lastAutomaticInvasionBlockReason = None
        if not self._acquireAutomaticInvasionRegistryLock():
            self.lastAutomaticInvasionBlockReason = 'the shared invasion registry is busy'
            return False
        try:
            data = self._readAutomaticInvasionRegistry()
            if data is None:
                self.lastAutomaticInvasionBlockReason = 'the shared invasion registry could not be read'
                return False
            now = time.time()
            self._cleanAutomaticInvasionRegistry(data, now)
            active = data['active']
            districtKey = str(getattr(self.air, 'districtId', 0))

            # A restarting district replaces its own stale record rather than
            # consuming a second slot for the same district id.
            active.pop(districtKey, None)
            maxActive = max(0, self._getConfigInt('automatic-cog-invasion-max-active', 2))
            if len(active) >= maxActive:
                self.lastAutomaticInvasionBlockReason = 'the global automatic invasion cap of %s is already active' % maxActive
                return False

            # Random invasions are also spaced globally so five districts do
            # not all begin one shortly after startup. Holiday/admin invasions
            # still obey the two-district cap, but are not delayed by this timer.
            if source == 'random':
                spacing = max(0.0, self._getConfigFloat(
                    'random-cog-invasion-global-min-spacing-minutes', 20.0)) * 60.0
                lastRandomStart = float(data.get('lastRandomStart', 0))
                remaining = spacing - (now - lastRandomStart)
                if lastRandomStart and remaining > 0:
                    self.lastAutomaticInvasionBlockReason = 'another random invasion began too recently (%s minutes remain)' % max(1, int(remaining / 60.0 + 0.999))
                    return False

            active[districtKey] = {
                'token': self.automaticInvasionToken,
                'districtId': int(getattr(self.air, 'districtId', 0)),
                'source': source,
                'cogType': cogType,
                'started': now,
                'heartbeat': now
            }
            if source == 'random':
                data['lastRandomStart'] = now
            if not self._writeAutomaticInvasionRegistry(data):
                self.lastAutomaticInvasionBlockReason = 'the shared invasion registry could not be updated'
                return False
            self.automaticInvasionSlotHeld = True
            self._scheduleAutomaticInvasionHeartbeat()
            return True
        finally:
            self._releaseAutomaticInvasionRegistryLock()

    def _releaseAutomaticInvasionSlot(self):
        taskMgr.remove(self.automaticInvasionHeartbeatTaskName)
        if not self._acquireAutomaticInvasionRegistryLock():
            self.notify.warning('Could not immediately release the automatic invasion registry slot; it will expire automatically.')
            self.automaticInvasionSlotHeld = False
            return False
        try:
            data = self._readAutomaticInvasionRegistry()
            if data is None:
                self.automaticInvasionSlotHeld = False
                return False
            now = time.time()
            self._cleanAutomaticInvasionRegistry(data, now)
            districtKey = str(getattr(self.air, 'districtId', 0))
            entry = data['active'].get(districtKey)
            if entry and entry.get('token') == self.automaticInvasionToken:
                del data['active'][districtKey]
                self._writeAutomaticInvasionRegistry(data)
            self.automaticInvasionSlotHeld = False
            return True
        finally:
            self._releaseAutomaticInvasionRegistryLock()

    def _scheduleAutomaticInvasionHeartbeat(self):
        taskMgr.remove(self.automaticInvasionHeartbeatTaskName)
        delay = max(10.0, self._getConfigFloat('automatic-cog-invasion-heartbeat-seconds', 30.0))
        taskMgr.doMethodLater(delay, self._automaticInvasionHeartbeatTask, self.automaticInvasionHeartbeatTaskName)

    def _automaticInvasionHeartbeatTask(self, task):
        if not self.invading or not self.automaticInvasionSlotHeld:
            return Task.done
        if not self._acquireAutomaticInvasionRegistryLock():
            return Task.again
        try:
            data = self._readAutomaticInvasionRegistry()
            if data is None:
                return Task.again
            now = time.time()
            self._cleanAutomaticInvasionRegistry(data, now)
            districtKey = str(getattr(self.air, 'districtId', 0))
            entry = data['active'].get(districtKey)
            if entry and entry.get('token') == self.automaticInvasionToken:
                entry['heartbeat'] = now
                entry['source'] = self.invasionSource
                entry['cogType'] = self.invadingCog
                self._writeAutomaticInvasionRegistry(data)
            else:
                self.notify.warning('Automatic invasion registry ownership was lost for district %s.' % districtKey)
                self.automaticInvasionSlotHeld = False
                return Task.done
        finally:
            self._releaseAutomaticInvasionRegistryLock()
        return Task.again

    def getInvadingCog(self):
        if not self.invading:
            return None, 0
        return self.invadingCog, self.invadingSkeleton

    def getInvading(self):
        return bool(self.invading)

    def getInvasionStatus(self):
        return (self.invading, self.invadingCog, self.numCogs, self.invadingSkeleton)

    def startInvasion(self, cogType, numCogs, skeleton=False, source='manual', holidayId=None, duration=None):
        if self.invading:
            return False
        if not self._isValidCogType(cogType):
            self.notify.warning('Cannot start invasion with invalid cog type: %s' % cogType)
            return False
        numCogs = int(numCogs)
        if numCogs <= 0:
            return False
        if self._isAutomaticInvasionSource(source):
            if not self._reserveAutomaticInvasionSlot(source, cogType):
                self.notify.info('Not starting %s invasion in district %s: %s.' % (
                    source, getattr(self.air, 'districtId', 0),
                    self.lastAutomaticInvasionBlockReason or 'automatic invasion limit unavailable'))
                return False
        taskMgr.remove(self.randomTaskName)
        taskMgr.remove(self.endTaskName)
        self.invadingCog = cogType
        self.invadingSkeleton = int(bool(skeleton))
        self.invading = 1
        self.numCogs = numCogs
        self.totalCogs = numCogs
        self.invasionStartTime = time.time()
        self.invasionSource = source
        self.activeEventHolidayId = holidayId
        self.nextUpdateRemaining = max(0, self.totalCogs - self._getUpdateStep())
        self.notify.info('Starting %s Cog invasion: cog=%s skeleton=%s count=%s holiday=%s' % (source, cogType, self.invadingSkeleton, numCogs, holidayId))
        self._sendDistrictStats()
        self._sendInvasionStatus(ToontownGlobals.SuitInvasionBegin)
        self._replaceStreetCogsForInvasion()
        self._scheduleBulletin()
        if duration is None:
            duration = self._getConfigFloat('cog-invasion-max-duration-minutes', 90.0) * 60.0
        if duration and duration > 0:
            taskMgr.doMethodLater(duration, self._maxDurationTask, self.endTaskName)
        return True

    def _replaceStreetCogsForInvasion(self):
        # Existing street cogs should not linger after the invasion starts.
        # Send every idle street suit to the sky, then let the suit planners
        # repopulate; createNewSuit() already switches to the invading cog and
        # marks fresh street suits to fly in while an invasion is active.
        planners = list(getattr(self.air, 'suitPlanners', {}).values())
        for planner in planners:
            try:
                planner.flySuits()
            except Exception:
                self.notify.warning('Could not fly away street suits for planner %s.' % planner)
        taskMgr.remove(self.streetRepopulateTaskName)
        delay = getattr(SuitTimings, 'toSky', 6.5) + 0.5
        taskMgr.doMethodLater(delay, self._repopulateStreetCogsForInvasion, self.streetRepopulateTaskName)

    def _repopulateStreetCogsForInvasion(self, task):
        if not self.invading:
            return Task.done
        for planner in list(getattr(self.air, 'suitPlanners', {}).values()):
            try:
                planner.upkeepSuitPopulation(None)
            except Exception:
                self.notify.warning('Could not repopulate invasion street cogs for planner %s.' % planner)
        return Task.done

    def endInvasion(self, announce=True, reason='ended', scheduleNext=True):
        if not self.invading:
            return False
        cogType = self.invadingCog
        skeleton = self.invadingSkeleton
        source = self.invasionSource
        holidayId = self.activeEventHolidayId
        self.notify.info('Ending Cog invasion: cog=%s skeleton=%s remaining=%s source=%s reason=%s' % (cogType, skeleton, self.numCogs, source, reason))
        taskMgr.remove(self.endTaskName)
        taskMgr.remove(self.bulletinTaskName)
        taskMgr.remove(self.automaticInvasionHeartbeatTaskName)
        if self.automaticInvasionSlotHeld:
            self._releaseAutomaticInvasionSlot()
        self.invadingCog = None
        self.invadingSkeleton = 0
        self.invading = 0
        self.numCogs = 0
        self.totalCogs = 0
        self.invasionStartTime = 0
        self.invasionSource = None
        self.activeEventHolidayId = None
        self.nextUpdateRemaining = 0
        self._sendDistrictStats(cogType=cogType, numRemaining=0, skeleton=skeleton)
        if announce:
            self._sendInvasionStatus(ToontownGlobals.SuitInvasionEnd, cogType=cogType, numRemaining=0, skeleton=skeleton)
        if scheduleNext:
            self.scheduleNextRandomInvasion(initial=False)
        return True

    def recordDefeatedCog(self, encounter):
        if not self.invading:
            return
        if not encounter:
            return
        if encounter.get('isVirtual'):
            return
        if encounter.get('type') != self.invadingCog:
            return
        if self.invadingSkeleton and not encounter.get('isSkelecog'):
            return
        self.numCogs = max(0, self.numCogs - 1)
        if self.numCogs <= 0:
            self.endInvasion(reason='defeated')
            return
        if self.numCogs <= self.nextUpdateRemaining:
            self._sendDistrictStats()
            self._sendInvasionStatus(ToontownGlobals.SuitInvasionUpdate)
            self.nextUpdateRemaining = max(0, self.numCogs - self._getUpdateStep())

    def recordDefeatedCogs(self, encounters):
        for encounter in encounters:
            self.recordDefeatedCog(encounter)

    def holidayStarted(self, holidayId):
        if holidayId not in self.HolidayInvasionInfo:
            return
        self.activeHolidayIds.add(holidayId)
        if self.invading:
            if self.invasionSource == 'random' and self._getConfigBool('holiday-invasions-preempt-random', True):
                self.endInvasion(reason='holiday-preempt')
            else:
                return
        self.startNextHolidayInvasion()

    def holidayEnded(self, holidayId):
        if holidayId in self.activeHolidayIds:
            self.activeHolidayIds.remove(holidayId)
        if self.invading and self.activeEventHolidayId == holidayId:
            self.endInvasion(reason='holiday-ended')

    def startNextHolidayInvasion(self):
        if self.invading:
            return False
        holidayIds = [holidayId for holidayId in self.activeHolidayIds if holidayId in self.HolidayInvasionInfo]
        if not holidayIds:
            return False
        holidayIds.sort()
        holidayId = holidayIds[0]
        cogType, skeleton, defaultCount = self.HolidayInvasionInfo[holidayId]
        count = self._getConfigInt('holiday-cog-invasion-count', defaultCount)
        duration = self._getConfigFloat('holiday-cog-invasion-duration-minutes', 120.0) * 60.0
        return self.startInvasion(cogType, count, skeleton, source='holiday', holidayId=holidayId, duration=duration)

    def startAdminInvasion(self, cogType, numCogs, minutes):
        if self.invading:
            self.endInvasion(reason='admin-replace', scheduleNext=False)
        duration = float(minutes) * 60.0
        return self.startInvasion(cogType, int(numCogs), False, source='admin', duration=duration)

    def queueAdminInvasionOrder(self, cogType, numCogs, minutes, target):
        if not self._isValidCogType(cogType):
            self.notify.warning('Cannot queue admin invasion with invalid cog type: %s' % cogType)
            return False
        try:
            numCogs = int(numCogs)
            minutes = int(minutes)
        except Exception:
            return False
        if not 1 <= numCogs <= 9999 or not 1 <= minutes <= 999:
            return False
        target = str(target or 'current').strip().lower()
        if not target:
            return False
        data = self._readAdminInvasionOrders()
        orders = data.get('orders', [])
        now = time.time()
        freshOrders = []
        for order in orders:
            try:
                created = float(order.get('created', 0))
            except Exception:
                created = 0
            if now - created < 86400.0:
                freshOrders.append(order)
        orderId = '%s-%s-%s' % (int(now * 1000), getattr(self.air, 'districtId', 0), random.randint(1000, 9999))
        freshOrders.append({
            'id': orderId,
            'created': now,
            'sourceDistrictId': int(getattr(self.air, 'districtId', 0)),
            'target': target,
            'cogType': cogType,
            'numCogs': numCogs,
            'minutes': minutes
        })
        data['orders'] = freshOrders[-100:]
        if self._writeAdminInvasionOrders(data):
            return True
        return False

    def _ensureAdminInvasionOrderDirectory(self):
        directory = os.path.dirname(self.AdminInvasionOrderFile)
        if directory and not os.path.exists(directory):
            try:
                os.makedirs(directory)
            except Exception:
                pass

    def _readAdminInvasionOrders(self):
        self._ensureAdminInvasionOrderDirectory()
        try:
            with open(self.AdminInvasionOrderFile, 'r') as orderFile:
                data = json.load(orderFile)
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        if not isinstance(data.get('orders'), list):
            data['orders'] = []
        return data

    def _writeAdminInvasionOrders(self, data):
        self._ensureAdminInvasionOrderDirectory()
        tempPath = self.AdminInvasionOrderFile + '.tmp.%s' % getattr(self.air, 'districtId', random.randint(1000, 9999))
        try:
            with open(tempPath, 'w') as orderFile:
                json.dump(data, orderFile, indent=2, sort_keys=True)
            if os.path.exists(self.AdminInvasionOrderFile):
                try:
                    os.remove(self.AdminInvasionOrderFile)
                except Exception:
                    pass
            os.rename(tempPath, self.AdminInvasionOrderFile)
            return True
        except Exception:
            self.notify.warning('Could not write admin invasion order file.')
            try:
                if os.path.exists(tempPath):
                    os.remove(tempPath)
            except Exception:
                pass
            return False

    def _rememberExistingAdminInvasionOrders(self):
        data = self._readAdminInvasionOrders()
        for order in data.get('orders', []):
            orderId = str(order.get('id', ''))
            if orderId:
                self.adminInvasionHandledOrders.add(orderId)

    def _scheduleAdminInvasionOrderPoll(self):
        taskMgr.remove(self.AdminInvasionOrderTaskName)
        taskMgr.doMethodLater(2.0, self._adminInvasionOrderTask, self.AdminInvasionOrderTaskName)

    def _adminInvasionOrderTask(self, task):
        self._processAdminInvasionOrders()
        return Task.again

    def _processAdminInvasionOrders(self):
        data = self._readAdminInvasionOrders()
        now = time.time()
        for order in data.get('orders', []):
            orderId = str(order.get('id', ''))
            if not orderId or orderId in self.adminInvasionHandledOrders:
                continue
            try:
                created = float(order.get('created', 0))
            except Exception:
                created = 0
            if created and now - created > 86400.0:
                self.adminInvasionHandledOrders.add(orderId)
                continue
            if not self._isAdminInvasionOrderForThisDistrict(order):
                continue
            self.adminInvasionHandledOrders.add(orderId)
            self._applyAdminInvasionOrder(order)

    def _isAdminInvasionOrderForThisDistrict(self, order):
        target = str(order.get('target', '')).strip().lower()
        if target == 'all':
            return True
        thisDistrictId = str(getattr(self.air, 'districtId', ''))
        for token in target.replace(';', ',').split(','):
            if token.strip() == thisDistrictId:
                return True
        return False

    def _applyAdminInvasionOrder(self, order):
        cogType = str(order.get('cogType', ''))
        try:
            numCogs = int(order.get('numCogs', 0))
            minutes = int(order.get('minutes', 0))
        except Exception:
            return False
        if not self._isValidCogType(cogType):
            self.notify.warning('Ignoring admin invasion order with invalid cog type: %s' % cogType)
            return False
        if not 1 <= numCogs <= 9999 or not 1 <= minutes <= 999:
            self.notify.warning('Ignoring admin invasion order with invalid count or duration.')
            return False
        self.notify.info('Applying admin invasion order in district %s: cog=%s count=%s minutes=%s' % (getattr(self.air, 'districtId', 0), cogType, numCogs, minutes))
        return self.startAdminInvasion(cogType, numCogs, minutes)

    def scheduleNextRandomInvasion(self, initial=False):
        taskMgr.remove(self.randomTaskName)
        if self.invading:
            return
        if self.activeHolidayIds:
            if self.startNextHolidayInvasion():
                return
            self._scheduleAutomaticInvasionRetry()
            return
        if not self._getConfigBool('want-random-cog-invasions', True):
            return
        if initial:
            minDelay = self._getConfigFloat('random-cog-invasion-initial-min-delay', 1800.0)
            maxDelay = self._getConfigFloat('random-cog-invasion-initial-max-delay', 3600.0)
        else:
            minDelay = self._getConfigFloat('random-cog-invasion-min-delay', 3600.0)
            maxDelay = self._getConfigFloat('random-cog-invasion-max-delay', 7200.0)
        delay = self._randomRangeFloat(minDelay, maxDelay)
        taskMgr.doMethodLater(delay, self._randomInvasionTask, self.randomTaskName)

    def _scheduleAutomaticInvasionRetry(self):
        if self.invading:
            return
        taskMgr.remove(self.randomTaskName)
        minDelay = self._getConfigFloat('automatic-cog-invasion-retry-min-delay', 900.0)
        maxDelay = self._getConfigFloat('automatic-cog-invasion-retry-max-delay', 1800.0)
        delay = self._randomRangeFloat(minDelay, maxDelay)
        taskMgr.doMethodLater(delay, self._randomInvasionTask, self.randomTaskName)

    def _randomInvasionTask(self, task):
        if self.invading:
            return Task.done
        if self.activeHolidayIds:
            if self.startNextHolidayInvasion():
                return Task.done
            self._scheduleAutomaticInvasionRetry()
            return Task.done
        if not self._getConfigBool('want-random-cog-invasions', True):
            return Task.done
        cogType = self._pickRandomCogType()
        minCount = self._getConfigInt('random-cog-invasion-min-count', 500)
        maxCount = self._getConfigInt('random-cog-invasion-max-count', 1500)
        count = int(self._randomRangeFloat(minCount, maxCount))
        if not self.startInvasion(cogType, count, False, source='random'):
            self._scheduleAutomaticInvasionRetry()
        return Task.done

    def _maxDurationTask(self, task):
        self.endInvasion(reason='timeout')
        return Task.done

    def _bulletinTask(self, task):
        if not self.invading:
            return Task.done
        self._sendInvasionStatus(ToontownGlobals.SuitInvasionBulletin)
        return Task.again

    def _scheduleBulletin(self):
        taskMgr.remove(self.bulletinTaskName)
        delay = self._getConfigFloat('cog-invasion-bulletin-minutes', 4.0) * 60.0
        if delay > 0:
            taskMgr.doMethodLater(delay, self._bulletinTask, self.bulletinTaskName)

    def _sendInvasionStatus(self, msgType, cogType=None, numRemaining=None, skeleton=None):
        if cogType is None:
            cogType = self.invadingCog
        if numRemaining is None:
            numRemaining = self.numCogs
        if skeleton is None:
            skeleton = self.invadingSkeleton
        if not cogType:
            return
        newsManager = getattr(self.air, 'newsManager', None)
        if newsManager:
            try:
                newsManager.sendUpdate('setInvasionStatus', [msgType, cogType, int(numRemaining), int(bool(skeleton))])
            except Exception:
                self.notify.warning('Could not send invasion status update.')

    def _sendDistrictStats(self, cogType=None, numRemaining=None, skeleton=None):
        districtStats = getattr(self.air, 'districtStats', None)
        if not districtStats:
            return
        if cogType is None:
            cogType = self.invadingCog or ''
        if numRemaining is None:
            numRemaining = self.numCogs
        if skeleton is None:
            skeleton = self.invadingSkeleton
        try:
            districtStats.b_setInvasionStatus(int(bool(self.invading)), cogType or '', int(numRemaining), int(bool(skeleton)))
        except Exception:
            self.notify.warning('Could not send district invasion stats.')

    def _getUpdateStep(self):
        configuredStep = self._getConfigInt('cog-invasion-update-step', 100)
        if configuredStep > 0:
            return configuredStep
        return max(1, int(self.totalCogs * 0.1))

    def _pickRandomCogType(self):
        cogType = random.choice(self.RandomInvasionCogs)
        if self._isValidCogType(cogType):
            return cogType
        validCogs = [name for name in SuitDNA.suitHeadTypes if self._isValidCogType(name)]
        if validCogs:
            return random.choice(validCogs)
        return 'cc'

    def _isValidCogType(self, cogType):
        return cogType in SuitBattleGlobals.SuitAttributes

    def _randomRangeFloat(self, minValue, maxValue):
        minValue = float(minValue)
        maxValue = float(maxValue)
        if maxValue < minValue:
            maxValue = minValue
        if maxValue == minValue:
            return minValue
        return random.uniform(minValue, maxValue)
