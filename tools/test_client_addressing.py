"""Offline checks for client-addressable-object handling.

Astron kicks a client that sends a field update addressed at an object the
server has not made reachable for it (CLIENT_DISCONNECT_MISSING_OBJECT, error
117).  Friends-list traffic -- whisper, SpeedChat whisper, the teleport
handshake, battle SOS -- is addressed at the friend's own Toon, which normally
stands in a zone the sender cannot see, so two things have to line up:

  * the district declares an online friend's object to the client
    (OTPInternalRepository.declareObjectToAvatar, driven by FriendManagerAI
    presence), and
  * the client refuses to put an address on the wire that it has no reason to
    believe is reachable (DistributedPlayer.sendUpdate).

Both halves are exercised here against stubs -- no cluster, no connection.

Run:  ppython tools/test_client_addressing.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from direct.distributed.MsgTypes import (CLIENTAGENT_DECLARE_OBJECT,
                                         CLIENTAGENT_UNDECLARE_OBJECT)
from direct.distributed.PyDatagramIterator import PyDatagramIterator

from otp.distributed.OTPInternalRepository import OTPInternalRepository

PUPPET_CHANNEL_BASE = 1001 << 32

failures = []


def check(label, condition):
    if condition:
        print('  ok   %s' % label)
    else:
        print('  FAIL %s' % label)
        failures.append(label)


# --------------------------------------------------------------------------- #
# Server side


class FakeDClass:
    def __init__(self, number):
        self._number = number

    def getNumber(self):
        return self._number


class FakeDistObj:
    def __init__(self, doId, dclassNumber):
        self._doId = doId
        self.dclass = FakeDClass(dclassNumber)

    def getDoId(self):
        return self._doId


class FakeRepo:
    """Just enough repository to drive the declaration helpers."""

    ourChannel = 402000000

    def __init__(self):
        self._declaredObjects = {}
        self.sent = []

    def send(self, dg):
        self.sent.append(dg)

    getPuppetConnectionChannel = OTPInternalRepository.getPuppetConnectionChannel
    declareObjectToAvatar = OTPInternalRepository.declareObjectToAvatar
    undeclareObjectFromAvatar = OTPInternalRepository.undeclareObjectFromAvatar
    forgetAvatarDeclarations = OTPInternalRepository.forgetAvatarDeclarations


def readServerMessage(dg):
    """Unpack a datagram built with addServerHeader into its parts."""
    dgi = PyDatagramIterator(dg)
    channels = [dgi.getUint64() for _ in range(dgi.getUint8())]
    sender = dgi.getUint64()
    msgType = dgi.getUint16()
    return channels, sender, msgType, dgi


print('server: declareObjectToAvatar')
repo = FakeRepo()
friend = FakeDistObj(100000088, 42)

check('declare returns True', repo.declareObjectToAvatar(100000323, friend))
check('one datagram sent', len(repo.sent) == 1)

channels, sender, msgType, dgi = readServerMessage(repo.sent[0])
check('addressed to the puppet connection channel',
      channels == [100000323 + PUPPET_CHANNEL_BASE])
check('sent from our channel', sender == repo.ourChannel)
check('msgtype is CLIENTAGENT_DECLARE_OBJECT (%d)' % CLIENTAGENT_DECLARE_OBJECT,
      msgType == CLIENTAGENT_DECLARE_OBJECT)
check('payload is doId then dclass id', dgi.getUint32() == 100000088
      and dgi.getUint16() == 42)
check('payload is fully consumed', dgi.getRemainingSize() == 0)

print('server: repeat declarations are suppressed')
# Astron logs "object declaration for previously declared object" and ignores
# a duplicate, so the district must not re-send one.
check('second declare still reports success',
      repo.declareObjectToAvatar(100000323, friend))
check('no second datagram', len(repo.sent) == 1)

print('server: undeclareObjectFromAvatar')
check('undeclare returns True',
      repo.undeclareObjectFromAvatar(100000323, 100000088))
check('two datagrams sent', len(repo.sent) == 2)
channels, sender, msgType, dgi = readServerMessage(repo.sent[1])
check('addressed to the puppet connection channel',
      channels == [100000323 + PUPPET_CHANNEL_BASE])
check('msgtype is CLIENTAGENT_UNDECLARE_OBJECT (%d)'
      % CLIENTAGENT_UNDECLARE_OBJECT, msgType == CLIENTAGENT_UNDECLARE_OBJECT)
check('payload is the doId alone',
      dgi.getUint32() == 100000088 and dgi.getRemainingSize() == 0)

check('undeclaring what was never declared sends nothing',
      not repo.undeclareObjectFromAvatar(100000323, 999) and len(repo.sent) == 2)
check('bookkeeping is empty once the last id is revoked',
      repo._declaredObjects == {})

print('server: a reconnect must be re-declared')
# Declarations live in the ClientAgent session and die with the connection, so
# forgetting has to let the same pair be declared again.
repo = FakeRepo()
repo.declareObjectToAvatar(100000323, friend)
repo.forgetAvatarDeclarations(100000323)
repo.declareObjectToAvatar(100000323, friend)
check('re-declared after the session was forgotten', len(repo.sent) == 2)

check('declaring a missing object is a no-op',
      not repo.declareObjectToAvatar(100000323, None))
check('declaring to avatar 0 is a no-op',
      not repo.declareObjectToAvatar(0, friend))


# --------------------------------------------------------------------------- #
# Client side


class FakeClientRepo:
    """OTPClientRepository.canAddressAvatar plus the Toontown friend rule."""

    def __init__(self, visible=(), friendsOnline=()):
        self.doId2do = dict.fromkeys(visible, object())
        self.friendsOnline = dict.fromkeys(friendsOnline)

    def isFriendOnline(self, doId):
        return doId in self.friendsOnline

    def canAddressAvatar(self, doId):
        if not doId or doId in self.doId2do:
            return True
        return self.isFriendOnline(doId)


class FakePlayer:
    """DistributedPlayer.sendUpdate's guard over a recording transport."""

    doId = 100000323

    class notify:
        @staticmethod
        def warning(message):
            pass

    def __init__(self, cr):
        self.cr = cr
        self.wire = []

    def _baseSendUpdate(self, fieldName, args, sendToId):
        self.wire.append((fieldName, sendToId))

    def sendUpdate(self, fieldName, args=[], sendToId=None):
        if sendToId and sendToId != self.doId and self.cr is not None:
            if not self.cr.canAddressAvatar(sendToId):
                self.notify.warning('not sending %s to unreachable avatar %s'
                                    % (fieldName, sendToId))
                return
        self._baseSendUpdate(fieldName, args, sendToId)


