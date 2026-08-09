"""Extract building doors and interior layouts for bot visits.

Run with the game's Panda python:

    ppython tools\\extract_bot_interiors.py

Bots that walk into a Toon HQ, gag shop, or a named Toon's shop need AI-side
coordinates the server normally never loads:

  * the world position/heading of each building's exterior door origin in
    every playground (from the same safe-zone DNA the collision worlds use),
  * the interior-side door origin(s) and the npc_origin_<posIndex> spots
    inside the shared HQ / gag shop / Toon shop models (interiors render at
    the scene origin on clients, so model-local coordinates are world
    coordinates inside the interior zone).

Generic Toon shops use the same four-entry ``TI_room`` catalog as
DistributedToonInterior.  The client seeds ``random.Random`` with the live
interior zone before choosing an entry, so recording the ordered catalog here
lets BotManagerAI select exactly the model every observing client selected.

Output: config/bot_interiors.json, consumed by toontown.bots.
"""

import json
import os
import re
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO_ROOT)
sys.path.insert(0, REPO_ROOT)

from panda3d.core import loadPrcFileData

loadPrcFileData('', 'window-type none')
loadPrcFileData('', 'model-path %s' % os.path.join(REPO_ROOT, 'resources').replace('\\', '/'))
loadPrcFileData('', 'default-model-extension .bam')

from direct.showbase.ShowBase import ShowBase

base = ShowBase()

from panda3d.core import CSDefault, NodePath
from panda3d.toontown import DNAStorage, loadDNAFile

# Same DNA sets as toontown.bots.BotCollisionWorld.SAFE_ZONE_DNA.
SAFE_ZONE_DNA = {
    1000: (('phase_4/dna/storage.dna', 'phase_6/dna/storage_DD.dna',
            'phase_6/dna/storage_DD_sz.dna'), 'phase_6/dna/donalds_dock_sz.dna'),
    2000: (('phase_4/dna/storage.dna', 'phase_4/dna/storage_TT.dna',
            'phase_4/dna/storage_TT_sz.dna'), 'phase_4/dna/toontown_central_sz.dna'),
    3000: (('phase_4/dna/storage.dna', 'phase_8/dna/storage_BR.dna',
            'phase_8/dna/storage_BR_sz.dna'), 'phase_8/dna/the_burrrgh_sz.dna'),
    4000: (('phase_4/dna/storage.dna', 'phase_6/dna/storage_MM.dna',
            'phase_6/dna/storage_MM_sz.dna'), 'phase_6/dna/minnies_melody_land_sz.dna'),
    5000: (('phase_4/dna/storage.dna', 'phase_8/dna/storage_DG.dna',
            'phase_8/dna/storage_DG_sz.dna'), 'phase_8/dna/daisys_garden_sz.dna'),
    9000: (('phase_4/dna/storage.dna', 'phase_8/dna/storage_DL.dna',
            'phase_8/dna/storage_DL_sz.dna'), 'phase_8/dna/donalds_dreamland_sz.dna'),
}

# Interior model per building kind (kind key matches bot waypoint POI kinds).
INTERIOR_MODELS = {
    'hq': 'phase_3.5/models/modules/HQ_interior',
    'gag_shop': 'phase_4/models/modules/gagShop_interior',
    'toon_interior': 'phase_3.5/models/modules/toon_interior',
    'toon_interior_2': 'phase_3.5/models/modules/toon_interior_2',
    'toon_interior_L': 'phase_3.5/models/modules/toon_interior_L',
    'toon_interior_T': 'phase_3.5/models/modules/toon_interior_T',
    'toon_hall': 'phase_3.5/models/modules/tt_m_ara_int_toonhall',
}

# This order is defined by phase_3.5/dna/storage_interior.dna and is consumed
# by DistributedToonInterior.randomDNAItem('TI_room', ...).  Do not sort it.
TOON_ROOM_CATALOG = [
    'toon_interior',
    'toon_interior_2',
    'toon_interior_L',
    'toon_interior_T',
]

BUILDING_TYPE_TO_KIND = {
    'hq': 'hq',
    'gagshop': 'gag_shop',
}

LANDMARK_RE = re.compile(r'(tb|sz)(\d+):')


