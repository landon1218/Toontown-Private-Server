"""Generate collision-tested bot waypoint graphs and POIs for every playground.

Run with the game's Panda python:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\generate_bot_waypoints.py

For each playground safe zone this tool loads the same DNA collision scene the
AI bot service uses (BotCollisionWorld), then:

  1. Rasterizes a walkability grid: a downward collision ray finds the floor at
     each sample, water/ponds are rejected by collision-node name, and samples
     hugging a wall closer than a toon's pusher sphere are discarded.
  2. Validates grid connectivity edge-by-edge with horizontal wall probes so a
     route never crosses a fence, hedge, pond rim, or building.
  3. Picks a spread-out set of waypoint nodes from the largest walkable region
     and connects them with straight, fully collision-tested edges (minimum
     spanning tree for guaranteed connectivity plus short redundant links).
  4. Extracts POIs (points of interest) from the scene: every named landmark
     building (Toon HQ, gag shop, clothes shop, pet shop, ...), each street
     link tunnel, the trolley, and the fishing spots.  POI positions snap to
     the nearest walkable sample so a bot can always be routed to them.

Output:
    config/bot_waypoints_auto.json    (consumed by BotManagerAI; hand-written
                                       config/bot_waypoints.json overrides it
                                       per zone key)
    logs/bots/waypoints_debug_<zone>.svg   top-down debug renders

Zone 2000 keeps its hand-tuned graph in bot_waypoints.json (hand keys win at
merge time); this tool still contributes its POIs.
"""

import heapq
import json
import math
import os
import random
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

from panda3d.core import (BitMask32, CollisionHandlerQueue, CollisionNode,
                          CollisionRay, CollisionSegment, CollisionSphere,
                          CollisionTraverser, CSDefault, NodePath, PandaNode,
                          Point3)
from panda3d.toontown import DNAStorage, loadDNAFile

from direct.showbase.PythonUtil import fitDestAngle2Src
from otp.otpbase import OTPGlobals
from toontown.bots.BotWalker import BotWalker

WALL_BITMASK = BitMask32(1)     # OTPGlobals.WallBitmask
FLOOR_BITMASK = BitMask32(2)    # OTPGlobals.FloorBitmask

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

# Zones whose node graphs are hand-tuned in config/bot_waypoints.json; the
# tool still emits their POIs but not nodes/neighbors.
#
# Toon Central (2000) used to live here on a 19-node hand graph while every
# other playground got 84-191 generated nodes.  It carries the largest share of
# the bot roster, so it had the game's busiest playground on its coarsest
# navigation: a median final approach leg of 31.8 units against 8-10 elsewhere,
# worst 83.5 (the clothes shop) against 14-18.  Generated like the rest now.
HAND_TUNED_GRAPH_ZONES = set()

GRID_STEP = 4.0            # walkability sample spacing
RAY_TOP_Z = 120.0          # floor probe start height
MIN_FLOOR_NORMAL_Z = 0.6   # steeper than this is not standable ground
PROBE_HEIGHT = 2.0         # z above floor for horizontal wall probes
MAX_STEP_DZ = 2.5          # max floor height change between adjacent samples

# Standing room is asked with the *same body* the bot walks with: BotWalker's
# wall collider is a CollisionSphere of this radius, centred that far above the
# Toon's feet, on WallBitmask.  This tool used to ask with a zero-width
# CollisionSegment, which accepts ground no Toon fits on -- and, worse, edges
# threading a gap between a fence post and a hedge or grazing a building
# corner.  A bot sent along one of those wedges its pusher sphere and never
# arrives; because it still creeps a little closer as it scrapes, it never
# trips the no-progress watchdog either, so the leg dies on its deadline, the
# trip re-routes onto another edge with the same flaw, and the bot spends its
# session running in small circles.  Whether a whole *edge* is walkable is a
# harder question than clearance and is settled by WalkerTrial;
# tools/audit_bot_waypoints.py re-checks the published graph.
BODY_RADIUS = 1.4          # BotWalker.AvatarRadius
NODE_SPACING = 17.0        # min distance between chosen waypoint nodes
EDGE_RANGE = 40.0          # max straight edge length between nodes
MAX_EXTRA_DEGREE = 4       # redundant links per node on top of the MST
POI_SNAP_RADIUS = 30.0     # how far a POI anchor may snap to walkable ground
# Tunnel POIs now anchor on tunnel_origin, the near mouth, so they need a
# *short* leash: the anchor is already right and a long snap is what previously
# let one tunnel's POI slide onto a different tunnel's apron.
#
# A fishing POI is the opposite case and needs a *long* one.  Its anchor is the
# dock itself, which stands out over the water where nothing is walkable by
# definition, so the useful destination is the shore behind it.  How far back
# that is varies enormously by hood -- measured nearest walkable ground is 3-8
# feet in Toontown Central, Donald's Dock, Minnie's and Daisy's, but 15-39 in
# The Brrrgh and 50-77 in Donald's Dreamland, whose ponds are much bigger.  At
# the old shared 30-foot leash both of those hoods silently lost most or all of
# their fishing POIs (Dreamland got none at all), so bots living there could
# never fish and their two recover-from-fish toontasks were unfinishable.
# Snapping to the shore is safe because the bot never has to walk onto the
# dock: BotBrain.__beginFishing sets it onto the real spot transform, exactly
# as the client's own EnterMovie does.
POI_KIND_SNAP_RADIUS = {'tunnel': 26.0, 'fishing': 85.0}
# How far outside the mouth a bot stands before stepping into the tunnel.
TUNNEL_APPROACH_DISTANCE = 9.0
WATER_NAME_HINTS = ('pond', 'water', 'swim', 'ice')

