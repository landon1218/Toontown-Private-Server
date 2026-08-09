"""Offline regression checks for Toon Bot street routing.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_street_routing.py

Loads every street's real DNA through SuitPlannerBase and drives
BotManagerAI.streetRoute / streetApproachRoute against it, so a bot's ability
to *walk* to its next Cog is checked against the actual maps rather than a
stub.  Bots used to be relocated onto the target battle cell; these routes are
what replaced that teleport.

Two properties matter and both are asserted per street:

  * Every battle cell can be reached on foot from every other one, ending in
    the target's zone with a zone on every leg (a leg with no zone would leave
    the bot's interest behind as it ran).
  * Routes stay near the straight-line distance.  The DNA suit graph is
    directed and its two sidewalks are unconnected, so routing it literally
    sent bots on a lap of the block to cross thirty units of road; the walking
    graph adds reverse edges and crossings through the battle cells.
"""

import math
import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData
loadPrcFileData('', 'window-type none')
loadPrcFileData('', 'model-path %s/resources' % REPO)

from direct.showbase.ShowBase import ShowBase
base = ShowBase()

from panda3d.toontown import loadDNAFileAI
from toontown.suit.SuitPlannerBase import SuitPlannerBase
from toontown.bots.BotManagerAI import BotManagerAI

# SuitPlannerBase.setupDNA reaches for simbase.air; give it the entry point the
# AI repository would have supplied.
base.loader.loadDNAFileAI = loadDNAFileAI

# Every street branch with a suit planner in a live district.
BRANCHES = (1100, 1200, 1300, 2100, 2200, 2300, 3100, 3200, 3300,
            4100, 4200, 4300, 5100, 5200, 5300, 9100, 9200)

# A Toon crossing a road should not lap the block.  These are generous: the
# directed-graph bug produced medians of 3-4x and individual routes over 60x.
MAX_MEDIAN_DETOUR = 3.0
MAX_WORST_DETOUR = 20.0


class Planner(SuitPlannerBase):
    def __init__(self, zoneId):
        SuitPlannerBase.__init__(self)
        self.zoneId = zoneId
        self.setupDNA()
        self.buildingFrontDoors = {}
        for point in self.frontdoorPointList:
            block = point.getLandmarkBuildingIndex()
            if block >= 0:
                self.buildingFrontDoors[block] = point

    def getZoneId(self):
        return self.zoneId


class FakeLog(object):
    def warning(self, tag, msg):
        raise AssertionError('%s: %s' % (tag, msg))

    def info(self, tag, msg):
        pass


class FakeAir(object):
    def __init__(self, planners):
        self.suitPlanners = planners


class FakeManager(object):
    """Only the attributes BotManagerAI's routing methods touch."""

    def __init__(self, planners):
        self.air = FakeAir(planners)
        self.log = FakeLog()
        self._BotManagerAI__streetGraphs = {}


for name in ('_BotManagerAI__streetPlanner', '_BotManagerAI__nearestGraphNode',
             '_BotManagerAI__streetEdgeZone', '_BotManagerAI__streetGraph',
             '_BotManagerAI__shortestStreetPath', 'streetRoute',
             '_BotManagerAI__streetNodeZone', 'streetBuildingRoute',
             'streetApproachRoute'):
    setattr(FakeManager, name, getattr(BotManagerAI, name))


def routeLength(legs, startPos):
    total = 0.0
    previous = startPos
    for _zone, pos in legs:
        total += math.hypot(pos[0] - previous[0], pos[1] - previous[1])
        previous = pos
    return total


