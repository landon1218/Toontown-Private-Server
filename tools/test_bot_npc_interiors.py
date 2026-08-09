"""Offline checks for dynamic named-NPC shop resolution.

Run with the game's Panda Python; this starts no server or district::

    python tools/test_bot_npc_interiors.py
"""

import json
import os
import random
import sys
import builtins

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')

from panda3d.core import (ClockObject, ConfigVariableBool, ConfigVariableInt,
                          ConfigVariableDouble, ConfigVariableString)


class _Config(object):
    def GetBool(self, name, default=False):
        return bool(ConfigVariableBool(name, default).getValue())

    def GetInt(self, name, default=0):
        return int(ConfigVariableInt(name, default).getValue())

    def GetFloat(self, name, default=0.0):
        return float(ConfigVariableDouble(name, default).getValue())

    def GetString(self, name, default=''):
        return str(ConfigVariableString(name, default).getValue())


class _SimBase(object):
    config = _Config()

    def destroy(self):
        pass


builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()

from toontown.bots import BotManagerAI
from toontown.bots import BotQuests
from toontown.toon import NPCToons


FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' %
          (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


class PosHpr(object):
    def getPos(self):
        return (40.0, 20.0, 0.5)

    def getHpr(self):
        return (90.0, 0.0, 0.0)


class Door(object):
    def isDeleted(self):
        return False

    def isLockedDoor(self):
        return False


class Npc(object):
    def __init__(self, npcId):
        self.npcId = npcId

    def isDeleted(self):
        return False

    def getNpcId(self):
        return self.npcId


class State(object):
    def __init__(self, name):
        self.name = name

    def getName(self):
        return self.name


class FSM(object):
    def __init__(self, name='toon'):
        self.name = name

    def getCurrentState(self):
        return State(self.name)


class FakeInterior(object):
    def __init__(self, npcs):
        self.npcs = npcs


class Building(object):
    def __init__(self, block, exteriorZone, interiorZone, npcId):
        self.doId = 88001
        self.block = block
        self.exteriorZone = exteriorZone
        self.interiorZone = interiorZone
        self.fsm = FSM()
        self.door = Door()
        self.insideDoor = Door()
        self.interior = FakeInterior([Npc(npcId + 9999), Npc(npcId)])
        self.elevator = object()

    def getExteriorAndInteriorZoneId(self):
        return self.exteriorZone, self.interiorZone

    def getBlock(self):
        return [self.block, self.interiorZone]


class DNAStore(object):
    def getDoorPosHprFromBlockNumber(self, block):
        return PosHpr()


class BuildingManager(object):
    def __init__(self, building):
        self.building = building
        self.dnaStore = DNAStore()

    def getBuildings(self):
        return [self.building]

    def getBuilding(self, block):
        if block != self.building.block:
            raise KeyError(block)
        return self.building


def streetNpc():
    for npcId, desc in sorted(NPCToons.NPCToonDict.items()):
        spec = BotQuests.npcBuildingSpec(npcId, 2000)
        if spec is not None and spec['street']:
            return npcId, spec
    raise AssertionError('No TTC street task NPC found')


def main():
    print('AI Toon named-NPC interior checks')
    with open('config/bot_interiors.json', 'r', encoding='utf-8') as stream:
        config = json.load(stream)

    expectedCatalog = ['toon_interior', 'toon_interior_2',
                       'toon_interior_L', 'toon_interior_T']
    check('generated config preserves the client TI_room catalog order',
          config.get('toonRoomCatalog') == expectedCatalog,
          repr(config.get('toonRoomCatalog')))
    for kind in expectedCatalog + ['toon_hall']:
        room = config.get('interiors', {}).get(kind, {})
        check('%s has a walkable door and NPC origin' % kind,
              bool(room.get('model') and room.get('doors')
                   and room.get('npcs')), repr(room))

    npcId, spec = streetNpc()
    building = Building(spec['block'], spec['branch'],
                        spec['interiorZone'], npcId)
    buildingMgr = BuildingManager(building)
    manager = BotManagerAI.BotManagerAI.__new__(BotManagerAI.BotManagerAI)
    manager.air = type('Air', (), {
        'buildingManagers': {spec['branch']: buildingMgr},
    })()
    manager.interiorConfig = config

    poi = manager.npcVisitPoi(npcId, spec['branch'])
    check('NPC dictionary entry resolves to the live landmark building',
          poi is not None and poi['npcId'] == npcId
          and poi['block'] == spec['block']
          and poi['interiorZone'] == spec['interiorZone'], repr(poi))
    check('the DNA door origin produces an open seven-unit approach',
          poi is not None and poi['doorPos'] == [40.0, 20.0, 0.5]
          and poi['pos'] == [47.0, 20.0, 0.5], repr(poi))

    live = manager.resolveNpcBuilding(poi)
    check('Toon ownership is reported separately from building identity',
          live is not None and live['toonOwned'] and not live['cogOwned'])
    visit = manager.resolveBuildingVisit(object(), poi)
    expectedKind = expectedCatalog[
        random.Random(spec['interiorZone']).randint(0, 3)]
    check('room selection exactly repeats the client zone-seeded choice',
          visit is not None and visit['layoutKind'] == expectedKind,
          repr(visit))
    check('only the exact task NPC is exposed to the interaction FSM',
          visit is not None and len(visit['npcs']) == 1
          and visit['npcs'][0].getNpcId() == npcId, repr(visit))

    building.fsm.name = 'suit'
    live = manager.resolveNpcBuilding(poi)
    check('Cog takeover exposes the elevator and blocks the Toon door visit',
          live is not None and live['cogOwned'] and live['elevator'] is not None
          and manager.resolveBuildingVisit(object(), poi) is None)

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED:' % len(FAILURES))
        for label in FAILURES:
            print('  * %s' % label)
        return 1
    print('All checks passed.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
