"""Persistent positions for Mitts Malone and Rosie Hopscotch.

The AI server is authoritative for these placements.  Defaults remain in the
service globals modules, while this small shared JSON file stores only admin
overrides made in-game.
"""

import json
import math
import os

from panda3d.core import ConfigVariableString


CONFIG_VERSION = 1
CONFIG_FILE = 'config/playground_service_npc_positions.json'
CONFIG_PATH = ConfigVariableString(
    'playground-service-npc-position-file', CONFIG_FILE).value

SERVICE_MITTS = 'mitts'
SERVICE_TELEPORTER = 'teleporter'
SERVICES = (SERVICE_MITTS, SERVICE_TELEPORTER)


def _normalizeSpot(spot):
    if spot is None or len(spot) != 4:
        raise ValueError('an NPC spot must contain x, y, z, and heading')
    values = [float(value) for value in spot]
    if not all(math.isfinite(value) for value in values):
        raise ValueError('NPC spot values must be finite numbers')
    x, y, z, heading = values
    heading = ((heading + 180.0) % 360.0) - 180.0
    return (round(x, 3), round(y, 3), round(z, 3), round(heading, 2))


def _emptyData():
    return {
        'version': CONFIG_VERSION,
        'positions': {
            SERVICE_MITTS: {},
            SERVICE_TELEPORTER: {},
        },
    }


def _readRawData():
    if not os.path.isfile(CONFIG_PATH):
        return _emptyData()
    with open(CONFIG_PATH, 'r') as configFile:
        data = json.load(configFile)
    if not isinstance(data, dict):
        raise ValueError('position config root must be an object')
    return data


def loadOverrides():
    """Return validated overrides as service -> hood id -> spot."""
    data = _readRawData()
    rawPositions = data.get('positions', {})
    if not isinstance(rawPositions, dict):
        raise ValueError('position config "positions" must be an object')

    overrides = {service: {} for service in SERVICES}
    for service in SERVICES:
        rawService = rawPositions.get(service, {})
        if not isinstance(rawService, dict):
            raise ValueError('position config service %s must be an object' % service)
        for rawHoodId, rawSpot in rawService.items():
            try:
                hoodId = int(rawHoodId)
                spot = _normalizeSpot(rawSpot)
            except (TypeError, ValueError):
                continue
            overrides[service][hoodId] = spot
    return overrides


def getSpot(service, hoodId, defaultSpot=None):
    """Return a saved override, falling back to the source-code default."""
    try:
        overrides = loadOverrides()
        return overrides.get(service, {}).get(int(hoodId), defaultSpot)
    except Exception:
        # A damaged optional override file must never prevent a district from
        # starting.  The manager logs the read error and defaults stay usable.
        return defaultSpot


def saveSpot(service, hoodId, spot):
    """Atomically save one service NPC position and return its normalized value."""
    if service not in SERVICES:
        raise ValueError('unknown playground service NPC: %s' % service)

    normalized = _normalizeSpot(spot)
    data = _readRawData()
    positions = data.setdefault('positions', {})
    if not isinstance(positions, dict):
        raise ValueError('position config "positions" must be an object')
    servicePositions = positions.setdefault(service, {})
    if not isinstance(servicePositions, dict):
        raise ValueError('position config service %s must be an object' % service)

    data['version'] = CONFIG_VERSION
    servicePositions[str(int(hoodId))] = list(normalized)

    directory = os.path.dirname(CONFIG_PATH)
    if directory and not os.path.isdir(directory):
        os.makedirs(directory)
    temporaryPath = '%s.tmp.%s' % (CONFIG_PATH, os.getpid())
    with open(temporaryPath, 'w') as configFile:
        json.dump(data, configFile, indent=2, sort_keys=True)
        configFile.write('\n')
    os.replace(temporaryPath, CONFIG_PATH)
    return normalized
