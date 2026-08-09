"""Optional user-authored Toon animation registry.

This lets tool-exported Toon animations be loaded through the existing
Toontown Actor part system without hardcoding every custom animation into
Toon.py.  Put a JSON file named custom_toon_anims.json in one of the searched
locations, or set the Panda config variable custom-toon-anims-file.

The runtime still uses the stock split Toon parts: legs, torso, and dog head.
This module only adds extra animation names/paths to the existing dictionaries.
"""

from __future__ import print_function

import json
import os

from direct.directnotify import DirectNotifyGlobal
from panda3d.core import ConfigVariableBool, ConfigVariableString

notify = DirectNotifyGlobal.directNotify.newCategory('ToonAnimUserRegistry')

SIZE_TO_LEGS = {
    'dgs': 's',
    'dgm': 'm',
    'dgl': 'l',
    's': 's',
    'm': 'm',
    'l': 'l',
}

SIZE_TO_TORSO_PREFIX = {
    'dgs': 's',
    'dgm': 'm',
    'dgl': 'l',
    's': 's',
    'm': 'm',
    'l': 'l',
}

# The newer dog heads in this source only have a skirt-specific head for dgm.
# Small/large skirt Toons use the matching shorts head unless an entry supplies
# explicit head_styles.
HEAD_STYLE_BY_BODY_BOTTOM = {
    ('dgs', 'shorts'): 'dsl',
    ('dgm', 'shorts'): 'dls',
    ('dgl', 'shorts'): 'dll',
    ('dgs', 'skirt'): 'dsl',
    ('dgm', 'skirt'): 'dss',
    ('dgl', 'skirt'): 'dll',
}

# Core gameplay animations use the same registry path as tool-exported user
# animations.  Keeping Hammer here makes the animation part of each Toon's
# normal Actor dictionaries instead of loading it ad hoc during a battle movie.
# This prevents the stock ``throw`` control from remaining visible when the
# Hammer movie begins, and it lets every generated Toon bind the animation in
# the same way as all other split-part animations.
BUILTIN_ANIMATIONS = (
    {
        'name': 'hammer-use',
        'parts': {
            'legs': {
                'l': 'phase_5/models/char/large_legs_use_hammer.bam',
            },
            'torso': {
                'l': 'phase_5/models/char/large_body_use_hammer.bam',
                'ls': 'phase_5/models/char/large_body_use_hammer.bam',
                'ld': 'phase_5/models/char/large_body_use_hammer.bam',
            },
        },
    },
)



def _norm_path(path):
    if not path:
        return path
    path = path.replace('\\\\', '/').replace('\\', '/')
    if path.endswith('.bam') or path.endswith('.egg') or path.endswith('.egg.pz'):
        path = path.rsplit('.', 1)[0]
        if path.endswith('.egg'):
            path = path[:-4]
    return path


def _first_existing(paths):
    for path in paths:
        if path and os.path.exists(path):
            return path
    return None


def _candidate_files():
    explicit = ConfigVariableString('custom-toon-anims-file', '').value
    env_file = os.environ.get('TOONTOWN_CUSTOM_TOON_ANIMS')
    names = []
    if explicit:
        names.append(explicit)
    if env_file:
        names.append(env_file)

    cwd = os.getcwd()
    names.extend([
        os.path.join(cwd, 'custom_toon_anims.json'),
        os.path.join(cwd, 'resources', 'custom_toon_anims.json'),
        os.path.join(cwd, 'tools', 'toon_anim_pipeline', 'custom_toon_anims.json'),
    ])
    return names


def _load_json():
    if not ConfigVariableBool('want-custom-toon-anims', 1).value:
        return None, None

    path = _first_existing(_candidate_files())
    if not path:
        return None, None
    try:
        with open(path, 'r') as handle:
            data = json.load(handle)
        return path, data
    except Exception as e:
        notify.warning('Could not read custom Toon animation registry %s: %s' % (path, e))
        return path, None


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def _derive_styles(entry):
    styles = entry.get('styles') or {}
    body = entry.get('body') or entry.get('size') or 'dgm'
    bottom = entry.get('bottom') or entry.get('torso_bottom') or 'shorts'

    legs_styles = _as_list(styles.get('legs') or entry.get('legs_style'))
    torso_styles = _as_list(styles.get('torso') or entry.get('torso_style'))
    head_styles = _as_list(styles.get('head') or entry.get('head_style'))

    if not legs_styles:
        legs_style = SIZE_TO_LEGS.get(body)
        if legs_style:
            legs_styles = [legs_style]

    if not torso_styles:
        prefix = SIZE_TO_TORSO_PREFIX.get(body)
        if prefix:
            suffix = 'd' if bottom == 'skirt' else 's'
            torso_styles = [prefix + suffix]

    if not head_styles:
        head_style = HEAD_STYLE_BY_BODY_BOTTOM.get((body, bottom))
        if head_style:
            head_styles = [head_style]

    return legs_styles, torso_styles, head_styles


