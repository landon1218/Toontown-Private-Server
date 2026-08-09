"""Offline regression checks for the Group Finder wire format and listing data.

Run with ``ppython tools/test_group_finder.py``.  Nothing here starts a
district or a client; it exercises GroupFinderGlobals, GroupFinderProtocol and
the validation half of GroupFinderManagerAI directly.

The check that matters most is :func:`checkRequestSizes`.  Requests and events
ride different DC fields with different declared limits::

    server -> client   setSystemMessage(uint32, string(0-256))
    client -> server   setTalkWhisper(..., string(0-400), ...)

A request that encodes past its limit does not raise anywhere the player can
see it -- ``sendRequest`` swallows the error and the Create button simply does
nothing.  So every reachable form permutation is measured here.
"""

import os
import sys
import time
import types

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)
sys.path.insert(0, REPO)

# GroupFinderManagerAI only needs these two BotQuests progression helpers; a
# stub module avoids importing NPCToons, which wants a live AI repository.
botQuests = types.ModuleType('toontown.bots.BotQuests')
botQuests.HOOD_LAFF = {2000: (15, 25)}
botQuests.hoodRank = lambda unusedHood: 0
sys.modules['toontown.bots.BotQuests'] = botQuests

from toontown.groupfinder import GroupFinderGlobals as Globals
from toontown.groupfinder import GroupFinderProtocol as Protocol
from toontown.groupfinder.GroupFinderManagerAI import GroupFinderManagerAI

# Straight from etc/otp.dc; the constants in GroupFinderProtocol must stay
# under these with room to spare.
DC_SYSTEM_MESSAGE_LIMIT = 256
DC_TALK_WHISPER_LIMIT = 400


class FakeToon(object):
    def __init__(self, doId, name, zoneId=2000, maxHp=50):
        self.doId = doId
        self.name = name
        self.zoneId = zoneId
        self.parentId = 1
        self.maxHp = maxHp
        self.hp = maxHp
        self.battleId = 0
        self.updates = []

    def getHp(self):
        return self.hp

    def getMaxHp(self):
        return self.maxHp

    def getBattleId(self):
        return self.battleId

    def getPos(self):
        return (10.0, 20.0, 0.0)

    def getH(self):
        return 90.0

    def getName(self):
        return self.name

    def isDeleted(self):
        return False

    def sendUpdate(self, fieldName, args):
        self.updates.append((fieldName, args))


class FakeAir(object):
    def __init__(self):
        self.doId2do = {1: FakeToon(1, 'Sir Bumbleflip')}
        self.districtId = 400000000
        self.districtName = 'Sillyville'
        self.botManager = None


def makeManager():
    air = FakeAir()
    return air, GroupFinderManagerAI(air)


def formPermutations():
    """Every (activity, objective, cogType) a player can actually submit."""
    for activity in Globals.ACTIVITIES:
        cogTypes = (Globals.COG_TYPES if Globals.supportsCogType(activity)
                    else (Globals.ANY_COG_TYPE,))
        for objective in Globals.objectivesFor(activity):
            for cogType in cogTypes:
                yield activity, objective, cogType


def checkProtocolLimitsFitTheDc():
    assert Protocol.SAFE_FIELD_CHARS < DC_SYSTEM_MESSAGE_LIMIT, (
        'server events must fit setSystemMessage string(0-256)')
    assert Protocol.SAFE_REQUEST_CHARS < DC_TALK_WHISPER_LIMIT, (
        'requests must fit setTalkWhisper string(0-400)')
    print('  protocol limits fit their DC fields (%s < %s, %s < %s)' % (
        Protocol.SAFE_FIELD_CHARS, DC_SYSTEM_MESSAGE_LIMIT,
        Protocol.SAFE_REQUEST_CHARS, DC_TALK_WHISPER_LIMIT))


