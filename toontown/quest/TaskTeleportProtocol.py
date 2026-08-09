"""Private client/AI transport for paid ToonTask NPC teleports.

This source tree does not ship DC files, so this deliberately follows the
existing Group Finder transport: an authenticated, self-addressed whisper goes
to the AI and an intercepted system message carries the result back.
"""

import base64
import json
import time
import zlib

from toontown.hood import ZoneUtil
from toontown.quest import TaskTeleportGlobals

CLIENT_PREFIX = '__TT_TASK_TELEPORT_REQUEST__:'
SERVER_PREFIX = '__TT_TASK_TELEPORT_EVENT__:'
MAX_JSON_BYTES = 4096
MAX_WIRE_BYTES = 8192
REQUEST_COOLDOWN = 1.5


def _encode(prefix, payload):
    raw = json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('ToonTask teleport payload is too large')
    packed = zlib.compress(raw, 6)
    encoded = base64.urlsafe_b64encode(packed).decode('ascii')
    wire = prefix + encoded
    if len(wire) > MAX_WIRE_BYTES:
        raise ValueError('ToonTask teleport wire message is too large')
    return wire


def _decode(prefix, message):
    if not isinstance(message, str) or not message.startswith(prefix):
        return None
    if len(message) > MAX_WIRE_BYTES:
        return None
    encoded = message[len(prefix):]
    if not encoded:
        return None
    try:
        packed = base64.urlsafe_b64decode(encoded.encode('ascii'))
        inflater = zlib.decompressobj()
        raw = inflater.decompress(packed, MAX_JSON_BYTES + 1)
        if (len(raw) > MAX_JSON_BYTES or inflater.unconsumed_tail or
                not inflater.eof or inflater.unused_data):
            return None
        payload = json.loads(raw.decode('utf-8'))
    except (TypeError, ValueError, UnicodeError, zlib.error):
        return None
    return payload if isinstance(payload, dict) else None


def encodeClientRequest(payload):
    return _encode(CLIENT_PREFIX, payload)


def decodeClientRequest(message):
    return _decode(CLIENT_PREFIX, message)


def encodeServerEvent(payload):
    return _encode(SERVER_PREFIX, payload)


def decodeServerEvent(message):
    return _decode(SERVER_PREFIX, message)


def isClientWireMessage(message):
    return isinstance(message, str) and message.startswith(CLIENT_PREFIX)


def _sendServerEvent(avatar, payload):
    try:
        avatar.sendUpdate('setSystemMessage', [0, encodeServerEvent(payload)])
        return True
    except Exception:
        return False


def _sendNotice(avatar, requestId, code, text):
    return _sendServerEvent(avatar, {
        'type': 'notice',
        'requestId': requestId,
        'code': code,
        'text': text,
    })


def _avatarCanTeleport(avatar):
    try:
        if avatar.getHp() <= 0 or avatar.getBattleId() != 0:
            return False
    except Exception:
        return False
    try:
        zoneId = int(getattr(avatar, 'zoneId', 0) or 0)
    except (TypeError, ValueError):
        return False
    return zoneId >= 1000


