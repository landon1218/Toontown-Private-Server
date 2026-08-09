"""Audit the published bot waypoint graphs by walking every edge for real.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\audit_bot_waypoints.py

``config/bot_waypoints_auto.json`` claims one connected component per zone, and
BotBrain trusts that claim: ``__queueTripToPoi`` BFSes the graph, picks the node
nearest its destination, and walks the legs back out.  If an edge in that route
is one no Toon can physically walk, the bot does not fail fast -- it scrapes
along the obstruction, creeping just close enough often enough that the
no-progress watchdog never fires, until the leg's deadline expires.  The trip
re-routes, draws another edge with the same flaw, and eventually abandons.  From
the outside that is a Toon running in small circles for its whole session.

So a "connected" graph is not the property that matters; a *walkably* connected
one is.  This tool cuts every edge a real BotWalker cannot traverse and reports
what is left:

  * unwalkable edges -- should be zero, because the generator now validates
    each edge with the same walker (see WalkerTrial in
    tools/generate_bot_waypoints.py)
  * component sizes after the cut -- how badly the bad edges fragment the graph
  * routable (start node, POI) pairs -- the number that actually predicts
    whether bots get anywhere, because one bad edge on an articulation point
    severs far more than itself

Before the generator validated edges this reported 45% of pairs routable across
the six playgrounds, and 8% in Daisy Gardens.
"""

import json
import math
import os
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

from panda3d.core import (CSDefault, CollisionTraverser, NodePath, PandaNode)
from panda3d.toontown import DNAStorage, loadDNAFile

from direct.showbase.PythonUtil import fitDestAngle2Src
from otp.otpbase import OTPGlobals
from toontown.bots.BotCollisionWorld import SAFE_ZONE_DNA
from toontown.bots.BotWalker import BotWalker

WAYPOINTS = os.path.join('config', 'bot_waypoints_auto.json')

# Mirrors BotBrain's leg driver closely enough to reproduce its verdict.
DT = 0.04
ARRIVE_DISTANCE = 1.25      # BotBrain.ARRIVE_DISTANCE
TURN_DEAD_ZONE = 2.5
TURN_IN_PLACE_ANGLE = 55.0


class _AuditToon(NodePath):
    def __init__(self):
        NodePath.__init__(self, 'auditToon')
        self.doId = 'audit'


def loadScene(zoneId):
    storageFiles, dnaFile = SAFE_ZONE_DNA[zoneId]
    storage = DNAStorage()
    for storageFile in storageFiles:
        loadDNAFile(storage, storageFile, CSDefault, 0)
    node = loadDNAFile(storage, dnaFile, CSDefault, 0)
    geom = (NodePath(node.getParent(0)) if node.getNumParents() == 1
            else NodePath(node))
    render = NodePath('auditRender-%d' % zoneId)
    geom.reparentTo(render)
    return render


def components(nodeCount, adjacency):
    seen = set()
    found = []
    for start in range(nodeCount):
        if start in seen:
            continue
        seen.add(start)
        stack = [start]
        comp = []
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nxt in adjacency.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        found.append(comp)
    return sorted(found, key=len, reverse=True)


def auditZone(zoneId, graph):
    render = loadScene(zoneId)
    wallTrav = CollisionTraverser('auditWalls')
    wallTrav.setRespectPrevTransform(1)
    floorTrav = CollisionTraverser('auditFloors')
    floorTrav.setRespectPrevTransform(0)

    def arrives(start, goal):
        toon = _AuditToon()
        toon.reparentTo(render)
        toon.setPosHpr(start[0], start[1], start[2], 0, 0, 0)
        walker = BotWalker(toon, wallTrav, floorTrav, render)
        try:
            if not walker.placeOnFloor():
                return False
            toon.setH(math.degrees(math.atan2(-(goal[0] - start[0]),
                                              goal[1] - start[1])))
            length = max(math.hypot(goal[0] - start[0],
                                    goal[1] - start[1]), 0.001)
            budget = (length / OTPGlobals.ToonForwardSpeed) * 4.0 + 8.0
            elapsed = 0.0
            while elapsed < budget:
                pos = toon.getPos()
                dx = goal[0] - pos[0]
                dy = goal[1] - pos[1]
                if math.hypot(dx, dy) <= ARRIVE_DISTANCE:
                    return abs(pos[2] - goal[2]) <= 2.5
                desiredH = fitDestAngle2Src(
                    toon.getH(), math.degrees(math.atan2(-dx, dy)))
                deltaH = desiredH - toon.getH()
                walker.setInputs(forward=abs(deltaH) <= TURN_IN_PLACE_ANGLE,
                                 turnLeft=deltaH > TURN_DEAD_ZONE,
                                 turnRight=deltaH < -TURN_DEAD_ZONE,
                                 speedScale=1.0, turnScale=1.0)
                walker.step(DT)
                PandaNode.resetAllPrevTransform()
                wallTrav.traverse(render)
                floorTrav.traverse(render)
                elapsed += DT
            return False
        finally:
            walker.destroy()
            toon.removeNode()

    nodes = [tuple(p) for p in graph['nodes']]
    neighbors = {int(k): v for k, v in graph['neighbors'].items()}
    pois = graph.get('pois', {})
    edges = sorted({(min(i, j), max(i, j))
                    for i, links in neighbors.items() for j in links})

    walkable = {}
    bad = []
    for i, j in edges:
        a, b = nodes[i], nodes[j]
        if arrives(a, b) and arrives(b, a):
            walkable.setdefault(i, []).append(j)
            walkable.setdefault(j, []).append(i)
        else:
            bad.append((i, j))

    after = components(len(nodes), walkable)

    # A POI is reachable from a start node when the node it anchors on is.
    poiNode = {}
    for name, poi in pois.items():
        pos = poi['pos']
        poiNode[name] = min(
            range(len(nodes)),
            key=lambda k: math.hypot(nodes[k][0] - pos[0],
                                     nodes[k][1] - pos[1]))
    componentOf = {}
    for index, comp in enumerate(after):
        for cell in comp:
            componentOf[cell] = index
    routable = total = 0
    for start in range(len(nodes)):
        for anchor in poiNode.values():
            total += 1
            routable += componentOf.get(start) == componentOf.get(anchor)

    print('zone %s: %d nodes, %d edges, %d POIs'
          % (zoneId, len(nodes), len(edges), len(pois)))
    print('  unwalkable edges: %d%s'
          % (len(bad), ('  %s' % bad[:8]) if bad else ''))
    print('  components after cut: %s' % [len(c) for c in after[:8]])
    print('  routable (start, POI) pairs: %d/%d (%.0f%%)'
          % (routable, total, 100.0 * routable / max(total, 1)))
    render.removeNode()
    return len(bad), routable, total


def main():
    graphs = json.load(open(WAYPOINTS))
    zones = [int(a) for a in sys.argv[1:]]
    if not zones:
        zones = sorted(int(k) for k in graphs if k.isdigit())

    badTotal = routableTotal = pairTotal = 0
    for zoneId in zones:
        graph = graphs.get(str(zoneId))
        if graph is None or 'nodes' not in graph:
            print('zone %s: no generated graph; skipped' % zoneId)
            continue
        bad, routable, total = auditZone(zoneId, graph)
        badTotal += bad
        routableTotal += routable
        pairTotal += total
        print()

    print('ALL ZONES: %d unwalkable edge(s), %d/%d (%.0f%%) routable pairs'
          % (badTotal, routableTotal, pairTotal,
             100.0 * routableTotal / max(pairTotal, 1)))
    return 1 if badTotal else 0


if __name__ == '__main__':
    sys.exit(main())