def checkBranch(branch):
    planner = Planner(branch)
    manager = FakeManager({branch: planner})
    cells = planner.battlePosDict
    if len(cells) < 2:
        print('  %-5s skipped (only %d battle cell(s))' % (branch, len(cells)))
        return
    zones = sorted(cells)
    ratios = []
    for i, fromZone in enumerate(zones):
        for toZone in zones[i + 1:]:
            fromPos = cells[fromZone]
            toPos = cells[toZone]
            legs = manager.streetRoute(branch, fromPos, toPos, toZone=toZone)
            assert legs, '%s: no route %s -> %s' % (branch, fromZone, toZone)
            assert all(zone is not None for zone, _pos in legs), (
                '%s: route %s -> %s has a leg with no zone'
                % (branch, fromZone, toZone))
            assert legs[-1][0] == toZone, (
                '%s: route %s -> %s ends in zone %s'
                % (branch, fromZone, toZone, legs[-1][0]))
            straight = math.hypot(toPos[0] - fromPos[0], toPos[1] - fromPos[1])
            if straight > 5.0:
                ratios.append(routeLength(legs, fromPos) / straight)

    ratios.sort()
    median = ratios[len(ratios) // 2]
    worst = ratios[-1]
    assert median <= MAX_MEDIAN_DETOUR, (
        '%s: median detour %.1fx exceeds %.1fx -- is the graph directed again?'
        % (branch, median, MAX_MEDIAN_DETOUR))
    assert worst <= MAX_WORST_DETOUR, (
        '%s: worst detour %.1fx exceeds %.1fx -- a sidewalk pair has no '
        'crossing' % (branch, worst, MAX_WORST_DETOUR))

    # Stepping out of a tunnel must start the bot a run away from the Cog,
    # not on top of the battle cell.
    for zone in zones[:5]:
        target = cells[zone]
        approach = manager.streetApproachRoute(branch, target, toZone=zone)
        assert approach is not None, '%s: no approach into %s' % (branch, zone)
        startZone, startPos, legs = approach
        assert startZone is not None, '%s: approach has no spawn zone' % branch
        assert legs[-1][0] == zone, '%s: approach ends in the wrong zone' % branch
        gap = math.hypot(startPos[0] - target[0], startPos[1] - target[1])
        assert gap > 40.0, (
            '%s: approach into %s spawns only %.0f units out'
            % (branch, zone, gap))

    # A building visit must finish from a sidewalk point connected to that
    # exact front door, not whichever sidewalk happens to be closest in a
    # straight line (which may be across the road).
    startPos = cells[zones[0]]
    for block, doorPoint in list(sorted(
            planner.buildingFrontDoors.items()))[:5]:
        doorPos = doorPoint.getPos()
        target = (doorPos[0], doorPos[1], doorPos[2])
        legs = manager.streetBuildingRoute(
            branch, block, startPos, target, toZone=branch)
        assert legs, '%s: no sidewalk route to block %s' % (branch, block)
        assert legs[-1] == (branch, target), (
            '%s: block %s route does not end at its exact door'
            % (branch, block))
        assert all(zone is not None for zone, _pos in legs), (
            '%s: block %s route has a leg with no zone' % (branch, block))
        if len(legs) > 1:
            adjacent = planner.dnaStore.getAdjacentPoints(doorPoint)
            sidewalkPositions = set()
            for index in range(adjacent.getNumPoints()):
                point = planner.pointIndexes[
                    adjacent.getPointIndex(index)]
                if point.getIndex() in manager._BotManagerAI__streetGraph(
                        branch)[0]:
                    pos = point.getPos()
                    sidewalkPositions.add((pos[0], pos[1], pos[2]))
            assert legs[-2][1] in sidewalkPositions, (
                '%s: block %s route approaches from an unrelated sidewalk'
                % (branch, block))

    print('  %-5s OK  %4d routes, detour median %.1fx / worst %.1fx, '
          '%d cells' % (branch, len(ratios), median, worst, len(cells)))


if __name__ == '__main__':
    checked = 0
    for branch in BRANCHES:
        try:
            planner = None
            checkBranch(branch)
            checked += 1
        except IOError:
            print('  %-5s skipped (no DNA)' % branch)
        except Exception as e:
            if 'not found' in str(e) or 'Could not load' in str(e):
                print('  %-5s skipped (no DNA: %s)' % (branch, e))
                continue
            raise
    assert checked >= 10, 'only %d streets checked' % checked
    print('\nAll bot street-routing checks passed (%d streets).' % checked)