def vec3(v):
    return [round(v[0], 3), round(v[1], 3), round(v[2], 3)]


def findLandmarkNode(scene, blockNumber):
    for np in scene.findAllMatches('**/*toon_landmark_*'):
        match = LANDMARK_RE.match(np.getName())
        if match and int(match.group(2)) == blockNumber:
            return np
    return None


def extractDoors(nodePath, scene):
    """All door_origin nodes under nodePath as {index: {'pos','hpr'}}."""
    doors = {}
    for np in nodePath.findAllMatches('**/door_origin_*'):
        suffix = np.getName().rsplit('_', 1)[-1]
        try:
            index = int(suffix)
        except ValueError:
            continue
        doors[str(index)] = {'pos': vec3(np.getPos(scene)),
                             'hpr': vec3(np.getHpr(scene))}
    if not doors:
        for np in nodePath.findAllMatches('**/door_origin'):
            doors['0'] = {'pos': vec3(np.getPos(scene)),
                          'hpr': vec3(np.getHpr(scene))}
            break
    return doors


def extractZone(zoneId):
    storageFiles, szFile = SAFE_ZONE_DNA[zoneId]
    storage = DNAStorage()
    for storageFile in storageFiles:
        loadDNAFile(storage, storageFile, CSDefault, 0)
    node = loadDNAFile(storage, szFile, CSDefault, 0)
    scene = NodePath(node.getParent(0)) if node.getNumParents() == 1 else NodePath(node)

    zoneData = {}
    for i in range(storage.getNumBlockNumbers()):
        blockNumber = storage.getBlockNumberAt(i)
        buildingType = storage.getBlockBuildingType(blockNumber)
        kind = BUILDING_TYPE_TO_KIND.get(buildingType)
        if kind is None:
            continue
        landmark = findLandmarkNode(scene, blockNumber)
        doors = extractDoors(landmark, scene) if landmark is not None else {}
        if not doors:
            # Standard single doors are also recorded in DNAStorage itself.
            try:
                posHpr = storage.getDoorPosHprFromBlockNumber(blockNumber)
                doors['0'] = {'pos': vec3(posHpr.getPos()),
                              'hpr': vec3(posHpr.getHpr())}
            except Exception as e:
                print('  zone %s block %s (%s): no doors found (%s)' %
                      (zoneId, blockNumber, buildingType, e))
                continue
        zoneData[kind] = {
            'block': blockNumber,
            'interiorZone': zoneId + 500 + blockNumber,
            'doors': doors,
        }
        print('  zone %s %s: block %s interiorZone %s doors %s' %
              (zoneId, kind, blockNumber, zoneId + 500 + blockNumber,
               sorted(doors)))
    scene.removeNode()
    return zoneData


def extractInterior(kind, modelPath):
    model = base.loader.loadModel(modelPath)
    doors = extractDoors(model, model)
    npcs = {}
    for np in model.findAllMatches('**/npc_origin_*'):
        suffix = np.getName().rsplit('_', 1)[-1]
        try:
            index = int(suffix)
        except ValueError:
            continue
        npcs[str(index)] = {'pos': vec3(np.getPos(model)),
                            'hpr': vec3(np.getHpr(model))}
    print('interior %s (%s): doors %s npc origins %s' %
          (kind, modelPath, sorted(doors), sorted(npcs)))
    model.removeNode()
    return {'model': modelPath, 'doors': doors, 'npcs': npcs}


def main():
    data = {
        '__comment': 'Generated by tools/extract_bot_interiors.py; '
                     'do not hand-edit positions, re-run the tool instead.',
        'interiors': {},
        'toonRoomCatalog': TOON_ROOM_CATALOG,
        'toonHallKind': 'toon_hall',
        'zones': {},
    }
    for kind, modelPath in INTERIOR_MODELS.items():
        data['interiors'][kind] = extractInterior(kind, modelPath)
    for zoneId in sorted(SAFE_ZONE_DNA):
        print('zone %s:' % zoneId)
        data['zones'][str(zoneId)] = extractZone(zoneId)

    outPath = os.path.join('config', 'bot_interiors.json')
    with open(outPath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, sort_keys=True)
    print('wrote %s' % outPath)


if __name__ == '__main__':
    main()
