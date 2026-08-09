"""Server side of the classic OTP avatar friend system.

The stock open-toontown code shipped this as an empty stub, so friending was
completely non-functional.  This implementation restores the classic invite
flow between two online avatars on the same district, and additionally lets
AI-controlled Toon Bots (toontown.bots) receive and answer friend requests.

Protocol (all contexts are allocated here on the AI):

    inviter client          FriendManagerAI              invitee client
    --------------          ---------------              --------------
    friendQuery(inviteeId) ->
                            inviteeFriendQuery(inviterId, name, dna, ctx) ->
                            <- inviteeFriendConsidering(yesNo, ctx)
    <- friendConsidering(yesNo, ctx)
                            <- inviteeFriendResponse(yesNoMaybe, ctx)
              [on yes: both avatars' friends lists updated + persisted]
    <- friendResponse(yesNoMaybe, ctx)

friendConsidering codes: 1 considering, 0 not available, 2 already friends,
3 asked self, 4 ignored, 6 not accepting friends, 10 no, 13 friends list full.
friendResponse codes: 1 yes, 0 no, 3 other's friends list full.

We also push online/offline presence (CLIENT_FRIEND_ONLINE / _OFFLINE) to
clients through CLIENTAGENT_SEND_DATAGRAM, scoped to this district.
"""

import random

from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from direct.distributed.MsgTypes import CLIENTAGENT_SEND_DATAGRAM
from direct.distributed.PyDatagram import PyDatagram
from direct.task import Task
from otp.otpbase import OTPGlobals

# The Astron flavor of MsgTypes omits the legacy friend presence ids, but the
# client dispatch understands them; bind them explicitly.
try:
    from direct.distributed.MsgTypes import CLIENT_FRIEND_ONLINE, CLIENT_FRIEND_OFFLINE
except ImportError:
    CLIENT_FRIEND_ONLINE = 53
    CLIENT_FRIEND_OFFLINE = 54

CONSIDERING = 1
NOT_AVAILABLE = 0
ALREADY_FRIENDS = 2
ASKED_SELF = 3
IGNORED = 4
NOT_ACCEPTING = 6
SAID_NO = 10
LIST_FULL = 13

RESPONSE_YES = 1
RESPONSE_NO = 0
RESPONSE_LIST_FULL = 3

# A bot inviter has no client to cancel an unanswered request, so a
# bot-initiated invite to a player self-expires after this long rather than
# lingering in ``self.requests`` for the life of the district.
BOT_INVITE_TIMEOUT_SECONDS = 180.0


class FriendRequest:
    def __init__(self, context, inviterId, inviteeId):
        self.context = context
        self.inviterId = inviterId
        self.inviteeId = inviteeId
        self.cancelled = False
        self.botAccept = False
        # True when a Toon Bot opened this request itself (see botFriendQuery).
        # Accepting a *bot's* invite must not run the companion-recruit hook the
        # way a player befriending a bot does.
        self.botInitiated = False


class FriendManagerAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('FriendManagerAI')

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.requests = {}
        self.__nextContext = 0

    def announceGenerate(self):
        DistributedObjectAI.announceGenerate(self)
        self.accept('avatarEntered', self.__handleAvatarEntered)
        self.accept('avatarExited', self.__handleAvatarExited)

    def delete(self):
        self.ignoreAll()
        for request in list(self.requests.values()):
            taskMgr.remove(self.__botTaskName(request))
        self.requests = {}
        DistributedObjectAI.delete(self)

    # ------------------------------------------------------------------ #
    # Helpers

    def allocateContext(self):
        self.__nextContext = (self.__nextContext + 1) & 0x3FFFFFFF
        return self.__nextContext

    def __botTaskName(self, request):
        return self.uniqueName('botFriend-%d' % request.context)

    @staticmethod
    def __areFriends(avatar, otherId):
        for friendId, flags in avatar.getFriendsList() or []:
            if friendId == otherId:
                return True
        return False

    @staticmethod
    def __listFull(avatar):
        return len(avatar.getFriendsList() or []) >= OTPGlobals.MaxFriends

    def __getBotManager(self):
        return getattr(self.air, 'botManager', None)

    def __isBot(self, avId):
        botMgr = self.__getBotManager()
        return botMgr is not None and botMgr.isBot(avId)

    # ------------------------------------------------------------------ #
    # Inviter -> AI

    def friendQuery(self, inviteeId):
        inviterId = self.air.getAvatarIdFromSender()
        if not inviterId:
            return
        context = self.allocateContext()
        inviter = self.air.doId2do.get(inviterId)
        invitee = self.air.doId2do.get(inviteeId)
        if inviter is None or invitee is None:
            self.sendUpdateToAvatarId(inviterId, 'friendConsidering',
                                      [NOT_AVAILABLE, context])
            return
        if inviterId == inviteeId:
            self.sendUpdateToAvatarId(inviterId, 'friendConsidering',
                                      [ASKED_SELF, context])
            return
        if self.__areFriends(inviter, inviteeId):
            self.sendUpdateToAvatarId(inviterId, 'friendConsidering',
                                      [ALREADY_FRIENDS, context])
            return
        if self.__listFull(invitee):
            self.sendUpdateToAvatarId(inviterId, 'friendConsidering',
                                      [LIST_FULL, context])
            return

        request = FriendRequest(context, inviterId, inviteeId)
        self.requests[context] = request
        self.notify.info('friendQuery: %s asks %s (context %s)' %
                         (inviterId, inviteeId, context))

        if self.__isBot(inviteeId):
            self.__beginBotInvite(request)
            return

        self.sendUpdateToAvatarId(inviteeId, 'inviteeFriendQuery',
                                  [inviterId, inviter.getName(),
                                   inviter.getDNAString(), context])

    def cancelFriendQuery(self, context):
        senderId = self.air.getAvatarIdFromSender()
        request = self.requests.get(context)
        if request is None or request.inviterId != senderId:
            return
        request.cancelled = True
        self.notify.info('cancelFriendQuery: %s cancelled context %s' %
                         (senderId, context))
        if self.__isBot(request.inviteeId):
            taskMgr.remove(self.__botTaskName(request))
            del self.requests[context]
            return
        self.sendUpdateToAvatarId(request.inviteeId, 'inviteeCancelFriendQuery',
                                  [context])

    # ------------------------------------------------------------------ #
    # Bot inviters (a Toon Bot invites someone)

    def botFriendQuery(self, inviterBotId, inviteeId):
        """Let a Toon Bot invite another avatar to be its friend.

        Mirrors ``friendQuery`` but for an inviter that has no client, so the
        bot id is passed in rather than read from the datagram sender.  A bot
        invitee is befriended immediately (both are AI, so there is no dialog to
        show); a real player is sent the ordinary accept/decline dialog and
        decides for itself.  Returns False when the invite could not even be
        started (missing avatars, already friends, or a full list on either
        side).
        """
        if not inviterBotId or not inviteeId or inviterBotId == inviteeId:
            return False
        inviter = self.air.doId2do.get(inviterBotId)
        invitee = self.air.doId2do.get(inviteeId)
        if inviter is None or invitee is None:
            return False
        if (self.__areFriends(inviter, inviteeId)
                or self.__areFriends(invitee, inviterBotId)):
            return False
        if self.__listFull(inviter) or self.__listFull(invitee):
            return False
        if self.__isBot(inviteeId):
            # Two AI Toons: nobody to prompt, just make the friendship.
            return self.makeFriends(inviterBotId, inviteeId, recruit=False)
        context = self.allocateContext()
        request = FriendRequest(context, inviterBotId, inviteeId)
        request.botInitiated = True
        self.requests[context] = request
        self.notify.info('botFriendQuery: bot %s invites %s (context %s)' %
                         (inviterBotId, inviteeId, context))
        self.sendUpdateToAvatarId(inviteeId, 'inviteeFriendQuery',
                                  [inviterBotId, inviter.getName(),
                                   inviter.getDNAString(), context])
        taskMgr.doMethodLater(BOT_INVITE_TIMEOUT_SECONDS, self.__botInviteExpire,
                              self.__botTaskName(request), extraArgs=[request])
        return True

    def __botInviteExpire(self, request):
        """Drop a bot's friend request to a player that was never answered."""
        self.requests.pop(request.context, None)
        return Task.done

    # ------------------------------------------------------------------ #
    # Invitee -> AI

    def inviteeFriendConsidering(self, yesNo, context):
        senderId = self.air.getAvatarIdFromSender()
        request = self.requests.get(context)
        if request is None or request.inviteeId != senderId:
            return
        if not request.cancelled:
            self.sendUpdateToAvatarId(request.inviterId, 'friendConsidering',
                                      [yesNo, context])
        if yesNo != CONSIDERING:
            self.requests.pop(context, None)

    def inviteeFriendResponse(self, yesNoMaybe, context):
        senderId = self.air.getAvatarIdFromSender()
        request = self.requests.get(context)
        if request is None or request.inviteeId != senderId:
            return
        self.requests.pop(context, None)
        response = yesNoMaybe
        if yesNoMaybe == RESPONSE_YES:
            # A player accepting a *bot's* own invite should just become friends,
            # not trigger the companion-recruit hook (that path is for a player
            # befriending a bot on their own initiative).
            recruit = not request.botInitiated
            if not self.makeFriends(request.inviterId, request.inviteeId,
                                    recruit=recruit):
                response = RESPONSE_LIST_FULL
        if not request.cancelled:
            self.sendUpdateToAvatarId(request.inviterId, 'friendResponse',
                                      [response, context])

    def inviteeAcknowledgeCancel(self, context):
        self.requests.pop(context, None)

    # ------------------------------------------------------------------ #
    # Bot invitees

    def __beginBotInvite(self, request):
        botMgr = self.__getBotManager()
        considerDelay, respondDelay, accept = botMgr.decideFriendRequest(
            request.inviterId, request.inviteeId)
        request.botAccept = accept
        taskMgr.doMethodLater(considerDelay, self.__botConsiderTask,
                              self.__botTaskName(request),
                              extraArgs=[request, respondDelay])

    def __botConsiderTask(self, request, respondDelay):
        if request.cancelled or request.context not in self.requests:
            return Task.done
        if request.inviteeId not in self.air.doId2do:
            # Bot logged off mid-request.
            self.requests.pop(request.context, None)
            self.sendUpdateToAvatarId(request.inviterId, 'friendConsidering',
                                      [NOT_AVAILABLE, request.context])
            return Task.done
        self.sendUpdateToAvatarId(request.inviterId, 'friendConsidering',
                                  [CONSIDERING, request.context])
        taskMgr.doMethodLater(respondDelay, self.__botRespondTask,
                              self.__botTaskName(request),
                              extraArgs=[request])
        return Task.done

    def __botRespondTask(self, request):
        if request.cancelled or request.context not in self.requests:
            return Task.done
        self.requests.pop(request.context, None)
        if request.botAccept:
            if self.makeFriends(request.inviterId, request.inviteeId):
                response = RESPONSE_YES
            else:
                response = RESPONSE_LIST_FULL
        else:
            response = RESPONSE_NO
        self.sendUpdateToAvatarId(request.inviterId, 'friendResponse',
                                  [response, request.context])
        return Task.done

    # ------------------------------------------------------------------ #
    # Making friends

    def makeFriends(self, avIdA, avIdB, friendCode=0, recruit=True):
        avA = self.air.doId2do.get(avIdA)
        avB = self.air.doId2do.get(avIdB)
        if avA is None or avB is None:
            return False
        if self.__areFriends(avA, avIdB) and self.__areFriends(avB, avIdA):
            return True
        if self.__listFull(avA) or self.__listFull(avB):
            return False
        avA.extendFriendsList(avIdB, friendCode)
        avB.extendFriendsList(avIdA, friendCode)
        # Update our local AI objects and broadcast the new list to online clients.
        # The DBSS persists the field data for the avatar when the persistent
        # field setter is used.
        avA.setFriendsList(avA.getFriendsList())
        avB.setFriendsList(avB.getFriendsList())
        avA.d_setFriendsList(avA.getFriendsList())
        avB.d_setFriendsList(avB.getFriendsList())
        self.__sendFriendPresence(avIdA, avIdB, online=True)
        self.__sendFriendPresence(avIdB, avIdA, online=True)
        self.air.writeServerEvent('friends-made', avIdA, '%s' % avIdB)
        self.notify.info('makeFriends: %s and %s are now friends' % (avIdA, avIdB))
        # For Toon Bots, accepting the friend request is also the recruitment
        # action.  The manager starts (or briefly queues) the new companion
        # after both persisted friend lists have been updated.  ``recruit`` is
        # False when the companion system itself is the caller (it has already
        # started the follow session and is only recording the friendship), so
        # the hook does not re-enter the recruitment flow.
        botMgr = self.__getBotManager()
        if recruit and botMgr is not None:
            if self.__isBot(avIdA) and not self.__isBot(avIdB):
                botMgr.recruitBefriendedBot(avIdB, avIdA)
            elif self.__isBot(avIdB) and not self.__isBot(avIdA):
                botMgr.recruitBefriendedBot(avIdA, avIdB)
        return True

    # ------------------------------------------------------------------ #
    # Presence (district-local online/offline pushes)

    def __declarePresentFriend(self, toAvId, aboutAvId, online):
        """Keep ``aboutAvId`` addressable by ``toAvId``'s client while online.

        A client may only send a field update to an object Astron knows it can
        reach; addressing anything else disconnects it outright (error 117).
        Friends-list traffic -- whisper, SpeedChat whisper, the teleport
        handshake, battle SOS -- is addressed at the friend's own Toon object,
        which is normally in a different zone and therefore invisible to the
        sender.  Declaring the object closes that gap.

        This deliberately shares the online/offline edges with the presence
        push below: the client treats "friend is online" as "I may talk to
        them", so the two must mean exactly the same set.  Bots have no client
        connection, so nothing needs declaring to them.

        Returns False when an online friend could not be declared, in which
        case the caller must not announce them either.
        """
        if self.__isBot(toAvId):
            # No client connection to declare anything to.
            return True
        if not online:
            self.air.undeclareObjectFromAvatar(toAvId, aboutAvId)
            return True
        about = self.air.doId2do.get(aboutAvId)
        if about is None:
            return False
        return self.air.declareObjectToAvatar(toAvId, about)

    @staticmethod
    def __sameVisibleLocation(parentId, zoneId, avatar):
        """Return True only when two Toons can share the same live interest.

        Quiet Zone is a transition bucket, not a playable location.  Treating
        every Toon in Quiet Zone as mutually visible would revoke declarations
        at exactly the point where clients still need them.
        """
        if not parentId or not zoneId or zoneId == OTPGlobals.QuietZone:
            return False
        return (getattr(avatar, 'parentId', None) == parentId and
                getattr(avatar, 'zoneId', None) == zoneId)

    def __syncFriendDeclarationsForLocation(self, avatar, parentId, zoneId,
                                            beforeMove):
        """Keep Astron friend declarations out of visible-zone generation.

        CLIENTAGENT_DECLARE_OBJECT makes an off-zone friend addressable.  On
        this Astron/Panda combination, leaving that declaration active while
        the same object becomes visible can suppress its normal generate.  The
        client then receives live DistributedToon fields against an
        AvatarHandle and falls out of sync.

        Revoke both directions before either friend becomes visible.  Once the
        move is complete, restore declarations only for friends who remain in a
        different playable location.
        """
        avId = getattr(avatar, 'doId', 0)
        if not avId:
            return
        getFriendsList = getattr(avatar, 'getFriendsList', None)
        if getFriendsList is None:
            return

        for friendId, flags in getFriendsList() or []:
            if not friendId or friendId == avId:
                continue
            friend = self.air.doId2do.get(friendId)
            if friend is None:
                continue

            sameLocation = self.__sameVisibleLocation(parentId, zoneId, friend)
            if sameLocation:
                # Revoke before the StateServer processes the location change,
                # so the following interest response contains a real generate.
                self.air.undeclareObjectFromAvatar(avId, friendId)
                self.air.undeclareObjectFromAvatar(friendId, avId)
            elif not beforeMove:
                # They are no longer mutually visible; restore off-zone direct
                # messaging without changing either client's friend presence.
                self.__declarePresentFriend(avId, friendId, True)
                self.__declarePresentFriend(friendId, avId, True)

    def prepareAvatarLocationChange(self, avatar, parentId, zoneId):
        self.__syncFriendDeclarationsForLocation(avatar, parentId, zoneId, True)

    def finishAvatarLocationChange(self, avatar):
        self.__syncFriendDeclarationsForLocation(
            avatar,
            getattr(avatar, 'parentId', None),
            getattr(avatar, 'zoneId', None),
            False)

    def __sendFriendPresence(self, toAvId, aboutAvId, online):
        """Deliver a CLIENT_FRIEND_ONLINE/OFFLINE message to toAvId's client.

        Harmless if toAvId has no client connection (e.g. it is a bot).
        """
        # Declare before announcing arrival and revoke after announcing
        # departure, so the friend is never advertised as reachable during a
        # window where addressing them would get this client kicked.  If the
        # declaration could not be made, stay quiet rather than invite the
        # client to address something Astron will kick it for.
        if online and not self.__declarePresentFriend(toAvId, aboutAvId, True):
            self.notify.warning('not announcing %s online to %s: could not '
                                'declare the object' % (aboutAvId, toAvId))
            return

        inner = PyDatagram()
        if online:
            inner.addUint16(CLIENT_FRIEND_ONLINE)
            inner.addUint32(aboutAvId)
            inner.addUint8(1)   # commonChatFlags
            inner.addUint8(1)   # whitelistChatFlags
        else:
            inner.addUint16(CLIENT_FRIEND_OFFLINE)
            inner.addUint32(aboutAvId)
        dg = PyDatagram()
        dg.addServerHeader(self.GetPuppetConnectionChannel(toAvId),
                           self.air.ourChannel, CLIENTAGENT_SEND_DATAGRAM)
        dg.addBlob(inner.getMessage())
        self.air.send(dg)

        if not online:
            self.__declarePresentFriend(toAvId, aboutAvId, False)

    def __handleAvatarEntered(self, avatar):
        avId = avatar.doId
        friendsList = avatar.getFriendsList() or []
        if not friendsList:
            return
        # Give the arriving client a moment to finish entering the shard
        # before pushing presence at it.
        taskMgr.doMethodLater(5.0, self.__presenceSweep,
                              self.uniqueName('friendPresence-%d' % avId),
                              extraArgs=[avId])

    def __presenceSweep(self, avId):
        avatar = self.air.doId2do.get(avId)
        if avatar is None:
            return Task.done
        for friendId, flags in avatar.getFriendsList() or []:
            if friendId in self.air.doId2do:
                self.__sendFriendPresence(avId, friendId, online=True)
                self.__sendFriendPresence(friendId, avId, online=True)
        return Task.done

    def __handleAvatarExited(self, avatar):
        avId = avatar.doId
        for friendId, flags in avatar.getFriendsList() or []:
            if friendId in self.air.doId2do:
                self.__sendFriendPresence(friendId, avId, online=False)
        # This avatar's own ClientAgent session is going away and takes every
        # declaration we made to it along with it; drop our record so a
        # reconnect is not mistaken for a session that already has them.
        self.air.forgetAvatarDeclarations(avId)

    # ------------------------------------------------------------------ #
    # True-friend secrets: not implemented yet; fail gracefully.

    def requestSecret(self):
        requesterId = self.air.getAvatarIdFromSender()
        if not requesterId:
            return
        self.notify.info('requestSecret from %s: secrets not implemented yet' %
                         requesterId)
        self.sendUpdateToAvatarId(requesterId, 'requestSecretResponse', [0, ''])

    def submitSecret(self, secret):
        requesterId = self.air.getAvatarIdFromSender()
        if not requesterId:
            return
        self.notify.info('submitSecret from %s: secrets not implemented yet' %
                         requesterId)
        self.sendUpdateToAvatarId(requesterId, 'submitSecretResponse', [0, 0])
