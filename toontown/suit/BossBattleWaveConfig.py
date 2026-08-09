"""Data-driven boss battle cog waves for the four Cog Suit bosses.

The AI boss classes call makeWaveSuits() before falling back to their
original suit planner logic. Keep this module light and defensive: a bad
JSON edit should not crash a boss battle.
"""

import json
import os
import random

from toontown.suit import DistributedSuitAI
from toontown.suit import SuitDNA
from toontown.battle import SuitBattleGlobals

CONFIG_RELATIVE_PATH = os.path.join('config', 'boss_battle_waves.json')

_cachedConfig = None
_cachedMtime = None


def _getRootPath():
    here = os.path.abspath(os.path.dirname(__file__))
    return os.path.abspath(os.path.join(here, os.pardir, os.pardir))


def getConfigPath():
    rootPath = _getRootPath()
    path = os.path.join(rootPath, CONFIG_RELATIVE_PATH)
    if os.path.exists(path):
        return path
    return os.path.join(os.getcwd(), CONFIG_RELATIVE_PATH)


def _loadConfig():
    global _cachedConfig
    global _cachedMtime
    path = getConfigPath()
    if not os.path.exists(path):
        return None
    try:
        mtime = os.path.getmtime(path)
        if _cachedConfig is not None and _cachedMtime == mtime:
            return _cachedConfig
        with open(path, 'r') as handle:
            data = json.load(handle)
        _cachedConfig = data
        _cachedMtime = mtime
        return data
    except Exception as error:
        print('BossBattleWaveConfig: could not read %s: %s' % (path, error))
        return None


def _asBool(value, default=False):
    if value is None:
        return default
    if isinstance(value, str):
        return value.lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


def _asInt(value, default=0, minimum=None, maximum=None):
    try:
        value = int(value)
    except Exception:
        value = default
    if minimum is not None:
        value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def _clampNamedSuitLevel(suitName, level):
    attributes = SuitBattleGlobals.SuitAttributes.get(suitName)
    if not attributes:
        return level
    minLevel = attributes['level'] + 1
    maxLevel = attributes['level'] + len(attributes['hp'])
    return max(minLevel, min(maxLevel, level))


def _getPhaseSpec(config, bossKey, battleNumber, teamSize):
    if not config or not _asBool(config.get('enabled'), True):
        return None
    bosses = config.get('bosses', {})
    bossSpec = bosses.get(bossKey)
    if not bossSpec or not _asBool(bossSpec.get('enabled'), True):
        return None
    phases = bossSpec.get('battle_phases', {})
    phaseSpec = phases.get(str(battleNumber))
    if not phaseSpec or not _asBool(phaseSpec.get('enabled'), True):
        return None
    teamGroups = phaseSpec.get('toon_groups', {})
    groupSpec = teamGroups.get(str(max(1, min(4, int(teamSize)))))
    if groupSpec is None:
        return None
    return bossSpec, phaseSpec, groupSpec


def _makeSuit(air, zoneId, entry, bossSpec, phaseSpec, defaultDept):
    dept = entry.get('dept') or bossSpec.get('dept') or defaultDept
    if dept not in SuitDNA.suitDepts:
        dept = defaultDept
    if dept not in SuitDNA.suitDepts:
        dept = random.choice(SuitDNA.suitDepts)

    level = _asInt(entry.get('level'), 1, 1, getattr(SuitBattleGlobals, 'COG_BATTLE_MAX_LEVEL', 12))
    suitName = entry.get('suit', 'random')
    suit = DistributedSuitAI.DistributedSuitAI(air, None)
    suit.dna = SuitDNA.SuitDNA()

    if suitName and suitName != 'random' and suitName in SuitDNA.suitHeadTypes:
        level = _clampNamedSuitLevel(suitName, level)
        suit.dna.newSuit(suitName)
    else:
        suitType = SuitDNA.getRandomSuitType(level)
        suit.dna.newSuitRandom(suitType, dept)

    suit.setLevel(level)

    defaultSkelecog = _asBool(phaseSpec.get('default_skelecog'), False)
    if _asBool(entry.get('skelecog'), defaultSkelecog):
        suit.setSkelecog(1)

    defaultRevives = _asInt(phaseSpec.get('default_revives'), 0, 0, 10)
    revives = _asInt(entry.get('revives'), defaultRevives, 0, 10)
    if revives and hasattr(suit, 'setSkeleRevives'):
        suit.setSkeleRevives(revives)

    if _asBool(entry.get('v2'), False) and hasattr(suit, 'setV2Cog'):
        suit.setV2Cog(1)

    suit.generateWithRequired(zoneId)
    try:
        suit.node().setName('suit-%s' % suit.doId)
    except Exception:
        pass
    return suit


def _deleteCreatedSuits(activeSuits, reserveSuits):
    for suit in activeSuits:
        try:
            suit.requestDelete()
        except Exception:
            pass
    for suit, _chance in reserveSuits:
        try:
            suit.requestDelete()
        except Exception:
            pass


def _entryCount(entry):
    return _asInt(entry.get('count'), 1, 1, 20)


def _buildSuits(air, zoneId, bossSpec, phaseSpec, groupSpec, defaultDept):
    activeSuits = []
    reserveSuits = []
    try:
        for entry in groupSpec.get('active', []):
            for _index in range(_entryCount(entry)):
                activeSuits.append(_makeSuit(air, zoneId, entry, bossSpec, phaseSpec, defaultDept))
        for entry in groupSpec.get('reserve', []):
            joinChance = _asInt(entry.get('join_chance'), 50, 0, 100)
            for _index in range(_entryCount(entry)):
                reserveSuits.append((_makeSuit(air, zoneId, entry, bossSpec, phaseSpec, defaultDept), joinChance))
    except Exception as error:
        print('BossBattleWaveConfig: failed to build configured wave: %s' % error)
        _deleteCreatedSuits(activeSuits, reserveSuits)
        return None

    while len(activeSuits) > 4:
        reserveSuits.insert(0, (activeSuits.pop(), 100))

    reserveSuits.sort(key=lambda info: info[1])
    return {'activeSuits': activeSuits, 'reserveSuits': reserveSuits}


def makeWaveSuits(air, zoneId, bossKey, battleNumber, teamSize, defaultDept=None):
    """Return suit handles for a configured boss wave, or None to use fallback."""
    try:
        teamSize = int(teamSize)
    except Exception:
        teamSize = 0
    if teamSize <= 0:
        return {'activeSuits': [], 'reserveSuits': []}

    config = _loadConfig()
    spec = _getPhaseSpec(config, bossKey, battleNumber, teamSize)
    if spec is None:
        return None
    bossSpec, phaseSpec, groupSpec = spec
    return _buildSuits(air, zoneId, bossSpec, phaseSpec, groupSpec, defaultDept)