LANDMARK_RE = re.compile(r'^(?:tb|sz)(\d+):toon_landmark_(.+?)_DNARoot$')
TUNNEL_RE = re.compile(r'^linktunnel_(\w+?)_(\d+)_DNARoot$')

OUTPUT_PATH = os.path.join('config', 'bot_waypoints_auto.json')
DEBUG_SVG_DIR = os.path.join('logs', 'bots')


class CollisionProbe:
    """Reusable downward-ray and horizontal-segment collision queries."""

    def __init__(self, sceneTop):
        self.top = sceneTop
        self.trav = CollisionTraverser('probe')
        self.queue = CollisionHandlerQueue()

        rayNode = CollisionNode('probeRay')
        self.ray = CollisionRay(0, 0, RAY_TOP_Z, 0, 0, -1)
        rayNode.addSolid(self.ray)
        rayNode.setFromCollideMask(FLOOR_BITMASK)
        rayNode.setIntoCollideMask(BitMask32.allOff())
        self.rayNP = sceneTop.attachNewNode(rayNode)

        segNode = CollisionNode('probeSeg')
        self.seg = CollisionSegment(0, 0, 0, 1, 0, 0)
        segNode.addSolid(self.seg)
        segNode.setFromCollideMask(WALL_BITMASK)
        segNode.setIntoCollideMask(BitMask32.allOff())
        self.segNP = sceneTop.attachNewNode(segNode)

        # The bot's own body, so "can a Toon stand here" is answered by the
        # collider that will actually have to.  Geometry matches
        # BotWalker.__setupWallCollider: the sphere sits one radius above the
        # avatar's feet, and the NodePath is positioned at the floor point.
        bodyNode = CollisionNode('probeBody')
        bodyNode.addSolid(CollisionSphere(0, 0, BODY_RADIUS, BODY_RADIUS))
        bodyNode.setFromCollideMask(WALL_BITMASK)
        bodyNode.setIntoCollideMask(BitMask32.allOff())
        self.bodyNP = sceneTop.attachNewNode(bodyNode)

        self.rayNP.stash()
        self.segNP.stash()
        self.bodyNP.stash()

    def floorsAt(self, x, y):
        """Every standable floor under (x, y) as (z, isWater), highest first.

        Playgrounds are not single-storey: Dreamland stacks bed frames over the
        street and Melodyland stacks terraces, so "the floor here" is a list.
        """
        self.rayNP.unstash()
        self.ray.setOrigin(Point3(x, y, RAY_TOP_Z))
        self.trav.clearColliders()
        self.trav.addCollider(self.rayNP, self.queue)
        self.queue.clearEntries()
        self.trav.traverse(self.top)
        self.rayNP.stash()

        found = []
        for i in range(self.queue.getNumEntries()):
            entry = self.queue.getEntry(i)
            if not entry.hasSurfacePoint():
                continue
            point = entry.getSurfacePoint(self.top)
            normal = entry.getSurfaceNormal(self.top)
            if normal[2] < MIN_FLOOR_NORMAL_Z:
                continue
            intoPath = str(entry.getIntoNodePath()).lower()
            isWater = any(hint in intoPath for hint in WATER_NAME_HINTS)
            found.append((point[2], isWater))
        found.sort(key=lambda f: -f[0])
        return found

    def floorAt(self, x, y):
        """Return (z, isWater) of the highest standable floor, or None."""
        found = self.floorsAt(x, y)
        return found[0] if found else None

    def wallBetween(self, ax, ay, az, bx, by, bz):
        """True when a wall blocks the straight probe between two points."""
        self.segNP.unstash()
        self.seg.setPointA(Point3(ax, ay, az + PROBE_HEIGHT))
        self.seg.setPointB(Point3(bx, by, bz + PROBE_HEIGHT))
        self.trav.clearColliders()
        self.trav.addCollider(self.segNP, self.queue)
        self.queue.clearEntries()
        self.trav.traverse(self.top)
        self.segNP.stash()
        return self.queue.getNumEntries() > 0

    def bodyFits(self, x, y, z):
        """True when a Toon's pusher sphere can stand on this floor point."""
        self.bodyNP.unstash()
        self.bodyNP.setPos(x, y, z)
        self.trav.clearColliders()
        self.trav.addCollider(self.bodyNP, self.queue)
        self.queue.clearEntries()
        self.trav.traverse(self.top)
        self.bodyNP.stash()
        return self.queue.getNumEntries() == 0


def loadZoneScene(zoneId):
    storageFiles, dnaFile = SAFE_ZONE_DNA[zoneId]
    storage = DNAStorage()
    for storageFile in storageFiles:
        loadDNAFile(storage, storageFile, CSDefault, 0)
    node = loadDNAFile(storage, dnaFile, CSDefault, 0)
    if node is None:
        raise RuntimeError('no scene from %s' % dnaFile)
    top = NodePath('zoneTop-%s' % zoneId)
    NodePath(node).reparentTo(top)
    return top


# --------------------------------------------------------------------- #
# Walker trial
#
# The authority on whether an edge belongs in the graph.  Every approximation
# of "can a Toon walk this" has been wrong in one direction or the other: a
# thin CollisionSegment accepts gaps no body fits through, and a body sphere
# demanding untouched clearance rejects every path a pusher would simply slide
# along.  Rather than keep tuning a proxy, this drives the real
# toontown.bots.BotWalker -- the same class, the same collider geometry, the
# same traverser ordering the AI uses -- along the candidate edge and asks
# whether it arrives.  An edge is in the graph if and only if a bot can walk
# it, which is the property the graph is supposed to have.

