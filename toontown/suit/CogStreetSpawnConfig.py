"""Server-side cog street spawn configuration loader.

This keeps street cog/V2.0 rules in a JSON file instead of forcing you to
edit DistributedSuitPlannerAI.py.  The AI server can live-reload the file for
new street spawns when the JSON timestamp changes.
"""

import copy
import json
import os

try:
    from panda3d.core import ConfigVariableString
except Exception:
    ConfigVariableString = None

STREET_MIX_NORMAL_TOKEN = 'normal'
CONFIG_FILENAME = 'cog_street_spawn_config.json'

# Legacy defaults.  These are used only if the JSON file is missing or broken.
DEFAULT_SUIT_HOOD_INFO = [[2100, 5, 15, 0, 5, 20, 3, (1, 5, 10, 40, 60, 80), (25, 25, 25, 25), (1, 2, 3), []],
 [2200, 6, 16, 0, 8, 17, 4, (1, 5, 10, 40, 60, 80), (10, 70, 10, 10), (1, 2, 3), []],
 [2300, 3, 10, 0, 5, 15, 3, (1, 5, 10, 40, 60, 80), (10, 10, 40, 40), (1, 2, 3), []],
 [1100, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (90, 10, 0, 0), (2, 3, 4), []],
 [1200, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (0, 0, 90, 10), (3, 4, 5, 6), []],
 [1300, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (40, 40, 10, 10), (3, 4, 5, 6), []],
 [3100, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (90, 10, 0, 0), (5, 6, 7), []],
 [3200, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (10, 20, 30, 40), (5, 6, 7), []],
 [3300, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (5, 85, 5, 5), (7, 8, 9), []],
 [4100, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (0, 0, 50, 50), (2, 3, 4), []],
 [4200, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (0, 0, 90, 10), (3, 4, 5, 6), []],
 [4300, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (50, 50, 0, 0), (3, 4, 5, 6), []],
 [5100, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (0, 20, 10, 70), (2, 3, 4), []],
 [5200, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (10, 70, 0, 20), (3, 4, 5, 6), []],
 [5300, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (5, 5, 5, 85), (3, 4, 5, 6), []],
 [9100, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (25, 25, 25, 25), (6, 7, 8, 9), []],
 [9200, 1, 5, 0, 99, 100, 4, (1, 5, 10, 40, 60, 80), (5, 5, 85, 5), (6, 7, 8, 9), []],
 [11000, 3, 15, 0, 0, 0, 4, (1, 5, 10, 40, 60, 80), (0, 0, 0, 100), (4, 5, 6), []],
 [11200, 10, 20, 0, 0, 0, 4, (1, 5, 10, 40, 60, 80), (0, 0, 0, 100), (4, 5, 6), []],
 [12000, 10, 20, 0, 0, 0, 4, (1, 5, 10, 40, 60, 80), (0, 0, 100, 0), (7, 8, 9), []],
 [13000, 10, 20, 0, 0, 0, 4, (1, 5, 10, 40, 60, 80), (0, 100, 0, 0), (8, 9, 10), []]]
DEFAULT_SPECIFIC_COG_HOOD_INFO = {2200: (('normal', 90), ('hh', 10))}
DEFAULT_V2_COG_HOOD_INFO = {1100: (12.5, 2, 1),
 1200: (12.5, 2, 1),
 1300: (12.5, 2, 1),
 2100: (12.5, 2, 1),
 2200: (8, 1, 1),
 2300: (12.5, 2, 1),
 3100: (12.5, 2, 1),
 3200: (12.5, 2, 1),
 3300: (12.5, 2, 1),
 4100: (12.5, 2, 1),
 4200: (12.5, 2, 1),
 4300: (12.5, 2, 1),
 5100: (12.5, 2, 1),
 5200: (12.5, 2, 1),
 5300: (12.5, 2, 1),
 9100: (12.5, 2, 1),
 9200: (12.5, 2, 1),
 11000: (12.5, 2, 1),
 11200: (12.5, 2, 1),
 12000: (12.5, 2, 1),
 13000: (12.5, 2, 1)}
DEFAULT_V2_SPECIFIC_COG_HOOD_INFO = {2200: (('normal', 95), ('hh', 5))}

