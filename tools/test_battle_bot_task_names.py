"""Offline regression check for bot battle task names on an ungenerated battle.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_battle_bot_task_names.py

The crash this pins, straight off the live AI console:

    File "toontown/building/DistributedSuitInteriorAI.py", line 385
      self.battle.setInitialMembers(self.toons, self.suits)
    ...
    File "toontown/battle/DistributedBattleBaseAI.py", line 2061, in __addBotTask
      name = self.uniqueName('botDrive-%s' % suffix)
    AttributeError: 'DistributedBattleBldgAI' object has no attribute 'doId'

DistributedSuitInteriorAI.__createFloorBattle hands the battle its members --
which pushes the FSM straight into FaceOff -- and only generates the object on
the *next* line.  So while enterFaceOff runs there is no doId yet, and both
DistributedObjectAI.uniqueName and .taskName read self.doId.

Vanilla enterFaceOff never touched either, so this only bites the Toon Bot
autopilot, and only on an all-bot floor (_scheduleBotFaceOffDone returns early
whenever a real player is in the battle).  Every all-bot Cog building floor
aborted halfway through creation, leaving the interior holding a battle that
was never generated.
"""

import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

import builtins  # noqa: E402

from panda3d.core import loadPrcFileData  # noqa: E402

loadPrcFileData('', 'window-type none')

from panda3d.core import (ClockObject, ConfigVariableBool,  # noqa: E402
                          ConfigVariableDouble, ConfigVariableInt,
                          ConfigVariableString)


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
    air = None

    def destroy(self):
        pass


class _Game(object):
    name = 'toontown'
    process = 'server'


builtins.game = _Game()
builtins.simbase = _SimBase()
builtins.base = _SimBase()
builtins.globalClock = ClockObject.getGlobalClock()

from direct.distributed import DistributedObjectAI  # noqa: E402
from direct.task.TaskManagerGlobal import taskMgr  # noqa: E402

# DistributedBattleBaseAI, BattleCalculatorAI and DistributedBattleAI form an
# import cycle.  Entering it at DistributedBattleAI is the order the AI server
# itself uses and the only one that resolves; importing the base module first
# leaves DistributedBattleAI's class body without a base class.
from toontown.battle import DistributedBattleAI  # noqa: E402,F401
from toontown.battle import DistributedBattleBaseAI as B  # noqa: E402

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


class UngeneratedBattle(object):
    """A battle at exactly the point __createFloorBattle reaches FaceOff.

    Deliberately has no doId at all, which is the state a DistributedObjectAI
    is in until generateWithRequired runs.  The bot-task machinery is bound
    from the real class so this cannot drift away from it.
    """

    # Bound under their mangled names: __addBotTask calls __botTaskKey through
    # self, so the private name has to resolve on this class too.
    _DistributedBattleBaseAI__addBotTask = (
        B.DistributedBattleBaseAI._DistributedBattleBaseAI__addBotTask)
    _DistributedBattleBaseAI__botTaskKey = (
        B.DistributedBattleBaseAI._DistributedBattleBaseAI__botTaskKey)
    _addBotTask = _DistributedBattleBaseAI__addBotTask
    # The real doId-based name helpers, so reintroducing a call to either one
    # reproduces the production AttributeError rather than a fixture gap.
    uniqueName = DistributedObjectAI.DistributedObjectAI.uniqueName
    taskName = DistributedObjectAI.DistributedObjectAI.taskName

    def __init__(self):
        self.taskNames = []


def _noop(task=None):
    return None


def test_scheduling_works_without_a_doid():
    battle = UngeneratedBattle()
    assert not hasattr(battle, 'doId'), 'fixture is not actually ungenerated'
    try:
        battle._addBotTask('faceOff', 3.0, _noop)
        ok, detail = True, battle.taskNames[0]
    except AttributeError as error:
        ok, detail = False, str(error)
    check('a bot task can be scheduled before the battle is generated',
          ok, detail)
    check('the task name is recorded for cleanup',
          len(battle.taskNames) == 1, '%r' % battle.taskNames)
    if battle.taskNames:
        check('the scheduled task really exists',
              bool(taskMgr.getTasksNamed(battle.taskNames[0])))
        for name in battle.taskNames:
            taskMgr.remove(name)


def test_the_name_does_not_change_when_the_doid_arrives():
    """generateWithRequired lands between two bot tasks on the same battle.

    If the key were re-read each time, the tasks scheduled during FaceOff
    would keep names nothing later removes, and would outlive the battle.
    """
    battle = UngeneratedBattle()
    battle._addBotTask('faceOff', 3.0, _noop)
    early = battle.taskNames[0]
    battle.doId = 1234567          # ... generateWithRequired happens here ...
    battle._addBotTask('movieDone', 3.0, _noop)
    late = battle.taskNames[1]
    check('both names share one battle key',
          early.rsplit('-', 1)[1] == late.rsplit('-', 1)[1],
          '%s vs %s' % (early, late))
    battle._addBotTask('faceOff', 3.0, _noop)
    check('a re-scheduled phase does not add a second name',
          len(battle.taskNames) == 2, '%r' % battle.taskNames)
    for name in list(battle.taskNames):
        taskMgr.remove(name)


def test_two_battles_do_not_share_task_names():
    """Every floor of a building is its own battle object, all ungenerated."""
    first = UngeneratedBattle()
    second = UngeneratedBattle()
    first._addBotTask('faceOff', 3.0, _noop)
    second._addBotTask('faceOff', 3.0, _noop)
    check('separate ungenerated battles get separate task names',
          first.taskNames[0] != second.taskNames[0],
          '%s vs %s' % (first.taskNames[0], second.taskNames[0]))
    for battle in (first, second):
        for name in battle.taskNames:
            taskMgr.remove(name)


def test_faceoff_bots_never_force_completion_with_a_player():
    """A player's faceoff must never be clipped by the bot task.

    The bots now always schedule the faceoff task -- they have to mark
    themselves responded, or a building floor with a human sits out the full
    TIMEOUT_PER_USER grace after the player's own faceoff.  The safety guard
    that used to skip scheduling entirely moved into __botsFaceOffDone: with a
    real toon present it may only close the gate once the player has already
    answered (allToonsResponded()), never on its own.
    """
    import inspect
    body = inspect.getsource(
        B.DistributedBattleBaseAI._DistributedBattleBaseAI__botsFaceOffDone)
    check('the bot faceoff task checks for real toons',
          '__hasRealToons()' in body)
    # The only handleFaceOffDone call inside the real-toon branch is gated on
    # allToonsResponded(); prove the gate is present.
    check('completion with a player present is gated on allToonsResponded',
          'allToonsResponded()' in body)


if __name__ == '__main__':
    print('Scheduling before generate')
    test_scheduling_works_without_a_doid()
    print('\nName stability')
    test_the_name_does_not_change_when_the_doid_arrives()
    test_two_battles_do_not_share_task_names()
    print('\nGuards')
    test_faceoff_bots_never_force_completion_with_a_player()

    print('\n' + '-' * 60)
    if FAILURES:
        print('%d check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
        sys.exit(1)
    print('All battle bot-task-name checks passed.')
