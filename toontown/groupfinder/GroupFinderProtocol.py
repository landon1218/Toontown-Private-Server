"""Private transport used by the Group Finder.

The source does not include its DC files, so the feature deliberately reuses
existing, self-addressed Toon message fields instead of introducing a new
DistributedObject. Requests travel as a whisper addressed to the sender's own
Toon object; replies travel as system messages to that same client. Both are
intercepted before normal chat/UI presentation.

Toontown's chat fields are intentionally small. A creation notice fits in one
field, while a real group snapshot usually does not. Server events therefore
use a small chunk envelope and are reassembled before JSON decoding. This is
why group listings and the HUD remain reliable even when all four member
records are present.
"""

import base64
import json
import time
import zlib

CLIENT_PREFIX = '__TT_GROUP_FINDER_REQUEST__:'
SERVER_PREFIX = '__TT_GROUP_FINDER_EVENT__:'
SERVER_CHUNK_PREFIX = '__TT_GROUP_FINDER_PART__:'
MAX_JSON_BYTES = 48000
MAX_WIRE_BYTES = 60000

# Keep every individual DC string comfortably below its declared ceiling. All
# generated wire data is ASCII, so character and byte counts are identical.
#
# The two directions do NOT share a limit, and conflating them was a live bug:
#   server -> client rides setSystemMessage(uint32, string(0-256))
#   client -> server rides setTalkWhisper(..., string(0-400), ...)
# Requests were being measured against the 220 server bound, and the widest
# create/update form already encoded to exactly 220 -- one character from
# silently failing, with no room to add a field to the listing form.
SAFE_FIELD_CHARS = 220
SAFE_REQUEST_CHARS = 360
CHUNK_TTL = 20.0

_serverChunkSerial = 0
_clientChunkSets = {}


def _encode(prefix, payload):
    raw = json.dumps(payload, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    if len(raw) > MAX_JSON_BYTES:
        raise ValueError('Group Finder payload is too large')
    packed = zlib.compress(raw, 6)
    encoded = base64.urlsafe_b64encode(packed).decode('ascii')
    wire = prefix + encoded
    if len(wire) > MAX_WIRE_BYTES:
        raise ValueError('Group Finder wire message is too large')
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
        if (len(raw) > MAX_JSON_BYTES or inflater.unconsumed_tail
                or not inflater.eof or inflater.unused_data):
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


def _nextChunkId(wire):
    global _serverChunkSerial
    _serverChunkSerial = (_serverChunkSerial + 1) & 0xFFFF
    checksum = zlib.crc32(wire.encode('ascii')) & 0xFFFFFFFF
    return '%08x%04x' % (checksum, _serverChunkSerial)


def encodeServerMessages(payload):
    """Return one or more DC-safe strings for one logical server event."""
    wire = encodeServerEvent(payload)
    if len(wire) <= SAFE_FIELD_CHARS:
        return [wire]

    chunkId = _nextChunkId(wire)
    # Reserve enough room for a three-digit index/count and separators. The
    # loop below still verifies the actual finished message size.
    reserve = len(SERVER_CHUNK_PREFIX) + len(chunkId) + len(':999:999:')
    pieceSize = max(32, SAFE_FIELD_CHARS - reserve)
    pieces = [wire[index:index + pieceSize]
              for index in range(0, len(wire), pieceSize)]
    total = len(pieces)
    messages = []
    for index, piece in enumerate(pieces):
        message = '%s%s:%s:%s:%s' % (
            SERVER_CHUNK_PREFIX, chunkId, index, total, piece)
        if len(message) > SAFE_FIELD_CHARS:
            raise ValueError('Group Finder chunk exceeded safe field size')
        messages.append(message)
    return messages


def isClientWireMessage(message):
    return isinstance(message, str) and message.startswith(CLIENT_PREFIX)


def _discardStaleChunks(now=None):
    if now is None:
        now = time.time()
    for chunkId, state in list(_clientChunkSets.items()):
        if now - state.get('updatedAt', now) > CHUNK_TTL:
            _clientChunkSets.pop(chunkId, None)


def _acceptServerChunk(message):
    """Consume one chunk and return a reconstructed wire string when complete."""
    if not isinstance(message, str) or not message.startswith(SERVER_CHUNK_PREFIX):
        return None, False

    now = time.time()
    _discardStaleChunks(now)
    body = message[len(SERVER_CHUNK_PREFIX):]
    try:
        chunkId, indexText, totalText, piece = body.split(':', 3)
        index = int(indexText)
        total = int(totalText)
    except (TypeError, ValueError):
        return None, True

    if (not chunkId or len(chunkId) > 32 or total < 1 or total > 999
            or index < 0 or index >= total):
        return None, True

    state = _clientChunkSets.get(chunkId)
    if state is None or state.get('total') != total:
        state = {'total': total, 'parts': {}, 'updatedAt': now}
        _clientChunkSets[chunkId] = state
    state['updatedAt'] = now
    state['parts'][index] = piece

    if len(state['parts']) != total:
        return None, True
    try:
        wire = ''.join(state['parts'][partIndex] for partIndex in range(total))
    except KeyError:
        return None, True
    _clientChunkSets.pop(chunkId, None)
    if len(wire) > MAX_WIRE_BYTES:
        return None, True
    return wire, True


def _dispatchServerPayload(payload):
    eventType = payload.get('type')
    if eventType == 'snapshot':
        try:
            base.localAvatar.groupFinderState = payload
        except Exception:
            pass
        messenger.send('groupFinderUpdate', [payload])
    elif eventType == 'notice':
        messenger.send('groupFinderNotice', [payload])
    elif eventType == 'teleport':
        messenger.send('groupFinderTeleport', [payload])


def handleServerMessage(message):
    """Consume one server event or event chunk on the client."""
    wire, wasChunk = _acceptServerChunk(message)
    if wasChunk:
        if wire is None:
            return True
        message = wire

    payload = decodeServerEvent(message)
    if payload is None:
        return False if not wasChunk else True
    _dispatchServerPayload(payload)
    return True


def sendRequest(action, **fields):
    """Send an authenticated request from the local Toon to its AI object."""
    toon = getattr(base, 'localAvatar', None)
    if toon is None:
        return False
    payload = {'action': str(action)}
    payload.update(fields)
    try:
        wire = encodeClientRequest(payload)
        # Requests fit in one field; guard it explicitly so a future form
        # expansion is a loud failure rather than a Create button that does
        # nothing.  ``tools/test_group_finder.py`` checks every permutation.
        if len(wire) > SAFE_REQUEST_CHARS:
            raise ValueError('Group Finder request is too large')
        # This field already has an AI receive copy for bot whispers. Addressing
        # it to our own object makes the owner channel the authenticated sender.
        toon.sendUpdate('setTalkWhisper', [0, 0, '', wire, [], 0])
    except Exception:
        return False
    return True