# Independent per-street Cog Field Office (Cogdo) targets.  The original
# allocator used a global 13.5 percent target, which normally produced about
# two to three Field Offices on each neighborhood street but stored no values
# the editor could display.  These defaults preserve that practical result.
DEFAULT_FIELD_OFFICE_HOOD_INFO = {
    1100: (2, 3), 1200: (2, 3), 1300: (2, 3),
    2100: (2, 3), 2200: (2, 3), 2300: (2, 3),
    3100: (2, 3), 3200: (2, 3), 3300: (2, 3),
    4100: (2, 3), 4200: (2, 3), 4300: (2, 3),
    5100: (2, 3), 5200: (2, 3), 5300: (2, 3),
    9100: (2, 3), 9200: (2, 3),
    10000: (0, 0), 11000: (0, 0), 11200: (0, 0),
    12000: (0, 0), 13000: (0, 0),
}
# Percentage of eligible ordinary walking spawns replaced by a Support Bot.
# Only real neighborhood streets are enabled; HQ courtyards remain unchanged.
# Values are deliberately varied and hard-capped at 15% by the loader.
DEFAULT_SUPPORT_BOT_HOOD_INFO = {
    1100: 5.0, 1200: 7.0, 1300: 9.0,
    2100: 4.0, 2200: 6.0, 2300: 8.0,
    3100: 8.0, 3200: 10.0, 3300: 12.0,
    4100: 7.0, 4200: 9.0, 4300: 11.0,
    5100: 9.0, 5200: 11.0, 5300: 13.0,
    9100: 12.0, 9200: 14.0,
}

_DEPT_KEYS = ('bossbot', 'lawbot', 'cashbot', 'sellbot')
_CONFIG_CACHE = None
_CONFIG_MTIME = None
_CONFIG_PATH = None
_LAST_ERROR = None


def _default_config_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), CONFIG_FILENAME)


def getConfigPath():
    explicit = ''
    if ConfigVariableString is not None:
        try:
            explicit = ConfigVariableString('cog-street-spawn-config', '').value
        except Exception:
            explicit = ''
    if explicit:
        return os.path.abspath(os.path.expanduser(explicit))
    return _default_config_path()


def _clean_int(value, fallback=0):
    try:
        return int(float(value))
    except Exception:
        return fallback


def _clean_float(value, fallback=0.0):
    try:
        return float(value)
    except Exception:
        return fallback


def _clamp(value, low, high):
    return max(low, min(high, value))


def _normalize_mix(entries):
    cleaned = []
    if not entries:
        return cleaned
    for entry in entries:
        if isinstance(entry, dict):
            code = entry.get('cog', entry.get('code', STREET_MIX_NORMAL_TOKEN))
            weight = entry.get('weight', 0)
        elif isinstance(entry, (list, tuple)) and len(entry) >= 2:
            code, weight = entry[0], entry[1]
        else:
            continue
        code = str(code)
        weight = _clean_int(weight, 0)
        if weight > 0:
            cleaned.append((code, weight))
    return tuple(cleaned)


def _default_street_dict():
    streets = {}
    for row in DEFAULT_SUIT_HOOD_INFO:
        zone = int(row[0])
        chance, max_active, revives = DEFAULT_V2_COG_HOOD_INFO.get(zone, (12.5, 2, 1))
        streets[zone] = {
            'name': '',
            'normal': {
                'minSuits': int(row[1]),
                'maxSuits': int(row[2]),
                'minBuildings': int(row[3]),
                'maxBuildings': int(row[4]),
                'buildingWeight': int(row[5]),
                'maxSuitsPerBattle': int(row[6]),
                'joinChances': [int(x) for x in row[7]],
                'deptWeights': {
                    _DEPT_KEYS[0]: int(row[8][0]),
                    _DEPT_KEYS[1]: int(row[8][1]),
                    _DEPT_KEYS[2]: int(row[8][2]),
                    _DEPT_KEYS[3]: int(row[8][3]),
                },
                'levels': [int(x) for x in row[9]],
                'supportBotChance': float(DEFAULT_SUPPORT_BOT_HOOD_INFO.get(zone, 0.0)),
                'exactCogMix': [{'cog': code, 'weight': weight} for code, weight in DEFAULT_SPECIFIC_COG_HOOD_INFO.get(zone, ())],
            },
            'fieldOffices': {
                'minBuildings': int(DEFAULT_FIELD_OFFICE_HOOD_INFO.get(zone, (0, 0))[0]),
                'maxBuildings': int(DEFAULT_FIELD_OFFICE_HOOD_INFO.get(zone, (0, 0))[1]),
            },
            'v2': {
                'chance': float(chance),
                'maxActive': int(max_active),
                'revives': int(revives),
                'invasionChance': float(chance),
                'buildingBossChance': float(chance),
                'buildingBossRevives': int(revives),
                'exactCogMix': [{'cog': code, 'weight': weight} for code, weight in DEFAULT_V2_SPECIFIC_COG_HOOD_INFO.get(zone, ())],
            },
        }
    return streets


