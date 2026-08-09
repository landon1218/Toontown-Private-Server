##################################################
# The Toontown Offline Magic Word Manager
##################################################
# Author: Benjamin Frisby
# Copyright: Copyright 2020, Toontown Offline
# Credits: Benjamin Frisby, John Cote, Ruby Lord, Frank, Nick, Little Cat, Ooowoo
# License: MIT
# Version: 1.0.0
# Email: belloqzafarian@gmail.com
##################################################

from direct.directnotify import DirectNotifyGlobal
from direct.distributed import DistributedObjectAI

from otp.avatar.DistributedPlayerAI import DistributedPlayerAI

from toontown.spellbook.MagicWordConfig import *
from toontown.spellbook.MagicWordIndex import *
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import ToontownGlobals
from toontown.suit import SuitDNA
from toontown.battle import SuitBattleGlobals
from toontown.coghq import CogDisguiseGlobals

import json
import os
import time

# All of the data regarding our Magic Words
MagicWordIndex = magicWordIndex.copy()

# You should only concern yourself with the following code if you want to add customization features to Magic Words
# This is only really useful in Toontown Offline, so other projects shouldn't have to really worry about it

# We allow server hosters to change a few things about the Magic Words on their server
# These are the default values generated with spellbook.json to help get them started
spellbookJsonDefaultValues = CUSTOM_SPELLBOOK_DEFAULT

# If we don't have a config directory, make it
if not os.path.exists('config/'):
    os.mkdir('config/')

# If spellbook.json doesn't exist, make it
if not os.path.isfile('config/spellbook.json'):
    with open('config/spellbook.json', 'w') as data:
        data.write(spellbookJsonDefaultValues)
        data.close()

# Now load the data from spellbook.json
with open('config/spellbook.json') as data:
    spellbook = json.load(data)

# Make changes to all the Magic Words based on the data in spellbook.json
for word in spellbook['words']:
    name = word['name']
    accessLevel = word['access']

    if accessLevel not in list(OTPGlobals.AccessLevelName2Int.keys()):
        break

    try:
        wordInfo = MagicWordIndex[str(name.lower())]
        for alias in wordInfo['aliases']:
            MagicWordIndex[alias]['access'] = accessLevel
    except:
        pass


