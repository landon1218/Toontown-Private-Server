"""Data-driven gag battle balance registry.

This module intentionally does not import ToontownBattleGlobals so it can be
loaded by both the client and AI without circular imports.  ToontownBattleGlobals
builds the legacy tables first, then asks this module to apply any JSON registry
values on top of those tables.
"""

import json
import os

REGISTRY_FILENAME = 'gag_battle_registry.json'
SCHEMA_VERSION = 1
TARGET_SINGLE = 'single'
TARGET_GROUP = 'group'

_registry_cache = None
_registry_path_cache = None


def _module_dir():
    return os.path.dirname(os.path.abspath(__file__))


def candidateRegistryPaths():
    module_dir = _module_dir()
    candidates = [
        os.path.join(module_dir, REGISTRY_FILENAME),
        os.path.join(os.getcwd(), 'toontown', 'toonbase', REGISTRY_FILENAME),
        os.path.join(os.getcwd(), 'resources', 'config', REGISTRY_FILENAME),
    ]
    clean = []
    for path in candidates:
        if path not in clean:
            clean.append(path)
    return clean


def findRegistryPath():
    for path in candidateRegistryPaths():
        if os.path.exists(path):
            return path
    return candidateRegistryPaths()[0]


def loadRegistry(force=False):
    global _registry_cache
    global _registry_path_cache
    if _registry_cache is not None and not force:
        return _registry_cache
    path = findRegistryPath()
    _registry_path_cache = path
    if not os.path.exists(path):
        _registry_cache = {}
        return _registry_cache
    try:
        with open(path, 'r') as handle:
            data = json.load(handle)
    except Exception as error:
        print('GagBattleRegistry: could not load %s: %s' % (path, error))
        data = {}
    if not isinstance(data, dict):
        data = {}
    _registry_cache = data
    return _registry_cache


def reloadRegistry():
    return loadRegistry(force=True)


def getRegistryPath():
    if _registry_path_cache:
        return _registry_path_cache
    findRegistryPath()
    return _registry_path_cache


def getTracks(registry=None):
    registry = registry if isinstance(registry, dict) else loadRegistry()
    tracks = registry.get('tracks', {})
    return tracks if isinstance(tracks, dict) else {}


def getTrack(trackName, registry=None):
    return getTracks(registry).get(str(trackName).upper(), {})


def getTrackLevel(trackName, level, registry=None):
    track = getTrack(trackName, registry)
    levels = track.get('levels', []) if isinstance(track, dict) else []
    try:
        level = int(level)
    except Exception:
        level = 0
    if isinstance(levels, list) and 0 <= level < len(levels) and isinstance(levels[level], dict):
        return levels[level]
    return {}


def getMovieLevelSpec(trackName, level, baseSpec=None, registry=None):
    """Return movie timing/prop overrides for a track level.

    Generated Movie*.py files can call this to let the same registry carry movie
    metadata without forcing the movie module itself to own all timing forever.
    """
    result = dict(baseSpec or {})
    level_data = getTrackLevel(trackName, level, registry)
    movie_data = level_data.get('movie') if isinstance(level_data, dict) else None
    if isinstance(movie_data, dict):
        result.update(movie_data)
    return result


def _as_list(value):
    if isinstance(value, (list, tuple)):
        return list(value)
    return []


def _coerce_int(value, default=0):
    try:
        return int(round(float(value)))
    except Exception:
        return default