def checkRequestSizes():
    worst = 0
    worstPayload = None
    count = 0
    for action in ('create', 'update'):
        for activity, objective, cogType in formPermutations():
            for purpose in Globals.PURPOSES:
                for gagTrack in Globals.GAG_TRACKS:
                    for allowAI in (True, False):
                        payload = {
                            'action': action,
                            'activity': activity,
                            'objective': objective,
                            'cogType': cogType,
                            'purpose': purpose,
                            'gagTrack': gagTrack,
                            'minLaff': Globals.MAX_MIN_LAFF,
                            'allowAI': allowAI,
                        }
                        size = len(Protocol.encodeClientRequest(payload))
                        count += 1
                        if size > worst:
                            worst, worstPayload = size, payload
    assert worst <= Protocol.SAFE_REQUEST_CHARS, (
        'request of %s chars exceeds the %s guard: %s' %
        (worst, Protocol.SAFE_REQUEST_CHARS, worstPayload))
    print('  %s form permutations encode; worst request %s/%s chars' %
          (count, worst, Protocol.SAFE_REQUEST_CHARS))


def checkSnapshotChunking():
    """A maximum snapshot must chunk into DC-safe strings and round-trip."""
    groups = []
    for index in range(Globals.MAX_VISIBLE_GROUPS):
        members = [{
            'id': 100000000 + index * 4 + seat,
            'name': 'Loopy McDoodlesnout %s' % seat,
            'laff': 137, 'currentLaff': 99, 'gagLevel': 7,
            'ai': bool(seat % 2), 'leader': seat == 0,
        } for seat in range(Globals.MAX_GROUP_SIZE)]
        groups.append({
            'id': index + 1, 'leaderId': members[0]['id'],
            'leaderName': members[0]['name'],
            'activity': 'Bossbot Country Club', 'objective': 'Middle Six',
            'cogType': Globals.ANY_COG_TYPE,
            'purpose': 'Questing + Training', 'gagTrack': 'Any Gag Track',
            'minLaff': Globals.MAX_MIN_LAFF, 'allowAI': True,
            'districtId': 400000000, 'districtName': 'Sillyville',
            'streetName': 'Silly Street',
            'playgroundName': 'Toontown Central', 'readyState': '',
            'size': len(members), 'maxSize': Globals.MAX_GROUP_SIZE,
            'members': members,
        })
    snapshot = {'type': 'snapshot', 'groups': groups, 'ownGroupId': 0,
                'ownGroup': None, 'serverTime': 1700000000}
    messages = Protocol.encodeServerMessages(snapshot)
    for message in messages:
        assert len(message) <= Protocol.SAFE_FIELD_CHARS, (
            'snapshot chunk of %s chars exceeds the %s guard' %
            (len(message), Protocol.SAFE_FIELD_CHARS))

    # Reassembling every chunk must reproduce the payload exactly.
    rebuilt = None
    for message in messages:
        wire, wasChunk = Protocol._acceptServerChunk(message)
        assert wasChunk, 'a full snapshot should always chunk'
        if wire is not None:
            rebuilt = Protocol.decodeServerEvent(wire)
    assert rebuilt == snapshot, 'snapshot did not survive chunk reassembly'
    print('  %s-group snapshot -> %s chunks, reassembles intact' %
          (len(groups), len(messages)))


def checkSnapshotKeepsBuildingCoverageVisible():
    """Old facility listings cannot push playground coverage past the cap."""
    air, manager = makeManager()

    def rawGroup(groupId, activity='Other', cogType=Globals.ANY_COG_TYPE,
                 zoneId=2000, createdAt=0):
        return {
            'id': groupId, 'leaderId': 1, 'members': [1],
            'activity': activity,
            'objective': Globals.objectivesFor(activity)[0],
            'cogType': cogType, 'purpose': 'Questing',
            'gagTrack': 'Any Gag Track', 'minLaff': 0, 'allowAI': False,
            'zoneId': zoneId, 'createdAt': createdAt,
        }

    groups = [rawGroup(index + 1, createdAt=index)
              for index in range(Globals.MAX_VISIBLE_GROUPS)]
    groups.append(rawGroup(1001, 'Cog Building', 'Sellbot', 2100, 1001))
    groups.append(rawGroup(1002, 'Cog Building', 'Lawbot', 1100, 1002))
    manager.groups = dict((group['id'], group) for group in groups)
    air.doId2do[1].updates = []
    manager._GroupFinderManagerAI__sendSnapshot(1)

    rebuilt = None
    for fieldName, args in air.doId2do[1].updates:
        assert fieldName == 'setSystemMessage'
        wire, wasChunk = Protocol._acceptServerChunk(args[1])
        if wasChunk and wire is not None:
            rebuilt = Protocol.decodeServerEvent(wire)
    assert rebuilt is not None
    visibleIds = [group['id'] for group in rebuilt['groups']]
    assert len(visibleIds) == Globals.MAX_VISIBLE_GROUPS
    assert visibleIds[:2] == [1001, 1002], visibleIds[:2]
    print('  bounded snapshots reserve space for every playground/type key')


