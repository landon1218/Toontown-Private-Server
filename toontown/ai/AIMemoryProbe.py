"""Opt-in memory probe for an AI district process.

Districts running the bot service sit far above a vanilla AI's footprint, and
the interesting question is never the absolute number -- it is *what* grows.
This samples the same district repeatedly and reports deltas, so a slow leak
separates itself from the fixed cost of loading a hood.

The three histograms answer three different questions:

* RSS grows, Python object counts flat -> the growth is C++ side (DNA scenes,
  geometry, Panda pools), so look at the world/pool counters.
* Python types grow -> an ordinary Python container is accumulating.
* ``doId2do`` grows -> distributed objects are being generated and never
  deleted, which is the failure that looks like "the district gets heavier the
  longer it runs".

Enabled with ``want-memory-probe #t``; off by default so a normal district
pays nothing for it.
"""

import gc
import os
import sys
import time

from direct.directnotify import DirectNotifyGlobal
from direct.task import Task
from direct.task.TaskManagerGlobal import taskMgr
from panda3d.core import ConfigVariableBool, ConfigVariableDouble, \
    ModelPool, StringStream, TexturePool

LOG_FOLDER = os.path.join('logs', 'memory')

# Only types with at least this many live instances are worth a line; below it
# the histogram is dominated by singletons and reads as noise.
MIN_TYPE_COUNT = 500
TOP_TYPES = 18
TOP_CLASSES = 15


def _rssBytes():
    """Working set of this process, or 0 where it cannot be read.

    ctypes/psapi on Windows (the platform the districts run on); /proc
    elsewhere so the probe still works if a district is ever run on Linux.
    """
    if sys.platform == 'win32':
        try:
            import ctypes
            import ctypes.wintypes as wt

            class _Counters(ctypes.Structure):
                _fields_ = [('cb', wt.DWORD),
                            ('PageFaultCount', wt.DWORD),
                            ('PeakWorkingSetSize', ctypes.c_size_t),
                            ('WorkingSetSize', ctypes.c_size_t),
                            ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                            ('QuotaPagedPoolUsage', ctypes.c_size_t),
                            ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                            ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                            ('PagefileUsage', ctypes.c_size_t),
                            ('PeakPagefileUsage', ctypes.c_size_t)]

            counters = _Counters()
            counters.cb = ctypes.sizeof(counters)
            getInfo = ctypes.windll.psapi.GetProcessMemoryInfo
            getInfo.argtypes = [wt.HANDLE, ctypes.POINTER(_Counters), wt.DWORD]
            getInfo.restype = wt.BOOL
            getPid = ctypes.windll.kernel32.GetCurrentProcess
            getPid.restype = wt.HANDLE
            if getInfo(getPid(), ctypes.byref(counters), counters.cb):
                return counters.WorkingSetSize
        except Exception:
            pass
        return 0
    try:
        with open('/proc/self/statm') as handle:
            return int(handle.read().split()[1]) * os.sysconf('SC_PAGE_SIZE')
    except Exception:
        return 0


def _mb(value):
    return value / (1024.0 * 1024.0)


def _modelPoolSize():
    """ModelPool exposes no count, but it will describe itself to a stream."""
    try:
        stream = StringStream()
        ModelPool.write(stream)
        text = stream.getData().decode('utf-8', 'replace')
        for line in text.splitlines():
            if 'total number of models:' in line:
                return int(line.split(':')[1].strip().split()[0])
    except Exception:
        pass
    return -1


def _texturePoolSize():
    """(texture count, estimated texture RAM).

    The RAM figure is the check on ``textures-header-only``: with it working
    the districts hold thousands of textures for a few MB, because only the
    headers are resident.  A large number here means the AI is paying for
    pixel data it will never draw.
    """
    try:
        textures = TexturePool.findAllTextures()
        total = 0
        for i in range(textures.getNumTextures()):
            try:
                total += textures.getTexture(i).estimateTextureMemory()
            except Exception:
                pass
        return textures.getNumTextures(), total
    except Exception:
        return -1, 0


def _delta(value):
    return '%+.1f' % value if value else '  0.0'