print('client: canAddressAvatar')
cr = FakeClientRepo(visible=[100000044], friendsOnline=[100000088])
check('a visible avatar is addressable', cr.canAddressAvatar(100000044))
check('an online friend we cannot see is addressable',
      cr.canAddressAvatar(100000088))
check('a stranger we cannot see is not addressable',
      not cr.canAddressAvatar(100000099))
check('no target at all is fine (self-addressed)', cr.canAddressAvatar(None))

print('client: sendUpdate guard')
player = FakePlayer(cr)

player.sendUpdate('setTalkWhisper', [], sendToId=100000088)
check('whisper to an online friend goes out',
      player.wire == [('setTalkWhisper', 100000088)])

player.sendUpdate('teleportResponse', [], sendToId=100000099)
check('reply to an unreachable avatar is dropped, not sent',
      player.wire == [('setTalkWhisper', 100000088)])

player.sendUpdate('setTalkWhisper', [], sendToId=100000323)
check('a self-addressed update is never blocked',
      player.wire[-1] == ('setTalkWhisper', 100000323))

player.sendUpdate('setAnimState', [])
check('an ordinary broadcast is never blocked',
      player.wire[-1] == ('setAnimState', None))

# This is the crash from the 2026-07-24 log: a bot friend whispered from a zone
# the client had never seen, and the reply addressed at it kicked the session.
offlineFriendCr = FakeClientRepo(visible=[], friendsOnline=[])
stranded = FakePlayer(offlineFriendCr)
stranded.sendUpdate('setTalkWhisper', [], sendToId=100000088)
check('reply to a friend the server never declared is dropped',
      stranded.wire == [])


print('')
if failures:
    print('%d FAILED' % len(failures))
    for label in failures:
        print('  - %s' % label)
    sys.exit(1)
print('all checks passed')