def checkCogTypeHelpers():
    assert Globals.cogTypeForTrack('s') == 'Sellbot'
    assert Globals.cogTypeForTrack('C') == 'Bossbot'
    assert Globals.cogTypeForTrack('') == Globals.ANY_COG_TYPE
    assert Globals.cogTypeForTrack(None) == Globals.ANY_COG_TYPE
    assert Globals.cogTypeForTrack('zzz') == Globals.ANY_COG_TYPE
    for cogType in Globals.COG_TRACK_TO_TYPE.values():
        assert cogType in Globals.COG_TYPES, cogType

    building = {'activity': 'Cog Building', 'objective': '4 Stories',
                'cogType': 'Sellbot'}
    assert Globals.activityLabel(building) == 'Sellbot Building'
    # The headline already says Sellbot, so the sub-line must not repeat it.
    assert Globals.objectiveLabel(building) == '4 Stories'

    street = {'activity': 'Street Cog Battle', 'objective': 'Any Cogs',
              'cogType': 'Lawbot'}
    assert Globals.activityLabel(street) == 'Street Cog Battle'
    assert 'Lawbot' in Globals.objectiveLabel(street)

    plain = {'activity': 'Cog Boss', 'objective': 'CFO',
             'cogType': Globals.ANY_COG_TYPE}
    assert Globals.activityLabel(plain) == 'Cog Boss'
    assert Globals.objectiveLabel(plain) == 'CFO'
    location = {'streetName': 'Silly Street',
                'playgroundName': 'Toontown Central',
                'districtName': 'Sillyville'}
    assert Globals.areaLabel(location) == 'Silly Street, Toontown Central'
    assert Globals.locationLabel(location) == \
        'Silly Street, Toontown Central  |  Sillyville'
    print('  Cog type helpers label buildings, streets and facilities')


def checkListingValidation():
    air, manager = makeManager()
    create = manager._GroupFinderManagerAI__create
    update = manager._GroupFinderManagerAI__updateListing

    create(1, {'activity': 'Cog Building', 'objective': '2 Stories',
               'cogType': 'Lawbot', 'purpose': 'Questing',
               'gagTrack': 'Trap', 'minLaff': 30, 'allowAI': True})
    group = manager.groups[manager.avatarGroups[1]]
    assert group['cogType'] == 'Lawbot', group
    assert manager.buildingCoverageCounts() == {(2000, 'Lawbot'): 1}
    assert manager.buildingCoverageLeaderIds() == {1}

    # Garbage never reaches a listing.
    update(1, {'activity': 'Cog Building', 'objective': '2 Stories',
               'cogType': 'Nonsensebot'})
    assert group['cogType'] == Globals.ANY_COG_TYPE, group

    # Switching to an activity with no department clears any stale tag.
    update(1, {'activity': 'Cog Building', 'objective': '2 Stories',
               'cogType': 'Cashbot'})
    assert group['cogType'] == 'Cashbot'
    update(1, {'activity': 'Cashbot Mint', 'objective': 'Coin Mint',
               'cogType': 'Cashbot'})
    assert group['activity'] == 'Cashbot Mint'
    assert group['cogType'] == Globals.ANY_COG_TYPE, group

    # An objective from another activity falls back instead of sticking.
    update(1, {'activity': 'Cog Boss', 'objective': '2 Stories'})
    assert group['objective'] == Globals.objectivesFor('Cog Boss')[0]

    # minLaff is clamped to the reachable range on both ends.
    update(1, {'activity': 'Cog Boss', 'objective': 'VP', 'minLaff': 99999})
    assert group['minLaff'] == Globals.MAX_MIN_LAFF
    update(1, {'activity': 'Cog Boss', 'objective': 'VP', 'minLaff': -5})
    assert group['minLaff'] == 0

    published = manager._GroupFinderManagerAI__publicGroup(group)
    assert 'cogType' in published, published
    assert published['districtId'] == air.districtId
    assert published['districtName'] == air.districtName
    assert published['streetName'] == 'Playground'
    assert published['playgroundName'] == 'Toontown Central'
    assert Globals.locationLabel(published) == \
        'Playground, Toontown Central  |  Sillyville'
    print('  AI validates listing fields and publishes district/street location')


