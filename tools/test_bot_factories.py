"""Offline invariants for AI Sellbot Factory routes."""

import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(REPO)
sys.path.insert(0, REPO)

from toontown.bots import BotFactories
from toontown.coghq import SellbotLegFactoryCogs
from toontown.groupfinder import GroupFinderGlobals
from toontown.suit import SuitDNA


failures = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' %
          (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        failures.append(label)


def main():
    print('AI Sellbot Factory route checks')
    objectives = GroupFinderGlobals.objectivesFor('Sellbot Factory')
    check('Group Finder exposes all three logical routes',
          objectives == BotFactories.ROUTE_NAMES, repr(objectives))

    estimates = [BotFactories.routeMeritEstimate(routeName)
                 for routeName in BotFactories.ROUTE_NAMES]
    check('route merit estimates increase from short through long',
          estimates[0] < estimates[1] < estimates[2], repr(estimates))
    check('short uses the real side entrance',
          BotFactories.entranceIdForRoute(
              BotFactories.SHORT_ROUTE) == 1)
    check('medium and long use the real front entrance',
          all(BotFactories.entranceIdForRoute(routeName) == 0
              for routeName in (
                  BotFactories.MEDIUM_ROUTE, BotFactories.LONG_ROUTE)))

    knownCells = set(SellbotLegFactoryCogs.BattleCells)
    check('every route references only real factory battle cells',
          all(set(cells).issubset(knownCells)
              for cells in BotFactories.ROUTE_CELLS.values()))
    check('every route ends at the real Foreman battle cell',
          all(cells[-1] == SellbotLegFactoryCogs.CenterSiloCell
              for cells in BotFactories.ROUTE_CELLS.values()))
    check('the long route clears every factory battle cell',
          set(BotFactories.ROUTE_CELLS[BotFactories.LONG_ROUTE]) ==
          knownCells)

    class FakeToon(object):
        def __init__(self, total, current):
            self.total = total
            self.current = current

        def getCogParts(self):
            return []

        def getCogMerits(self):
            merits = [0] * len(SuitDNA.suitDepts)
            merits[SuitDNA.suitDepts.index('s')] = self.current
            return merits

    oldComplete = BotFactories.CogDisguiseGlobals.isSuitComplete
    oldTotal = BotFactories.CogDisguiseGlobals.getTotalMerits
    try:
        BotFactories.CogDisguiseGlobals.isSuitComplete = (
            lambda unusedParts, unusedDept: True)
        BotFactories.CogDisguiseGlobals.getTotalMerits = (
            lambda toon, unusedDept: toon.total)
        total = estimates[-1] + 100
        choices = [
            BotFactories.routeForToon(
                FakeToon(total, total - estimates[0])),
            BotFactories.routeForToon(
                FakeToon(total, total - estimates[0] - 1)),
            BotFactories.routeForToon(
                FakeToon(total, total - estimates[1] - 1)),
        ]
    finally:
        BotFactories.CogDisguiseGlobals.isSuitComplete = oldComplete
        BotFactories.CogDisguiseGlobals.getTotalMerits = oldTotal
    check('remaining merits choose the shortest sufficient route',
          choices == list(BotFactories.ROUTE_NAMES), repr(choices))

    print('\n%s' % ('All checks passed.' if not failures
                    else '%s check(s) failed.' % len(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