def handleClientMessage(avatar, message):
    """Validate, charge and approve one request on the AI server."""
    payload = decodeClientRequest(message)
    if payload is None:
        return False

    try:
        requestId = int(payload.get('requestId', 0))
    except (TypeError, ValueError):
        requestId = 0

    if payload.get('action') != 'teleport':
        _sendNotice(avatar, requestId, 'invalid', TaskTeleportGlobals.INVALID_TASK_TEXT)
        return True

    now = time.time()
    lastRequest = float(getattr(avatar, '_lastTaskTeleportRequestTime', 0.0) or 0.0)
    if now - lastRequest < REQUEST_COOLDOWN:
        _sendNotice(avatar, requestId, 'wait', TaskTeleportGlobals.WAIT_TEXT)
        return True
    avatar._lastTaskTeleportRequestTime = now

    questDesc = TaskTeleportGlobals.normalizeQuestDesc(payload.get('quest'))
    if questDesc is None or questDesc not in getattr(avatar, 'quests', []):
        _sendNotice(avatar, requestId, 'invalid', TaskTeleportGlobals.INVALID_TASK_TEXT)
        return True
    if not _avatarCanTeleport(avatar):
        _sendNotice(avatar, requestId, 'busy', TaskTeleportGlobals.BUSY_TEXT)
        return True

    info = TaskTeleportGlobals.getTaskTeleportInfo(avatar, questDesc)
    if info is None:
        _sendNotice(avatar, requestId, 'invalid', TaskTeleportGlobals.INVALID_TASK_TEXT)
        return True

    currentZoneId = int(getattr(avatar, 'zoneId', 0) or 0)
    if currentZoneId == info['zoneId']:
        _sendNotice(avatar, requestId, 'already',
                    TaskTeleportGlobals.ALREADY_THERE_TEXT % info['npcName'])
        return True

    cost = info['cost']
    walletBefore = int(getattr(avatar, 'money', 0) or 0)
    bankBefore = int(getattr(avatar, 'bankMoney', 0) or 0)
    if not avatar.takeMoney(cost, True):
        _sendNotice(avatar, requestId, 'money',
                    TaskTeleportGlobals.NOT_ENOUGH_TEXT % (cost, info['npcName']))
        return True

    approved = _sendServerEvent(avatar, {
        'type': 'approved',
        'requestId': requestId,
        'npcId': info['npcId'],
        'npcName': info['npcName'],
        'zoneId': info['zoneId'],
        'hoodId': info['hoodId'],
        'cost': cost,
    })
    if not approved:
        # Do not keep a fee when the result could not reach the client.  Restore
        # the exact wallet/bank split instead of using addMoney, which can run
        # reward multipliers and would not preserve jar-first accounting.
        avatar.b_setMoney(walletBefore)
        avatar.b_setBankMoney(bankBefore)
        return True

    try:
        avatar.air.writeServerEvent(
            'boughtTaskTeleport', avatar.doId,
            '%s|%s|%s|%s' % (info['npcId'], cost, info['zoneId'], questDesc[0]))
    except Exception:
        pass
    return True


def sendRequest(questDesc, requestId):
    """Send one authenticated request from the local Toon to its AI object."""
    toon = getattr(base, 'localAvatar', None)
    if toon is None:
        return False
    questDesc = TaskTeleportGlobals.normalizeQuestDesc(questDesc)
    if questDesc is None:
        return False
    try:
        wire = encodeClientRequest({
            'action': 'teleport',
            'requestId': int(requestId),
            'quest': questDesc,
        })
        toon.sendUpdate('setTalkWhisper', [0, 0, '', wire, [], 0])
    except Exception:
        return False
    return True


def _showSystemMessage(text):
    try:
        base.localAvatar.setSystemMessage(0, str(text))
    except Exception:
        pass


def _performApprovedTeleport(payload):
    try:
        zoneId = int(payload['zoneId'])
    except (KeyError, TypeError, ValueError):
        _showSystemMessage(TaskTeleportGlobals.FAILED_TEXT)
        return

    try:
        toon = base.localAvatar
        place = base.cr.playGame.getPlace()
    except Exception:
        place = None
        toon = None
    if toon is None or place is None:
        _showSystemMessage(TaskTeleportGlobals.FAILED_TEXT)
        return

    if toon.hasActiveBoardingGroup():
        _showSystemMessage(TaskTeleportGlobals.BUSY_TEXT)
        return

    state = place.getState()
    if state == 'stickerBook':
        # Use the book's own close-and-teleport path so the normal CloseBook and
        # TeleportOut animations run in the intended order.
        toon.book.doneStatus = {'mode': 'teleport', 'hood': zoneId}
        messenger.send('bookDone')
        return
    if state == 'walk':
        try:
            toon.questPage.hideQuestsOnscreen()
        except Exception:
            pass
        place.requestTeleport(ZoneUtil.getHoodId(zoneId), zoneId, None, -1)
        return

    _showSystemMessage(TaskTeleportGlobals.BUSY_TEXT)


def handleServerMessage(message):
    """Consume one AI result on the client before normal whisper display."""
    payload = decodeServerEvent(message)
    if payload is None:
        return False

    messenger.send('taskTeleportResult', [payload])
    eventType = payload.get('type')
    if eventType == 'notice':
        _showSystemMessage(payload.get('text') or TaskTeleportGlobals.FAILED_TEXT)
    elif eventType == 'approved':
        _performApprovedTeleport(payload)
    return True
