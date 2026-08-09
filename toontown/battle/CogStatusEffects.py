"""Compact Cog battle-status transport shared by the AI and client.

The original battle DC schema only exposes a string containing the indices of
lured Cogs.  Reuse that existing field with a versioned payload so status data
can stay server-authoritative without changing the DC files.  The client
passes the legacy lure-index string into the preserved stock battle class.
"""

STATUS_PAYLOAD_PREFIX = '!CSE1!'

EFFECT_LURE = 'lure'
EFFECT_SOAKED = 'soaked'
EFFECT_SPLATTERED = 'splattered'
EFFECT_RINGING = 'ringing'
EFFECT_DAZED = 'dazed'
EFFECT_SCORCHED = 'scorched'

EFFECT_CATEGORY_BUFF = 'buff'
EFFECT_CATEGORY_DEBUFF = 'debuff'

# Outcome flags used by the server's beginning-of-round Scorched tick.
STATUS_DAMAGE_FLAG_DIED = 0x01
STATUS_DAMAGE_FLAG_REVIVED = 0x02

_EFFECT_CATEGORIES = {
    EFFECT_LURE: EFFECT_CATEGORY_DEBUFF,
    EFFECT_SOAKED: EFFECT_CATEGORY_DEBUFF,
    EFFECT_SPLATTERED: EFFECT_CATEGORY_DEBUFF,
    EFFECT_RINGING: EFFECT_CATEGORY_DEBUFF,
    EFFECT_DAZED: EFFECT_CATEGORY_DEBUFF,
    EFFECT_SCORCHED: EFFECT_CATEGORY_DEBUFF,
}

_EFFECT_TO_CODE = {
    EFFECT_LURE: 'L',
    EFFECT_SOAKED: 'W',
    EFFECT_SPLATTERED: 'P',
    EFFECT_RINGING: 'R',
    EFFECT_DAZED: 'D',
    EFFECT_SCORCHED: 'C',
}
_CODE_TO_EFFECT = dict((code, effect) for effect, code in _EFFECT_TO_CODE.items())


def getEffectCategory(effectName):
    """Return whether an effect uses the buff or debuff tile style."""
    return _EFFECT_CATEGORIES.get(effectName, EFFECT_CATEGORY_DEBUFF)


def _safePositiveInt(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return 0
    return max(0, value)


def makeEffectData(level, value):
    """Build normalized data for a gag-applied Cog status effect."""
    return {
        'level': max(0, min(8, _safePositiveInt(level))),
        'value': _safePositiveInt(value),
    }


def getEffectLevel(effectData, default=0):
    if isinstance(effectData, dict):
        return max(0, min(8, _safePositiveInt(effectData.get('level', default))))
    return max(0, min(8, _safePositiveInt(default)))


def getEffectValue(effectData, default=0):
    if isinstance(effectData, dict):
        return _safePositiveInt(effectData.get('value', default))
    value = _safePositiveInt(effectData)
    return value if value > 0 else _safePositiveInt(default)


def encodeCogStatusEffects(suitIds, effectsBySuitId):
    """Return a compact, versioned status payload for the setMembers string.

    Lure retains its legacy ``L<rounds>`` entry.  Gag debuffs use
    ``<code><level>.<value>`` so the client can show the exact source-gag icon
    while the AI keeps the authoritative percentage or delayed damage.
    """
    entries = []
    for suitIndex, suitId in enumerate(suitIds):
        effects = effectsBySuitId.get(suitId, {})
        encodedEffects = []
        for effectName, effectCode in _EFFECT_TO_CODE.items():
            effectData = effects.get(effectName, 0)
            value = getEffectValue(effectData)
            if value <= 0:
                continue
            if effectName == EFFECT_LURE:
                encodedEffects.append('%s%d' % (effectCode, value))
            else:
                level = getEffectLevel(effectData)
                encodedEffects.append('%s%d.%d' % (effectCode, level, value))
        if encodedEffects:
            entries.append('%d:%s' % (suitIndex, ','.join(encodedEffects)))

    if not entries:
        return ''
    return STATUS_PAYLOAD_PREFIX + ';'.join(entries)


def decodeCogStatusEffects(suitIds, payload):
    """Decode a payload into ``(legacyLuredIndices, effectsBySuitId)``.

    Unversioned strings are returned unchanged so a new client remains
    compatible with an older AI server.
    """
    if not isinstance(payload, str) or not payload.startswith(STATUS_PAYLOAD_PREFIX):
        return payload, {}

    effectsBySuitId = {}
    luredIndices = []
    body = payload[len(STATUS_PAYLOAD_PREFIX):]
    if not body:
        return '', effectsBySuitId

    for entry in body.split(';'):
        if not entry or ':' not in entry:
            continue
        indexText, encodedEffects = entry.split(':', 1)
        try:
            suitIndex = int(indexText)
        except ValueError:
            continue
        if suitIndex < 0 or suitIndex >= len(suitIds):
            continue

        suitEffects = {}
        for encodedEffect in encodedEffects.split(','):
            if len(encodedEffect) < 2:
                continue
            effectName = _CODE_TO_EFFECT.get(encodedEffect[0])
            if not effectName:
                continue
            encodedData = encodedEffect[1:]
            if effectName == EFFECT_LURE:
                rounds = _safePositiveInt(encodedData)
                if rounds > 0:
                    suitEffects[effectName] = rounds
                continue

            if '.' in encodedData:
                levelText, valueText = encodedData.split('.', 1)
                level = _safePositiveInt(levelText)
                value = _safePositiveInt(valueText)
            else:
                # Tolerate early development payloads that carried only a value.
                level = 0
                value = _safePositiveInt(encodedData)
            if value > 0:
                suitEffects[effectName] = makeEffectData(level, value)

        if suitEffects:
            suitId = suitIds[suitIndex]
            effectsBySuitId[suitId] = suitEffects
            if getEffectValue(suitEffects.get(EFFECT_LURE, 0)) > 0:
                luredIndices.append(str(suitIndex))

    return ''.join(luredIndices), effectsBySuitId
