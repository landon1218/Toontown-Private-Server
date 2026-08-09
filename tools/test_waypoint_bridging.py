"""Offline checks for the waypoint generator's cluster-bridging step.

Run with the game's Panda python; touches no DNA and no server:

    B:\Panda3D-1.11.0-x64\python\ppython.exe tools\test_waypoint_bridging.py

Two bugs these pin, both found 2026-07-22:

* the drop branch cleared an unreachable cluster's *edges* but left its nodes,
  and nodeComponents walks range(len(nodes)), so the edgeless nodes came back
  as their own components forever -- an infinite loop that emitted megabytes of
  the same line.  It was unreachable until POI seeding put a node on ground the
  grid could not route from.
* stepping stones were appended without checking whether a node already sat on
  that cell, so the generator emitted duplicate XYZ that
  BotManagerAI.__normalizeWaypointGraph then had to merge at load time.
"""
import os
import sys
import importlib.util

REPO = 'B:/open-toontown-develop'
sys.path.insert(0, REPO)

# Import the generator without running main().
spec = importlib.util.spec_from_file_location(
    'genwp', os.path.join(REPO, 'tools', 'generate_bot_waypoints.py'))
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)


class UnroutableGrid(object):
    """Every bridge attempt fails -- the case that used to spin forever."""

    def path(self, a, b):
        return None

    def cellNear(self, x, y):
        return (int(x), int(y))

    def pos(self, cell):
        return (float(cell[0]), float(cell[1]), 0.0)

    def walkableLine(self, *a):
        return True


class LineGrid(object):
    """A straight corridor of cells; bridging always succeeds."""

    def path(self, a, b):
        step = 1 if b[0] >= a[0] else -1
        return [(x, 0) for x in range(a[0], b[0] + step, step)]

    def cellNear(self, x, y):
        return (int(round(x)), int(round(y)))

    def pos(self, cell):
        return (float(cell[0]), float(cell[1]), 0.0)

    def walkableLine(self, *a):
        return True


def run(grid, nodes, neighbors):
    lines = []
    gen.bridgeComponents(grid, nodes, neighbors, lines.append)
    return lines


def test_unroutable_clusters_terminate():
    # Three mutually unreachable singletons.
    nodes = [[0.0, 0.0, 0.0], [50.0, 0.0, 0.0], [100.0, 0.0, 0.0]]
    neighbors = {}
    started = len(nodes)
    lines = run(UnroutableGrid(), nodes, neighbors)
    drops = [l for l in lines if 'no grid route' in l]
    # n singleton clusters need n-1 drops to collapse to one; anything more
    # means the loop is reconsidering nodes it already gave up on.
    assert len(drops) <= started - 1, (
        'drop branch ran %d times for %d nodes -- still looping'
        % (len(drops), started))
    comps = gen.nodeComponents(nodes, neighbors)
    assert len(comps) <= 1, 'unreachable nodes survived: %s' % (comps,)
    assert len(nodes) <= 1, 'dropped nodes were left in the list: %s' % (nodes,)
    print('unroutable: OK (terminates, %d drop message(s), %d node(s) left)'
          % (len(drops), len(nodes)))


def test_bridge_reuses_existing_nodes():
    # Two clusters whose connecting corridor runs straight over cell (5, 0),
    # where a node already sits: bridging must reuse it, not clone it.
    nodes = [[0.0, 0.0, 0.0], [5.0, 0.0, 0.0], [10.0, 0.0, 0.0]]
    neighbors = {'0': [1], '1': [0]}   # node 2 is its own cluster
    before = len(nodes)
    run(LineGrid(), nodes, neighbors)
    positions = [tuple(n) for n in nodes]
    assert len(positions) == len(set(positions)), (
        'duplicate XYZ emitted: %s' % (positions,))
    comps = gen.nodeComponents(nodes, neighbors)
    assert len(comps) == 1, 'bridge did not connect the clusters: %s' % (comps,)
    print('dedup: OK (%d -> %d nodes, no duplicate positions, 1 component)'
          % (before, len(nodes)))


def test_already_connected_is_a_noop():
    nodes = [[0.0, 0.0, 0.0], [5.0, 0.0, 0.0]]
    neighbors = {'0': [1], '1': [0]}
    lines = run(LineGrid(), nodes, neighbors)
    assert not lines, 'did work on an already-connected graph: %s' % lines
    assert len(nodes) == 2
    print('connected: OK (no-op)')


if __name__ == '__main__':
    test_already_connected_is_a_noop()
    test_bridge_reuses_existing_nodes()
    test_unroutable_clusters_terminate()
    print('\nAll bridgeComponents checks passed.')
