"""Offline tests for the login FSM's waitForShardList state.

    ppython tools/test_shard_list_wait.py

The state this covers is the one a player stares at as a grey screen between
"logged in" and the toon picker. It waits on two interest-completion events,
and when one of them failed to arrive the client used to sit there for the rest
of the session with nothing logged and no dialog -- which is exactly what a
remote player reported. Every case below is one whose failure mode is "the game
never starts", so they are worth having even though the code is short.

Rather than import ToontownClientRepository (which drags in DirectGui, the
avatar chooser and a graphics pipe), the methods under test are lifted out of
the source with ast and exec'd against stubs. Same trick the ToonTask editor
uses on Quests.py.
"""

import ast
import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(REPO_ROOT, 'toontown', 'distributed', 'ToontownClientRepository.py')

METHODS = (
    'enterWaitForShardList',
    '_wantShardListComplete',
    '_queueShardListRetry',
    '_handleShardListRetrySignal',
    '_handleShardListRetryTask',
    '_handleShardStatsTimeout',
    'shardDetailStatsComplete',
    'exitWaitForShardList',
)
CONSTANTS = ('ShardListRetryTaskName', 'ShardStatsTaskName')

FAILURES = []
CHECKS = [0]


def check(condition, label):
    CHECKS[0] += 1
    if condition:
        return
    FAILURES.append(label)
    print('  FAIL  %s' % label)


# --------------------------------------------------------------------------
# Stubs


class FakeTaskMgr:
    """Records doMethodLater calls; the test decides when they fire."""

    def __init__(self, clock):
        self.clock = clock
        self.tasks = {}

    def doMethodLater(self, delay, method, name, extraArgs=None):
        self.tasks[name] = (self.clock.t + delay, method)

    def remove(self, name):
        self.tasks.pop(name, None)

    def runDue(self):
        """Fire every task whose time has come, soonest first."""
        while True:
            due = [(when, name) for name, (when, _) in self.tasks.items()
                   if when <= self.clock.t]
            if not due:
                return
            due.sort()
            name = due[0][1]
            method = self.tasks.pop(name)[1]
            method(None)


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def getRealTime(self):
        return self.t


class FakeMessenger:
    def __init__(self):
        self.sent = []

    def send(self, event, args=None):
        self.sent.append(event)


class FakeFSM:
    def __init__(self):
        self.state = 'waitForShardList'
        self.requests = []

    def request(self, state):
        self.requests.append(state)
        self.state = state

    def getCurrentState(self):
        fsm = self

        class _State:
            def getName(self):
                return fsm.state

        return _State()


class FakeStatsModule:
    """Stands in for the ToontownDistrictStats module."""

    def __init__(self):
        self.refreshes = 0

    def EventName(self):
        return 'ShardPopulationSet'

    def refresh(self, event=None):
        self.refreshes += 1


class FakeDistrict:
    def __init__(self, available=True):
        self.available = available


class FakeCR:
    """Just enough of ToontownClientRepository to run the lifted methods."""

    def __init__(self, env):
        self.activeDistrictMap = {}
        self.loginFSM = FakeFSM()
        self.notify = self
        self.accepted = {}
        self.baseEnterCalls = 0
        self.baseExitCalls = 0
        self._env = env

    # notify
    def info(self, msg):
        pass

    def warning(self, msg):
        self._env['warnings'].append(msg)

    # DirectObject
    def acceptOnce(self, event, method, extraArgs=None):
        self.accepted[event] = method

    def ignore(self, event):
        self.accepted.pop(event, None)

    def fire(self, event):
        method = self.accepted.pop(event, None)
        if method is not None:
            method()

    def _shardsAreReady(self):
        return any(d.available for d in self.activeDistrictMap.values())


def build_namespace():
    """exec the methods under test against stubs, return (cls, env)."""
    with open(SOURCE, 'r', encoding='utf-8', errors='replace') as fh:
        tree = ast.parse(fh.read(), SOURCE)

    classdef = None
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == 'ToontownClientRepository':
            classdef = node
            break
    if classdef is None:
        raise SystemExit('ToontownClientRepository class not found in %s' % SOURCE)

    wanted = []
    for node in classdef.body:
        if isinstance(node, ast.FunctionDef) and node.name in METHODS:
            wanted.append(node)
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if any(name in CONSTANTS for name in names):
                wanted.append(node)

    found = set(n.name for n in wanted if isinstance(n, ast.FunctionDef))
    missing = set(METHODS) - found
    if missing:
        raise SystemExit('methods not found in source: %s' % ', '.join(sorted(missing)))

    module = ast.Module(body=wanted, type_ignores=[])
    ast.fix_missing_locations(module)

    clock = FakeClock()
    taskMgr = FakeTaskMgr(clock)

    class FakeConfigVariableDouble:
        def __init__(self, name, default):
            self.value = float(env['config'].get(name, default))

    class FakeTask:
        done = 'done'
        cont = 'cont'

    class FakeBase:
        """OTPClientRepository.OTPClientRepository.<method>(self) passthrough."""

        class OTPClientRepository:
            @staticmethod
            def enterWaitForShardList(cr):
                cr.baseEnterCalls += 1

            @staticmethod
            def exitWaitForShardList(cr):
                cr.baseExitCalls += 1

    env = {
        'taskMgr': taskMgr,
        'globalClock': clock,
        'messenger': FakeMessenger(),
        'ConfigVariableDouble': FakeConfigVariableDouble,
        'Task': FakeTask,
        'ToontownDistrictStats': FakeStatsModule(),
        'OTPClientRepository': FakeBase,
        'config': {},
        'warnings': [],
        'clock': clock,
        'taskMgrRef': taskMgr,
    }
    exec(compile(module, SOURCE, 'exec'), env)

    attrs = dict((name, env[name]) for name in list(found) + list(CONSTANTS)
                 if name in env)
    cls = type('LiftedCR', (FakeCR,), attrs)
    return cls, env