TRIAL_DT = 0.04                 # matches the district's ai-sleep frame
TRIAL_ARRIVE_DISTANCE = 1.25    # BotBrain.ARRIVE_DISTANCE
TRIAL_TURN_DEAD_ZONE = 2.5
TRIAL_TURN_IN_PLACE_ANGLE = 55.0


class _TrialToon(NodePath):
    def __init__(self):
        NodePath.__init__(self, 'trialToon')
        self.doId = 'trial'


class WalkerTrial:
    """Drives a real BotWalker between two points to see if it gets there."""

    def __init__(self, top):
        # BotWalker resolves against one scene graph, so the scene has to hang
        # under the root the walker is given; see BotWalker.__adoptIntoWorld.
        self.render = NodePath('trialRender')
        top.reparentTo(self.render)
        self.wallTrav = CollisionTraverser('trialWalls')
        self.wallTrav.setRespectPrevTransform(1)
        self.floorTrav = CollisionTraverser('trialFloors')
        self.floorTrav.setRespectPrevTransform(0)
        self.cache = {}
        self.trials = 0

    def __arrives(self, start, goal):
        toon = _TrialToon()
        toon.reparentTo(self.render)
        toon.setPosHpr(start[0], start[1], start[2], 0, 0, 0)
        walker = BotWalker(toon, self.wallTrav, self.floorTrav, self.render)
        try:
            if not walker.placeOnFloor():
                return False
            # Start facing the target: the trial is about the route, not about
            # how long the Toon spends turning on the spot at the near end.
            toon.setH(math.degrees(math.atan2(-(goal[0] - start[0]),
                                              goal[1] - start[1])))
            length = max(math.hypot(goal[0] - start[0],
                                    goal[1] - start[1]), 0.001)
            # The same budget BotBrain gives the leg (__startLegTo), so an edge
            # only counts as walkable if it is walkable in the time a bot will
            # actually allow for it.
            budget = (length / OTPGlobals.ToonForwardSpeed) * 4.0 + 8.0
            elapsed = 0.0
            while elapsed < budget:
                pos = toon.getPos()
                dx = goal[0] - pos[0]
                dy = goal[1] - pos[1]
                if math.hypot(dx, dy) <= TRIAL_ARRIVE_DISTANCE:
                    # BotBrain judges arrival in 2D, which is fine until the
                    # ground is stacked: Donald's Dock's pier decks and
                    # Melodyland's terraces put two standable surfaces at one
                    # XY, and a bot that "arrived" on the lower one is stood
                    # under its own waypoint with the next leg unreachable.
                    # Requiring the right storey here keeps those edges out.
                    return abs(pos[2] - goal[2]) <= MAX_STEP_DZ
                desiredH = fitDestAngle2Src(
                    toon.getH(), math.degrees(math.atan2(-dx, dy)))
                deltaH = desiredH - toon.getH()
                walker.setInputs(
                    forward=abs(deltaH) <= TRIAL_TURN_IN_PLACE_ANGLE,
                    turnLeft=deltaH > TRIAL_TURN_DEAD_ZONE,
                    turnRight=deltaH < -TRIAL_TURN_DEAD_ZONE,
                    speedScale=1.0, turnScale=1.0)
                walker.step(TRIAL_DT)
                PandaNode.resetAllPrevTransform()
                self.wallTrav.traverse(self.render)
                self.floorTrav.traverse(self.render)
                elapsed += TRIAL_DT
            return False
        finally:
            walker.destroy()
            toon.removeNode()

    def canWalk(self, ax, ay, az, bx, by, bz):
        """True when a bot walks it in both directions.

        Both, because the graph is undirected and BFS will send bots each way:
        an edge that only works downhill is a trap in one of them.
        """
        key = (round(ax, 2), round(ay, 2), round(az, 2),
               round(bx, 2), round(by, 2), round(bz, 2))
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        self.trials += 1
        result = (self.__arrives((ax, ay, az), (bx, by, bz))
                  and self.__arrives((bx, by, bz), (ax, ay, az)))
        self.cache[key] = result
        self.cache[key[3:] + key[:3]] = result
        return result


# --------------------------------------------------------------------- #
# Walkability grid