class AIMemoryProbe:
    notify = DirectNotifyGlobal.directNotify.newCategory('AIMemoryProbe')

    TASK_NAME = 'aiMemoryProbe'

    def __init__(self, air):
        self.air = air
        self.handle = None
        self.startRss = 0
        self.lastRss = 0
        self.lastTypes = {}
        self.lastClasses = {}
        self.sample = 0
        self.startTime = time.time()
        self.interval = ConfigVariableDouble('memory-probe-interval', 120.0).value
        # A full gc pass before sampling keeps cycle garbage from being counted
        # as a leak.  It costs a pause, which is exactly why the probe is
        # opt-in rather than always on.
        self.collectFirst = ConfigVariableBool('memory-probe-collect', True).value
        self.__open()

    def __open(self):
        try:
            if not os.path.exists(LOG_FOLDER):
                os.makedirs(LOG_FOLDER)
            name = getattr(self.air, 'districtName', '') or 'district'
            safe = ''.join(c if c.isalnum() or c in '._-' else '_' for c in name)
            path = os.path.join(LOG_FOLDER, '%s.log' % safe)
            self.handle = open(path, 'a', encoding='utf-8')
            self.notify.info('Memory probe logging to %s (every %.0fs).'
                             % (path, self.interval))
        except Exception as e:
            self.handle = None
            self.notify.warning('Could not open memory probe log: %s' % e)

    def start(self):
        taskMgr.remove(self.TASK_NAME)
        taskMgr.doMethodLater(self.interval, self.__sample, self.TASK_NAME)

    def stop(self):
        taskMgr.remove(self.TASK_NAME)
        if self.handle:
            try:
                self.handle.close()
            except Exception:
                pass
            self.handle = None

    def __write(self, line):
        if not self.handle:
            return
        try:
            self.handle.write(line + '\n')
            self.handle.flush()
        except Exception:
            pass

    def __typeHistogram(self):
        counts = {}
        for obj in gc.get_objects():
            try:
                name = type(obj).__name__
            except Exception:
                continue
            counts[name] = counts.get(name, 0) + 1
        return counts

    def __doIdHistogram(self):
        counts = {}
        doId2do = getattr(self.air, 'doId2do', None)
        if not doId2do:
            return counts
        for obj in list(doId2do.values()):
            try:
                name = obj.__class__.__name__
            except Exception:
                continue
            counts[name] = counts.get(name, 0) + 1
        return counts

    def __report(self, title, counts, previous, minimum, limit):
        """Rank by growth first, then size: a leak is a delta, not a total."""
        rows = []
        for name, count in counts.items():
            was = previous.get(name, 0)
            if count < minimum and (count - was) < minimum:
                continue
            rows.append((count - was, count, name))
        if not rows:
            return
        rows.sort(key=lambda row: (-abs(row[0]), -row[1]))
        self.__write('  %s' % title)
        for growth, count, name in rows[:limit]:
            self.__write('      %-42s %8d  %+7d' % (name[:42], count, growth))

    def __sample(self, task):
        try:
            self.__doSample()
        except Exception as e:
            # A diagnostic must never be the reason a district dies.
            self.notify.warning('Memory probe sample failed: %s' % e)
        return Task.again

    def __doSample(self):
        if self.collectFirst:
            gc.collect()
        rss = _rssBytes()
        self.sample += 1
        if not self.startRss:
            # Baseline the clock here, not at construction: the rate below is
            # measured against startRss, so both must start at the same sample
            # or the first few readings understate the trend.
            self.startRss = rss
            self.lastRss = rss
            self.startTime = time.time()
        elapsed = time.time() - self.startTime

        types = self.__typeHistogram()
        classes = self.__doIdHistogram()

        self.__write('')
        self.__write('=' * 78)
        self.__write('sample %d  |  uptime %.1f min  |  %s'
                     % (self.sample, elapsed / 60.0,
                        time.strftime('%Y-%m-%d %H:%M:%S')))
        self.__write('  RSS %8.1f MB   since last %s MB   since start %s MB'
                     % (_mb(rss), _delta(_mb(rss - self.lastRss)),
                        _delta(_mb(rss - self.startRss))))
        if elapsed > 60:
            self.__write('  growth rate %.1f MB/hour'
                         % (_mb(rss - self.startRss) / (elapsed / 3600.0)))

        texCount, texBytes = _texturePoolSize()
        self.__write('  python objects %d   tasks %d'
                     % (len(gc.get_objects()),
                        len(taskMgr.getTasks()) + len(taskMgr.getDoLaters())))
        self.__write('  model pool %d   texture pool %d (%.1f MB of pixels)'
                     % (_modelPoolSize(), texCount, _mb(texBytes)))

        bots = getattr(self.air, 'botManager', None)
        if bots is not None:
            worlds = getattr(bots, 'collisionWorlds', {})
            brains = getattr(bots, 'activeBots', {})
            geomNodes = 0
            for world in worlds.values():
                geom = getattr(world, 'geom', None)
                if geom is not None and not geom.isEmpty():
                    geomNodes += geom.findAllMatches('**').getNumPaths()
            self.__write('  bots %d   collision worlds %d   world nodes %d'
                         % (len(brains), len(worlds), geomNodes))

        self.__write('  distributed objects %d'
                     % len(getattr(self.air, 'doId2do', {})))

        self.__report('python types (count, growth):', types, self.lastTypes,
                      MIN_TYPE_COUNT, TOP_TYPES)
        self.__report('distributed objects (count, growth):', classes,
                      self.lastClasses, 1, TOP_CLASSES)

        self.lastRss = rss
        self.lastTypes = types
        self.lastClasses = classes


def startMemoryProbe(air):
    """Start the probe if ``want-memory-probe`` is set; else do nothing."""
    if not ConfigVariableBool('want-memory-probe', False).value:
        return None
    probe = AIMemoryProbe(air)
    probe.start()
    return probe