def new_cr():
    cls, env = build_namespace()
    cr = cls(env)
    return cr, env


def advance(env, seconds):
    env['clock'].t += seconds
    env['taskMgrRef'].runDue()


# --------------------------------------------------------------------------
# Cases


def test_happy_path():
    print('happy path: both interest events arrive')
    cr, env = new_cr()
    cr.enterWaitForShardList()
    cr.activeDistrictMap[401000001] = FakeDistrict()

    # What the real 'ShardList_Complete' handler does. The event itself is
    # registered by the base class, which is stubbed out here.
    cr._wantShardListComplete()
    check(env['ToontownDistrictStats'].refreshes == 1, 'stats refresh requested once')
    check(cr.loginFSM.state == 'waitForShardList', 'still waiting before stats arrive')

    cr.fire('ShardPopulationSet')
    check(cr.loginFSM.requests == ['waitForAvatarList'], 'advanced to waitForAvatarList')
    cr.exitWaitForShardList()
    check(env['taskMgrRef'].tasks == {}, 'no task left running after exit')


def test_shard_list_event_lost():
    """The reported hang: districts arrive, the completion event does not."""
    print('lost ShardList_Complete: poll still finds the districts')
    cr, env = new_cr()
    cr.enterWaitForShardList()
    check(cr.ShardListRetryTaskName in env['taskMgrRef'].tasks,
          'poll armed on entry, not on the first completion event')

    # District object generated from the interest payload; event never fires.
    cr.activeDistrictMap[401000001] = FakeDistrict()
    advance(env, 0.6)
    check(env['ToontownDistrictStats'].refreshes == 1, 'poll noticed the district')

    cr.fire('ShardPopulationSet')
    check(cr.loginFSM.requests == ['waitForAvatarList'],
          'reached avatar selection without ShardList_Complete')


def test_stats_event_lost():
    """The other half: districts are fine, the stats interest never completes."""
    print('lost ShardPopulationSet: falls through after district-stats-timeout')
    cr, env = new_cr()
    cr.enterWaitForShardList()
    cr.activeDistrictMap[401000001] = FakeDistrict()
    advance(env, 0.6)
    check(cr.loginFSM.state == 'waitForShardList', 'still waiting on stats')

    advance(env, 9.9)
    check(cr.loginFSM.state == 'waitForShardList', 'has not given up early')
    advance(env, 0.2)
    check(cr.loginFSM.requests == ['waitForAvatarList'],
          'entered avatar selection without population counts')
    check(any('population stats' in w for w in env['warnings']),
          'logged why it gave up on the stats')


def test_no_districts_at_all():
    print('no districts: offers the no-districts dialog, once')
    cr, env = new_cr()
    cr.enterWaitForShardList()
    for _ in range(70):
        advance(env, 0.5)
    check(cr.loginFSM.requests == ['noShards'], 'requested noShards exactly once')
    check(any('no district became available' in w for w in env['warnings']),
          'logged the give-up reason')


def test_unavailable_district_does_not_count():
    print('district present but not available: keeps waiting, then noShards')
    cr, env = new_cr()
    cr.enterWaitForShardList()
    cr.activeDistrictMap[401000001] = FakeDistrict(available=False)
    advance(env, 5.0)
    check(env['ToontownDistrictStats'].refreshes == 0, 'did not advance on an unavailable shard')
    check(cr.loginFSM.state == 'waitForShardList', 'still waiting')
    for _ in range(60):
        advance(env, 0.5)
    check(cr.loginFSM.requests == ['noShards'], 'gave up with noShards')


def test_double_completion_is_harmless():
    """The stats event and its timeout can land on the same frame."""
    print('stats event and timeout race: only one FSM request')
    cr, env = new_cr()
    cr.enterWaitForShardList()
    cr.activeDistrictMap[401000001] = FakeDistrict()
    advance(env, 0.6)
    cr.fire('ShardPopulationSet')
    cr.shardDetailStatsComplete()
    check(cr.loginFSM.requests == ['waitForAvatarList'], 'one request, not two')


def test_late_event_after_exit():
    print('late ShardList_Complete after leaving the state is ignored')
    cr, env = new_cr()
    cr.enterWaitForShardList()
    cr.activeDistrictMap[401000001] = FakeDistrict()
    advance(env, 0.6)
    cr.fire('ShardPopulationSet')
    cr.exitWaitForShardList()
    before = list(cr.loginFSM.requests)
    cr._wantShardListComplete()
    check(cr.loginFSM.requests == before, 'a late event did not re-drive the FSM')
    check(env['taskMgrRef'].tasks == {}, 'exit left no tasks behind')


def main():
    for test in (test_happy_path,
                 test_shard_list_event_lost,
                 test_stats_event_lost,
                 test_no_districts_at_all,
                 test_unavailable_district_does_not_count,
                 test_double_completion_is_harmless,
                 test_late_event_after_exit):
        test()

    print()
    if FAILURES:
        print('%s of %s checks FAILED:' % (len(FAILURES), CHECKS[0]))
        for failure in FAILURES:
            print('  - %s' % failure)
        return 1
    print('all %s checks passed' % CHECKS[0])
    return 0


if __name__ == '__main__':
    sys.exit(main())