class WalkGrid:
    def __init__(self, probe, top, trial=None):
        self.probe = probe
        # None in unit tests and probes that only want the raster; graph
        # generation always supplies one, and without it walkableLine falls
        # back to the pre-filter alone.
        self.trial = trial
        self.samples = {}       # (ix, iy) -> z
        self.component = {}     # (ix, iy) -> component id
        self.adjacency = {}     # (cellA, cellB) normalized -> bool

        lo, hi = top.getTightBounds()
        self.minX = math.floor(lo[0] / GRID_STEP) * GRID_STEP
        self.minY = math.floor(lo[1] / GRID_STEP) * GRID_STEP
        self.countX = int((hi[0] - self.minX) / GRID_STEP) + 1
        self.countY = int((hi[1] - self.minY) / GRID_STEP) + 1

    def pos(self, cell):
        return (self.minX + cell[0] * GRID_STEP,
                self.minY + cell[1] * GRID_STEP,
                self.samples[cell])

    def cellNear(self, x, y):
        return (int(round((x - self.minX) / GRID_STEP)),
                int(round((y - self.minY) / GRID_STEP)))

    def build(self):
        for ix in range(self.countX):
            for iy in range(self.countY):
                x = self.minX + ix * GRID_STEP
                y = self.minY + iy * GRID_STEP
                floor = self.probe.floorAt(x, y)
                if floor is None or floor[1]:
                    continue
                z = floor[0]
                if not self.probe.bodyFits(x, y, z):
                    continue
                self.samples[(ix, iy)] = z

    def connected(self, a, b):
        """Collision-tested adjacency between two sampled cells (memoized)."""
        key = (a, b) if a <= b else (b, a)
        cached = self.adjacency.get(key)
        if cached is not None:
            return cached
        za, zb = self.samples[a], self.samples[b]
        if abs(za - zb) > MAX_STEP_DZ:
            result = False
        else:
            ax, ay, _ = self.pos(a)
            bx, by, _ = self.pos(b)
            # Region discovery only, so this stays the cheap thin probe: its
            # job is to propose where walkable space is and give A* something
            # to route over.  Whether a Toon can really walk a given chord is
            # settled by walkableLine, which ends in a real BotWalker trial.
            result = not self.probe.wallBetween(ax, ay, za, bx, by, zb)
        self.adjacency[key] = result
        return result

    def path(self, start, goal):
        """A* route over walkable cells; None when no route exists."""
        if start not in self.samples or goal not in self.samples:
            return None
        gx, gy, _ = self.pos(goal)

        def heuristic(cell):
            x, y, _ = self.pos(cell)
            return math.hypot(x - gx, y - gy)

        openHeap = [(heuristic(start), 0.0, start)]
        cameFrom = {start: None}
        costs = {start: 0.0}
        while openHeap:
            _, cost, current = heapq.heappop(openHeap)
            if current == goal:
                path = []
                while current is not None:
                    path.append(current)
                    current = cameFrom[current]
                path.reverse()
                return path
            if cost > costs.get(current, 1e18):
                continue
            cx, cy = current
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nxt = (cx + dx, cy + dy)
                    if nxt not in self.samples:
                        continue
                    nextCost = cost + GRID_STEP * math.hypot(dx, dy)
                    if nextCost >= costs.get(nxt, 1e18):
                        continue
                    if not self.connected(current, nxt):
                        continue
                    costs[nxt] = nextCost
                    cameFrom[nxt] = current
                    heapq.heappush(openHeap,
                                   (nextCost + heuristic(nxt), nextCost, nxt))
        return None

    def labelComponents(self):
        cid = 0
        for start in self.samples:
            if start in self.component:
                continue
            stack = [start]
            self.component[start] = cid
            while stack:
                cur = stack.pop()
                cx, cy = cur
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        if dx == 0 and dy == 0:
                            continue
                        nxt = (cx + dx, cy + dy)
                        if nxt not in self.samples or nxt in self.component:
                            continue
                        if self.connected(cur, nxt):
                            self.component[nxt] = cid
                            stack.append(nxt)
            cid += 1
        counts = {}
        for c in self.component.values():
            counts[c] = counts.get(c, 0) + 1
        return max(counts, key=counts.get) if counts else None

    def walkableLine(self, ax, ay, az, bx, by, bz):
        """Validate a straight walking route with short chained probes."""
        length = math.hypot(bx - ax, by - ay)
        if length < 0.001:
            return True
        # Cheap reject: the route has to stay over ground the raster knows
        # about.  Nothing here tries to judge clearance or slope -- every
        # geometric proxy for that was either too permissive (a thin segment
        # threads gaps no Toon fits) or too strict (a full-radius sphere
        # demanding untouched clearance cut Melodyland from 231 nodes to 24,
        # because a pusher slides along walls it touches).  The walker settles
        # it below.
        steps = max(int(length / (GRID_STEP * 0.5)), 1)
        for i in range(1, steps + 1):
            t = i / steps
            cell = self.cellNear(ax + (bx - ax) * t, ay + (by - ay) * t)
            if cell not in self.samples:
                return False
        if self.trial is None:
            return True
        return self.trial.canWalk(ax, ay, az, bx, by, bz)


# --------------------------------------------------------------------- #
# Node graph selection

SEED_SEARCH_CELLS = 6      # how far out a POI may look for a node site


def seedCell(grid, mainComponent, x, y):
    """The walkable grid cell a POI should get a node on, or None.

    Every node has to be an actual grid sample on the main region: the whole
    bridging step assumes it can A* between any two nodes, and ``grid.path``
    refuses a cell it has no sample for.  Seeding a raw POI position (which is
    snapped ground, but not necessarily on a cell centre) put unroutable nodes
    in the graph and sent bridgeComponents into a loop.

    The search reaches SEED_SEARCH_CELLS out because some POIs deliberately sit
    off the main region -- a tunnel apron is frequently its own walkability
    island, cut off by a ramp steeper than MAX_STEP_DZ, and extractPois leaves
    tunnel positions unsnapped on purpose.  Landing a node on the nearest main
    region cell still shortens the walk a long way; returning None just means
    the bot covers the last stretch off-graph as it did before.
    """
    cx, cy = grid.cellNear(x, y)
    best = None
    span = range(-SEED_SEARCH_CELLS, SEED_SEARCH_CELLS + 1)
    for dx in span:
        for dy in span:
            cell = (cx + dx, cy + dy)
            if cell not in grid.samples:
                continue
            if grid.component.get(cell) != mainComponent:
                continue
            px, py, _ = grid.pos(cell)
            d = math.hypot(px - x, py - y)
            if best is None or d < best[0]:
                best = (d, cell)
    return best[1] if best else None