def _coerce_bool(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        value = value.strip().lower()
        if value in ('1', 'true', 'yes', 'on'):
            return True
        if value in ('0', 'false', 'no', 'off'):
            return False
    try:
        return bool(int(value))
    except Exception:
        return default


def _ensure_len(row, length, fill):
    row = list(row) if isinstance(row, (list, tuple)) else []
    if not row:
        row = [fill for _ in range(length)]
    while len(row) < length:
        row.append(row[-1])
    return row[:length]


def _damage_tuple(value, default):
    if isinstance(value, (list, tuple)):
        if len(value) >= 2:
            return (_coerce_int(value[0], default[0]), _coerce_int(value[1], default[1]))
        if len(value) == 1:
            one = _coerce_int(value[0], default[0])
            return (one, one)
    if value is not None:
        one = _coerce_int(value, default[0])
        return (one, one)
    return default


def _target_value(value, default, single_value, group_value):
    if isinstance(value, str):
        value = value.strip().lower()
        if value in ('group', 'aoe', 'all', 'multi'):
            return group_value
        if value in ('single', 'one', 'target'):
            return single_value
    try:
        return group_value if int(value) == int(group_value) else single_value
    except Exception:
        return default



def _movie_pie_name(level_data):
    movie_data = level_data.get('movie') if isinstance(level_data, dict) else None
    if isinstance(movie_data, dict):
        value = movie_data.get('pie_name') or movie_data.get('throw_prop')
        if value:
            return str(value)
    return None

def _level_range(levels, track, level, max_skill):
    if level < len(levels[track]) - 1:
        return (levels[track][level], levels[track][level + 1])
    return (levels[track][level], max_skill)


def _set_table_row(table, track, row):
    table = list(table)
    while len(table) <= track:
        table.append(())
    table[track] = tuple(row)
    return tuple(table)


def _metadata_from_track(track_data):
    metadata = {}
    for key in (
        'role',
        'movie_module',
        'movie_function',
        'miss_hurts_toon',
        'miss_damage_ratio',
        'lured_heal_ratio',
        'lured_backfire',
        'lured_backfire_ratio',
        'uses_lure_knockback_bonus',
        'clears_lure',
        'can_receive_team_bonus',
        'organic_bonus',
        'prop_bonus',
        'velvet_rope_after_level',
    ):
        if key in track_data:
            metadata[key] = track_data[key]
    return metadata


def applyRegistryToGlobals(globalsDict, trackConstants):
    """Apply registry values to the already-expanded legacy battle tables."""
    registry = loadRegistry()
    tracks = getTracks(registry)
    if not tracks:
        return registry

    # Keep the progression ceiling in the same data-driven registry as each
    # gag's unlock threshold.  Both the client and AI import these globals, so
    # unlock checks, reward bars, battle EXP, and admin commands stay aligned.
    regular_max_skill = _coerce_int(
        registry.get('regular_max_skill'),
        globalsDict.get('regMaxSkill', 16500),
    )
    uber_skill = _coerce_int(
        registry.get('uber_skill'),
        globalsDict.get('UberSkill', 1000),
    )
    if regular_max_skill > 0 and uber_skill > 0:
        globalsDict['regMaxSkill'] = regular_max_skill
        globalsDict['UberSkill'] = uber_skill
        globalsDict['MaxSkill'] = regular_max_skill + uber_skill

    levels = globalsDict.get('Levels')
    av_props = globalsDict.get('AvProps')
    av_props_new = globalsDict.get('AvPropsNew')
    accuracy = globalsDict.get('AvPropAccuracy')
    damage = globalsDict.get('AvPropDamage')
    target_categories = globalsDict.get('AvPropTargetCat')
    target_row_lookup = list(globalsDict.get('AvPropTarget', ()))
    pie_names = list(globalsDict.get('pieNames', ()))
    max_skill = globalsDict.get('MaxSkill', 17500)
    single = globalsDict.get('ATK_SINGLE_TARGET', 0)
    group = globalsDict.get('ATK_GROUP_TARGET', 1)

    if not all(value is not None for value in (levels, av_props, av_props_new, accuracy, damage, target_categories)):
        return registry

    levels = [list(row) for row in levels]
    target_categories = [tuple(row) for row in target_categories]
    metadata = dict(globalsDict.get('GagBattleMetadata', {}))
    configured_levels = set(globalsDict.get('ConfiguredGagLevels', set()))
    max_targets = dict(globalsDict.get('GagMaxTargets', {}))
    lure_knockback_bonuses = list(globalsDict.get(
        'LureKnockbackBonuses', (20, 25, 30, 35, 40, 50, 60, 70, 80)))

    for track_name, track_data in tracks.items():
        if not isinstance(track_data, dict):
            continue
        track_name = str(track_name).upper()
        if track_name not in trackConstants:
            continue
        track = trackConstants[track_name]
        if track < 0 or track >= len(levels):
            continue
        row_len = len(levels[track])
        registry_levels = track_data.get('levels', [])
        if not isinstance(registry_levels, list):
            registry_levels = []
        registry_levels = _ensure_len(registry_levels, row_len, {})

        level_row = list(levels[track])
        prop_row = list(av_props[track])
        icon_row = list(av_props_new[track])
        accuracy_row = list(accuracy[track])
        damage_row = list(damage[track])
        default_target_row = target_categories[target_row_lookup[track]] if track < len(target_row_lookup) else ()
        default_target_row = _ensure_len(default_target_row, row_len, single)
        target_row = list(default_target_row)

        for level_index, level_data in enumerate(registry_levels):
            if not isinstance(level_data, dict):
                continue
            if 'skill' in level_data:
                level_row[level_index] = _coerce_int(level_data.get('skill'), level_row[level_index])
            if level_data.get('prop'):
                prop_row[level_index] = str(level_data.get('prop'))
            if level_data.get('icon'):
                icon_row[level_index] = str(level_data.get('icon'))
            if 'accuracy' in level_data:
                accuracy_row[level_index] = _coerce_int(level_data.get('accuracy'), accuracy_row[level_index])
            if 'target' in level_data:
                target_row[level_index] = _target_value(level_data.get('target'), target_row[level_index], single, group)
            if 'placeholder' in level_data:
                if _coerce_bool(level_data.get('placeholder'), True):
                    configured_levels.discard((track, level_index))
                else:
                    configured_levels.add((track, level_index))
            if 'max_targets' in level_data:
                cap = _coerce_int(level_data.get('max_targets'), 0)
                if cap > 0:
                    max_targets[(track, level_index)] = cap
                else:
                    max_targets.pop((track, level_index), None)
            if track_name == 'THROW' and level_index < len(pie_names):
                pie_name = _movie_pie_name(level_data)
                if pie_name:
                    pie_names[level_index] = pie_name
            if track_name == 'LURE' and 'knockback_bonus' in level_data:
                while len(lure_knockback_bonuses) <= level_index:
                    lure_knockback_bonuses.append(lure_knockback_bonuses[-1])
                lure_knockback_bonuses[level_index] = _coerce_int(
                    level_data.get('knockback_bonus'),
                    lure_knockback_bonuses[level_index])

        levels[track] = level_row
        for level_index, level_data in enumerate(registry_levels):
            if not isinstance(level_data, dict):
                continue
            default_damage = damage_row[level_index][0] if level_index < len(damage_row) else (0, 0)
            if 'damage' in level_data:
                damage_range = _damage_tuple(level_data.get('damage'), default_damage)
            else:
                damage_range = default_damage
            damage_row[level_index] = (damage_range, _level_range(levels, track, level_index, max_skill))

        av_props = _set_table_row(av_props, track, prop_row)
        av_props_new = _set_table_row(av_props_new, track, icon_row)
        accuracy = _set_table_row(accuracy, track, accuracy_row)
        damage = _set_table_row(damage, track, damage_row)
        target_categories.append(tuple(target_row))
        while len(target_row_lookup) <= track:
            target_row_lookup.append(0)
        target_row_lookup[track] = len(target_categories) - 1

        track_metadata = _metadata_from_track(track_data)
        metadata[track] = track_metadata
        metadata[track_name] = track_metadata

    globalsDict['Levels'] = [list(row) for row in levels]
    globalsDict['AvProps'] = av_props
    globalsDict['AvPropsNew'] = av_props_new
    globalsDict['AvPropAccuracy'] = accuracy
    globalsDict['AvPropDamage'] = damage
    globalsDict['AvPropTargetCat'] = tuple(target_categories)
    globalsDict['AvPropTarget'] = tuple(target_row_lookup)
    globalsDict['pieNames'] = pie_names
    globalsDict['GagBattleMetadata'] = metadata
    globalsDict['ConfiguredGagLevels'] = configured_levels
    globalsDict['GagMaxTargets'] = max_targets
    globalsDict['LureKnockbackBonuses'] = tuple(lure_knockback_bonuses)
    return registry
