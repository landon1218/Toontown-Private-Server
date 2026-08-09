"""Records Python thread stacks when Panda's main loop stops advancing.

The background watcher never calls Panda3D, and that rule is absolute.  Panda
keeps its current Thread in thread-local storage, so *any* call into the engine
from a thread it did not create trips ``thread != nullptr`` in
threadWin32Impl.cxx.  That assertion sets Panda's global assert-failed flag, and
the very next engine call on the main thread -- typically an innocent
``loader.loadModel`` -- raises the AssertionError instead, killing the client.
A watchdog that crashes the game it is watching is worse than no watchdog.

``notify`` counts as calling Panda: with ``notify-integrate`` on (the default)
``Notifier.__print`` writes through a C++ StreamWriter.  So the watcher thread
reports through ``sys.stderr`` only, and hands the path to the heartbeat task to
announce from the main thread, where notify is safe.

Panda's task thread only updates a timestamp and an occasional task-name
snapshot.
"""

from __future__ import print_function

import datetime
import faulthandler
import os
import sys
import threading
import time
import traceback

from direct.directnotify import DirectNotifyGlobal

notify = DirectNotifyGlobal.directNotify.newCategory('HangWatchdog')

_HEARTBEAT_TASK = 'toontown-client-hang-heartbeat'
_STALL_SECONDS = 6.0

_installed = False
_lastHeartbeat = 0.0
_lastTaskSnapshot = ''
_dumpedForCurrentStall = False
# Set by the watcher thread, consumed by the heartbeat task: the main thread is
# the only place a notify call is legal.
_pendingDumpPath = None
_stateLock = threading.Lock()


def _snapshotTasks():
    try:
        names = []
        for task in taskMgr.getTasks():
            try:
                names.append('%s(sort=%s)' % (task.getName(), task.getSort()))
            except Exception:
                try:
                    names.append(task.getName())
                except Exception:
                    pass
        return ', '.join(names)
    except Exception as error:
        return 'Could not snapshot tasks: %s' % error


def _heartbeat(task):
    global _lastHeartbeat
    global _lastTaskSnapshot
    global _dumpedForCurrentStall
    global _pendingDumpPath

    now = time.monotonic()
    with _stateLock:
        _lastHeartbeat = now
        _dumpedForCurrentStall = False
        pendingDump = _pendingDumpPath
        _pendingDumpPath = None

    # This task runs on Panda's own thread, so notify is safe here and only
    # here.  It is the first thing to run after a stall ends.
    if pendingDump:
        notify.warning('Client hang stack written to %s' % pendingDump)

    nextSnapshot = getattr(task, '_nextSnapshot', 0.0)
    if now >= nextSnapshot:
        snapshot = _snapshotTasks()
        with _stateLock:
            _lastTaskSnapshot = snapshot
        task._nextSnapshot = now + 1.0
    return task.cont


def _hangLogPath():
    logDir = os.path.join(os.getcwd(), 'logs')
    try:
        if not os.path.isdir(logDir):
            os.makedirs(logDir)
    except Exception:
        logDir = os.getcwd()
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    return os.path.join(logDir, 'client-hang-%s.log' % stamp)


def _writeHangDump(stalledFor, snapshot):
    path = _hangLogPath()
    try:
        with open(path, 'w') as handle:
            handle.write('Toontown client main-loop hang detected.\n')
            handle.write('Detected at: %s\n' % datetime.datetime.now().isoformat())
            handle.write('Heartbeat stalled for: %.2f seconds\n\n' % stalledFor)
            handle.write('Last active Panda task snapshot:\n%s\n\n' % snapshot)
            handle.write('faulthandler thread dump:\n')
            handle.flush()
            faulthandler.dump_traceback(file=handle, all_threads=True)
            handle.write('\nExpanded Python stacks:\n')
            for threadId, frame in sys._current_frames().items():
                handle.write('\n--- thread id %s ---\n' % threadId)
                traceback.print_stack(frame, file=handle)
            handle.flush()
        # stderr only -- see the module docstring. CrashLog tees this to the
        # console and the crash log, so nothing is lost by not using notify.
        global _pendingDumpPath
        try:
            sys.stderr.write('HangWatchdog: client hang stack written to %s\n'
                             % path)
        except Exception:
            pass
        with _stateLock:
            _pendingDumpPath = path
    except Exception as error:
        try:
            sys.stderr.write('HangWatchdog could not write hang dump: %s\n' % error)
            faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
        except Exception:
            pass


def _watchLoop():
    global _dumpedForCurrentStall

    while True:
        time.sleep(1.0)
        now = time.monotonic()
        with _stateLock:
            heartbeat = _lastHeartbeat
            snapshot = _lastTaskSnapshot
            alreadyDumped = _dumpedForCurrentStall

        if heartbeat <= 0.0:
            continue

        stalledFor = now - heartbeat
        if stalledFor < _STALL_SECONDS or alreadyDumped:
            continue

        with _stateLock:
            if _dumpedForCurrentStall:
                continue
            _dumpedForCurrentStall = True
        _writeHangDump(stalledFor, snapshot)


def install(base=None):
    global _installed
    global _lastHeartbeat

    if _installed:
        return False

    _installed = True
    _lastHeartbeat = time.monotonic()
    taskMgr.remove(_HEARTBEAT_TASK)
    taskMgr.add(_heartbeat, _HEARTBEAT_TASK, sort=-1000)

    watcher = threading.Thread(target=_watchLoop, name='ToontownHangWatchdog')
    watcher.daemon = True
    watcher.start()
    notify.info('Installed client main-loop hang watchdog.')
    return True