def chooseNodes(grid, mainComponent, rng, seeds=()):
    """Poisson-ish scatter of nodes over the walkable region.

    ``seeds`` are cells placed first and never skipped for spacing.  Every POI
    is seeded, because a bot BFSes the graph to the node nearest its
    destination and then walks the remainder off-graph in a straight line: a
    POI with no node near it is a Toon marching diagonally across open ground
    to a door.  Donald's Dock's 1301 tunnel sat 44 units from the nearest node
    for exactly this reason.
    """
    chosen = []
    seen = set()
    for cell in seeds:
        if cell in seen:
            continue
        seen.add(cell)
        chosen.append(grid.pos(cell))
    seedCount = len(chosen)

    cells = [c for c in grid.samples
             if grid.component.get(c) == mainComponent]
    rng.shuffle(cells)
    for cell in cells:
        x, y, z = grid.pos(cell)
        if all(math.hypot(x - nx, y - ny) >= NODE_SPACING
               for nx, ny, _ in chosen):
            chosen.append((x, y, z))
    return chosen, seedCount


def buildEdges(grid, nodes):
    candidates = []
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            ax, ay, az = nodes[i]
            bx, by, bz = nodes[j]
            dist = math.hypot(bx - ax, by - ay)
            if dist > EDGE_RANGE:
                continue
            if grid.walkableLine(ax, ay, az, bx, by, bz):
                candidates.append((dist, i, j))
    candidates.sort()

    # Kruskal MST first so the graph stays connected, then short extras.
    parent = list(range(len(nodes)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    edges = set()
    degree = [0] * len(nodes)
    for dist, i, j in candidates:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj
            edges.add((i, j))
            degree[i] += 1
            degree[j] += 1
    for dist, i, j in candidates:
        if (i, j) in edges:
            continue
        if degree[i] < MAX_EXTRA_DEGREE and degree[j] < MAX_EXTRA_DEGREE:
            edges.add((i, j))
            degree[i] += 1
            degree[j] += 1

    neighbors = {}
    for i, j in edges:
        neighbors.setdefault(str(i), []).append(j)
        neighbors.setdefault(str(j), []).append(i)
    for key in neighbors:
        neighbors[key].sort()
    return neighbors


def nodeComponents(nodes, neighbors):
    seen = set()
    components = []
    for start in range(len(nodes)):
        if start in seen:
            continue
        comp = {start}
        seen.add(start)
        stack = [start]
        while stack:
            cur = stack.pop()
            for nxt in neighbors.get(str(cur), []):
                if nxt not in comp:
                    comp.add(nxt)
                    seen.add(nxt)
                    stack.append(nxt)
        components.append(comp)
    return components


def bridgeComponents(grid, nodes, neighbors, log):
    """Join separated node clusters with stepping-stone chains.

    Straight 40-unit edges fail across terraced ground (ramps, stairs), which
    strands whole areas like Donald's Dock's upper decks.  Every chosen node
    lives on the same walkable grid region, so an A* route over the fine grid
    always exists; nodes are dropped along it and chained with the longest
    collision-tested chords that hold.
    """

    def link(i, j):
        neighbors.setdefault(str(i), []).append(j)
        neighbors.setdefault(str(j), []).append(i)

    # Stepping stones are dropped on grid cells, and a bridge path readily
    # crosses ground an existing node already sits on -- more so when several
    # clusters are bridged in turn.  Appending blindly emitted the same XYZ
    # twice, which BotManagerAI.__normalizeWaypointGraph then had to merge at
    # load time.  Reuse the node that is already there instead.
    indexByPosition = {}
    for index, node in enumerate(nodes):
        indexByPosition.setdefault((node[0], node[1], node[2]), index)

    def nodeAt(x, y, z):
        """Index of the node on this exact floor point, adding one if needed."""
        key = (round(x, 2), round(y, 2), round(z, 2))
        existing = indexByPosition.get(key)
        if existing is not None:
            return existing
        nodes.append([key[0], key[1], key[2]])
        index = len(nodes) - 1
        indexByPosition[key] = index
        return index

    # A cluster that cannot be reached is removed from play here.  Clearing its
    # edges is not enough: nodeComponents walks range(len(nodes)), so an
    # edgeless node comes straight back as its own component, gets picked as
    # `second` again, fails again, and the loop spins forever printing the same
    # line.  Remembering the casualties is what makes this terminate.
    dropped = set()

    while True:
        components = [c for c in nodeComponents(nodes, neighbors)
                      if not c <= dropped]
        if len(components) <= 1:
            break
        components.sort(key=len, reverse=True)
        main, second = components[0], components[1]

        best = None
        for a in main:
            ax, ay, _ = nodes[a]
            for b in second:
                bx, by, _ = nodes[b]
                dist = math.hypot(ax - bx, ay - by)
                if best is None or dist < best[0]:
                    best = (dist, a, b)
        _, a, b = best
        cellPath = grid.path(grid.cellNear(nodes[a][0], nodes[a][1]),
                             grid.cellNear(nodes[b][0], nodes[b][1]))
        if cellPath is None:
            # Should not happen (all nodes share a grid region); drop the
            # cluster rather than leave an unreachable island.
            log('    ! no grid route between node clusters; dropping %d node(s)'
                % len(second))
            dropped |= set(second)
            for idx in second:
                neighbors.pop(str(idx), None)
            for key in list(neighbors):
                neighbors[key] = [n for n in neighbors[key] if n not in second]
            continue

        # Every chord emitted here has to survive walkableLine, including the
        # last one onto ``b`` and the minimum single-cell hop.  Linking those
        # two unchecked is how a bridge produced edges no Toon can walk: the
        # graph reported one component, BFS routed cheerfully through the
        # fabricated link, and each bot sent that way ran at a wall until its
        # leg timed out.  Grid A* only promises the *cells* connect under the
        # cheap probe; whether a Toon's body fits the chord is a separate
        # question, and it is asked here.
        def chordWalkable(cellA, cellB):
            pa = grid.pos(cellA)
            pb = grid.pos(cellB)
            return grid.walkableLine(pa[0], pa[1], pa[2], pb[0], pb[1], pb[2])

        def nodeChord(fromIdx, toIdx):
            ax, ay, az = nodes[fromIdx]
            bx, by, bz = nodes[toIdx]
            return grid.walkableLine(ax, ay, az, bx, by, bz)

        log('    bridging node clusters (%d + %d) with a %d-cell path'
            % (len(main), len(second), len(cellPath)))
        chain = []
        lastCell = 0
        i = 0
        stalled = False
        while i < len(cellPath) - 1:
            j = min(i + 3, len(cellPath) - 1)
            while j > i and not chordWalkable(cellPath[i], cellPath[j]):
                j -= 1
            if j == i:
                # Not even the next cell is reachable with a Toon's body on
                # this chord.  The A* route is not walkable, so this cluster
                # has no honest bridge.
                stalled = True
                break
            chain.append(cellPath[j])
            lastCell = j
            i = j
        if stalled or not nodeChord(nodeAt(*grid.pos(cellPath[lastCell])), b):
            log('    ! no walkable bridge to that cluster; dropping %d node(s)'
                % len(second))
            dropped |= set(second)
            for idx in second:
                neighbors.pop(str(idx), None)
            for key in list(neighbors):
                neighbors[key] = [n for n in neighbors[key] if n not in second]
            continue

        lastNode = a
        for cell in chain:
            x, y, z = grid.pos(cell)
            newIdx = nodeAt(x, y, z)
            if newIdx != lastNode:
                link(lastNode, newIdx)
                lastNode = newIdx
        if lastNode != b:
            link(lastNode, b)

    # An unreachable node left in the list is a place a bot can be told to walk
    # to and never arrive, so the casualties come out of the graph entirely and
    # the remaining indices are renumbered to match.
    if dropped:
        keep = [i for i in range(len(nodes)) if i not in dropped]
        remap = {old: new for new, old in enumerate(keep)}
        remapped = {}
        for oldKey, links in neighbors.items():
            old = int(oldKey)
            if old in dropped:
                continue
            remapped[str(remap[old])] = sorted(
                {remap[n] for n in links if n not in dropped})
        nodes[:] = [nodes[i] for i in keep]
        neighbors.clear()
        neighbors.update(remapped)
        log('    dropped %d unreachable node(s); %d remain'
            % (len(dropped), len(nodes)))


# --------------------------------------------------------------------- #
# POI extraction

def snapToWalkable(grid, mainComponent, x, y, radius=POI_SNAP_RADIUS,
                   nearZ=None, maxDz=6.0):
    """Nearest walkable sample to (x, y), optionally on the caller's own level.

    The grid is indexed in 2D, so a plain nearest-cell search happily returns
    ground on a different storey.  Minnie's Melodyland and Donald's Dreamland
    both have walkable surfaces stacked twenty feet apart, and tunnel POIs
    snapped straight through the floor onto them.  ``nearZ`` rejects samples
    that are not on roughly the same level as the anchor.
    """
    best = None
    for cell, z in grid.samples.items():
        if grid.component.get(cell) != mainComponent:
            continue
        cx, cy, cz = grid.pos(cell)
        if nearZ is not None and abs(cz - nearZ) > maxDz:
            continue
        d = math.hypot(cx - x, cy - y)
        if d <= radius and (best is None or d < best[0]):
            best = (d, (round(cx, 2), round(cy, 2), round(cz, 2)))
    return best[1] if best else None


def landmarkAnchor(np, top):
    """World anchor for a landmark: its door trigger when it has one."""
    triggers = np.findAllMatches('**/door_trigger*')
    if triggers.getNumPaths():
        pos = triggers.getPath(0).getPos(top)
        return pos[0], pos[1]
    pos = np.getPos(top)
    if abs(pos[0]) > 0.01 or abs(pos[1]) > 0.01:
        return pos[0], pos[1]
    lo, hi = Point3(), Point3()
    if np.calcTightBounds(lo, hi):
        return (lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0
    return None


def landmarkKind(dnaName):
    low = dnaName.lower()
    if low.startswith('hq'):
        return 'hq'
    for kind in ('gag_shop', 'pet_shop', 'clothes_shop'):
        if kind in low:
            return kind
    return None


def extractPois(zoneId, top, grid, mainComponent, log):
    pois = {}

    def addPoi(name, kind, x, y, extra=None, nearZ=None):
        radius = POI_KIND_SNAP_RADIUS.get(kind, POI_SNAP_RADIUS)
        snapped = snapToWalkable(grid, mainComponent, x, y, radius, nearZ=nearZ)
        if snapped is None:
            log('    ! POI %s at (%.1f, %.1f) has no walkable ground nearby; skipped'
                % (name, x, y))
            return
        poi = {'pos': list(snapped), 'kind': kind}
        if extra:
            poi.update(extra)
        pois[name] = poi

    hqDoors = []
    for np in top.findAllMatches('**/*toon_landmark_*'):
        match = LANDMARK_RE.match(np.getName())
        if not match:
            continue
        block = int(match.group(1))
        dnaName = match.group(2)
        anchor = landmarkAnchor(np, top)
        if anchor is None:
            continue
        interiorZone = zoneId + 500 + block
        kind = landmarkKind(dnaName)
        if kind == 'hq':
            # HQ geometry sits at the scene origin; its real doors are the
            # door_trigger_<doorIndex> nodes inside the subtree.
            for trig in np.findAllMatches('**/door_trigger*'):
                pos = trig.getPos(top)
                hqDoors.append((pos[0], pos[1]))
            if not hqDoors:
                hqDoors.append(anchor)
            addPoi('hq', 'hq', hqDoors[0][0], hqDoors[0][1],
                   {'interiorZone': interiorZone})
        else:
            name = kind or re.sub(r'^[A-Z]{2,3}_', '', dnaName).lower()
            addPoi(name, kind or 'building', anchor[0], anchor[1],
                   {'interiorZone': interiorZone})

    for np in top.findAllMatches('**/linktunnel_*'):
        match = TUNNEL_RE.match(np.getName())
        if not match:
            continue
        targetZone = int(match.group(2))
        branch = targetZone - targetZone % 100
        # The linktunnel group node sits at the far, street-side end of the
        # tunnel -- 112 feet away from the playground in every hood measured.
        # Anchoring on it and then snapping to "nearby" walkable ground put
        # tunnel POIs tens of feet from their real mouth, and in Toontown
        # Central it snapped the Toontown Central 2300 tunnel onto the Goofy
        # Speedway tunnel's apron: an identical position for two different
        # destinations.  tunnel_origin is the near mouth, and it is exactly the
        # node the client builds its own toph_* placeholders from
        # (HoodMgr.addLinkTunnelHooks), so it is also the frame the tunnel
        # movie is played in.
        origin = np.find('**/tunnel_origin')
        if origin.isEmpty():
            log('    ! tunnel to %d has no tunnel_origin; skipped' % targetZone)
            continue
        pos = origin.getPos(top)
        h = origin.getHpr(top)[0]
        # Stand a short way outside the mouth rather than in it.  In
        # tunnel_origin space +Y points out of the tunnel: the client's
        # emergence movie finishes at y=+5, and its entry movie runs inward to
        # the pivot at y=-6.
        forward = (-math.sin(math.radians(h)), math.cos(math.radians(h)))
        ax = pos[0] + forward[0] * TUNNEL_APPROACH_DISTANCE
        ay = pos[1] + forward[1] * TUNNEL_APPROACH_DISTANCE
        # Deliberately NOT snapped to the walkable grid.  A tunnel apron is
        # often its own little walkability component -- separated from the main
        # region by a ramp steeper than MAX_STEP_DZ -- so snapping either threw
        # the POI tens of feet onto unrelated ground or dropped it entirely,
        # and Minnie's Melodyland and Donald's Dreamland lost every tunnel that
        # way.  The floor directly outside a tunnel mouth is flat and solid in
        # every hood (verified by ray probe), the bot routes to the nearest
        # graph node and walks the last few feet under real collision, so the
        # exact geometric point is both correct and reachable.
        floor = grid.probe.floorAt(ax, ay)
        if floor is None:
            log('    ! tunnel to %d has no floor outside its mouth; skipped'
                % targetZone)
            continue
        poi = {'pos': [round(ax, 2), round(ay, 2), round(floor[0], 2)],
               'kind': 'tunnel', 'branch': branch, 'targetZone': targetZone,
               'origin': [round(pos[0], 3), round(pos[1], 3),
                          round(pos[2], 3), round(h, 3)]}
        pois['tunnel_%d' % targetZone] = poi

    trolleys = top.findAllMatches('**/prop_trolley_station_DNARoot')
    if trolleys.getNumPaths():
        pos = trolleys.getPath(0).getPos(top)
        addPoi('trolley', 'trolley', pos[0], pos[1])

    for idx, np in enumerate(top.findAllMatches('**/fishing_spot_DNARoot')):
        pos = np.getPos(top)
        # The long fishing leash (see POI_KIND_SNAP_RADIUS) can reach the far
        # side of a big pond, and Dreamland stacks walkable bed frames over the
        # street.  Anchor the snap to the dock's own level so the shore point it
        # lands on is the pond's shore, not a surface twenty feet above it.
        addPoi('fishing_%d' % idx, 'fishing', pos[0], pos[1], nearZ=pos[2])

    return pois


# --------------------------------------------------------------------- #
# Debug SVG

def writeDebugSvg(zoneId, grid, mainComponent, nodes, neighbors, pois):
    if not grid.samples:
        return
    xs = [grid.pos(c)[0] for c in grid.samples]
    ys = [grid.pos(c)[1] for c in grid.samples]
    minX, maxX = min(xs) - 10, max(xs) + 10
    minY, maxY = min(ys) - 10, max(ys) + 10
    scale = 3.0

    def sx(x):
        return (x - minX) * scale

    def sy(y):
        return (maxY - y) * scale

    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" '
             'style="background:#101418">'
             % (int((maxX - minX) * scale), int((maxY - minY) * scale))]
    for cell in grid.samples:
        x, y, _ = grid.pos(cell)
        color = '#2e7d32' if grid.component.get(cell) == mainComponent else '#4a3a1a'
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                     'fill="%s" fill-opacity="0.55"/>'
                     % (sx(x) - scale * GRID_STEP / 2, sy(y) - scale * GRID_STEP / 2,
                        scale * GRID_STEP, scale * GRID_STEP, color))
    for key, links in neighbors.items():
        i = int(key)
        for j in links:
            if j < i:
                continue
            ax, ay, _ = nodes[i]
            bx, by, _ = nodes[j]
            parts.append('<line x1="%.1f" y1="%.1f" x2="%.1f" y2="%.1f" '
                         'stroke="#80cbc4" stroke-width="2"/>'
                         % (sx(ax), sy(ay), sx(bx), sy(by)))
    for idx, (x, y, _) in enumerate(nodes):
        parts.append('<circle cx="%.1f" cy="%.1f" r="5" fill="#ffca28"/>'
                     % (sx(x), sy(y)))
        parts.append('<text x="%.1f" y="%.1f" fill="#ffca28" font-size="11">%d</text>'
                     % (sx(x) + 6, sy(y) - 6, idx))
    for name, poi in pois.items():
        x, y, _ = poi['pos']
        parts.append('<circle cx="%.1f" cy="%.1f" r="6" fill="none" '
                     'stroke="#ef5350" stroke-width="2.5"/>' % (sx(x), sy(y)))
        parts.append('<text x="%.1f" y="%.1f" fill="#ef9a9a" font-size="12">%s</text>'
                     % (sx(x) + 8, sy(y) + 4, name))
    parts.append('</svg>')

    os.makedirs(DEBUG_SVG_DIR, exist_ok=True)
    path = os.path.join(DEBUG_SVG_DIR, 'waypoints_debug_%d.svg' % zoneId)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(''.join(parts))


# --------------------------------------------------------------------- #

def generateZone(zoneId, output):
    print('=== Zone %d ===' % zoneId)
    rng = random.Random(zoneId * 7919)
    top = loadZoneScene(zoneId)
    try:
        probe = CollisionProbe(top)
        # Reparents ``top`` under its own render, which every later query is
        # relative to; positions are unaffected because that render sits at the
        # origin, exactly as a zone's AIZoneData render does.
        trial = WalkerTrial(top)
        grid = WalkGrid(probe, top, trial=trial)
        grid.build()
        mainComponent = grid.labelComponents()
        mainCount = sum(1 for c in grid.component.values() if c == mainComponent)
        print('  walkable samples: %d (main region %d)'
              % (len(grid.samples), mainCount))
        if mainComponent is None or mainCount < 20:
            print('  ! not enough walkable ground; zone skipped')
            return

        # POIs first: they seed the node graph, so every destination a bot can
        # be sent to has a node standing on it rather than a long off-graph
        # walk at the end of the trip.
        pois = extractPois(zoneId, top, grid, mainComponent,
                           lambda msg: print(msg))
        print('  pois: %s' % ', '.join(sorted(pois)))

        seeds = []
        for name in sorted(pois):
            pos = pois[name].get('pos')
            if pos is None:
                continue
            cell = seedCell(grid, mainComponent, pos[0], pos[1])
            if cell is None:
                print('    ! POI %s has no walkable cell to seed a node on' % name)
                continue
            seeds.append(cell)
        nodes, seedCount = chooseNodes(grid, mainComponent, rng, seeds=seeds)
        neighbors = buildEdges(grid, nodes)
        nodes = [[round(x, 2), round(y, 2), round(z, 2)] for x, y, z in nodes]
        bridgeComponents(grid, nodes, neighbors, lambda msg: print(msg))
        for key in neighbors:
            neighbors[key] = sorted(set(neighbors[key]))
        edgeCount = sum(len(v) for v in neighbors.values()) // 2
        print('  walker trials: %d (%d edges accepted)'
              % (trial.trials, sum(1 for v in trial.cache.values() if v) // 2))
        print('  nodes: %d (%d seeded on POIs), edges: %d (%d clusters)'
              % (len(nodes), seedCount, edgeCount,
                 len(nodeComponents(nodes, neighbors))))

        zoneOut = {'pois': pois}
        if zoneId not in HAND_TUNED_GRAPH_ZONES:
            zoneOut.update({
                'nodes': nodes,
                'neighbors': neighbors,
                'wanderRadius': 8.0,
                'microWanderChance': 0.4,
                'idleSeconds': [2.0, 10.0],
            })
        output[str(zoneId)] = zoneOut

        writeDebugSvg(zoneId, grid, mainComponent, nodes, neighbors, pois)
    finally:
        top.removeNode()


def main():
    zones = [int(z) for z in sys.argv[1:]] or sorted(SAFE_ZONE_DNA)
    output = {
        '__comment': 'GENERATED by tools/generate_bot_waypoints.py - do not '
                     'hand-edit. Per-zone keys in config/bot_waypoints.json '
                     'override these values.',
    }
    if os.path.exists(OUTPUT_PATH):
        try:
            with open(OUTPUT_PATH, 'r', encoding='utf-8') as f:
                previous = json.load(f)
            for key, value in previous.items():
                if key not in output:
                    output[key] = value
        except Exception:
            pass

    for zoneId in zones:
        generateZone(zoneId, output)

    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        json.dump(output, f, indent=1)
    print('Wrote %s' % OUTPUT_PATH)
    print('Debug SVGs in %s' % DEBUG_SVG_DIR)


if __name__ == '__main__':
    main()