def checkReadyCheck():
    air, manager = makeManager()
    air.doId2do[2] = FakeToon(2, 'Loopy Doodle')
    create = manager._GroupFinderManagerAI__create
    join = manager._GroupFinderManagerAI__join
    start = manager._GroupFinderManagerAI__startGroup
    finish = manager._GroupFinderManagerAI__finishReadyCheck

    create(1, {'activity': 'Cog Building', 'allowAI': False})
    group = manager.groups[manager.avatarGroups[1]]
    join(2, {'groupId': group['id']})
    start(1, {})
    assert group['readyCheckUntil'] > time.time()
    assert ('setSC', [manager.READY_QUESTION_SPEEDCHAT]) in \
        air.doId2do[1].updates
    assert manager.handleSpeedChat(2, manager.READY_NO_SPEEDCHAT)
    assert group['readyCheckDeclined']
    assert not group['readyCheckPassed']

    group['lastStartAt'] = time.time() - manager.START_COOLDOWN - 0.01
    group['readyCheckRetryAt'] = time.time() - 0.01
    start(1, {})
    group['readyCheckUntil'] = time.time() - 0.01
    assert finish(group, time.time())
    assert group['readyCheckPassed']
    assert ('setSC', [manager.READY_GO_SPEEDCHAT]) in air.doId2do[1].updates
    print('  leader asks with SpeedChat; No waits, silence proceeds')


def checkCategories():
    """Every activity is filed under exactly one Shticker Book section."""
    filed = {}
    for name, activities in Globals.CATEGORIES:
        assert name in Globals.CATEGORY_NAMES, name
        for activity in activities:
            assert activity in Globals.ACTIVITIES, activity
            assert activity not in filed, (
                '%s is filed under both %s and %s'
                % (activity, filed.get(activity), name))
            filed[activity] = name
    missing = [activity for activity in Globals.ACTIVITIES
               if activity not in filed]
    assert not missing, 'unfiled activities: %s' % missing

    for activity in Globals.ACTIVITIES:
        assert Globals.categoryFor(activity) == filed[activity], activity
    # An activity this table has not been taught about still lands somewhere.
    assert Globals.categoryFor('Kart Racing') == Globals.CATEGORY_NAMES[-1]
    assert Globals.categoryFor(None) == Globals.CATEGORY_NAMES[-1]

    ranks = [Globals.categoryRank(name) for name in Globals.CATEGORY_NAMES]
    assert ranks == sorted(ranks) and len(set(ranks)) == len(ranks), ranks
    assert Globals.categoryRank('Nonsense') >= len(Globals.CATEGORY_NAMES)
    print('  %s sections cover all %s activities'
          % (len(Globals.CATEGORIES), len(Globals.ACTIVITIES)))


def checkMinLaffIsReachable():
    from toontown.toonbase import ToontownGlobals
    assert Globals.MAX_MIN_LAFF <= ToontownGlobals.MaxHpLimit, (
        'a group could demand more Laff than any Toon can have')
    print('  MAX_MIN_LAFF %s <= MaxHpLimit %s' %
          (Globals.MAX_MIN_LAFF, ToontownGlobals.MaxHpLimit))


CHECKS = (
    checkProtocolLimitsFitTheDc,
    checkRequestSizes,
    checkSnapshotChunking,
    checkSnapshotKeepsBuildingCoverageVisible,
    checkCogTypeHelpers,
    checkCategories,
    checkListingValidation,
    checkReadyCheck,
    checkMinLaffIsReachable,
)

if __name__ == '__main__':
    for check in CHECKS:
        print('%s:' % check.__name__)
        check()
    print('\nAll Group Finder checks passed.')
