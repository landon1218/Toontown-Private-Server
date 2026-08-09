"""Dedicated logging for the Toon Bot service.

Every bot event (creation, login, logout, behavior changes, friend requests,
errors) is appended to logs/bots/bots.log so the win32 bot-log console window
can live-tail it.  Lines are also mirrored to the AI server console through
directNotify so nothing is hidden from the main district window.
"""

import atexit
import os
import time

from direct.directnotify import DirectNotifyGlobal
from direct.task import Task
from direct.task.TaskManagerGlobal import taskMgr

LOG_FOLDER = os.path.join('logs', 'bots')
LOG_FILE = os.path.join(LOG_FOLDER, 'bots.log')
LOG_FLUSH_INTERVAL = 1.0
LOG_FLUSH_BATCH = 128

_botLog = None


class _BotLog:
    notify = DirectNotifyGlobal.directNotify.newCategory('ToonBots')

    def __init__(self):
        self.logPath = None
        self.handle = None
        self.writeFailed = False
        self.district = ''
        self.pendingLines = 0
        self.flushTaskName = 'toonBotLogFlush-%s' % id(self)
        self.__open()
        try:
            taskMgr.doMethodLater(LOG_FLUSH_INTERVAL, self.__flushTask,
                                  self.flushTaskName)
        except Exception:
            # Command-line tools may import this module without an active task
            # manager.  Batch-size flushing below still keeps them safe.
            pass
        atexit.register(self.close)
        self.info('SYS', '================ Toon Bot service log opened ================')

    def setDistrict(self, districtName):
        """Tag every line with the district; several district processes
        share this one log file."""
        self.district = districtName or ''

    def __open(self):
        try:
            if not os.path.exists(LOG_FOLDER):
                os.makedirs(LOG_FOLDER)
            self.logPath = LOG_FILE
            self.handle = open(self.logPath, 'a', encoding='utf-8')
        except Exception as e:
            self.handle = None
            self.notify.warning('Could not open bot log file: %s' % e)

    def __write(self, level, tag, message):
        stamp = time.strftime('%Y-%m-%d %H:%M:%S')
        where = ('[%s] ' % self.district) if self.district else ''
        line = '[%s] %-7s %s[%s] %s' % (stamp, level, where, tag, message)
        if self.handle:
            try:
                self.handle.write(line + '\n')
                self.pendingLines += 1
                # A hard batch cap protects tools/processes where the periodic
                # task is unavailable.  The AI normally flushes once per second
                # instead of forcing Windows to sync the file for every bot
                # state transition.
                if self.pendingLines >= LOG_FLUSH_BATCH:
                    self.flush()
                self.writeFailed = False
            except Exception as e:
                if not self.writeFailed:
                    self.writeFailed = True
                    self.notify.warning('Bot log write failed: %s' % e)

    def __flushTask(self, task):
        self.flush()
        return Task.again

    def flush(self):
        if not self.handle or not self.pendingLines:
            return
        try:
            self.handle.flush()
            self.pendingLines = 0
            self.writeFailed = False
        except Exception as e:
            if not self.writeFailed:
                self.writeFailed = True
                self.notify.warning('Bot log flush failed: %s' % e)

    def close(self):
        try:
            taskMgr.remove(self.flushTaskName)
        except Exception:
            pass
        if self.handle:
            try:
                self.flush()
                self.handle.close()
            except Exception:
                pass
            self.handle = None

    def info(self, tag, message):
        self.__write('INFO', tag, message)
        self.notify.info('[%s] %s' % (tag, message))

    def debug(self, tag, message):
        self.__write('DEBUG', tag, message)
        self.notify.debug('[%s] %s' % (tag, message))

    def warning(self, tag, message):
        self.__write('WARNING', tag, message)
        self.notify.warning('[%s] %s' % (tag, message))


def getBotLog():
    global _botLog
    if _botLog is None:
        _botLog = _BotLog()
    return _botLog