def _build_default_part_paths(entry, leg_dict, torso_dict, head_dict):
    phase = entry.get('phase') or entry.get('phaseStr') or 'phase_3.5'
    body = entry.get('body') or entry.get('size') or 'dgm'
    bottom = entry.get('bottom') or entry.get('torso_bottom') or 'shorts'
    stem = entry.get('file_stem') or entry.get('stem') or entry.get('source') or entry.get('name')

    legs_styles, torso_styles, head_styles = _derive_styles(entry)
    paths = {'legs': {}, 'torso': {}, 'head': {}}

    for style in legs_styles:
        prefix = leg_dict.get(style)
        if prefix and stem:
            paths['legs'][style] = _norm_path(phase + prefix + stem)

    for style in torso_styles:
        prefix = torso_dict.get(style)
        if prefix and stem:
            paths['torso'][style] = _norm_path(phase + prefix + stem)

    for style in head_styles:
        prefix = head_dict.get(style)
        if prefix and stem:
            paths['head'][style] = _norm_path(phase + prefix + stem)

    return paths


def _entry_part_paths(entry, leg_dict, torso_dict, head_dict):
    supplied = entry.get('parts') or {}

    # Supported explicit forms:
    #   "parts": {"torso": "phase_3.5/models/char/foo"}
    #   "parts": {"torso": {"ms": "phase_3.5/models/char/foo"}}
    # If explicit parts are present, only those parts are registered.  This is
    # important because several stock Toon styles intentionally have torso-only
    # or missing-head/missing-leg animation sets.
    if not supplied:
        return _build_default_part_paths(entry, leg_dict, torso_dict, head_dict)

    result = {'legs': {}, 'torso': {}, 'head': {}}
    for part in ('legs', 'torso', 'head'):
        value = supplied.get(part)
        if not value:
            continue
        if isinstance(value, dict):
            for style, path in value.items():
                result[part][style] = _norm_path(path)
        else:
            styles = _derive_styles(entry)[('legs', 'torso', 'head').index(part)]
            for style in styles:
                result[part][style] = _norm_path(value)
    return result


def _install_part(anim_dict, styles_to_paths, anim_name):
    count = 0
    for style, path in styles_to_paths.items():
        if not style or not path:
            continue
        anim_dict.setdefault(style, {})
        anim_dict[style][anim_name] = path
        count += 1
    return count


def applyCustomToonAnims(legs_anim_dict, torso_anim_dict, head_anim_dict,
                         leg_dict, torso_dict, head_dict):
    """Add built-in and user-authored animations to the Toon dictionaries.

    User JSON is applied last, so an explicit custom entry can still override a
    built-in path without requiring changes to Toon.py or a battle movie.
    Returns the number of per-part/per-style animation bindings installed.
    """
    installed = 0

    def install_entries(entries, source_name):
        count = 0
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if entry.get('enabled', True) is False:
                continue
            anim_name = entry.get('name') or entry.get('anim') or entry.get('animation')
            if not anim_name:
                notify.warning('Skipping custom animation without a name in %s' % source_name)
                continue
            part_paths = _entry_part_paths(entry, leg_dict, torso_dict, head_dict)
            count += _install_part(legs_anim_dict, part_paths.get('legs', {}), anim_name)
            count += _install_part(torso_anim_dict, part_paths.get('torso', {}), anim_name)
            count += _install_part(head_anim_dict, part_paths.get('head', {}), anim_name)
        return count

    installed += install_entries(BUILTIN_ANIMATIONS, 'built-in Toon animations')

    path, data = _load_json()
    if data:
        entries = data.get('animations', data if isinstance(data, list) else [])
        user_installed = install_entries(entries, path)
        installed += user_installed
        if user_installed:
            notify.info('Loaded %s custom Toon animation bindings from %s' %
                        (user_installed, path))

    return installed
