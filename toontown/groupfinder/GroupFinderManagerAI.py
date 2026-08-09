"""District-local, server-authoritative Group Finder service."""

import random
import time

from direct.directnotify import DirectNotifyGlobal
from direct.showbase.DirectObject import DirectObject
from direct.task import Task

from toontown.bots import BotQuests
from toontown.groupfinder import GroupFinderGlobals
from toontown.groupfinder import GroupFinderProtocol
from toontown.hood import ZoneUtil


class GroupFinderManagerAI(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('GroupFinderManagerAI')
    UPDATE_TASK = 'groupFinderManagerUpdate'
    UPDATE_PERIOD = 2.0
    # AI helpers should feel like real players finding and joining a listing,
    # not like three NPCs spawning the instant the Create button is pressed.
    # With three open slots these ranges normally produce arrivals around
    # 5-9s, 12-18s, and 19-27s after group creation.
    AI_RECRUIT_FIRST_DELAY = (5.0, 9.0)
    AI_RECRUIT_STEP_DELAY = (7.0, 9.0)
    AI_RECRUIT_RETRY_DELAY = (4.0, 6.0)
    # A bot that needs a Cog building or a Cog HQ run advertises a real public
    # listing, but it follows a deliberately different fill policy from an
    # ordinary player-created group.  Some AI teammates are attached
    # immediately, the last seat remains available to a real player for a
    # while, and only then may a final AI teammate take it.
    #
    # The two waits and the helper count are the levers over how many public
    # groups exist at once -- a listing is only visible while its leader is
    # still assembling -- so all three are PRC-overridable in __init__ and the
    # values here are just the defaults.  The Cog HQ wait used to be a
    # hardcoded thirty seconds, which was long enough for a crew to assemble
    # and leave again before anybody browsing Group Finder ever saw it.
    BOT_BUILDING_INITIAL_HELPERS = 2
    BOT_BUILDING_PLAYER_WAIT = 600.0
    BOT_BUILDING_RETRY_DELAY = (1.0, 2.0)
    BOT_FACTORY_PLAYER_WAIT = 300.0
    # Playground residents are the last-resort filler for any listing (see the
    # recruitment tiers in __tryRecruitAI).  This is how many of one
    # playground's permanent cast may be away in groups at once, so filling a
    # Cog HQ run can never empty the hood the residents exist to populate.
    RESIDENT_AWAY_MAX = 2
    AI_PROGRESSION_OVERLEVEL_GRACE = 5
    START_COOLDOWN = 5.0
    READY_CHECK_SECONDS = 5.0
    READY_RETRY_SECONDS = 8.0
    READY_QUESTION_SPEEDCHAT = 5007
    READY_YES_SPEEDCHAT = 1
    READY_NO_SPEEDCHAT = 2
    READY_GO_SPEEDCHAT = 5008
    GREETING_SPEEDCHATS = (100, 101, 102, 103, 104)
    # Raw DistributedObject parent/zone values can briefly change while the
    # client adjusts interest or crosses a visibility boundary inside one
    # street. Only disband after the leader has genuinely left the canonical
    # area for several consecutive updates.
    LEADER_LOCATION_GRACE = 6.0
    SNAPSHOT_HEARTBEAT = 10.0
    INSTANCED_ACTIVITIES = frozenset((
        'Cog Building', 'Sellbot Factory', 'Cashbot Mint',
        'Lawbot Office', 'Bossbot Country Club', 'Cog Boss'))

    def __init__(self, air):
        DirectObject.__init__(self)
        self.air = air
        # How long a bot-led listing stays open and joinable is the single
        # lever over how many public groups a browsing player sees at once: a
        # listing only exists while its leader is still assembling.
        self.BOT_BUILDING_PLAYER_WAIT = max(0.0, config.GetFloat(
            'bot-group-building-player-wait',
            GroupFinderManagerAI.BOT_BUILDING_PLAYER_WAIT))
        self.BOT_FACTORY_PLAYER_WAIT = max(0.0, config.GetFloat(
            'bot-group-cog-hq-player-wait',
            GroupFinderManagerAI.BOT_FACTORY_PLAYER_WAIT))
        # Seats an AI Toon takes up front. Lower it to spread the same bot
        # population over more simultaneous listings (and leave more open seats
        # for real players); raise it to fill each group faster.
        self.BOT_BUILDING_INITIAL_HELPERS = min(
            GroupFinderGlobals.MAX_GROUP_SIZE - 1,
            max(0, config.GetInt(
                'bot-group-initial-helpers',
                GroupFinderManagerAI.BOT_BUILDING_INITIAL_HELPERS)))
        # 0 turns the cap off entirely and lets any number of a playground's
        # residents be away in groups at the same time.
        self.RESIDENT_AWAY_MAX = max(0, config.GetInt(
            'bot-group-resident-away-max',
            GroupFinderManagerAI.RESIDENT_AWAY_MAX))
        self.groups = {}
        self.avatarGroups = {}
        self.subscribers = set()
        self.nextGroupId = 1
        self.lastHeartbeatAt = 0.0
        self.started = False

    def start(self):
        if self.started:
            return
        self.started = True
        taskMgr.doMethodLater(self.UPDATE_PERIOD, self.__update,
                              self.UPDATE_TASK)

    def destroy(self):
        if not self.started:
            return
        self.started = False
        taskMgr.remove(self.UPDATE_TASK)
        for groupId in list(self.groups):
            self.__disband(groupId, 'disbanded', leaderMoved=False)
        self.groups.clear()
        self.avatarGroups.clear()
        self.subscribers.clear()
        self.ignoreAll()

    # ------------------------------------------------------------------
    # Server-side bot building listings

    def createBotBuildingGroup(self, leaderId, numFloors=1,
                               buildingDoId=0, cogTrack='', gatherZone=0,
                               gatherPos=None, gatherHeading=None):
        """Create a public Cog-building listing led by an AI Toon.

        Client requests still use :meth:`__create`; this small server-side API
        exists because an AI Toon has no client panel from which to press the
        Create button.  Its tagged policy is intentionally local to this one
        listing, so player-led groups retain their normal staggered AI fill.

        Returns the group id, or ``0`` when the leader cannot create one.
        Calling it again for the same bot is idempotent.
        """
        try:
            leaderId = int(leaderId or 0)
        except (TypeError, ValueError):
            return 0
        existing = self.__avatarGroup(leaderId)
        if existing is not None:
            return (int(existing['id'])
                    if existing.get('botBuildingGroup') else 0)
        if not self.__isBot(leaderId):
            return 0
        leader = self.__getAvatar(leaderId)
        if not self.__avatarCanGroup(leader):
            return 0

        try:
            floors = max(1, min(5, int(numFloors or 1)))
        except (TypeError, ValueError):
            floors = 1
        objective = '%s %s' % (
            floors, 'Story' if floors == 1 else 'Stories')
        cogType = GroupFinderGlobals.cogTypeForTrack(cogTrack)
        self.__create(leaderId, {
            'activity': 'Cog Building',
            'objective': objective,
            'cogType': cogType,
            'purpose': 'Questing',
            'gagTrack': 'Any Gag Track',
            'minLaff': 0,
            'allowAI': True,
        })
        group = self.__avatarGroup(leaderId)
        if group is None:
            return 0

        now = time.time()
        group['botBuildingGroup'] = True
        group['buildingDoId'] = int(buildingDoId or 0)
        try:
            anchor = tuple(gatherPos or leader.getPos())
            if len(anchor) != 3:
                raise ValueError
            anchor = (float(anchor[0]), float(anchor[1]), float(anchor[2]))
        except (TypeError, ValueError, IndexError):
            leaderPos = leader.getPos()
            anchor = (float(leaderPos[0]), float(leaderPos[1]),
                      float(leaderPos[2]))
        try:
            group['gatherZoneId'] = int(
                gatherZone or getattr(leader, 'zoneId', 0) or 0)
        except (TypeError, ValueError):
            group['gatherZoneId'] = int(getattr(leader, 'zoneId', 0) or 0)
        group['gatherPos'] = anchor
        if gatherHeading is None:
            gatherHeading = getattr(leader, 'getH', lambda: 0.0)()
        try:
            group['gatherHeading'] = float(gatherHeading or 0.0)
        except (TypeError, ValueError):
            group['gatherHeading'] = 0.0
        group['playerWaitStartedAt'] = 0.0
        group['fallbackAt'] = 0.0
        group['botStartRequested'] = False
        group['teleportJoinedMembers'] = []
        # The normal create delay is useful for human groups, but these first
        # two teammates are meant to appear essentially at once.  Membership
        # is published immediately; their BotBrains then perform the visible
        # teleport/gather animation at the activity entrance.
        group['nextAiRecruitAt'] = now
        for unused in range(self.BOT_BUILDING_INITIAL_HELPERS):
            if not self.__tryRecruitAI(group, now, force=True):
                break
        self.__updateBotBuildingTiming(group, now)
        self.__publish()
        self.notify.info(
            'AI Toon %s created bot-led Cog-building listing %s (%s %s)' %
            (leaderId, group['id'], cogType, objective))
        return int(group['id'])

    def createBotFactoryGroup(self, leaderId,
                              activity='Sellbot Factory',
                              objective='Short Route',
                              gatherZone=0, gatherPos=None,
                              gatherHeading=None, newbieLaff=0):
        """Create a public Cog HQ facility/boss listing led by an AI Toon."""
        try:
            leaderId = int(leaderId or 0)
        except (TypeError, ValueError):
            return 0
        existing = self.__avatarGroup(leaderId)
        if existing is not None:
            return (int(existing['id'])
                    if existing.get('botFactoryGroup') else 0)
        if not self.__isBot(leaderId):
            return 0
        leader = self.__getAvatar(leaderId)
        if not self.__avatarCanGroup(leader):
            return 0

        facilityActivities = (
            'Sellbot Factory', 'Cashbot Mint', 'Lawbot Office',
            'Bossbot Country Club', 'Cog Boss')
        activity = self.__choice(
            activity, facilityActivities, 'Sellbot Factory')
        objectiveChoices = GroupFinderGlobals.objectivesFor(activity)
        objective = self.__choice(
            objective, objectiveChoices, objectiveChoices[0])
        minLaff = {
            'Sellbot Factory': {
                'Short Route': 38, 'Medium Route': 43, 'Long Route': 48},
            'Cashbot Mint': {
                'Coin Mint': 50, 'Dollar Mint': 62, 'Bullion Mint': 75},
            'Lawbot Office': {
                'Office A': 60, 'Office B': 70,
                'Office C': 80, 'Office D': 90},
            'Bossbot Country Club': {
                'Front Three': 75, 'Middle Six': 88, 'Back Nine': 100},
            'Cog Boss': {
                'VP': 50, 'CFO': 65, 'CJ': 80, 'CEO': 95},
        }.get(activity, {}).get(objective, 0)
        self.__create(leaderId, {
            'activity': activity,
            'objective': objective,
            'cogType': GroupFinderGlobals.ANY_COG_TYPE,
            'purpose': 'Questing',
            'gagTrack': 'Any Gag Track',
            'minLaff': minLaff,
            'allowAI': True,
        })
        group = self.__avatarGroup(leaderId)
        if group is None:
            return 0

        now = time.time()
        group['botFactoryGroup'] = True
        try:
            group['factoryNewbieLaff'] = max(0, int(newbieLaff or 0))
        except (TypeError, ValueError):
            group['factoryNewbieLaff'] = 0
        try:
            anchor = tuple(gatherPos or leader.getPos())
            if len(anchor) != 3:
                raise ValueError
            anchor = (float(anchor[0]), float(anchor[1]), float(anchor[2]))
        except (TypeError, ValueError, IndexError):
            leaderPos = leader.getPos()
            anchor = (float(leaderPos[0]), float(leaderPos[1]),
                      float(leaderPos[2]))
        try:
            group['gatherZoneId'] = int(
                gatherZone or getattr(leader, 'zoneId', 0) or 0)
        except (TypeError, ValueError):
            group['gatherZoneId'] = int(getattr(leader, 'zoneId', 0) or 0)
        group['gatherPos'] = anchor
        if gatherHeading is None:
            gatherHeading = getattr(leader, 'getH', lambda: 0.0)()
        try:
            group['gatherHeading'] = float(gatherHeading or 0.0)
        except (TypeError, ValueError):
            group['gatherHeading'] = 0.0
        group['playerWaitStartedAt'] = 0.0
        group['fallbackAt'] = 0.0
        group['botStartRequested'] = False
        group['teleportJoinedMembers'] = []
        group['nextAiRecruitAt'] = now
        for unused in range(self.BOT_BUILDING_INITIAL_HELPERS):
            if not self.__tryRecruitAI(group, now, force=True):
                break
        self.__updateBotBuildingTiming(group, now)
        self.__publish()
        self.notify.info(
            'AI Toon %s created bot-led %s listing %s (%s)' %
            (leaderId, activity, group['id'], objective))
        return int(group['id'])

    def joinBotBuildingGroupForTeleport(self, playerId, botId):
        """Claim a bot-led building group's reserved player seat.

        A real player who explicitly teleports to one of the three waiting AI
        Toons has clearly chosen that crew, even when they used the ordinary
        friends-list teleport button instead of opening Group Finder first.
        Treat that deliberate teleport as joining the one reserved human seat,
        but only while the listing is still waiting outside the building.
        """
        try:
            playerId = int(playerId or 0)
            botId = int(botId or 0)
        except (TypeError, ValueError):
            return False
        if not playerId or not botId or self.__isBot(playerId):
            return False

        group = self.__avatarGroup(botId)
        if (group is None or not group.get('botBuildingGroup') or
                botId not in group.get('members', ()) or
                group.get('activityStarted') or
                group.get('botStartRequested')):
            return False

        existing = self.__avatarGroup(playerId)
        if existing is not None:
            return existing is group
        if len(group.get('members', ())) >= GroupFinderGlobals.MAX_GROUP_SIZE:
            return False

        # The bot-led policy reserves exactly one seat for a real player.  Do
        # not silently move a second passer-by into a group whose human seat is
        # already claimed.
        unusedAI, humanHelpers = self.__botBuildingHelperCounts(group)
        if humanHelpers:
            return False

        player = self.__getAvatar(playerId)
        if (not self.__avatarCanGroup(player) or
                self.__maxLaff(player) < int(group.get('minLaff', 0) or 0)):
            return False
        if not self.__addMember(group, playerId):
            return False

        self.__greetNewMember(group, playerId)
        teleportMembers = group.setdefault('teleportJoinedMembers', [])
        if playerId not in teleportMembers:
            teleportMembers.append(playerId)
        group['nextAiRecruitAt'] = 0.0
        group['botStartRequested'] = False
        self.__publish()
        self.__notice(playerId, 'joined')
        self.notify.info(
            'Player %s claimed the reserved seat in bot-led building group %s '
            'by teleporting to AI Toon %s' %
            (playerId, group['id'], botId))
        return True

    def botBuildingGroupState(self, leaderId):
        """Return the stable public state consumed by ``BotBrain``.

        Wall-clock timestamps are included for logging/diagnostics; callers
        should use ``ready`` rather than comparing them to Panda's frame clock.
        """
        try:
            leaderId = int(leaderId or 0)
        except (TypeError, ValueError):
            leaderId = 0
        group = self.__avatarGroup(leaderId)
        if (group is None or group.get('leaderId') != leaderId or
                not group.get('botBuildingGroup')):
            return {
                'exists': False,
                'groupId': 0,
                'memberCount': 0,
                'aiHelpers': 0,
                'humanHelpers': 0,
                'initialHelpersReady': False,
                'playerWaitStartedAt': 0.0,
                'fallbackAt': 0.0,
                'ready': False,
                'started': False,
                'readyCheckActive': False,
            }
        self.__finishReadyCheck(group, time.time())
        self.__updateBotBuildingTiming(group, time.time())
        aiHelpers, humanHelpers = self.__botBuildingHelperCounts(group)
        memberCount = len(group.get('members', ()))
        return {
            'exists': True,
            'groupId': int(group['id']),
            'memberCount': memberCount,
            'aiHelpers': aiHelpers,
            'humanHelpers': humanHelpers,
            'initialHelpersReady': (
                aiHelpers >= self.BOT_BUILDING_INITIAL_HELPERS),
            'playerWaitStartedAt': float(
                group.get('playerWaitStartedAt', 0.0) or 0.0),
            'fallbackAt': float(group.get('fallbackAt', 0.0) or 0.0),
            'ready': memberCount >= GroupFinderGlobals.MAX_GROUP_SIZE,
            'started': bool(group.get('botStartRequested')),
            'readyCheckActive': bool(
                float(group.get('readyCheckUntil', 0.0) or 0.0)),
        }

    def startBotBuildingGroup(self, leaderId):
        """Ask the team, then press Start when nobody answers No."""
        state = self.botBuildingGroupState(leaderId)
        if not state['exists'] or not state['ready']:
            return False
        group = self.__avatarGroup(int(leaderId))
        if group.get('botStartRequested'):
            return True
        if state.get('readyCheckActive'):
            return False
        if time.time() < float(group.get('readyCheckRetryAt', 0.0) or 0.0):
            return False
        previousStart = float(group.get('lastStartAt', 0.0) or 0.0)
        self.__startGroup(int(leaderId), {})
        # Beginning the question is intentionally not "started"; BotBrain
        # keeps waiting outside until the response window completes.
        return bool(group.get('botStartRequested') and
                    float(group.get('lastStartAt', 0.0) or 0.0) >
                    previousStart)

    def cancelBotBuildingGroup(self, leaderId):
        """Remove a bot-led listing without affecting ordinary groups."""
        try:
            leaderId = int(leaderId or 0)
        except (TypeError, ValueError):
            return False
        group = self.__avatarGroup(leaderId)
        if (group is None or group.get('leaderId') != leaderId or
                not group.get('botBuildingGroup')):
            return False
        self.__disband(group['id'], 'disbanded', leaderMoved=False)
        return True

    def botFactoryGroupState(self, leaderId):
        """Return the assembly state for a bot-led factory listing."""
        try:
            leaderId = int(leaderId or 0)
        except (TypeError, ValueError):
            leaderId = 0
        group = self.__avatarGroup(leaderId)
        if (group is None or group.get('leaderId') != leaderId or
                not group.get('botFactoryGroup')):
            return {
                'exists': False,
                'groupId': 0,
                'memberCount': 0,
                'aiHelpers': 0,
                'humanHelpers': 0,
                'initialHelpersReady': False,
                'playerWaitStartedAt': 0.0,
                'fallbackAt': 0.0,
                'ready': False,
                'started': False,
                'readyCheckActive': False,
            }
        self.__finishReadyCheck(group, time.time())
        self.__updateBotBuildingTiming(group, time.time())
        aiHelpers, humanHelpers = self.__botBuildingHelperCounts(group)
        memberCount = len(group.get('members', ()))
        newbieReady = self.__factoryNewbieSatisfied(group)
        return {
            'exists': True,
            'groupId': int(group['id']),
            'memberCount': memberCount,
            'aiHelpers': aiHelpers,
            'humanHelpers': humanHelpers,
            'initialHelpersReady': (
                aiHelpers >= self.BOT_BUILDING_INITIAL_HELPERS),
            'playerWaitStartedAt': float(
                group.get('playerWaitStartedAt', 0.0) or 0.0),
            'fallbackAt': float(group.get('fallbackAt', 0.0) or 0.0),
            'ready': (memberCount >= GroupFinderGlobals.MAX_GROUP_SIZE and
                      newbieReady),
            'started': bool(group.get('botStartRequested')),
            'readyCheckActive': bool(
                float(group.get('readyCheckUntil', 0.0) or 0.0)),
        }

    def startBotFactoryGroup(self, leaderId):
        """Ask the team, then start when the normal ready check passes."""
        state = self.botFactoryGroupState(leaderId)
        if not state['exists'] or not state['ready']:
            return False
        group = self.__avatarGroup(int(leaderId))
        if group.get('botStartRequested'):
            return True
        if state.get('readyCheckActive'):
            return False
        if time.time() < float(group.get('readyCheckRetryAt', 0.0) or 0.0):
            return False
        previousStart = float(group.get('lastStartAt', 0.0) or 0.0)
        self.__startGroup(int(leaderId), {})
        return bool(group.get('botStartRequested') and
                    float(group.get('lastStartAt', 0.0) or 0.0) >
                    previousStart)

    def cancelBotFactoryGroup(self, leaderId):
        """Remove only the caller's bot-led Cog HQ activity listing."""
        try:
            leaderId = int(leaderId or 0)
        except (TypeError, ValueError):
            return False
        group = self.__avatarGroup(leaderId)
        if (group is None or group.get('leaderId') != leaderId or
                not group.get('botFactoryGroup')):
            return False
        self.__disband(group['id'], 'disbanded', leaderMoved=False)
        return True

    # ------------------------------------------------------------------
    # Private wire transport

    def handleClientMessage(self, avId, message):
        payload = GroupFinderProtocol.decodeClientRequest(message)
        if payload is None:
            return False
        avatar = self.__getAvatar(avId)
        if avatar is None:
            return True

        action = payload.get('action')
        handlers = {
            'subscribe': self.__subscribe,
            'unsubscribe': self.__unsubscribe,
            'refresh': self.__refresh,
            'create': self.__create,
            'join': self.__join,
            'leave': self.__leave,
            'kick': self.__kick,
            'disband': self.__requestDisband,
            'teleport': self.__teleport,
            'start': self.__startGroup,
            'update': self.__updateListing,
        }
        handler = handlers.get(action)
        if handler is None:
            self.__notice(avId, 'invalid')
            return True
        try:
            handler(avId, payload)
        except Exception as error:
            self.notify.warning('Request %s from %s failed: %s' %
                                (action, avId, error))
            self.__notice(avId, 'invalid')
        return True

    def __sendEvent(self, avId, payload):
        avatar = self.__getAvatar(avId)
        if avatar is None:
            self.subscribers.discard(avId)
            return False
        try:
            messages = GroupFinderProtocol.encodeServerMessages(payload)
            for message in messages:
                avatar.sendUpdate('setSystemMessage', [0, message])
            return True
        except Exception as error:
            self.notify.warning('Could not send Group Finder %s event to %s: %s' %
                                (payload.get('type', 'unknown'), avId, error))
            return False

    def __notice(self, avId, code, text=''):
        self.__sendEvent(avId, {
            'type': 'notice',
            'code': code,
            'text': text or GroupFinderGlobals.NOTICE_MESSAGES.get(code, ''),
        })

    def __subscribe(self, avId, payload):
        self.subscribers.add(avId)
        self.__sendSnapshot(avId)

    def __unsubscribe(self, avId, payload):
        self.subscribers.discard(avId)

    def __refresh(self, avId, payload):
        self.__sendSnapshot(avId)

    # ------------------------------------------------------------------
    # Group mutations

    def __create(self, avId, payload):
        if avId in self.avatarGroups:
            self.__notice(avId, 'already')
            return
        avatar = self.__getAvatar(avId)
        if not self.__avatarCanGroup(avatar):
            self.__notice(avId, 'busy')
            return

        activity = self.__choice(payload.get('activity'),
                                 GroupFinderGlobals.ACTIVITIES,
                                 GroupFinderGlobals.ACTIVITIES[0])
        objectiveChoices = GroupFinderGlobals.objectivesFor(activity)
        objective = self.__choice(payload.get('objective'), objectiveChoices,
                                  objectiveChoices[0])
        cogType = self.__cogType(activity, payload.get('cogType'))
        purpose = self.__choice(payload.get('purpose'),
                                GroupFinderGlobals.PURPOSES,
                                GroupFinderGlobals.PURPOSES[0])
        gagTrack = self.__choice(payload.get('gagTrack'),
                                 GroupFinderGlobals.GAG_TRACKS,
                                 GroupFinderGlobals.GAG_TRACKS[0])
        minLaff = self.__boundedInt(payload.get('minLaff'), 0,
                                    GroupFinderGlobals.MAX_MIN_LAFF, 0)
        allowAI = bool(payload.get('allowAI', True))

        groupId = self.nextGroupId
        self.nextGroupId += 1
        now = time.time()
        leaderPos = avatar.getPos()
        leaderHeading = float(getattr(avatar, 'getH', lambda: 0.0)())
        group = {
            'id': groupId,
            'leaderId': avId,
            'activity': activity,
            'objective': objective,
            'cogType': cogType,
            'purpose': purpose,
            'gagTrack': gagTrack,
            'minLaff': minLaff,
            'allowAI': allowAI,
            'members': [avId],
            'createdAt': now,
            'parentId': getattr(avatar, 'parentId', 0),
            'zoneId': getattr(avatar, 'zoneId', 0),
            'areaKey': self.__areaKey(getattr(avatar, 'zoneId', 0)),
            'leaderMissingSince': 0.0,
            'leaderMovedSince': 0.0,
            'lastAiRecruitAt': 0.0,
            'nextAiRecruitAt': (
                now + random.uniform(*self.AI_RECRUIT_FIRST_DELAY)
                if allowAI else 0.0),
            'lastStartAt': 0.0,
            'activityStarted': False,
            'activityEntered': False,
            'activityStartedAt': 0.0,
            'activityZoneId': 0,
            'activityAreaKey': None,
            'elevatorId': 0,
            'gatherZoneId': int(getattr(avatar, 'zoneId', 0) or 0),
            'gatherPos': (float(leaderPos[0]), float(leaderPos[1]),
                          float(leaderPos[2])),
            'gatherHeading': leaderHeading,
            'readyCheckStartedAt': 0.0,
            'readyCheckUntil': 0.0,
            'readyCheckRetryAt': 0.0,
            'readyCheckDeclined': False,
            'readyCheckResponses': set(),
            'readyCheckPassed': False,
            'greetedMembers': set((avId,)),
            'activityDisbandPending': False,
        }
        self.groups[groupId] = group
        self.avatarGroups[avId] = groupId
        # Publish the authoritative group first; the small success notice then
        # follows it instead of masking a failed/late snapshot on the client.
        self.__publish()
        self.__notice(avId, 'created')
        self.notify.info('%s created Group Finder listing %s (%s / %s / %s)' %
                         (avId, groupId, activity, cogType, objective))

    def __join(self, avId, payload):
        if avId in self.avatarGroups:
            self.__notice(avId, 'already')
            return
        group = self.__payloadGroup(payload)
        if group is None:
            self.__notice(avId, 'missing')
            return
        avatar = self.__getAvatar(avId)
        if not self.__avatarCanGroup(avatar):
            self.__notice(avId, 'busy')
            return
        if len(group['members']) >= GroupFinderGlobals.MAX_GROUP_SIZE:
            self.__notice(avId, 'full')
            return
        if self.__maxLaff(avatar) < group['minLaff']:
            self.__notice(avId, 'laff')
            return
        self.__addMember(group, avId)
        self.__greetNewMember(group, avId)
        self.__publish()
        self.__notice(avId, 'joined')

    def __leave(self, avId, payload):
        group = self.__avatarGroup(avId)
        if group is None:
            self.__notice(avId, 'missing')
            return
        if group['leaderId'] == avId:
            self.__disband(group['id'], 'disbanded', leaderMoved=False)
            return
        self.__removeMember(group, avId, forceBotRelease=True)
        self.__notice(avId, 'left')
        self.__publish()

    def __kick(self, avId, payload):
        group = self.__avatarGroup(avId)
        if group is None or group['leaderId'] != avId:
            self.__notice(avId, 'leaderOnly')
            return
        targetId = self.__boundedInt(payload.get('avatarId'), 1, 0xFFFFFFFF, 0)
        if not targetId or targetId == avId or targetId not in group['members']:
            self.__notice(avId, 'invalid')
            return
        self.__removeMember(group, targetId, forceBotRelease=True)
        self.__notice(targetId, 'kicked')
        self.__publish()

    def __requestDisband(self, avId, payload):
        group = self.__avatarGroup(avId)
        if group is None or group['leaderId'] != avId:
            self.__notice(avId, 'leaderOnly')
            return
        self.__disband(group['id'], 'disbanded', leaderMoved=False)

    def __updateListing(self, avId, payload):
        group = self.__avatarGroup(avId)
        if group is None or group['leaderId'] != avId:
            self.__notice(avId, 'leaderOnly')
            return
        activity = self.__choice(payload.get('activity'),
                                 GroupFinderGlobals.ACTIVITIES,
                                 group['activity'])
        objectiveChoices = GroupFinderGlobals.objectivesFor(activity)
        group['activity'] = activity
        group['objective'] = self.__choice(payload.get('objective'),
                                           objectiveChoices,
                                           objectiveChoices[0])
        group['cogType'] = self.__cogType(activity, payload.get('cogType'))
        group['purpose'] = self.__choice(payload.get('purpose'),
                                         GroupFinderGlobals.PURPOSES,
                                         group['purpose'])
        group['gagTrack'] = self.__choice(payload.get('gagTrack'),
                                          GroupFinderGlobals.GAG_TRACKS,
                                          group['gagTrack'])
        group['minLaff'] = self.__boundedInt(payload.get('minLaff'), 0,
                                             GroupFinderGlobals.MAX_MIN_LAFF,
                                             group['minLaff'])
        previouslyAllowedAI = bool(group.get('allowAI'))
        group['allowAI'] = bool(payload.get('allowAI', group['allowAI']))
        if group['allowAI'] and not previouslyAllowedAI:
            group['nextAiRecruitAt'] = (
                time.time() + random.uniform(*self.AI_RECRUIT_FIRST_DELAY))
        elif not group['allowAI']:
            group['nextAiRecruitAt'] = 0.0
        self.__resetReadyCheck(group)
        self.__publish()

    def __teleport(self, avId, payload):
        group = self.__avatarGroup(avId)
        if group is None or group['leaderId'] == avId:
            self.__notice(avId, 'teleportDenied')
            return
        member = self.__getAvatar(avId)
        leader = self.__getAvatar(group['leaderId'])
        if (not self.__avatarCanTeleport(member)
                or not self.__avatarCanTeleport(leader)
                or self.__areaKey(getattr(leader, 'zoneId', 0)) !=
                group.get('areaKey')):
            self.__notice(avId, 'teleportDenied')
            return
        self.__sendTeleportToLeader(avId, group, leader)

    def __startGroup(self, avId, payload):
        group = self.__avatarGroup(avId)
        if group is None or group['leaderId'] != avId:
            self.__notice(avId, 'leaderOnly')
            return
        if len(group['members']) < 2:
            self.__notice(avId, 'startWaiting')
            return

        now = time.time()
        if float(group.get('readyCheckUntil', 0.0) or 0.0):
            # A second Start press should never restart or extend an active
            # question. If its window just elapsed, finish that same check.
            self.__finishReadyCheck(group, now)
            return
        if now - float(group.get('lastStartAt', 0.0)) < self.START_COOLDOWN:
            self.__notice(avId, 'startCooldown')
            return
        if now < float(group.get('readyCheckRetryAt', 0.0) or 0.0):
            self.__notice(avId, 'startCooldown')
            return

        leader = self.__getAvatar(group['leaderId'])
        if (not self.__avatarCanTeleport(leader)
                or self.__areaKey(getattr(leader, 'zoneId', 0)) !=
                group.get('areaKey')):
            self.__notice(avId, 'startBusy')
            return

        members = []
        for memberId in list(group['members']):
            member = self.__getAvatar(memberId)
            if member is None or not self.__avatarCanTeleport(member):
                self.__notice(avId, 'startBusy')
                return
            members.append((memberId, member))

        group['lastStartAt'] = now
        group['readyCheckStartedAt'] = now
        group['readyCheckUntil'] = now + self.READY_CHECK_SECONDS
        group['readyCheckRetryAt'] = 0.0
        group['readyCheckDeclined'] = False
        group['readyCheckResponses'] = set()
        group['readyCheckPassed'] = False
        group['botStartRequested'] = False

        # Use the stock Boarding Group SpeedChat vocabulary. AI members answer
        # Yes immediately; real players have the full check window to say No.
        self.__saySpeedChat(group['leaderId'],
                            self.READY_QUESTION_SPEEDCHAT)
        for memberId, unusedMember in members:
            if memberId == group['leaderId']:
                continue
            if self.__isBot(memberId):
                group['readyCheckResponses'].add(memberId)
                self.__saySpeedChat(memberId, self.READY_YES_SPEEDCHAT)
        for memberId, unusedMember in members:
            self.__notice(memberId, 'readyCheck')
        self.__publish()

    def __gatherGroup(self, group, members, now):
        """Freeze the entrance formation and send every member there."""
        leader = self.__getAvatar(group['leaderId'])
        if leader is None:
            return False

        # Start is pressed while the leader stands beside the chosen elevator.
        # Freeze that exact spot as the activity anchor; helpers can sit there
        # without following the leader into circles around the entrance.
        leaderPos = leader.getPos()
        group['gatherZoneId'] = int(getattr(leader, 'zoneId', 0) or 0)
        group['gatherPos'] = (float(leaderPos[0]), float(leaderPos[1]),
                              float(leaderPos[2]))
        group['gatherHeading'] = float(
            getattr(leader, 'getH', lambda: 0.0)())
        # A member attached by the ordinary friends-list teleport is already
        # loading this exact bot/zone.  Do not send a second Group Finder
        # teleport on top of that handshake; duplicate teleport movies can
        # leave the client in a transition while the leader starts boarding.
        alreadyTeleporting = set(group.pop('teleportJoinedMembers', ()))
        botManager = getattr(self.air, 'botManager', None)
        for memberId, member in members:
            if memberId == group['leaderId']:
                continue
            if botManager is not None and botManager.isBot(memberId):
                brain = botManager.activeBots.get(memberId)
                if brain is not None:
                    try:
                        slotIndex = max(1, group['members'].index(memberId))
                        brain.gatherForGroupFinder(
                            group['leaderId'],
                            gatherZone=group['gatherZoneId'],
                            gatherPos=group['gatherPos'],
                            gatherHeading=group['gatherHeading'],
                            slotIndex=slotIndex)
                    except Exception as error:
                        self.notify.warning('Could not gather Group Finder bot %s: %s' %
                                            (memberId, error))
                continue
            if memberId not in alreadyTeleporting:
                self.__sendTeleportToLeader(memberId, group, leader)

        for memberId, unusedMember in members:
            self.__notice(memberId, 'started')
        group['readyCheckPassed'] = True
        group['botStartRequested'] = self.__isBotManagedGroup(group)
        self.__saySpeedChat(group['leaderId'], self.READY_GO_SPEEDCHAT)
        self.__publish()
        return True

    def __finishReadyCheck(self, group, now):
        """Advance one active ready check and gather when nobody said No."""
        until = float(group.get('readyCheckUntil', 0.0) or 0.0)
        if not until:
            return bool(group.get('readyCheckPassed'))
        if not group.get('readyCheckDeclined') and now < until:
            return False

        group['readyCheckUntil'] = 0.0
        if group.get('readyCheckDeclined'):
            group['readyCheckPassed'] = False
            group['botStartRequested'] = False
            group['readyCheckRetryAt'] = now + self.READY_RETRY_SECONDS
            for memberId in list(group.get('members', ())):
                self.__notice(memberId, 'readyDeclined')
            self.__publish()
            return False

        leader = self.__getAvatar(group['leaderId'])
        members = []
        if (leader is None or not self.__avatarCanTeleport(leader)
                or self.__areaKey(getattr(leader, 'zoneId', 0)) !=
                group.get('areaKey')):
            self.__notice(group['leaderId'], 'startBusy')
            group['readyCheckRetryAt'] = now + self.READY_RETRY_SECONDS
            return False
        for memberId in list(group.get('members', ())):
            member = self.__getAvatar(memberId)
            if member is None or not self.__avatarCanTeleport(member):
                self.__notice(group['leaderId'], 'startBusy')
                group['readyCheckRetryAt'] = now + self.READY_RETRY_SECONDS
                return False
            members.append((memberId, member))
        return self.__gatherGroup(group, members, now)

    def handleSpeedChat(self, avId, msgId):
        """Record a real group member's Yes/No during the ready check."""
        try:
            avId = int(avId or 0)
            msgId = int(msgId)
        except (TypeError, ValueError):
            return False
        if msgId not in (self.READY_YES_SPEEDCHAT,
                         self.READY_NO_SPEEDCHAT):
            return False
        group = self.__avatarGroup(avId)
        if (group is None or avId == group.get('leaderId')
                or not float(group.get('readyCheckUntil', 0.0) or 0.0)):
            return False

        now = time.time()
        if now > float(group.get('readyCheckUntil', 0.0) or 0.0):
            self.__finishReadyCheck(group, now)
            return False
        responses = group.setdefault('readyCheckResponses', set())
        responses.add(avId)
        if msgId == self.READY_NO_SPEEDCHAT:
            group['readyCheckDeclined'] = True
            group['readyCheckUntil'] = now
            self.__finishReadyCheck(group, now)
        return True

    def __sendTeleportToLeader(self, avId, group, leader):
        zoneId = int(getattr(leader, 'zoneId', 0))
        return self.__sendEvent(avId, {
            'type': 'teleport',
            'leaderId': int(group['leaderId']),
            'shardId': int(self.air.districtId),
            'hoodId': int(ZoneUtil.getHoodId(zoneId)),
            'zoneId': zoneId,
        })

    def handleElevatorBoarded(self, elevator, avId):
        """Use the stock group-boarding show to seat the entire listing."""
        group = self.__avatarGroup(avId)
        if (group is None or int(group.get('leaderId', 0)) != int(avId)
                or group.get('activity') not in self.INSTANCED_ACTIVITIES):
            return 0
        if not getattr(elevator, 'accepting', 0):
            return 0
        if elevator.findAvatar(avId) is None:
            return 0

        botManager = getattr(self.air, 'botManager', None)
        membersToBoard = []
        for memberId in list(group['members']):
            if memberId == avId or elevator.findAvatar(memberId) is not None:
                continue
            member = self.__getAvatar(memberId)
            brain = (botManager.activeBots.get(memberId)
                     if botManager is not None and self.__isBot(memberId)
                     else None)
            try:
                valid = (member is not None and member.getBattleId() == 0
                         and member.getHp() > 0
                         and elevator.avIsOKToBoard(member))
            except Exception:
                valid = False
            if self.__isBot(memberId) and brain is None:
                valid = False
            if not valid:
                self.__cancelGroupBoard(elevator, group, avId)
                return 0
            membersToBoard.append((memberId, member, brain))

        if len(membersToBoard) > elevator.countOpenSeats():
            self.__cancelGroupBoard(elevator, group, avId)
            return 0

        group['activityStarted'] = True
        group['activityStartedAt'] = time.time()
        group['elevatorId'] = int(getattr(elevator, 'doId', 0) or 0)

        boarded = 0
        for memberId, member, brain in membersToBoard:
            try:
                if brain is not None and group.get('activity') == 'Cog Building':
                    if not botManager.boardCogBuilding(
                            brain, elevator, wantBoardingShow=1):
                        raise RuntimeError('bot boarding was rejected')
                else:
                    # BoardingGroupShow runs nearby Toons to the entrance and
                    # teleports distant ones there before seating them. This is
                    # the same established path used by Boarding Parties.
                    elevator.partyAvatarBoard(
                        member, wantBoardingShow=1)
                    if elevator.findAvatar(memberId) is None:
                        raise RuntimeError('party boarding was rejected')
                boarded += 1
            except Exception as error:
                self.notify.warning(
                    'Could not board Group Finder member %s with leader %s: %s' %
                    (memberId, avId, error))
                self.__cancelGroupBoard(elevator, group, avId)
                return 0

        # A helper may already have stepped onto the car before the leader.
        # Make sure those AI Toons enter the normal building FSM too.
        if botManager is not None and group.get('activity') == 'Cog Building':
            for memberId in list(group['members']):
                if memberId == avId or not self.__isBot(memberId):
                    continue
                if elevator.findAvatar(memberId) is None:
                    continue
                brain = botManager.activeBots.get(memberId)
                if brain is not None:
                    try:
                        if not brain.groupFinderBuildingBoarded(
                                avId, elevator):
                            raise RuntimeError(
                                'bot building handoff was rejected')
                    except Exception as error:
                        self.notify.warning(
                            'Could not hand Group Finder AI Toon %s to '
                            'building %s: %s' %
                            (memberId, getattr(elevator, 'bldgDoId', 0),
                             error))
                        self.__cancelGroupBoard(elevator, group, avId)
                        return 0

        # Defer a fraction of a second so Boarding Party group-show code can
        # finish seating members first. The listing disappears before the
        # elevator transition, but no Toon is released or teleported away.
        if not group.get('activityDisbandPending'):
            group['activityDisbandPending'] = True
            taskName = 'groupFinderActivityEntry-%s' % group['id']
            taskMgr.remove(taskName)
            taskMgr.doMethodLater(
                0.35, self.__finishActivityEntry, taskName,
                extraArgs=[group['id'], int(getattr(elevator, 'doId', 0) or 0),
                           int(avId)], appendTask=True)
        return boarded

    def __cancelGroupBoard(self, elevator, group, leaderId):
        """Keep a failed all-member board from sending the leader in alone."""
        group['activityStarted'] = False
        group['activityStartedAt'] = 0.0
        group['elevatorId'] = 0
        for memberId in list(group.get('members', ())):
            if elevator.findAvatar(memberId) is None:
                continue
            try:
                elevator.acceptExiter(memberId)
            except Exception:
                pass
        self.__notice(leaderId, 'boardBusy')

    def __finishActivityEntry(self, groupId, elevatorId, leaderId, task):
        group = self.groups.get(groupId)
        elevator = self.air.doId2do.get(elevatorId)
        if group is None:
            return Task.done
        group['activityDisbandPending'] = False
        if (elevator is None or elevator.isDeleted() or
                elevator.findAvatar(leaderId) is None):
            # The leader stepped back out before entry committed. Keep the
            # listing usable and allow another boarding attempt.
            group['activityStarted'] = False
            group['activityStartedAt'] = 0.0
            group['elevatorId'] = 0
            return Task.done
        self.__disbandForActivity(groupId)
        return Task.done

    # ------------------------------------------------------------------
    # Membership helpers / AI participation
    # ------------------------------------------------------------------

    def __addMember(self, group, avId):
        if avId in self.avatarGroups or avId in group['members']:
            return False
        self.__resetReadyCheck(group)
        group['members'].append(avId)
        self.avatarGroups[avId] = group['id']
        return True

    def __resetReadyCheck(self, group):
        """Cancel readiness whenever the advertised team changes."""
        group['readyCheckStartedAt'] = 0.0
        group['readyCheckUntil'] = 0.0
        group['readyCheckRetryAt'] = 0.0
        group['readyCheckDeclined'] = False
        group['readyCheckResponses'] = set()
        group['readyCheckPassed'] = False
        group['botStartRequested'] = False

    def __saySpeedChat(self, avId, msgId):
        avatar = self.__getAvatar(avId)
        if avatar is None:
            return False
        try:
            avatar.sendUpdate('setSC', [int(msgId)])
            return True
        except Exception:
            return False

    def __greetNewMember(self, group, newMemberId):
        """Have every assembled AI Toon welcome one visibly arrived member."""
        greetedMembers = group.setdefault(
            'greetedMembers', set((group.get('leaderId'),)))
        if newMemberId in greetedMembers:
            return False
        member = self.__getAvatar(newMemberId)
        if member is None or not self.__memberAtGatherPoint(group, member):
            return False
        for memberId in list(group.get('members', ())):
            if memberId == newMemberId or not self.__isBot(memberId):
                continue
            self.__saySpeedChat(
                memberId, random.choice(self.GREETING_SPEEDCHATS))
        if self.__isBot(newMemberId):
            self.__saySpeedChat(
                newMemberId, random.choice(self.GREETING_SPEEDCHATS))
        greetedMembers.add(newMemberId)
        return True

    def handleMemberArrived(self, leaderId, memberId):
        """Arrival callback used by clientless AI Toon teleport movement."""
        group = self.__avatarGroup(memberId)
        if (group is None or int(group.get('leaderId', 0) or 0) !=
                int(leaderId or 0)):
            return False
        return self.__greetNewMember(group, memberId)

    def __memberAtGatherPoint(self, group, member):
        try:
            gatherZone = int(group.get(
                'gatherZoneId', group.get('zoneId', 0)) or 0)
            if self.__areaKey(member.zoneId) != self.__areaKey(gatherZone):
                return False
            target = tuple(group.get('gatherPos') or ())
            if len(target) != 3:
                return True
            pos = member.getPos()
            dx = float(target[0]) - float(pos[0])
            dy = float(target[1]) - float(pos[1])
            return dx * dx + dy * dy <= 625.0
        except Exception:
            return False

    def __botBuildingHelperCounts(self, group):
        """Return ``(AI helpers, human helpers)`` excluding the leader."""
        aiHelpers = 0
        humanHelpers = 0
        leaderId = int(group.get('leaderId', 0) or 0)
        for memberId in group.get('members', ()):
            if int(memberId or 0) == leaderId:
                continue
            if self.__isBot(memberId):
                aiHelpers += 1
            else:
                humanHelpers += 1
        return aiHelpers, humanHelpers

    @staticmethod
    def __isBotManagedGroup(group):
        return bool(group.get('botBuildingGroup') or
                    group.get('botFactoryGroup'))

    def __updateBotBuildingTiming(self, group, now):
        """Maintain a bot-led activity's player-only fourth-seat window."""
        if not self.__isBotManagedGroup(group):
            return
        aiHelpers, humanHelpers = self.__botBuildingHelperCounts(group)
        if humanHelpers:
            # A real player claimed the reserved seat.  Keep any already
            # established timestamp for diagnostics, but it no longer gates
            # filling: the group can recruit whatever initial AI is missing.
            return
        if aiHelpers < self.BOT_BUILDING_INITIAL_HELPERS:
            # The window begins only when both promised initial helpers really
            # are members.  If one disconnects before then, a replacement is
            # recruited first and receives a fresh full window.
            group['playerWaitStartedAt'] = 0.0
            group['fallbackAt'] = 0.0
            return
        if not float(group.get('playerWaitStartedAt', 0.0) or 0.0):
            group['playerWaitStartedAt'] = now
            waitSeconds = (self.BOT_FACTORY_PLAYER_WAIT
                           if group.get('botFactoryGroup')
                           else self.BOT_BUILDING_PLAYER_WAIT)
            group['fallbackAt'] = now + waitSeconds
            self.notify.info(
                'Bot-led activity group %s has two AI helpers; reserving its '
                'last seat for a real player until %.3f' %
                (group['id'], group['fallbackAt']))

    def __botBuildingRecruitAllowed(self, group, now):
        """Whether this tagged group may add another AI at ``now``."""
        self.__updateBotBuildingTiming(group, now)
        aiHelpers, humanHelpers = self.__botBuildingHelperCounts(group)
        if humanHelpers:
            # A player joined early; finish assembling the requested initial
            # AI contingent if there is still room.
            return aiHelpers < self.BOT_BUILDING_INITIAL_HELPERS
        if aiHelpers < self.BOT_BUILDING_INITIAL_HELPERS:
            return True
        fallbackAt = float(group.get('fallbackAt', 0.0) or 0.0)
        if fallbackAt and now < fallbackAt:
            group['nextAiRecruitAt'] = fallbackAt
            return False
        # The player window elapsed without a human member.  One last AI may
        # now fill the fourth and final seat.
        return aiHelpers < GroupFinderGlobals.MAX_GROUP_SIZE - 1

    def __removeMember(self, group, avId, forceBotRelease=False):
        self.__resetReadyCheck(group)
        group.setdefault('greetedMembers', set()).discard(avId)
        if avId in group['members']:
            group['members'].remove(avId)
        teleportMembers = group.get('teleportJoinedMembers')
        if teleportMembers and avId in teleportMembers:
            teleportMembers.remove(avId)
        self.avatarGroups.pop(avId, None)
        self.__releaseBot(avId, group, forceBotRelease)
        if self.__isBotManagedGroup(group):
            # A group that changed after Start must gather/start again once a
            # replacement arrives.  Recalculate whether that replacement is
            # an initial helper or the post-window fallback immediately.
            group['botStartRequested'] = False
            now = time.time()
            self.__updateBotBuildingTiming(group, now)
            aiHelpers, humanHelpers = self.__botBuildingHelperCounts(group)
            fallbackAt = float(group.get('fallbackAt', 0.0) or 0.0)
            if (not humanHelpers and
                    aiHelpers >= self.BOT_BUILDING_INITIAL_HELPERS and
                    fallbackAt > now):
                group['nextAiRecruitAt'] = fallbackAt
            else:
                group['nextAiRecruitAt'] = now
            return
        # A vacated slot is filled after a short, visible delay. This applies
        # equally to a kicked AI, a disconnected helper, or a human leaving.
        if (group.get('allowAI') and not group.get('activityStarted') and
                len(group.get('members', ())) < GroupFinderGlobals.MAX_GROUP_SIZE):
            now = time.time()
            replacementAt = now + random.uniform(*self.AI_RECRUIT_FIRST_DELAY)
            currentAt = float(group.get('nextAiRecruitAt', 0.0) or 0.0)
            if not currentAt or currentAt <= now:
                group['nextAiRecruitAt'] = replacementAt

    def __disband(self, groupId, noticeCode, leaderMoved=False):
        group = self.groups.pop(groupId, None)
        if group is None:
            return
        members = list(group['members'])
        for memberId in members:
            self.avatarGroups.pop(memberId, None)
            # When the leader entered the advertised elevator with an AI Toon,
            # let that bot continue through the activity.  Manual disbands,
            # kicks, disconnects, and same-zone removals release it immediately.
            self.__releaseBot(memberId, group, not leaderMoved)
            self.__notice(memberId, noticeCode)
        self.__publish()
        self.notify.info('Disbanded Group Finder listing %s' % groupId)

    def __disbandForActivity(self, groupId):
        """Remove the listing while preserving every participant in-place."""
        group = self.groups.pop(groupId, None)
        if group is None:
            return False
        members = list(group.get('members', ()))
        botManager = getattr(self.air, 'botManager', None)
        elevator = self.air.doId2do.get(int(group.get('elevatorId', 0) or 0))
        for memberId in members:
            self.avatarGroups.pop(memberId, None)
            if botManager is not None and botManager.isBot(memberId):
                brain = botManager.activeBots.get(memberId)
                if brain is not None:
                    # Only preserve helpers that actually entered the activity.
                    # A failed qualification or full elevator must not strand a
                    # seated AI outside in the detached activity state.
                    inActivity = False
                    try:
                        inActivity = (elevator is not None and
                                      not elevator.isDeleted() and
                                      elevator.findAvatar(memberId) is not None)
                    except Exception:
                        inActivity = False
                    if not inActivity:
                        bot = self.__getAvatar(memberId)
                        if bot is not None:
                            try:
                                botArea = self.__areaKey(bot.zoneId)
                                inActivity = (botArea != group.get('areaKey') and
                                              botArea[0] == 'dynamic')
                            except Exception:
                                pass
                    try:
                        if inActivity:
                            brain.detachGroupFinderForActivity(group['leaderId'])
                        else:
                            brain.leaveGroupFinder(
                                group['leaderId'], group['zoneId'], force=True)
                    except Exception as error:
                        self.notify.warning(
                            'Could not release Group Finder AI Toon %s on activity start: %s' %
                            (memberId, error))
            self.__notice(memberId, 'disbanded')
        self.__publish()
        self.notify.info(
            'Disbanded Group Finder listing %s on activity entry; participants remain' %
            groupId)
        return True

    def __releaseBot(self, avId, group, force):
        botManager = getattr(self.air, 'botManager', None)
        if botManager is None or not botManager.isBot(avId):
            return
        brain = botManager.activeBots.get(avId)
        if brain is None:
            return
        try:
            brain.leaveGroupFinder(group['leaderId'], group['zoneId'], force)
        except Exception as error:
            self.notify.debug('Could not release Group Finder bot %s: %s' %
                              (avId, error))

    @staticmethod
    def __groupCogHqDept(group):
        """The Cog department this listing belongs to, or '' for street work."""
        from toontown.bots import BotCogHQ
        activity = group.get('activity', '')
        if activity == 'Cog Boss':
            return BotCogHQ.DEPT_BY_BOSS.get(group.get('objective', ''), '')
        return BotCogHQ.deptForActivity(activity)

    def __residentsAway(self, botManager):
        """{home playground: residents currently committed to some group}.

        A playground resident that answers a Cog HQ listing is gone from its
        playground for the length of a facility run, which is exactly the
        opposite of what a permanent playground cast is for.  Counting them
        here is what lets __tryRecruitAI stop before a hood is emptied.
        """
        away = {}
        for avId in list(self.avatarGroups):
            try:
                if not botManager.isResidentBot(avId):
                    continue
                brain = botManager.activeBots.get(avId)
                if brain is None:
                    continue
                zone = int(getattr(brain, 'homeZone', 0) or 0)
            except Exception:
                continue
            away[zone] = away.get(zone, 0) + 1
        return away

    def __tryRecruitAI(self, group, now, force=False):
        if not group['allowAI'] or len(group['members']) >= GroupFinderGlobals.MAX_GROUP_SIZE:
            group['nextAiRecruitAt'] = 0.0
            return 0
        leader = self.__getAvatar(group['leaderId'])
        botManagedGroup = self.__isBotManagedGroup(group)
        if (leader is None or
                (self.__isBot(group['leaderId']) and not botManagedGroup)):
            return 0
        if botManagedGroup and group.get('botStartRequested'):
            return 0
        if (botManagedGroup and
                not self.__botBuildingRecruitAllowed(group, now)):
            return 0
        nextRecruitAt = float(group.get('nextAiRecruitAt', 0.0) or 0.0)
        if not nextRecruitAt:
            delay = (self.BOT_BUILDING_RETRY_DELAY if botManagedGroup
                     else self.AI_RECRUIT_FIRST_DELAY)
            group['nextAiRecruitAt'] = now + random.uniform(*delay)
            return 0
        if not force and now < nextRecruitAt:
            return 0
        group['lastAiRecruitAt'] = now

        botManager = getattr(self.air, 'botManager', None)
        if botManager is None:
            delay = (self.BOT_BUILDING_RETRY_DELAY if botManagedGroup
                     else self.AI_RECRUIT_RETRY_DELAY)
            group['nextAiRecruitAt'] = now + random.uniform(*delay)
            return 0

        requiredLaff, requiredGagLevel = self.__aiRequirements(group, leader)
        targetHood, targetLow, targetHigh = self.__aiProgressionBand(
            group, leader, requiredLaff)
        targetCenter = (targetLow + targetHigh) / 2.0
        newbieLaff = int(group.get('factoryNewbieLaff', 0) or 0)
        needsNewbie = (newbieLaff > 0 and
                       not self.__factoryNewbieSatisfied(group))
        maximumLaff = targetHigh + self.AI_PROGRESSION_OVERLEVEL_GRACE
        if group.get('activity') in (
                'Sellbot Factory', 'Cashbot Mint', 'Lawbot Office',
                'Bossbot Country Club', 'Cog Boss'):
            # Cog HQ instances are endgame team content, not neighborhood
            # street listings.  A stronger eligible Toon is a valid fallback
            # when the district has no helper in the narrow preferred band.
            maximumLaff = max(
                maximumLaff, GroupFinderGlobals.MAX_MIN_LAFF)
        candidates = []
        rejected = 0
        rejectedOverlevel = 0
        rejectedRemote = 0
        residentsAway = self.__residentsAway(botManager)
        # Resolved once per attempt rather than once per candidate: both of
        # these walk the whole roster.
        try:
            residentIds = botManager.residentIds()
        except Exception:
            residentIds = set()
        try:
            crewDepts = botManager.cogHqDepts()
        except Exception:
            crewDepts = {}
        groupDept = self.__groupCogHqDept(group)
        for botId, brain in list(botManager.activeBots.items()):
            if botId in self.avatarGroups:
                continue
            toon = getattr(brain, 'toon', None)
            if toon is None:
                continue
            try:
                if not brain.readyForGroupFinder(
                        group['leaderId'], requiredLaff, requiredGagLevel):
                    rejected += 1
                    continue
            except Exception:
                rejected += 1
                continue
            if not self.__toonCanEnterBoss(group, toon):
                rejected += 1
                continue
            maxLaff, gagLevel, stock = self.__botStrength(toon)
            if maxLaff > maximumLaff:
                rejectedOverlevel += 1
                continue
            if needsNewbie and maxLaff > newbieLaff:
                rejected += 1
                continue

            botHomeZone = int(getattr(brain, 'homeZone', 0) or 0)
            botHood = ZoneUtil.getCanonicalHoodId(botHomeZone or toon.zoneId)
            sameProgressionHood = bool(targetHood and botHood == targetHood)
            sameLiveHood = (ZoneUtil.getHoodId(toon.zoneId) ==
                            ZoneUtil.getHoodId(leader.zoneId))

            # Who is allowed to answer a listing, in order.  A real player has
            # already had the reserved seat to themselves for the whole
            # player-wait window (see __botBuildingRecruitAllowed) by the time
            # the last seat opens to AI at all.
            #
            #   tier 0  a Toon that is *already here*.  The storyline cast
            #           plays the game for real, so one of them joins a group
            #           when it happens to be in that neighborhood -- not by
            #           teleporting across the world out of a Cog HQ listing it
            #           could never have walked to.  Cog HQ crews qualify for
            #           their own HQ's listings the same way.
            #   tier 1  a playground resident.  The permanent playground cast
            #           is the filler that keeps everything moving when nobody
            #           else is nearby, and is capped so a hood is never
            #           emptied to staff a facility.
            #
            # A Cog HQ crew Toon counts as being "here" for its own HQ's
            # listings wherever it happens to be standing: that HQ is the area
            # it belongs to, and travelling to it between runs is its whole
            # existence.  It is still held to the tier rules everywhere else.
            crewDept = crewDepts.get(botId, '')
            if crewDept and groupDept and crewDept == groupDept:
                tier = 0
            elif botId in residentIds:
                tier = 1
                if (self.RESIDENT_AWAY_MAX and
                        residentsAway.get(botHomeZone, 0) >=
                        self.RESIDENT_AWAY_MAX):
                    rejected += 1
                    continue
            elif sameLiveHood:
                tier = 0
            else:
                rejectedRemote += 1
                continue

            # Progression match is more important than raw strength. A TTC
            # listing should choose a 20-Laff Toon before a 70-Laff Toon even
            # when the latter happens to be standing closer to the leader.
            candidates.append((
                tier,
                0 if sameProgressionHood else 1,
                abs(maxLaff - targetCenter),
                abs(gagLevel - requiredGagLevel),
                -stock,
                random.random(), botId, brain))
        candidates.sort(key=lambda item: item[:6])
        if not candidates:
            self.notify.info(
                'Group %s found no progression-matched AI candidates '
                '(target %s-%s Laff, max %s, gag level %s; %s unavailable, '
                '%s overlevel, %s not in this area)' %
                (group['id'], targetLow, targetHigh, maximumLaff,
                 requiredGagLevel + 1, rejected, rejectedOverlevel,
                 rejectedRemote))
            delay = (self.BOT_BUILDING_RETRY_DELAY if botManagedGroup
                     else self.AI_RECRUIT_RETRY_DELAY)
            group['nextAiRecruitAt'] = now + random.uniform(*delay)
            return 0

        recruited = 0
        for (unusedTier, unusedHome, unusedLaff, unusedGag,
             unusedStock, unusedRoll, botId, brain) in candidates:
            if not self.__addMember(group, botId):
                continue
            try:
                slotIndex = max(1, group['members'].index(botId))
                if not brain.joinGroupFinder(
                        group['leaderId'], requiredLaff, requiredGagLevel,
                        activity=group.get('activity', ''),
                        objective=group.get('objective', ''),
                        gatherZone=group.get('gatherZoneId', group['zoneId']),
                        gatherPos=group.get('gatherPos'),
                        gatherHeading=group.get('gatherHeading', 0.0),
                        slotIndex=slotIndex):
                    self.__removeMember(group, botId, forceBotRelease=True)
                    continue
            except Exception as error:
                self.__removeMember(group, botId, forceBotRelease=True)
                self.notify.warning('Bot %s could not join Group Finder group %s: %s' %
                                    (botId, group['id'], error))
                continue
            self.__greetNewMember(group, botId)
            recruited += 1
            # Deliberately recruit at most one AI per update window so the
            # group fills over roughly thirty seconds instead of all at once.
            break

        if recruited:
            if botManagedGroup:
                self.__updateBotBuildingTiming(group, now)
            if len(group['members']) < GroupFinderGlobals.MAX_GROUP_SIZE:
                if botManagedGroup:
                    aiHelpers, humanHelpers = \
                        self.__botBuildingHelperCounts(group)
                    fallbackAt = float(
                        group.get('fallbackAt', 0.0) or 0.0)
                    if (not humanHelpers and
                            aiHelpers >= self.BOT_BUILDING_INITIAL_HELPERS and
                            fallbackAt > now):
                        group['nextAiRecruitAt'] = fallbackAt
                    else:
                        group['nextAiRecruitAt'] = (
                            now + random.uniform(
                                *self.BOT_BUILDING_RETRY_DELAY))
                else:
                    group['nextAiRecruitAt'] = (
                        now + random.uniform(*self.AI_RECRUIT_STEP_DELAY))
            else:
                group['nextAiRecruitAt'] = 0.0
            self.notify.info('Group %s recruited one AI Toon; %s/%s slots filled '
                             '(next helper will not be immediate)' %
                             (group['id'], len(group['members']),
                              GroupFinderGlobals.MAX_GROUP_SIZE))
        else:
            delay = (self.BOT_BUILDING_RETRY_DELAY if botManagedGroup
                     else self.AI_RECRUIT_RETRY_DELAY)
            group['nextAiRecruitAt'] = now + random.uniform(*delay)
        return recruited

    @staticmethod
    def __toonCanEnterBoss(group, toon):
        """Apply the same promotion gate as the selected boss elevator."""
        if group.get('activity') != 'Cog Boss':
            return True
        dept = {
            'VP': 's',
            'CFO': 'm',
            'CJ': 'l',
            'CEO': 'c',
        }.get(group.get('objective'))
        if dept is None:
            return False
        try:
            from toontown.coghq import CogDisguiseGlobals
            from toontown.suit import SuitDNA
            deptIndex = SuitDNA.suitDepts.index(dept)
            return (
                CogDisguiseGlobals.isSuitComplete(
                    toon.getCogParts(), deptIndex)
                and bool(toon.readyForPromotion(deptIndex)))
        except Exception:
            return False

    def __aiRequirements(self, group, leader=None):
        """Reasonable automatic-AI floor for the advertised activity.

        The leader's explicit Laff limit always wins. These values only stop a
        random brand-new AI Toon from being selected for a difficult facility.
        Gag levels are zero-based here (0 is the first gag in a track).
        """
        activity = group.get('activity', '')
        objective = group.get('objective', '')
        laff = 15
        gagLevel = 0

        leaderHood = 0
        if leader is not None:
            try:
                leaderHood = ZoneUtil.getCanonicalHoodId(leader.zoneId)
            except Exception:
                leaderHood = 0

        # Street activities and Cog buildings are matched to the progression
        # of the playground whose street the listing was created on. This is
        # intentionally more important than the building's story count: a
        # difficult TTC building should attract brave TTC-era Toons, not a
        # squad of maxed Donald's Dreamland veterans.
        hoodMatchedActivity = activity in (
            'Cog Building', 'Street Cog Battle', 'ToonTask Help',
            'Gag Training')
        if hoodMatchedActivity and leaderHood in BotQuests.HOOD_LAFF:
            laff = BotQuests.HOOD_LAFF[leaderHood][0]
            gagByHood = (0, 1, 1, 2, 2, 3)
            gagLevel = gagByHood[BotQuests.hoodRank(leaderHood)]
            return max(int(group.get('minLaff', 0) or 0), laff), gagLevel

        if activity == 'Cog Building':
            try:
                stories = int(str(objective).split()[0])
            except (TypeError, ValueError, IndexError):
                stories = 1
            laff = (15, 20, 28, 38, 50, 65)[max(1, min(5, stories))]
            gagLevel = max(0, min(4, stories - 1))
        elif activity == 'Sellbot Factory':
            values = {
                'Short Route': (38, 3),
                'Medium Route': (43, 3),
                'Long Route': (48, 4),
            }
            laff, gagLevel = values.get(objective, (38, 3))
        elif activity == 'Cashbot Mint':
            values = {
                'Coin Mint': (50, 4),
                'Dollar Mint': (62, 4),
                'Bullion Mint': (75, 5),
            }
            laff, gagLevel = values.get(objective, (50, 4))
        elif activity == 'Lawbot Office':
            values = {
                'Office A': (60, 4), 'Office B': (70, 4),
                'Office C': (80, 5), 'Office D': (90, 5),
            }
            laff, gagLevel = values.get(objective, (60, 4))
        elif activity == 'Bossbot Country Club':
            values = {
                'Front Three': (75, 5),
                'Middle Six': (88, 5),
                'Back Nine': (100, 6),
            }
            laff, gagLevel = values.get(objective, (75, 5))
        elif activity == 'Cog Boss':
            values = {
                'VP': (50, 4), 'CFO': (65, 4),
                'CJ': (80, 5), 'CEO': (95, 5),
            }
            laff, gagLevel = values.get(objective, (50, 4))
        elif activity in ('Street Cog Battle', 'ToonTask Help', 'Gag Training'):
            laff, gagLevel = 15, 0

        return max(int(group.get('minLaff', 0) or 0), laff), gagLevel

    def __aiProgressionBand(self, group, leader, requiredLaff):
        """Return ``(hood, lowLaff, highLaff)`` for AI helper selection.

        Public street/building groups use the local playground's story band.
        Facility and boss groups use a narrow range around their activity's
        normal minimum. A leader-set minimum Laff is always honored.
        """
        activity = group.get('activity', '')
        leaderHood = 0
        try:
            leaderHood = ZoneUtil.getCanonicalHoodId(leader.zoneId)
        except Exception:
            pass
        if (activity in ('Cog Building', 'Street Cog Battle',
                         'ToonTask Help', 'Gag Training') and
                leaderHood in BotQuests.HOOD_LAFF):
            low, high = BotQuests.HOOD_LAFF[leaderHood]
            low = max(int(low), int(group.get('minLaff', 0) or 0))
            if low > high:
                # An explicit high minimum is allowed, but still select within
                # a modest band rather than falling back to the strongest bot.
                high = low + 7
            return leaderHood, low, max(low, int(high))

        low = max(int(requiredLaff), int(group.get('minLaff', 0) or 0))
        return 0, low, low + 12

    @staticmethod
    def __botStrength(toon):
        maxLaff = 0
        gagLevel = -1
        stock = 0
        try:
            maxLaff = int(toon.getMaxHp())
        except Exception:
            pass
        inventory = getattr(toon, 'inventory', None)
        experience = getattr(toon, 'experience', None)
        if inventory is not None:
            stock = int(getattr(inventory, 'totalProps', 0) or 0)
        if experience is not None:
            for track in range(len(getattr(inventory, 'inventory', []) or [])):
                try:
                    if toon.hasTrackAccess(track):
                        gagLevel = max(gagLevel, int(experience.getExpLevel(track)))
                except Exception:
                    continue
        return maxLaff, gagLevel, stock

    def __factoryNewbieSatisfied(self, group):
        """Whether a factory task has another Toon within its newbie limit."""
        newbieLaff = int(group.get('factoryNewbieLaff', 0) or 0)
        if newbieLaff <= 0:
            return True
        leaderId = int(group.get('leaderId', 0) or 0)
        for avId in group.get('members', ()):
            if int(avId or 0) == leaderId:
                continue
            avatar = self.__getAvatar(avId)
            if (avatar is not None and
                    self.__maxLaff(avatar) <= newbieLaff):
                return True
        return False

    def areGrouped(self, firstId, secondId):
        """Used by boarding parties to auto-accept an invited AI member."""
        groupId = self.avatarGroups.get(firstId)
        return bool(groupId and self.avatarGroups.get(secondId) == groupId)

    # ------------------------------------------------------------------
    # Snapshot / lifecycle

    def __sendSnapshot(self, avId):
        # Reserve the front of the bounded snapshot for one Cog-building
        # listing of every department in every playground.  The building
        # coverage director can legitimately coexist with dozens of Cog HQ
        # listings, and a plain created-at sort let those older groups hide the
        # very neighborhood coverage the director was maintaining.
        orderedGroups = sorted(
            self.groups.values(), key=lambda item: item['createdAt'])
        coverageGroups = []
        remainingGroups = []
        coverageKeys = set()
        for group in orderedGroups:
            key = self.__buildingCoverageKey(group)
            if key and key not in coverageKeys:
                coverageKeys.add(key)
                coverageGroups.append(group)
            else:
                remainingGroups.append(group)

        publicGroups = []
        for group in coverageGroups + remainingGroups:
            publicGroups.append(self.__publicGroup(group))
            if len(publicGroups) >= GroupFinderGlobals.MAX_VISIBLE_GROUPS:
                break
        ownGroup = self.__avatarGroup(avId)
        ownPublicGroup = self.__publicGroup(ownGroup) if ownGroup else None
        if ownPublicGroup is not None and not any(
                item.get('id') == ownPublicGroup.get('id') for item in publicGroups):
            publicGroups.append(ownPublicGroup)
        self.__sendEvent(avId, {
            'type': 'snapshot',
            'groups': publicGroups,
            'ownGroupId': ownGroup['id'] if ownGroup else 0,
            'ownGroup': ownPublicGroup,
            'serverTime': int(time.time()),
        })

    def __publish(self):
        targets = set(self.subscribers)
        targets.update(self.avatarGroups)
        for avId in list(targets):
            self.__sendSnapshot(avId)

    def __publicGroup(self, group):
        members = []
        for memberId in group['members']:
            avatar = self.__getAvatar(memberId)
            if avatar is None:
                continue
            maxLaff, gagLevel, unusedStock = self.__botStrength(avatar)
            try:
                currentLaff = int(avatar.getHp())
            except Exception:
                currentLaff = maxLaff
            members.append({
                'id': int(memberId),
                'name': str(getattr(avatar, 'getName', lambda: 'Toon')()),
                'laff': int(maxLaff),
                'currentLaff': int(currentLaff),
                'gagLevel': int(gagLevel + 1 if gagLevel >= 0 else 0),
                'ai': bool(self.__isBot(memberId)),
                'leader': memberId == group['leaderId'],
            })
        leaderName = next((member['name'] for member in members if member['leader']), 'Toon')
        districtName = str(getattr(self.air, 'districtName', '') or '')
        if not districtName:
            districtName = str(int(getattr(self.air, 'districtId', 0) or 0))
        streetName = self.__streetName(group.get('zoneId', 0))
        playgroundName = self.__playgroundName(group.get('zoneId', 0))
        if group.get('readyCheckPassed'):
            readyState = 'ready'
        elif float(group.get('readyCheckUntil', 0.0) or 0.0):
            readyState = 'asking'
        elif group.get('readyCheckDeclined'):
            readyState = 'declined'
        else:
            readyState = ''
        return {
            'id': int(group['id']),
            'leaderId': int(group['leaderId']),
            'leaderName': leaderName,
            'activity': group['activity'],
            'objective': group['objective'],
            'cogType': group.get('cogType', GroupFinderGlobals.ANY_COG_TYPE),
            'purpose': group['purpose'],
            'gagTrack': group['gagTrack'],
            'minLaff': int(group['minLaff']),
            'allowAI': bool(group['allowAI']),
            'districtId': int(getattr(self.air, 'districtId', 0) or 0),
            'districtName': districtName,
            'streetName': streetName,
            'playgroundName': playgroundName,
            'readyState': readyState,
            'size': len(members),
            'maxSize': GroupFinderGlobals.MAX_GROUP_SIZE,
            'members': members,
        }

    @staticmethod
    def __streetName(zoneId):
        """Resolve a stable street/playground label from the listing zone."""
        try:
            branchId = ZoneUtil.getCanonicalBranchZone(int(zoneId or 0))
            return str(ZoneUtil.getStreetName(branchId))
        except Exception:
            pass
        try:
            hoodId = ZoneUtil.getCanonicalHoodId(int(zoneId or 0))
            hoodName = getattr(ZoneUtil, 'hoodNameMap', {}).get(hoodId)
            if isinstance(hoodName, (tuple, list)):
                hoodName = hoodName[-1]
            if hoodName:
                return str(hoodName)
        except Exception:
            pass
        return 'Unknown Street'

    @staticmethod
    def __playgroundName(zoneId):
        """Resolve the playground containing a public street listing."""
        try:
            hoodId = ZoneUtil.getCanonicalSafeZoneId(int(zoneId or 0))
            hoodName = getattr(ZoneUtil, 'hoodNameMap', {}).get(hoodId)
            if isinstance(hoodName, (tuple, list)):
                hoodName = hoodName[-1]
            if hoodName:
                return str(hoodName)
        except Exception:
            pass
        return ''

    @staticmethod
    def __buildingCoverageKey(group):
        """``(playground, Cog type)`` for a concrete building listing."""
        if group is None or group.get('activity') != 'Cog Building':
            return None
        cogType = group.get('cogType', GroupFinderGlobals.ANY_COG_TYPE)
        if cogType == GroupFinderGlobals.ANY_COG_TYPE:
            return None
        try:
            hoodId = ZoneUtil.getCanonicalSafeZoneId(
                int(group.get('zoneId', 0) or 0))
        except Exception:
            return None
        return (hoodId, cogType)

    def buildingCoverageCounts(self):
        """Open building listings keyed by ``(playground, Cog type)``.

        BotManagerAI consumes this public summary instead of reaching into the
        Group Finder's private group dictionaries.  Player-created and
        organically task-created listings count too; the director only fills
        a real gap rather than competing with a group that already exists.
        """
        counts = {}
        for group in self.groups.values():
            key = self.__buildingCoverageKey(group)
            if key:
                counts[key] = counts.get(key, 0) + 1
        return counts

    def buildingCoverageLeaderIds(self):
        """AI/player leaders already publishing concrete building coverage."""
        return set(group.get('leaderId', 0) for group in self.groups.values()
                   if self.__buildingCoverageKey(group))

    def __update(self, task):
        now = time.time()
        changed = False
        for groupId, group in list(self.groups.items()):
            leader = self.__getAvatar(group['leaderId'])
            if leader is None:
                missingSince = float(group.get('leaderMissingSince', 0.0) or 0.0)
                if not missingSince:
                    group['leaderMissingSince'] = now
                    self.notify.info(
                        'Group %s leader %s is temporarily unavailable; waiting before disband' %
                        (groupId, group['leaderId']))
                elif now - missingSince >= self.LEADER_LOCATION_GRACE:
                    self.notify.info(
                        'Disbanding Group Finder listing %s: leader %s remained unavailable for %.1fs' %
                        (groupId, group['leaderId'], now - missingSince))
                    self.__disband(groupId, 'disbanded', leaderMoved=False)
                    changed = True
                continue

            group['leaderMissingSince'] = 0.0
            currentZone = int(getattr(leader, 'zoneId', 0) or 0)
            currentArea = self.__areaKey(currentZone)
            originalArea = group.get('areaKey')

            # Any private building/facility/boss area consumes the temporary
            # listing immediately. This catches karts and special doors that do
            # not inherit DistributedElevatorAI as well as ordinary elevators.
            if (group.get('activity') in self.INSTANCED_ACTIVITIES and
                    currentArea != originalArea and currentArea[0] == 'dynamic'):
                self.notify.info(
                    'Group Finder listing %s entered activity area %s' %
                    (groupId, currentArea))
                self.__disbandForActivity(groupId)
                changed = True
                continue
            elif currentArea != originalArea:
                movedSince = float(group.get('leaderMovedSince', 0.0) or 0.0)
                if not movedSince:
                    group['leaderMovedSince'] = now
                    self.notify.info(
                        'Group %s leader %s location changed from area %s to %s; waiting for transition' %
                        (groupId, group['leaderId'], originalArea, currentArea))
                elif now - movedSince >= self.LEADER_LOCATION_GRACE:
                    self.notify.info(
                        'Disbanding Group Finder listing %s: leader %s left area %s for %s' %
                        (groupId, group['leaderId'], originalArea, currentArea))
                    self.__disband(groupId, 'disbanded', leaderMoved=True)
                    changed = True
                continue

            # Keep the live exact location current for teleporting and for the
            # elevator hand-off. Internal zone/parent changes within the same
            # canonical street area must not destroy the listing.
            group['leaderMovedSince'] = 0.0
            group['parentId'] = int(getattr(leader, 'parentId', 0) or 0)
            group['zoneId'] = currentZone
            readyUntil = float(group.get('readyCheckUntil', 0.0) or 0.0)
            if readyUntil and (group.get('readyCheckDeclined')
                               or now >= readyUntil):
                self.__finishReadyCheck(group, now)
                changed = True
            for memberId in list(group['members']):
                if memberId == group['leaderId']:
                    continue
                member = self.__getAvatar(memberId)
                removeMember = member is None
                if not removeMember and self.__isBot(memberId):
                    botManager = getattr(self.air, 'botManager', None)
                    brain = botManager.activeBots.get(memberId) if botManager else None
                    removeMember = (brain is None or
                                    int(getattr(brain, 'groupFinderLeaderId', 0) or 0) !=
                                    int(group['leaderId']))
                if removeMember:
                    self.__removeMember(group, memberId, forceBotRelease=True)
                    changed = True
                else:
                    self.__greetNewMember(group, memberId)
            # Never recruit replacements after an activity has started;
            # a new bot cannot legitimately teleport into a private building
            # interior halfway through the run.
            if not group.get('activityStarted'):
                before = len(group['members'])
                self.__tryRecruitAI(group, now)
                changed = changed or len(group['members']) != before

        for avId in list(self.subscribers):
            if self.__getAvatar(avId) is None:
                self.subscribers.discard(avId)
        heartbeat = now - self.lastHeartbeatAt >= self.SNAPSHOT_HEARTBEAT
        if changed or heartbeat:
            self.lastHeartbeatAt = now
            self.__publish()
        return Task.again

    # ------------------------------------------------------------------
    # Validation helpers

    def __getAvatar(self, avId):
        avatar = self.air.doId2do.get(int(avId or 0))
        if avatar is None:
            return None
        try:
            if avatar.isDeleted():
                return None
        except Exception:
            pass
        return avatar

    def __avatarGroup(self, avId):
        return self.groups.get(self.avatarGroups.get(avId))

    def __payloadGroup(self, payload):
        groupId = self.__boundedInt(payload.get('groupId'), 1, 0x7FFFFFFF, 0)
        return self.groups.get(groupId)

    def __isBot(self, avId):
        botManager = getattr(self.air, 'botManager', None)
        return bool(botManager and botManager.isBot(avId))


    @staticmethod
    def __areaKey(zoneId):
        """Return the stable gameplay area represented by a raw zone id.

        Toontown may use neighboring visibility zones and temporary parent
        changes while a Toon remains on the same street. The branch zone is
        the correct identity for ordinary playground/street/HQ exteriors.
        Dynamic interiors remain exact so entering an elevator or facility
        still counts as leaving the advertised area.
        """
        try:
            zoneId = int(zoneId or 0)
        except (TypeError, ValueError):
            zoneId = 0
        canonicalZone = ZoneUtil.getCanonicalZoneId(zoneId)
        if ZoneUtil.isDynamicZone(canonicalZone):
            return ('dynamic', canonicalZone)
        return ('branch', ZoneUtil.getCanonicalBranchZone(canonicalZone))

    def __avatarCanGroup(self, avatar):
        if avatar is None:
            return False
        try:
            return avatar.getHp() > 0 and avatar.getBattleId() == 0
        except Exception:
            return False

    def __avatarCanTeleport(self, avatar):
        if not self.__avatarCanGroup(avatar):
            return False
        zoneId = int(getattr(avatar, 'zoneId', 0) or 0)
        return zoneId >= 1000

    @staticmethod
    def __maxLaff(avatar):
        try:
            return int(avatar.getMaxHp())
        except Exception:
            return int(getattr(avatar, 'maxHp', 0) or 0)

    @staticmethod
    def __choice(value, choices, default):
        value = str(value or '')
        return value if value in choices else default

    @staticmethod
    def __cogType(activity, value):
        """Validate a requested Cog department against its activity.

        Activities that do not advertise a department are always stored as
        ``ANY_COG_TYPE`` so switching a listing from a building to a facility
        cannot leave a stale ``Sellbot`` tag behind on the wire.
        """
        if not GroupFinderGlobals.supportsCogType(activity):
            return GroupFinderGlobals.ANY_COG_TYPE
        value = str(value or '')
        return (value if value in GroupFinderGlobals.COG_TYPES
                else GroupFinderGlobals.ANY_COG_TYPE)

    @staticmethod
    def __boundedInt(value, minimum, maximum, default):
        try:
            value = int(value)
        except (TypeError, ValueError):
            return default
        return max(minimum, min(maximum, value))