def _read_json_config(path):
    with open(path, 'r', encoding='utf-8') as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError('top-level JSON value must be an object')
    return data


def _street_entry_for(data, zone):
    streets = data.get('streets', {})
    if not isinstance(streets, dict):
        return {}
    return streets.get(str(zone), streets.get(zone, {})) or {}


def _dept_tuple(value, fallback):
    if isinstance(value, dict):
        return tuple(_clean_int(value.get(key), fallback[i]) for i, key in enumerate(_DEPT_KEYS))
    if isinstance(value, (list, tuple)):
        result = []
        for i in range(4):
            result.append(_clean_int(value[i], fallback[i]) if i < len(value) else fallback[i])
        return tuple(result)
    return tuple(fallback)


def _normalize_config(data):
    result = {'version': 2, 'streets': {}}
    defaults = _default_street_dict()
    for zone in sorted(defaults.keys()):
        default_entry = defaults[zone]
        raw_entry = _street_entry_for(data, zone)
        if not isinstance(raw_entry, dict):
            raw_entry = {}
        raw_normal = raw_entry.get('normal', {})
        if not isinstance(raw_normal, dict):
            raw_normal = {}
        raw_field_offices = raw_entry.get('fieldOffices', raw_entry.get('cogdos', {}))
        if not isinstance(raw_field_offices, dict):
            raw_field_offices = {}
        raw_v2 = raw_entry.get('v2', {})
        if not isinstance(raw_v2, dict):
            raw_v2 = {}
        normal_default = default_entry['normal']
        field_office_default = default_entry['fieldOffices']
        v2_default = default_entry['v2']
        normal = {
            'minSuits': max(0, _clean_int(raw_normal.get('minSuits'), normal_default['minSuits'])),
            'maxSuits': max(0, _clean_int(raw_normal.get('maxSuits'), normal_default['maxSuits'])),
            'minBuildings': max(0, _clean_int(raw_normal.get('minBuildings'), normal_default['minBuildings'])),
            'maxBuildings': max(0, _clean_int(raw_normal.get('maxBuildings'), normal_default['maxBuildings'])),
            'buildingWeight': max(0, _clean_int(raw_normal.get('buildingWeight'), normal_default['buildingWeight'])),
            'maxSuitsPerBattle': max(1, _clean_int(raw_normal.get('maxSuitsPerBattle'), normal_default['maxSuitsPerBattle'])),
            'joinChances': [_clamp(_clean_int(x, 0), 0, 100) for x in raw_normal.get('joinChances', normal_default['joinChances'])],
            'deptWeights': _dept_tuple(raw_normal.get('deptWeights'), tuple(normal_default['deptWeights'][key] for key in _DEPT_KEYS)),
            'levels': tuple(max(1, _clean_int(x, 1)) for x in raw_normal.get('levels', normal_default['levels'])),
            'supportBotChance': _clamp(
                _clean_float(raw_normal.get('supportBotChance'),
                             normal_default['supportBotChance']), 0.0, 15.0),
            'exactCogMix': _normalize_mix(raw_normal.get('exactCogMix', normal_default['exactCogMix'])),
        }
        if not normal['levels']:
            normal['levels'] = tuple(normal_default['levels'])
        field_office_min = max(0, _clean_int(
            raw_field_offices.get('minBuildings', raw_field_offices.get('min')),
            field_office_default['minBuildings']))
        field_office_max = max(field_office_min, _clean_int(
            raw_field_offices.get('maxBuildings', raw_field_offices.get('max')),
            field_office_default['maxBuildings']))
        field_offices = {
            'minBuildings': field_office_min,
            'maxBuildings': field_office_max,
        }
        v2_chance = _clamp(_clean_float(raw_v2.get('chance'), v2_default['chance']), 0.0, 100.0)
        v2 = {
            'chance': v2_chance,
            'maxActive': max(0, _clean_int(raw_v2.get('maxActive', raw_v2.get('maxCount')), v2_default['maxActive'])),
            'revives': max(0, _clean_int(raw_v2.get('revives'), v2_default['revives'])),
            'invasionChance': _clamp(_clean_float(raw_v2.get('invasionChance'), v2_chance), 0.0, 100.0),
            'buildingBossChance': _clamp(_clean_float(raw_v2.get('buildingBossChance'), v2_default.get('buildingBossChance', v2_chance)), 0.0, 100.0),
            'buildingBossRevives': max(0, _clean_int(raw_v2.get('buildingBossRevives'), v2_default.get('buildingBossRevives', v2_default['revives']))),
            'exactCogMix': _normalize_mix(raw_v2.get('exactCogMix', v2_default['exactCogMix'])),
        }
        result['streets'][zone] = {
            'name': str(raw_entry.get('name', default_entry.get('name', ''))),
            'normal': normal,
            'fieldOffices': field_offices,
            'v2': v2,
        }
    return result


