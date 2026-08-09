# Before anything else: tee this process's output to <user folder>\Crash Logs.
# It has to run first, because a traceback raised while the engine is still
# starting is exactly the kind we could never see from a player's machine.
from toontown.launcher import CrashLog
CrashLog.install()

if __debug__:
    from panda3d.core import loadPrcFile
    loadPrcFile('etc/Configrc.prc')
else:
    import sys
    sys.path = ['']

from toontown.launcher.QuickLauncher import QuickLauncher
launcher = QuickLauncher()
launcher.notify.info('Reached end of StartQuickLauncher.py.')
