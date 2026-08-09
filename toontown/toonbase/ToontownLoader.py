from panda3d.core import *
from panda3d.toontown import *
from direct.directnotify.DirectNotifyGlobal import *
from direct.showbase import Loader
from direct.task import Task
from toontown.toontowngui import ToontownLoadingScreen
from toontown.toonbase import FullDetailLOD

class ToontownLoader(Loader.Loader):
    TickPeriod = 0.2

    def __init__(self, base):
        Loader.Loader.__init__(self, base)
        self.inBulkBlock = None
        self.blockName = None
        self.loadingScreen = ToontownLoadingScreen.ToontownLoadingScreen()
        self.deferredBulkLoadName = None
        self.deferredBulkLoadTaskName = 'finishDeferredBulkLoad'
        return

    def destroy(self):
        self.loadingScreen.destroy()
        del self.loadingScreen
        Loader.Loader.destroy(self)

    def beginBulkLoad(self, name, label, range, gui, tipCategory):
        self._loadStartT = globalClock.getRealTime()
        Loader.Loader.notify.info("starting bulk load of block '%s'" % name)
        if self.inBulkBlock:
            Loader.Loader.notify.warning("Tried to start a block ('%s'), but am already in a block ('%s')" % (name, self.blockName))
            return None
        self.inBulkBlock = 1
        self._lastTickT = globalClock.getRealTime()
        self.blockName = name
        self.loadingScreen.begin(range, label, gui, tipCategory)
        return None

    def endBulkLoad(self, name):
        if not self.inBulkBlock:
            Loader.Loader.notify.warning("Tried to end a block ('%s'), but not in one" % name)
            return None
        if name != self.blockName:
            Loader.Loader.notify.warning("Tried to end a block ('%s'), other then the current one ('%s')" % (name, self.blockName))
            return None
        if self.deferredBulkLoadName == name:
            self.deferredBulkLoadName = None
        taskMgr.remove(self.deferredBulkLoadTaskName)
        self.inBulkBlock = None
        expectedCount, loadedCount = self.loadingScreen.end()
        now = globalClock.getRealTime()
        Loader.Loader.notify.info("At end of block '%s', expected %s, loaded %s, duration=%s" % (self.blockName,
         expectedCount,
         loadedCount,
         now - self._loadStartT))
        return

    def deferBulkLoadEnd(self, name):
        """Keep the loading screen alive until the destination place reveals.

        Quiet-zone loads can finish their assets before the local avatar has been
        moved into the new place. Ending the bulk load at that point exposes
        Panda's gray clear frame with only the toon shadow/name visible.
        """
        if not self.inBulkBlock:
            Loader.Loader.notify.warning("Tried to defer ending block ('%s'), but not in one" % name)
            return None
        if name != self.blockName:
            Loader.Loader.notify.warning("Tried to defer ending block ('%s'), other then the current one ('%s')" % (name, self.blockName))
            return None
        self.deferredBulkLoadName = name
        return None

    def finishDeferredBulkLoad(self, name = None, delay = 0.05):
        pendingName = self.deferredBulkLoadName
        if not pendingName:
            return False
        if name is not None and name != pendingName:
            return False

        taskMgr.remove(self.deferredBulkLoadTaskName)

        def finishTask(task, self = self, pendingName = pendingName):
            if self.deferredBulkLoadName == pendingName:
                self.endBulkLoad(pendingName)
            return Task.done

        if delay and delay > 0:
            taskMgr.doMethodLater(delay, finishTask, self.deferredBulkLoadTaskName)
        else:
            finishTask(None)
        return True

    def abortBulkLoad(self):
        if self.inBulkBlock:
            Loader.Loader.notify.info("Aborting block ('%s')" % self.blockName)
            taskMgr.remove(self.deferredBulkLoadTaskName)
            self.deferredBulkLoadName = None
            self.inBulkBlock = None
            self.loadingScreen.abort()
        return

    def tick(self):
        if self.inBulkBlock:
            now = globalClock.getRealTime()
            if now - self._lastTickT > self.TickPeriod:
                self._lastTickT += self.TickPeriod
                self.loadingScreen.tick()
                try:
                    base.cr.considerHeartbeat()
                except:
                    pass

    def loadModel(self, *args, **kw):
        ret = Loader.Loader.loadModel(self, *args, **kw)
        FullDetailLOD.forceHighestDetail(ret)
        self.tick()
        return ret

    def loadFont(self, *args, **kw):
        ret = Loader.Loader.loadFont(self, *args, **kw)
        self.tick()
        return ret

    def loadTexture(self, texturePath, alphaPath = None, okMissing = False):
        ret = Loader.Loader.loadTexture(self, texturePath, alphaPath, okMissing=okMissing)
        self.tick()
        if alphaPath:
            self.tick()
        return ret

    def loadSfx(self, soundPath):
        ret = Loader.Loader.loadSfx(self, soundPath)
        self.tick()
        return ret

    def loadMusic(self, soundPath):
        ret = Loader.Loader.loadMusic(self, soundPath)
        self.tick()
        return ret

    def loadDNAFileAI(self, dnaStore, dnaFile):
        ret = loadDNAFileAI(dnaStore, dnaFile, CSDefault)
        self.tick()
        return ret

    def loadDNAFile(self, dnaStore, dnaFile):
        ret = loadDNAFile(dnaStore, dnaFile, CSDefault, 0)
        self.tick()
        return ret