def loadConfig(force=False):
    global _CONFIG_CACHE, _CONFIG_MTIME, _CONFIG_PATH, _LAST_ERROR
    path = getConfigPath()
    try:
        mtime = os.path.getmtime(path)
    except Exception:
        mtime = None
    if not force and _CONFIG_CACHE is not None and _CONFIG_PATH == path and _CONFIG_MTIME == mtime:
        return _CONFIG_CACHE
    try:
        if mtime is None:
            data = {}
        else:
            data = _read_json_config(path)
        _CONFIG_CACHE = _normalize_config(data)
        _CONFIG_MTIME = mtime
        _CONFIG_PATH = path
        _LAST_ERROR = None
    except Exception as error:
        _LAST_ERROR = str(error)
        _CONFIG_CACHE = _normalize_config({})
        _CONFIG_MTIME = mtime
        _CONFIG_PATH = path
    return _CONFIG_CACHE


def reloadIfChanged(force=False):
    old_path = _CONFIG_PATH
    old_mtime = _CONFIG_MTIME
    loadConfig(force=force)
    return force or old_path != _CONFIG_PATH or old_mtime != _CONFIG_MTIME


def getLastError():
    return _LAST_ERROR


def _clone_rows(rows):
    return [list(row) for row in copy.deepcopy(rows)]


def getSuitHoodInfo():
    config = loadConfig()
    rows = []
    for zone in sorted(config['streets'].keys()):
        normal = config['streets'][zone]['normal']
        rows.append([
            int(zone),
            int(normal['minSuits']),
            int(normal['maxSuits']),
            int(normal['minBuildings']),
            int(normal['maxBuildings']),
            int(normal['buildingWeight']),
            int(normal['maxSuitsPerBattle']),
            tuple(int(x) for x in normal['joinChances']),
            tuple(int(x) for x in normal['deptWeights']),
            tuple(int(x) for x in normal['levels']),
            [],
        ])
    return _clone_rows(rows)


def getSpecificCogHoodInfo():
    config = loadConfig()
    result = {}
    for zone, entry in config['streets'].items():
        mix = tuple(entry['normal'].get('exactCogMix') or ())
        if mix:
            result[int(zone)] = mix
    return copy.deepcopy(result)


def getSupportBotHoodInfo():
    config = loadConfig()
    return {int(zone): float(entry['normal']['supportBotChance'])
            for zone, entry in config['streets'].items()}


def getSupportBotStreetChance(zoneId):
    return getSupportBotHoodInfo().get(int(zoneId), 0.0)


def getFieldOfficeHoodInfo():
    config = loadConfig()
    result = {}
    for zone, entry in config['streets'].items():
        field_offices = entry['fieldOffices']
        result[int(zone)] = {
            'minBuildings': int(field_offices['minBuildings']),
            'maxBuildings': int(field_offices['maxBuildings']),
        }
    return copy.deepcopy(result)


def getFieldOfficeStreetSettings(zoneId):
    zoneId = int(zoneId)
    table = getFieldOfficeHoodInfo()
    return table.get(zoneId, {'minBuildings': 0, 'maxBuildings': 0})


def getV2CogHoodInfo():
    config = loadConfig()
    result = {}
    for zone, entry in config['streets'].items():
        v2 = entry['v2']
        result[int(zone)] = {
            'chance': float(v2['chance']),
            'max': int(v2['maxActive']),
            'maxCount': int(v2['maxActive']),
            'revives': int(v2['revives']),
            'invasionChance': float(v2['invasionChance']),
            'buildingBossChance': float(v2['buildingBossChance']),
            'buildingBossRevives': int(v2['buildingBossRevives']),
        }
    return copy.deepcopy(result)


def getV2SpecificCogHoodInfo():
    config = loadConfig()
    result = {}
    for zone, entry in config['streets'].items():
        mix = tuple(entry['v2'].get('exactCogMix') or ())
        if mix:
            result[int(zone)] = mix
    return copy.deepcopy(result)


def getV2StreetSettings(zoneId):
    zoneId = int(zoneId)
    table = getV2CogHoodInfo()
    return table.get(zoneId, {'chance': 0.0, 'max': 0, 'maxCount': 0, 'revives': 0, 'invasionChance': 0.0, 'buildingBossChance': 0.0, 'buildingBossRevives': 0})