class ToontownMagicWordManagerAI(DistributedObjectAI.DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('ToontownMagicWordManagerAI')
    ADMIN_BOOK_CONFIG_PATH = 'config/admin_book_roles.json'
    ADMIN_BOOK_LOG_PATH = 'logs/admin_book_actions.log'
    ADMIN_BOOK_DEFAULT_CONFIG = {
        'admins': {
            'landonthebest': ['owner']
        },
        'rolePermissions': {
            'owner': ['all'],
            'player': ['player'],
            'gags': ['gags'],
            'spawns': ['spawns'],
            'invasions': ['invasions'],
            'events': ['events'],
            'districts': ['districts'],
            'testing': ['testing'],
            'builder': ['player', 'testing'],
            'event_manager': ['events', 'invasions', 'districts'],
            'moderator': ['player', 'gags', 'events', 'invasions']
        }
    }

    def __init__(self, air):
        DistributedObjectAI.DistributedObjectAI.__init__(self, air)
        self.adminBookConfig = None
        self.adminBookConfigMtime = None
        self.__loadAdminBookConfig(force=True)

    def requestAdminBookAction(self, action, value):
        avId = self.air.getAvatarIdFromSender()
        if not avId:
            self.notify.warning('requestAdminBookAction: request had no avatar sender.')
            return

        toon = self.air.doId2do.get(avId)
        if not toon:
            self.notify.warning('requestAdminBookAction: request came from unknown avatar %s.' % avId)
            return

        self.__checkAdminBookAccess(
            avId,
            toon,
            lambda accountName, roles: self.__executeAdminBookAction(avId, toon, accountName, roles, action, value))

    def __sendAdminBookResponse(self, toon, message):
        if toon:
            toon.d_setSystemMessage(0, 'Admin Book: %s' % message)

    def __ensureAdminBookConfigFile(self):
        if not os.path.exists('config/'):
            os.mkdir('config/')
        if not os.path.isfile(self.ADMIN_BOOK_CONFIG_PATH):
            with open(self.ADMIN_BOOK_CONFIG_PATH, 'w') as data:
                json.dump(self.ADMIN_BOOK_DEFAULT_CONFIG, data, indent=2, sort_keys=True)

    def __loadAdminBookConfig(self, force=False):
        self.__ensureAdminBookConfigFile()
        try:
            mtime = os.path.getmtime(self.ADMIN_BOOK_CONFIG_PATH)
        except Exception:
            mtime = None
        if not force and self.adminBookConfig is not None and mtime == self.adminBookConfigMtime:
            return self.adminBookConfig
        try:
            with open(self.ADMIN_BOOK_CONFIG_PATH) as data:
                config = json.load(data)
        except Exception as error:
            self.notify.warning('Could not load %s: %s. Falling back to defaults.' % (self.ADMIN_BOOK_CONFIG_PATH, error))
            config = dict(self.ADMIN_BOOK_DEFAULT_CONFIG)
        if not isinstance(config, dict):
            config = dict(self.ADMIN_BOOK_DEFAULT_CONFIG)
        if 'admins' not in config or not isinstance(config.get('admins'), dict):
            config['admins'] = dict(self.ADMIN_BOOK_DEFAULT_CONFIG['admins'])
        if 'rolePermissions' not in config or not isinstance(config.get('rolePermissions'), dict):
            config['rolePermissions'] = dict(self.ADMIN_BOOK_DEFAULT_CONFIG['rolePermissions'])
        self.adminBookConfig = config
        self.adminBookConfigMtime = mtime
        return config

    def __normalizeAdminBookName(self, value):
        return str(value or '').strip().lower()

    def __getAccountFieldValue(self, fields, fieldName, default=''):
        value = fields.get(fieldName, default)
        if isinstance(value, (list, tuple)) and len(value) == 1:
            return value[0]
        return value

    def __getAdminBookRolesForAccount(self, accountName):
        config = self.__loadAdminBookConfig()
        wantedName = self.__normalizeAdminBookName(accountName)
        admins = config.get('admins', {})
        rawRoles = None
        for configuredName, configuredRoles in list(admins.items()):
            if self.__normalizeAdminBookName(configuredName) == wantedName:
                rawRoles = configuredRoles
                break
        if rawRoles is None:
            return []
        if isinstance(rawRoles, dict):
            rawRoles = rawRoles.get('roles', [])
        if isinstance(rawRoles, str):
            rawRoles = [rawRoles]
        try:
            return [self.__normalizeAdminBookName(role) for role in rawRoles]
        except Exception:
            return []

    def __getAdminBookPermissionsForRoles(self, roles):
        config = self.__loadAdminBookConfig()
        rolePermissions = config.get('rolePermissions', {})
        permissions = set()
        for role in roles:
            role = self.__normalizeAdminBookName(role)
            permissions.add(role)
            configured = rolePermissions.get(role, [])
            if isinstance(configured, str):
                configured = [configured]
            try:
                for permission in configured:
                    permissions.add(self.__normalizeAdminBookName(permission))
            except Exception:
                pass
        return permissions

    def __adminBookHasPermissions(self, roles, requiredPermissions):
        permissions = self.__getAdminBookPermissionsForRoles(roles)
        if 'all' in permissions or '*' in permissions or 'owner' in permissions:
            return True
        for permission in requiredPermissions:
            if self.__normalizeAdminBookName(permission) not in permissions:
                return False
        return True

    def __getCandidateAdminBookAccountNames(self, toon):
        return [
            getattr(toon, 'accountName', ''),
            getattr(toon, 'DISLname', '')
        ]

    def __checkAdminBookAccess(self, avId, toon, callback):
        # Fast path for dev/offline builds that already keep the account name on the avatar.
        for accountName in self.__getCandidateAdminBookAccountNames(toon):
            roles = self.__getAdminBookRolesForAccount(accountName)
            if roles:
                callback(str(accountName), roles)
                return

        accountId = self.air.getAccountIdFromSender() or getattr(toon, 'DISLid', 0)
        accountDclass = self.air.dclassesByName.get('AstronAccountAI')
        if not accountId or not accountDclass or not hasattr(self.air, 'dbInterface'):
            self.notify.warning('Rejected admin book action from %s: account could not be verified.' % avId)
            self.__sendAdminBookResponse(toon, 'not authorized.')
            self.__logAdminBookAction(avId, toon, 'unknown', [], 'access-denied', 0, 'account could not be verified')
            return

        def handleAccount(dclass, fields):
            if dclass != accountDclass:
                self.notify.warning('Rejected admin book action from %s: account %s returned dclass %s.' % (avId, accountId, dclass))
                self.__sendAdminBookResponse(toon, 'not authorized.')
                self.__logAdminBookAction(avId, toon, str(accountId), [], 'access-denied', 0, 'bad account dclass')
                return

            accountName = self.__getAccountFieldValue(fields, 'ACCOUNT_ID')
            roles = self.__getAdminBookRolesForAccount(accountName)
            if not roles:
                self.notify.warning('Rejected admin book action from %s: account "%s" is not allowed.' % (avId, accountName))
                self.__sendAdminBookResponse(toon, 'not authorized.')
                self.__logAdminBookAction(avId, toon, accountName, [], 'access-denied', 0, 'account not listed')
                return

            callback(str(accountName), roles)

        self.air.dbInterface.queryObject(
            self.air.dbId,
            accountId,
            handleAccount,
            accountDclass,
            ('ACCOUNT_ID',))

    def __logAdminBookAction(self, avId, toon, accountName, roles, action, value, result):
        try:
            if not os.path.exists('logs/'):
                os.mkdir('logs/')
            toonName = ''
            try:
                toonName = toon.getName()
            except Exception:
                toonName = getattr(toon, 'name', '')
            line = '[%s] account=%s roles=%s avId=%s toon=%s action=%s value=%s result=%s\n' % (
                time.strftime('%Y-%m-%d %H:%M:%S'),
                str(accountName or ''),
                ','.join([str(role) for role in roles]),
                str(avId),
                str(toonName).replace('\n', ' '),
                str(action).replace('\n', ' '),
                str(value).replace('\n', ' '),
                str(result).replace('\n', ' '))
            with open(self.ADMIN_BOOK_LOG_PATH, 'a') as log:
                log.write(line)
        except Exception as error:
            self.notify.warning('Could not write admin book action log: %s' % error)

    def __getDefaultTrackAccess(self):
        access = [0] * ToontownBattleGlobals.NUM_GAG_TRACKS
        access[ToontownBattleGlobals.THROW_TRACK] = 1
        access[ToontownBattleGlobals.SQUIRT_TRACK] = 1
        if hasattr(ToontownBattleGlobals, 'HAMMER_TRACK'):
            access[ToontownBattleGlobals.HAMMER_TRACK] = 1
        return access

    def __isValidTrack(self, track):
        return 0 <= track < ToontownBattleGlobals.NUM_GAG_TRACKS

    def __getTrackName(self, track):
        if self.__isValidTrack(track):
            return ToontownBattleGlobals.Tracks[track].capitalize()
        return 'Unknown'

    def __restockGags(self, toon):
        toon.inventory.maxOutInv()
        toon.d_setInventory(toon.inventory.makeNetString())

    def __refillTopGagsDown(self, toon):
        for track in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
            if not self.__isValidTrack(track):
                continue
            highestRegularForTrack = min(ToontownBattleGlobals.LAST_REGULAR_GAG_LEVEL,
                                         len(ToontownBattleGlobals.Levels[track]) - 1)
            for level in range(highestRegularForTrack + 1):
                toon.inventory.inventory[track][level] = 0

        toon.inventory.calcTotalProps()
        carryLimit = int(toon.getMaxCarry())
        added = 0
        highestRegularLevel = 0
        for levels in ToontownBattleGlobals.Levels[:ToontownBattleGlobals.NUM_GAG_TRACKS]:
            highestRegularLevel = max(highestRegularLevel, min(ToontownBattleGlobals.LAST_REGULAR_GAG_LEVEL, len(levels) - 1))

        for level in range(highestRegularLevel, -1, -1):
            addedAtLevel = 1
            while addedAtLevel and toon.inventory.totalProps < carryLimit:
                addedAtLevel = 0
                for track in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
                    if toon.inventory.totalProps >= carryLimit:
                        break
                    if not self.__isValidTrack(track) or level >= len(ToontownBattleGlobals.Levels[track]):
                        continue
                    result = toon.inventory.addItem(track, level)
                    if result > 0:
                        added += 1
                        addedAtLevel = 1

        toon.inventory.calcTotalProps()
        toon.d_setInventory(toon.inventory.makeNetString())
        if added:
            self.__sendAdminBookResponse(toon, 'top gag loadout refilled (%s regular gags).' % added)
        else:
            self.__sendAdminBookResponse(toon, 'no unlocked gag space was available.')

    def __zeroTrackInventory(self, toon, track):
        for level in range(len(ToontownBattleGlobals.Levels[track])):
            toon.inventory.inventory[track][level] = 0
        toon.inventory.calcTotalProps()
        toon.d_setInventory(toon.inventory.makeNetString())

    def __getExpandedTrackAccess(self, toon):
        trackAccess = list(toon.getTrackAccess())
        while len(trackAccess) < ToontownBattleGlobals.NUM_GAG_TRACKS:
            trackAccess.append(0)
        return trackAccess

    def __clampTrackInventory(self, toon, track):
        for level in range(len(ToontownBattleGlobals.Levels[track])):
            maxAmount = 0
            try:
                if toon.hasTrackAccess(track):
                    maxAmount = toon.inventory.getMax(track, level)
            except Exception:
                maxAmount = 0
            toon.inventory.inventory[track][level] = min(toon.inventory.inventory[track][level], maxAmount)
        toon.inventory.calcTotalProps()
        toon.d_setInventory(toon.inventory.makeNetString())

    def __getAdminGagMax(self, toon, track, level):
        if level > ToontownBattleGlobals.LAST_REGULAR_GAG_LEVEL:
            return 1
        return max(1, min(255, int(toon.getMaxCarry())))

    def __ensureAdminGagUsable(self, toon, track, level):
        trackAccess = self.__getExpandedTrackAccess(toon)
        if not trackAccess[track]:
            trackAccess[track] = 1
            toon.b_setTrackAccess(trackAccess)

        requiredExp = ToontownBattleGlobals.Levels[track][level]
        if toon.experience.getExp(track) < requiredExp:
            toon.experience.setExp(track, requiredExp)
            toon.d_setExperience(toon.experience.makeNetString())

    def __unlockGagTrack(self, toon, track):
        trackAccess = self.__getExpandedTrackAccess(toon)
        trackAccess[track] = 1
        toon.b_setTrackAccess(trackAccess)
        toon.experience.setExp(track, ToontownBattleGlobals.MaxSkill)
        toon.d_setExperience(toon.experience.makeNetString())
        self.__restockGags(toon)

    def __resetGagTrack(self, toon, track):
        trackAccess = self.__getExpandedTrackAccess(toon)
        trackAccess[track] = self.__getDefaultTrackAccess()[track]
        toon.b_setTrackAccess(trackAccess)
        toon.experience.setExp(track, ToontownBattleGlobals.StartingLevel)
        toon.d_setExperience(toon.experience.makeNetString())
        self.__zeroTrackInventory(toon, track)

    def __setGagTrackLevel(self, toon, encoded):
        track = int(encoded) // 100
        level = int(encoded) % 100
        if not self.__isValidTrack(track):
            self.__sendAdminBookResponse(toon, 'invalid gag track.')
            return
        maxLevel = len(ToontownBattleGlobals.Levels[track])
        if not 0 <= level <= maxLevel:
            self.__sendAdminBookResponse(toon, 'gag level must be 0-%s.' % maxLevel)
            return

        trackAccess = self.__getExpandedTrackAccess(toon)
        if level <= 0:
            trackAccess[track] = 0
            exp = ToontownBattleGlobals.StartingLevel
        else:
            trackAccess[track] = 1
            exp = ToontownBattleGlobals.Levels[track][level - 1]

        toon.b_setTrackAccess(trackAccess)
        toon.experience.setExp(track, exp)
        toon.d_setExperience(toon.experience.makeNetString())
        self.__clampTrackInventory(toon, track)

        if level <= 0:
            self.__sendAdminBookResponse(toon, '%s locked.' % self.__getTrackName(track))
        else:
            self.__sendAdminBookResponse(toon, '%s set to level %s (%s XP).' % (self.__getTrackName(track), level, exp))

    def __buyGagFromAdminShop(self, toon, encoded):
        track = int(encoded) // 100
        level = int(encoded) % 100
        if not self.__isValidTrack(track) or not 0 <= level < len(ToontownBattleGlobals.Levels[track]):
            self.__sendAdminBookResponse(toon, 'invalid gag purchase.')
            toon.d_setInventory(toon.inventory.makeNetString())
            return

        currentAmount = toon.inventory.numItem(track, level)
        maxAmount = self.__getAdminGagMax(toon, track, level)
        if currentAmount >= maxAmount:
            toon.d_setInventory(toon.inventory.makeNetString())
            self.__sendAdminBookResponse(toon, 'you already have the maximum for that gag.')
            return
        if level <= ToontownBattleGlobals.LAST_REGULAR_GAG_LEVEL and toon.inventory.totalProps >= toon.getMaxCarry():
            toon.d_setInventory(toon.inventory.makeNetString())
            self.__sendAdminBookResponse(toon, 'gag pouch is full.')
            return

        self.__ensureAdminGagUsable(toon, track, level)
        toon.inventory.inventory[track][level] = min(255, currentAmount + 1)
        toon.inventory.calcTotalProps()
        toon.d_setInventory(toon.inventory.makeNetString())

    def __deleteGagFromAdminShop(self, toon, encoded):
        track = int(encoded) // 100
        level = int(encoded) % 100
        if not self.__isValidTrack(track) or not 0 <= level < len(ToontownBattleGlobals.Levels[track]):
            self.__sendAdminBookResponse(toon, 'invalid gag deletion.')
            toon.d_setInventory(toon.inventory.makeNetString())
            return
        if toon.inventory.numItem(track, level) > 0:
            toon.inventory.useItem(track, level)
        toon.d_setInventory(toon.inventory.makeNetString())

    def __syncAdminGagShop(self, toon):
        toon.d_setInventory(toon.inventory.makeNetString())
        toon.d_setMoney(toon.getMoney())

    def __setGagLimit(self, toon, value):
        if not 1 <= value <= 255:
            self.__sendAdminBookResponse(toon, 'gag limit must be 1-255.')
            return
        toon.b_setMaxCarry(value)
        toon.inventory.calcTotalProps()
        toon.d_setInventory(toon.inventory.makeNetString())
        self.__sendAdminBookResponse(toon, 'gag limit set to %s.' % value)

    def __unlockAllMaps(self, toon):
        hoods = list(ToontownGlobals.HoodsForTeleportAll)
        toon.b_setHoodsVisited(hoods)
        toon.b_setTeleportAccess(hoods)
        self.__sendAdminBookResponse(toon, 'all maps discovered and teleport access unlocked.')

    def __getExpandedDeptList(self, values):
        values = list(values or [])
        while len(values) < len(SuitDNA.suitDepts):
            values.append(0)
        return values

    def __setSuit(self, toon, payload):
        try:
            suitIndex = int(payload[0])
            level = int(payload[1])
        except Exception:
            self.__sendAdminBookResponse(toon, 'invalid suit settings.')
            return
        maxSuits = SuitDNA.suitsPerDept * len(SuitDNA.suitDepts)
        if not 0 <= suitIndex < min(maxSuits, len(SuitDNA.suitHeadTypes)):
            self.__sendAdminBookResponse(toon, 'invalid suit type.')
            return
        cogTypeStr = SuitDNA.suitHeadTypes[suitIndex]
        if cogTypeStr not in SuitBattleGlobals.SuitAttributes:
            self.__sendAdminBookResponse(toon, 'invalid suit type.')
            return
        dept = suitIndex // SuitDNA.suitsPerDept
        typeInDept = suitIndex % SuitDNA.suitsPerDept
        baseLevel = SuitBattleGlobals.SuitAttributes[cogTypeStr]['level']
        if typeInDept >= SuitDNA.suitsPerDept - 1:
            maxLevel = ToontownGlobals.MaxCogSuitLevel
        else:
            maxLevel = baseLevel + 4
        storedLevel = level - 1
        if not baseLevel <= storedLevel <= maxLevel:
            self.__sendAdminBookResponse(
                toon, 'suit level must be %s-%s for that cog.' % (baseLevel + 1, maxLevel + 1))
            return

        cogTypes = self.__getExpandedDeptList(toon.getCogTypes())
        cogLevels = self.__getExpandedDeptList(toon.getCogLevels())
        cogParts = self.__getExpandedDeptList(toon.getCogParts())
        cogMerits = self.__getExpandedDeptList(toon.getCogMerits())
        cogTypes[dept] = typeInDept
        cogLevels[dept] = storedLevel
        cogParts[dept] = CogDisguiseGlobals.PartsPerSuitBitmasks[dept]
        cogMerits[dept] = 0
        toon.b_setCogTypes(cogTypes)
        toon.b_setCogLevels(cogLevels)
        toon.b_setCogParts(cogParts)
        toon.b_setCogMerits(cogMerits)

        deptName = SuitDNA.suitDeptFullnames[SuitDNA.suitDepts[dept]]
        cogName = SuitBattleGlobals.SuitAttributes[cogTypeStr]['name']
        self.__sendAdminBookResponse(
            toon, '%s disguise set to %s, level %s.' % (deptName, cogName, level))

    def __getValidAdminInvasionCogs(self):
        return [cogType for cogType in SuitDNA.suitHeadTypes if cogType in SuitBattleGlobals.SuitAttributes]

    def __startAdminInvasionLocal(self, toon, cogType, count, minutes):
        invasionManager = getattr(self.air, 'suitInvasionManager', None)
        if not invasionManager:
            self.__sendAdminBookResponse(toon, 'invasion manager is not available.')
            return False
        if hasattr(invasionManager, 'startAdminInvasion'):
            started = invasionManager.startAdminInvasion(cogType, count, minutes)
        else:
            if invasionManager.getInvading():
                invasionManager.endInvasion(reason='admin-replace', scheduleNext=False)
            started = invasionManager.startInvasion(cogType, count, False, source='admin', duration=float(minutes) * 60.0)
        if started:
            cogName = SuitBattleGlobals.SuitAttributes[cogType]['name']
            self.__sendAdminBookResponse(toon, '%s invasion started here: %s cogs for %s minutes.' % (cogName, count, minutes))
            return True
        self.__sendAdminBookResponse(toon, 'invasion failed to start.')
        return False

    def __queueAdminInvasion(self, toon, cogType, count, minutes, target):
        invasionManager = getattr(self.air, 'suitInvasionManager', None)
        if not invasionManager:
            self.__sendAdminBookResponse(toon, 'invasion manager is not available.')
            return False
        if not hasattr(invasionManager, 'queueAdminInvasionOrder'):
            self.__sendAdminBookResponse(toon, 'district targeting needs the updated invasion manager on the server.')
            return False
        if invasionManager.queueAdminInvasionOrder(cogType, count, minutes, target):
            cogName = SuitBattleGlobals.SuitAttributes[cogType]['name']
            if str(target).lower() == 'all':
                targetLabel = 'all districts'
            else:
                targetLabel = 'district %s' % target
            self.__sendAdminBookResponse(toon, '%s invasion queued for %s: %s cogs for %s minutes.' % (cogName, targetLabel, count, minutes))
            return True
        self.__sendAdminBookResponse(toon, 'invasion order could not be queued.')
        return False

    def __startAdminInvasion(self, toon, encoded):
        cogIndex = int(encoded) % 100
        count = (int(encoded) // 100) % 10000
        minutes = (int(encoded) // 1000000) % 1000
        self.__startAdminInvasionFromValues(toon, cogIndex, count, minutes, 'current')

    def __startAdminInvasionFromPayload(self, toon, payload):
        try:
            cogIndex = int(payload[0])
            count = int(payload[1])
            minutes = int(payload[2])
            target = str(payload[3]).strip().lower() if len(payload) > 3 else 'current'
        except Exception:
            self.__sendAdminBookResponse(toon, 'invalid invasion settings.')
            return
        self.__startAdminInvasionFromValues(toon, cogIndex, count, minutes, target)

    def __startAdminInvasionFromValues(self, toon, cogIndex, count, minutes, target):
        validCogs = self.__getValidAdminInvasionCogs()
        if not 0 <= cogIndex < len(validCogs):
            self.__sendAdminBookResponse(toon, 'invalid cog type.')
            return
        if not 1 <= count <= 9999:
            self.__sendAdminBookResponse(toon, 'invasion count must be 1-9999.')
            return
        if not 1 <= minutes <= 999:
            self.__sendAdminBookResponse(toon, 'invasion minutes must be 1-999.')
            return
        cogType = validCogs[cogIndex]
        target = str(target or 'current').strip().lower()
        if target in ('current', 'this', 'local'):
            self.__startAdminInvasionLocal(toon, cogType, count, minutes)
            return
        if target == 'all':
            self.__queueAdminInvasion(toon, cogType, count, minutes, 'all')
            return
        targetIds = []
        currentDistrictId = str(getattr(self.air, 'districtId', ''))
        for token in target.replace(';', ',').split(','):
            token = token.strip().lower()
            if not token:
                continue
            if token in ('current', 'this', 'local'):
                if currentDistrictId:
                    targetIds.append(currentDistrictId)
                continue
            try:
                targetIds.append(str(int(token)))
            except Exception:
                self.__sendAdminBookResponse(toon, 'invalid district target.')
                return
        if not targetIds:
            self.__sendAdminBookResponse(toon, 'invalid district target.')
            return
        if len(targetIds) == 1 and targetIds[0] == currentDistrictId:
            self.__startAdminInvasionLocal(toon, cogType, count, minutes)
            return
        self.__queueAdminInvasion(toon, cogType, count, minutes, ','.join(targetIds))

    def __getMultiplierEventManager(self, toon):
        manager = getattr(self.air, 'multiplierEventManager', None)
        if not manager:
            self.__sendAdminBookResponse(toon, 'multiplier event manager is not available.')
            return None
        return manager

    def __startMultiplierEventFromPayload(self, toon, payload):
        manager = self.__getMultiplierEventManager(toon)
        if not manager:
            return
        try:
            eventType = str(payload[0]).strip().lower() if len(payload) > 0 else 'jellybean'
            multiplier = int(payload[1]) if len(payload) > 1 else 2
            minutes = int(payload[2]) if len(payload) > 2 else 60
        except Exception:
            self.__sendAdminBookResponse(toon, 'invalid multiplier event settings.')
            return
        if not 2 <= multiplier <= 99:
            self.__sendAdminBookResponse(toon, 'event multiplier must be 2-99.')
            return
        if not 1 <= minutes <= 10080:
            self.__sendAdminBookResponse(toon, 'event minutes must be 1-10080.')
            return
        now = time.time()
        response = manager.startEvent(eventType, multiplier, now, now + (float(minutes) * 60.0))
        self.__sendAdminBookResponse(toon, response)

    def __stopMultiplierEventFromPayload(self, toon, payload):
        manager = self.__getMultiplierEventManager(toon)
        if not manager:
            return
        eventType = str(payload[0]).strip().lower() if payload else 'all'
        if eventType in ('', 'both'):
            eventType = 'all'
        response = manager.stopEvent(eventType)
        self.__sendAdminBookResponse(toon, response)

    def __sendMultiplierEventStatus(self, toon):
        manager = self.__getMultiplierEventManager(toon)
        if manager:
            self.__sendAdminBookResponse(toon, manager.getStatusText())

    def __getAdminBookActionPermissions(self, action, actionPayload):
        action = str(action or '').strip().lower()
        if action in ('fill-beans', 'unlock-maps', 'task-slots', 'set-laff', 'set-suit'):
            return ['player']
        if action in ('restock-gags', 'refill-top-gags', 'unlock-gag', 'unlock-all-gags',
                      'reset-gag', 'reset-all-gags', 'set-gag-limit', 'set-gag-level',
                      'buy-gag', 'delete-gag', 'gag-shop-sync'):
            return ['gags']
        if action == 'start-invasion':
            permissions = ['invasions']
            target = 'current'
            if actionPayload and len(actionPayload) > 3:
                target = str(actionPayload[3]).strip().lower()
            if target not in ('', 'current', 'this', 'local'):
                currentDistrictId = str(getattr(self.air, 'districtId', ''))
                targetTokens = [token.strip().lower() for token in target.replace(';', ',').split(',') if token.strip()]
                localOnly = bool(currentDistrictId) and targetTokens and all(token == currentDistrictId for token in targetTokens)
                if not localOnly:
                    permissions.append('districts')
            return permissions
        if action in ('start-multiplier-event', 'stop-multiplier-event', 'multiplier-event-status'):
            return ['events']
        return ['testing']

    def __executeAdminBookAction(self, avId, toon, accountName, roles, action, value):
        rawAction = str(action or '').strip()
        actionParts = rawAction.split('|')
        action = actionParts[0].strip().lower()
        actionPayload = actionParts[1:]
        try:
            value = int(value)
        except Exception:
            value = 0

        requiredPermissions = self.__getAdminBookActionPermissions(action, actionPayload)
        if not self.__adminBookHasPermissions(roles, requiredPermissions):
            self.notify.warning('Rejected admin book action from %s: account "%s" lacks %s for %s.' % (
                avId, accountName, ','.join(requiredPermissions), action))
            self.__sendAdminBookResponse(toon, 'not authorized for %s.' % ', '.join(requiredPermissions))
            self.__logAdminBookAction(avId, toon, accountName, roles, rawAction, value, 'permission denied: %s' % ','.join(requiredPermissions))
            return

        result = 'ok'
        try:
            if action == 'restock-gags':
                self.__restockGags(toon)
                self.__sendAdminBookResponse(toon, 'gags restocked.')
            elif action == 'refill-top-gags':
                self.__refillTopGagsDown(toon)
            elif action == 'fill-beans':
                toon.b_setMoney(toon.getMaxMoney())
                self.__sendAdminBookResponse(toon, 'jellybean jar filled.')
            elif action == 'unlock-gag':
                if not self.__isValidTrack(value):
                    self.__sendAdminBookResponse(toon, 'invalid gag track.')
                    result = 'invalid gag track'
                    return
                self.__unlockGagTrack(toon, value)
                self.__sendAdminBookResponse(toon, '%s unlocked.' % self.__getTrackName(value))
            elif action == 'unlock-all-gags':
                toon.b_setTrackAccess([1] * ToontownBattleGlobals.NUM_GAG_TRACKS)
                for track in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
                    toon.experience.setExp(track, ToontownBattleGlobals.MaxSkill)
                toon.d_setExperience(toon.experience.makeNetString())
                self.__restockGags(toon)
                self.__sendAdminBookResponse(toon, 'all gags unlocked.')
            elif action == 'reset-gag':
                if not self.__isValidTrack(value):
                    self.__sendAdminBookResponse(toon, 'invalid gag track.')
                    result = 'invalid gag track'
                    return
                self.__resetGagTrack(toon, value)
                self.__sendAdminBookResponse(toon, '%s reset.' % self.__getTrackName(value))
            elif action == 'reset-all-gags':
                toon.b_setTrackAccess(self.__getDefaultTrackAccess())
                toon.experience.zeroOutExp()
                toon.d_setExperience(toon.experience.makeNetString())
                toon.inventory.zeroInv(killUber=1)
                toon.d_setInventory(toon.inventory.makeNetString())
                self.__sendAdminBookResponse(toon, 'all gags reset.')
            elif action == 'task-slots':
                if not 1 <= value <= ToontownGlobals.MaxQuestCarryLimit:
                    self.__sendAdminBookResponse(toon, 'task slots must be 1-%s.' % ToontownGlobals.MaxQuestCarryLimit)
                    result = 'invalid task slots'
                    return
                toon.b_setQuestCarryLimit(value)
                self.__sendAdminBookResponse(toon, 'task slots set to %s.' % value)
            elif action == 'set-laff':
                if not 1 <= value <= 125:
                    self.__sendAdminBookResponse(toon, 'laff must be 1-125.')
                    result = 'invalid laff'
                    return
                toon.b_setMaxHp(value)
                toon.b_setHp(value)
                self.__sendAdminBookResponse(toon, 'maximum laff set to %s.' % value)
            elif action == 'set-gag-limit':
                self.__setGagLimit(toon, value)
            elif action == 'set-gag-level':
                self.__setGagTrackLevel(toon, value)
            elif action == 'unlock-maps':
                self.__unlockAllMaps(toon)
            elif action == 'set-suit':
                self.__setSuit(toon, actionPayload)
            elif action == 'buy-gag':
                self.__buyGagFromAdminShop(toon, value)
            elif action == 'delete-gag':
                self.__deleteGagFromAdminShop(toon, value)
            elif action == 'gag-shop-sync':
                self.__syncAdminGagShop(toon)
            elif action == 'start-invasion':
                if actionPayload:
                    self.__startAdminInvasionFromPayload(toon, actionPayload)
                else:
                    self.__startAdminInvasion(toon, value)
            elif action == 'start-multiplier-event':
                self.__startMultiplierEventFromPayload(toon, actionPayload)
            elif action == 'stop-multiplier-event':
                self.__stopMultiplierEventFromPayload(toon, actionPayload)
            elif action == 'multiplier-event-status':
                self.__sendMultiplierEventStatus(toon)
            else:
                self.notify.warning('Unknown admin book action from %s: %s' % (avId, action))
                self.__sendAdminBookResponse(toon, 'unknown action.')
                result = 'unknown action'
        finally:
            self.__logAdminBookAction(avId, toon, accountName, roles, rawAction, value, result)

    def requestExecuteMagicWord(self, affectRange, affectType, affectExtra, lastClickedAvId, magicWord):
        avId = self.air.getAvatarIdFromSender()

        # It's not good if we can't get the avId for whatever reason
        if not avId:
            self.notify.warning('requestExecuteMagicWord: Magic Word use requested but invoker avId is non-existent!')
            return

        # We also need the Toon as well, or else this Magic Word isn't going to do much good
        toon = self.air.doId2do.get(avId)
        if not toon:
            self.notify.warning('requestExecuteMagicWord: Magic Word use requested but invoker avatar is non-existent!')
            return

        # Same thing with the Toontorial. Magic Words are strictly forbidden here
        # Tell the user they can't use it because they're in the Toontorial
        if hasattr(self.air, 'tutorialManager') and avId in self.air.tutorialManager.playerDict:
            self.generateResponse(avId=avId, responseType="Tutorial")
            return

        # Our Magic Word affectRange is either SELF (the invoker) or BOTH (invoker and a target)
        # Because of this, we should add the invoker to the target list
        targetIds = []
        if affectRange in (AFFECT_SELF, AFFECT_BOTH):
            targetIds.append(avId)

        # This Magic Word's affectRange is either OTHER (a target) or BOTH (invoker and a target)
        # However, it's also a NORMAL affectType, so it's not as if we're targeting a zone or the whole server
        # In that case, let's try to grab the single target by the lastClickedAvId provided by the invoker
        lastClickedToon = None
        if (affectRange in (AFFECT_OTHER, AFFECT_BOTH)) and affectType == AFFECT_NORMAL:
            if lastClickedAvId:
                lastClickedToon = self.air.doId2do.get(lastClickedAvId)
                if lastClickedToon:
                    targetIds.append(lastClickedAvId)
            else:
                self.generateResponse(avId=avId, responseType="NoTarget")
                return

        # The affectType is ZONE (zone the invoker is in), SERVER (the entire server), or RANK (specified access level)
        # Gather all of the Toons using whichever method this Magic Word requests
        if affectType in (AFFECT_ZONE, AFFECT_SERVER, AFFECT_RANK):
            toonIds = []
            # Iterate over a copy of every single doId on the server
            for doId in list(self.air.doId2do.keys())[:]:
                do = self.air.doId2do.get(doId)
                # We only care if our DistributedObject is a player that is NOT our invoker (we dealt with that earlier)
                if isinstance(do, DistributedPlayerAI) and do.isPlayerControlled() and do != toon:
                    # Only add the Toons that are in the same zone as the invoker
                    if affectType == AFFECT_ZONE and do.zoneId == toon.zoneId:
                        toonIds.append(doId)
                    # Add every Toon regardless of zone
                    elif affectType == AFFECT_SERVER:
                        toonIds.append(doId)
                    # Only add the Toons that have the Access Level specified when the Magic Word was used
                    elif affectType == AFFECT_RANK and do.getAccessLevel() == affectExtra:
                        toonIds.append(doId)

            # There were no Toons we could perform this Magic Word on, so let the invoker know that
            if not toonIds and not targetIds:
                self.generateResponse(avId=avId, responseType="NoTarget")
                return

            # Add the found Toons to the targetId list
            targetIds += toonIds

        # If, at this point, we still don't have any targets somehow, then let the invoker know that
        if not targetIds:
            self.generateResponse(avId=avId, responseType="NoTarget")
            return

        # Access level of the invoker
        invokerAccess = int(round(toon.getAccessLevel(), -2))

        # Access level of the selected target, if we have one
        targetAccess = 0
        if lastClickedAvId and lastClickedToon:
            targetAccess = lastClickedToon.getAccessLevel()

        # Now that we have all the avIds of who we want to target with this Magic Word, let's run some sanity checks
        # First things first, let's make sure the invoker is allowed to target who they want to target
        for targetId in targetIds:
            # Of course the invoker has access to target themselves
            if targetId == avId:
                continue
            # If our target DistributedObject doesn't exist anymore for whatever reason, just ignore them
            targetToon = self.air.doId2do.get(targetId)
            if not targetToon:
                continue
            # Get the Access Level of the target and round it to the nearest 100th
            # This kind of thing is useful for roles like BUILDER, that are technically higher than USER
            # They should have more perms than USERS, but shouldn't be allowed to target them
            targetAccess = int(round(targetToon.getAccessLevel(), -2))
            # If the Access Level of the target is greater than or equal to than that of the invoker, remove them
            if targetAccess >= invokerAccess:
                targetIds.remove(targetId)
                continue

        # Function that returns a readable name in place of the Toon's Access Level
        def getAccessName(accessLevel):
            return OTPGlobals.AccessLevelDebug2Name.get(OTPGlobals.AccessLevelInt2Name.get(accessLevel))

        # If, after the previous check, we don't have any more targets, let's inform the invoker about it
        if len(targetIds) == 0:
            # If affectType is NORMAL, let the invoker know what their Access Level is compared to their target
            if (affectRange in (AFFECT_OTHER, AFFECT_BOTH)) and affectType == AFFECT_NORMAL:
                # Parse the Access Level of the invoker and target
                parsedTargetAccess = getAccessName(targetAccess)
                parsedInvokerAccess = getAccessName(invokerAccess)
                # Create a nice little message to tell the invoker the difference between the Access Levels
                returnValue = MAGIC_WORD_RESPONSES.get("NoAccessSingleTarget")
                returnValue = returnValue.format(lastClickedToon.getName(), parsedTargetAccess, parsedInvokerAccess)
                self.generateResponse(avId=avId, responseType="Success", returnValue=returnValue)
            # Otherwise, just let the invoker know that everyone who was targeted was not allowed to be
            else:
                self.generateResponse(avId=avId, responseType="NoAccessToTarget")
            return

        # We're finally done determining everything related to the targets. Finally, let's get into the word itself
        # We start by separating the word used from it's arguments
        magicWord, args = (magicWord.split(' ', 1) + [''])[:2]

        # Get the name of the word in lowercase
        magicWord = magicWord.lower()

        # Lookup the info for this word
        magicWordInfo = MagicWordIndex[magicWord]

        # Make sure the invoker has a high enough Access Level to use this Magic Word in the first place
        # If they don't, them let them know about it
        if toon.getAccessLevel() < OTPGlobals.AccessLevelName2Int.get(magicWordInfo['access']):
            self.generateResponse(avId=avId, responseType="NoAccess")
            return

        # If a config option disables cheaty Magic Words and ours is deemed cheaty, let the invoker know
        if hasattr(self.air, 'nonCheaty') and self.air.nonCheaty:
            if not magicWordInfo['administrative']:
                self.generateResponse(avId=avId, responseType="NonCheaty")
                return

        # If the affectRange circumstance made by the invoker is not allowed, let them know about it
        # This kind of thing is good to make sure that words that shouldn't really have a particular target don't end
        # up getting used in mass. For example, you don't want to use a word intended to kill a Cog Boss on other Toons
        if affectRange not in magicWordInfo['affectRange']:
            self.generateResponse(avId=avId, responseType="RestrictionOther")
            return

        # Get the arguments the Magic Word will accept
        commandArgs = magicWordInfo['args']

        # Determine the max and min amount of arguments the word will accept
        maxArgs = len(commandArgs)
        minArgs = 0
        argList = args.split(None, maxArgs-1)
        for argSet in commandArgs:
            isRequired = argSet[ARGUMENT_REQUIRED]
            if isRequired:
                minArgs += 1

        # If we have less arguments provided than are required, let the invoker know that
        messageData = "{} argument{}"
        if len(argList) < minArgs:
            messageData = messageData.format(minArgs, "s" if minArgs != 1 else '')
            self.generateResponse(avId=avId, responseType="NotEnoughArgs", extraMessageData=messageData)
            return
        # On the other hand, if we have more than what we need, tell them that instead
        elif len(argList) > maxArgs:
            messageData = messageData.format(maxArgs, "s" if maxArgs != 1 else '')
            self.generateResponse(avId=avId, responseType="TooManyArgs", extraMessageData=messageData)
            return

        # If we have less arguments provided than the max, use the defaults of the ones not provided
        if len(argList) < maxArgs:
            for x in range(minArgs, maxArgs):
                if commandArgs[x][ARGUMENT_REQUIRED] or len(argList) >= x + 1:
                    continue
                argList.append(commandArgs[x][ARGUMENT_DEFAULT])

        # Parse through all the args we had provided
        parsedArgList = []
        for x in range(len(argList)):
            arg = argList[x]
            argType = commandArgs[x][ARGUMENT_TYPE]
            try:
                parsedArg = argType(arg)
            except:
                self.generateResponse(avId=avId, responseType="BadArgs")
                return

            parsedArgList.append(parsedArg)

        # If this is a client-sided Magic Word, execute it on the client
        if magicWordInfo['execLocation'] == EXEC_LOC_CLIENT:
            # We are only allowed to target ourselves with client-sided Magic Words
            if len(targetIds) == 1 and avId in targetIds:
                self.sendClientCommand(avId, magicWord, magicWordInfo['classname'], targetIds=targetIds,
                                       parsedArgList=parsedArgList, affectRange=affectRange, affectType=affectType,
                                       affectExtra=affectExtra, lastClickedAvId=lastClickedAvId)
            else:
                self.generateResponse(avId=avId, responseType="CannotTarget")
                return
        # But if it's a server-sided one, execute it on the server
        else:
            # Find the class associated with our Magic Word and load it
            command = magicWordInfo['class']
            command.loadWord(self.air, None, avId, targetIds, parsedArgList)
            # Execute the Magic Word and grab a return value
            returnValue = command.executeWord()
            # If we have a return value, pass it over to the invoker
            if returnValue:
                # If the word returns more than one values, assume that the word wants to teleport the target somewhere.
                if type(returnValue) is tuple:
                    teleportingAvId = avId
                    if len(returnValue) == 3:
                        teleportingAvId = returnValue[1]
                    self.sendTeleportResponse(teleportingAvId, *returnValue[-1])
                    self.generateResponse(avId=avId, responseType="Success", returnValue=returnValue[0])
                else:
                    self.generateResponse(avId=avId, responseType="Success", returnValue=returnValue)
            # Otherwise just throw a default response to them
            else:
                self.generateResponse(avId=avId, responseType="SuccessNoResp", magicWord=magicWord,
                                      parsedArgList=parsedArgList, affectRange=affectRange, affectType=affectType,
                                      affectExtra=affectExtra, lastClickedAvId=lastClickedAvId)

    def generateResponse(self, avId, responseType="BadWord", magicWord='', parsedArgList=(), returnValue='',
                         affectRange=0, affectType=0, affectExtra=0, lastClickedAvId=0, extraMessageData=''):
        # Pack up the arg list so it's ready to ship to the client
        parsedArgList = json.dumps(parsedArgList)
        # Send the invoker a response to their use of the word
        self.sendUpdateToAvatarId(avId, 'generateResponse',
                                  [responseType, magicWord, parsedArgList, returnValue, affectRange, affectType,
                                   affectExtra, lastClickedAvId, extraMessageData])

    def sendClientCommand(self, avId, word, commandName, targetIds=(), parsedArgList=(), affectRange=0, affectType=0,
                          affectExtra=0, lastClickedAvId=0):
        # Pack up the arg list so it's ready to ship to the client
        parsedArgList = json.dumps(parsedArgList)
        # Execute the Magic Word on the client, because it's a client-sided Magic Word
        self.sendUpdateToAvatarId(avId, "executeMagicWord", [word, commandName, targetIds, parsedArgList, affectRange,
                                                             affectType, affectExtra, lastClickedAvId])
    
    def sendTeleportResponse(self, avId, loaderId, whereId, how, hoodId, zoneId, targetAvId):
        self.sendUpdateToAvatarId(avId, "teleportResponse", [loaderId, whereId, how, hoodId, zoneId, targetAvId])
