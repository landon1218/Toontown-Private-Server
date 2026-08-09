from direct.gui.DirectGui import *
from direct.directnotify.DirectNotifyGlobal import directNotify
from direct.showbase.MessengerGlobal import messenger
from direct.task.Task import Task
from panda3d.core import *
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import TTLocalizer
import random

class ToontownLoadingScreen:
    notify = directNotify.newCategory('ToontownLoadingScreen')
    MinimumLoadTime = 2.0
    MaximumLoadTime = 3.0
    StartupMinimumLoadTime = 3.8
    StartupMaximumLoadTime = 4.6
    StartupLogoRiseTime = 1.0
    StartupBarRevealTime = 1.25
    StartupLogoStartZ = -1.3
    StartupLogoEndZ = 0.42
    RunnerStartX = -1.04
    RunnerEndX = 1.04
    RunnerZ = -0.84
    RunnerHeight = 0.24
    CogRunnerHeight = 0.3

    def __init__(self):
        self.__expectedCount = 0
        self.__count = 0
        self.__loadComplete = False
        self.__completionFrameShown = False
        self.__showing = False
        self.__cogTheme = False
        self.__startupMode = False
        self.__runner = None
        self.__creatingRunner = False
        self.__runnerFailed = False
        self.__audioHeld = False
        self.__worldAvatarHidden = None
        self.__startTime = 0.0
        self.__minimumDuration = self.MinimumLoadTime
        self.__progressTaskName = 'ToontownLoadingScreen-progress-%s' % id(self)
        self.__audioReleaseTaskName = 'ToontownLoadingScreen-audioRelease-%s' % id(self)
        self.__finishedEvent = 'ToontownLoadingScreen-finished-%s' % id(self)
        self.__startupGagTemplates = []
        self.__startupGags = []
        self.__nextStartupGagProgress = 0.08
        self.root = NodePath('ToontownLoadingScreen')
        self.gui = loader.loadModel('phase_3/models/gui/progress-background')
        self.gui.reparentTo(self.root)
        self.cogGui = self.gui.copyTo(self.root)
        cogBackground = self.cogGui.find('**/bg')
        cogBackground.setTextureOff(1)
        cogBackground.setColor(0.11, 0.115, 0.12, 1)
        self.cogGui.find('**/logo').hide()
        self.cogGui.hide()
        self.cogLogo = DirectFrame(parent=self.root, relief=None, image='phase_3/maps/GameLogo_Toontown_CogVersion.png', image_scale=(0.54, 1, 0.36), pos=(0, 0, 0.69))
        self.cogLogo.setTransparency(TransparencyAttrib.MAlpha)
        self.cogLogo.hide()
        self.banner = loader.loadModel('phase_3/models/gui/toon_council').find('**/scroll')
        self.banner.reparentTo(self.root)
        self.banner.setScale(0.4, 0.4, 0.4)
        self.banner.setZ(0.11)
        self.tip = DirectLabel(guiId='ToontownLoadingScreenTip', parent=self.banner, relief=None, text='', text_scale=TTLocalizer.TLStip, textMayChange=1, pos=(-1.2, 0.0, 0.1), text_fg=(0.4, 0.3, 0.2, 1), text_wordwrap=13, text_align=TextNode.ALeft)
        self.title = DirectLabel(guiId='ToontownLoadingScreenTitle', parent=self.root, relief=None, pos=(-1.06, 0, -0.5), text='', textMayChange=1, text_scale=0.08, text_fg=(0, 0, 0.5, 1), text_align=TextNode.ALeft)
        self.waitBar = DirectWaitBar(guiId='ToontownLoadingScreenWaitBar', parent=self.root, frameSize=(-1.06,
         1.06,
         -0.03,
         0.03), pos=(0, 0, -0.88), text='')
        self.__toonBarColor = self.waitBar['barColor']
        self.__toonFrameColor = self.waitBar['frameColor']
        self.startupLogo = DirectFrame(parent=self.root, relief=None,
                                       image='phase_3/maps/toontown-logo.png',
                                       image_scale=(0.82, 1, 0.31),
                                       pos=(-0.18, 0, self.StartupLogoStartZ))
        self.startupLogo.setTransparency(TransparencyAttrib.MAlpha)
        self.startupLogo.hide()
        self.startupVersion = DirectLabel(parent=self.root, relief=None, text='',
                                          text_scale=0.055,
                                          text_fg=(1, 0.95, 0.25, 1),
                                          text_shadow=(0.1, 0.05, 0, 1),
                                          text_align=TextNode.ALeft,
                                          pos=(0.7, 0, self.StartupLogoEndZ - 0.03))
        self.startupVersion.hide()
        self.startupLoadingText = DirectLabel(parent=self.root, relief=None,
                                              text=TTLocalizer.LoaderLabel,
                                              text_scale=0.065,
                                              text_fg=(0.1, 0.2, 0.55, 1),
                                              pos=(0, 0, -0.69))
        self.startupLoadingText.hide()
        self.root.reparentTo(hidden)
        return

    def destroy(self):
        try:
            taskMgr.remove(self.__progressTaskName)
            taskMgr.remove(self.__audioReleaseTaskName)
        except:
            pass
        self.__releaseAudio()
        self.__restoreWorldAvatar()
        self.__destroyRunner()
        self.__clearStartupGags()
        self.__releaseStartupGagTemplates()
        self.tip.destroy()
        self.cogLogo.destroy()
        self.title.destroy()
        self.waitBar.destroy()
        self.startupLogo.destroy()
        self.startupVersion.destroy()
        self.startupLoadingText.destroy()
        self.banner.removeNode()
        self.gui.removeNode()
        self.cogGui.removeNode()
        self.root.removeNode()

    def getTip(self, tipCategory):
        return TTLocalizer.TipTitle + '\n' + random.choice(TTLocalizer.TipDict.get(tipCategory))

    def getFinishedEvent(self):
        return self.__finishedEvent

    def isShowing(self):
        return self.__showing

    def setStartupMode(self, serverVersion):
        """Use the animated presentation for the client's initial bulk load."""
        self.__startupMode = True
        self.startupVersion['text'] = 'Version %s' % serverVersion
        self.__releaseStartupGagTemplates()
        gagModels = ('phase_3.5/models/props/squirting-flower',
         'phase_3.5/models/props/tart',
         'phase_4/models/props/anvil-mod',
         'phase_5/models/props/banana-peel-mod',
         'phase_5/models/props/bikehorn',
         'phase_5/models/props/cream-pie-slice',
         'phase_5/models/props/lipstick',
         'phase_5/models/props/megaphone')
        for modelName in gagModels:
            try:
                self.__startupGagTemplates.append(loader.loadModel(modelName))
            except Exception as exception:
                self.notify.warning('Unable to load startup gag %s: %s' % (modelName, exception))

    def __releaseStartupGagTemplates(self):
        for model in self.__startupGagTemplates:
            model.removeNode()
        self.__startupGagTemplates = []

    def __clearStartupGags(self):
        for gagInfo in self.__startupGags:
            gagInfo['model'].removeNode()
        self.__startupGags = []

    def __spawnStartupGag(self, progress, now):
        if not self.__startupGagTemplates:
            return
        gag = random.choice(self.__startupGagTemplates).copyTo(self.root)
        bounds = gag.getTightBounds()
        size = 1.0
        if bounds:
            extent = bounds[1] - bounds[0]
            size = max(extent[0], extent[2], 0.01)
        gag.setScale(0.15 / size)
        startX = -1.0 + 2.0 * progress
        gag.setPos(startX, 10, -0.6)
        gag.setHpr(random.uniform(0, 360), random.uniform(-20, 20), random.uniform(-25, 25))
        gag.setLightOff(1)
        gag.setTransparency(TransparencyAttrib.MAlpha)
        gag.setDepthTest(0, 1)
        gag.setDepthWrite(0, 1)
        gag.setBin('gui-popup', 1, 1)
        self.__startupGags.append({'model': gag,
         'startTime': now,
         'duration': random.uniform(0.8, 1.15),
         'startX': startX,
         'velocityX': random.uniform(-0.35, 0.35),
         'height': random.uniform(0.55, 0.8),
         'spin': random.uniform(-260, 260)})

    def __updateStartupPresentation(self, progress):
        now = globalClock.getRealTime()
        elapsed = max(0.0, now - self.__startTime)
        rise = min(elapsed / self.StartupLogoRiseTime, 1.0)
        rise = rise * rise * (3.0 - 2.0 * rise)
        logoZ = self.StartupLogoStartZ + (self.StartupLogoEndZ - self.StartupLogoStartZ) * rise
        self.startupLogo.setZ(logoZ)

        versionAlpha = min(max((elapsed - 0.78) / 0.35, 0.0), 1.0)
        self.startupVersion.setColorScale(1, 1, 1, versionAlpha)
        if elapsed >= self.StartupBarRevealTime:
            self.waitBar.show()
            self.startupLoadingText.show()
            if progress >= self.__nextStartupGagProgress:
                self.__spawnStartupGag(progress, now)
                self.__nextStartupGagProgress = progress + random.uniform(0.07, 0.13)
        else:
            self.waitBar.hide()
            self.startupLoadingText.hide()

        liveGags = []
        for gagInfo in self.__startupGags:
            gagTime = (now - gagInfo['startTime']) / gagInfo['duration']
            if gagTime >= 1.0:
                gagInfo['model'].removeNode()
                continue
            gag = gagInfo['model']
            gag.setX(gagInfo['startX'] + gagInfo['velocityX'] * gagTime)
            gag.setZ(-0.6 + gagInfo['height'] * (2.4 * gagTime - 1.4 * gagTime * gagTime))
            gag.setR(gagInfo['spin'] * gagTime)
            if gagTime > 0.72:
                gag.setColorScale(1, 1, 1, (1.0 - gagTime) / 0.28)
            liveGags.append(gagInfo)
        self.__startupGags = liveGags

    def __isCogFacility(self, tipCategory):
        if tipCategory == TTLocalizer.TIP_COGHQ:
            return True
        try:
            place = base.cr.playGame.getPlace()
        except:
            place = None
        if not place:
            return False
        placeName = ('%s.%s' % (place.__class__.__module__, place.__class__.__name__)).lower()
        facilityMarkers = ('coghq', 'factory', 'mint', 'lawoffice', 'countryclub', 'suitinterior', 'cogdo')
        for marker in facilityMarkers:
            if marker in placeName:
                return True
        return False

    def __setTheme(self, tipCategory):
        if self.__startupMode:
            self.__cogTheme = False
            self.cogGui.hide()
            self.cogLogo.hide()
            self.gui.show()
            self.gui.find('**/logo').hide()
            self.gui.find('**/bar_shadow').hide()
            self.banner.hide()
            self.title.hide()
            self.waitBar.setPos(0, 0, -0.6)
            self.waitBar['barColor'] = (0.2, 0.75, 0.25, 1)
            self.waitBar['frameColor'] = (0.08, 0.2, 0.5, 1)
            self.startupLogo.setZ(self.StartupLogoStartZ)
            self.startupLogo.show()
            self.startupVersion.setColorScale(1, 1, 1, 0)
            self.startupVersion.show()
            self.startupLoadingText.hide()
            self.waitBar.hide()
            return

        self.__cogTheme = self.__isCogFacility(tipCategory)
        self.gui.find('**/logo').show()
        self.gui.find('**/bar_shadow').show()
        self.startupLogo.hide()
        self.startupVersion.hide()
        self.startupLoadingText.hide()
        self.waitBar.setPos(0, 0, -0.88)
        self.waitBar.show()
        self.title.show()
        tipText = self.getTip(tipCategory)
        self.tip['text'] = tipText
        if self.__cogTheme:
            self.gui.hide()
            self.cogGui.show()
            self.cogLogo.show()
            self.banner.show()
            self.title['text_fg'] = (0.94, 0.94, 0.96, 1)
            self.waitBar['barColor'] = (0.93, 0.72, 0.16, 1)
            self.waitBar['frameColor'] = (0.06, 0.07, 0.09, 1)
        else:
            self.cogGui.hide()
            self.cogLogo.hide()
            self.gui.show()
            self.banner.show()
            self.title['text_fg'] = (0, 0, 0.5, 1)
            self.waitBar['barColor'] = self.__toonBarColor
            self.waitBar['frameColor'] = self.__toonFrameColor

    def __destroyRunner(self):
        runner = self.__runner
        self.__runner = None
        if not runner:
            return
        try:
            runner.stop()
        except:
            pass
        try:
            runner.delete()
        except:
            runner.removeNode()

    def __holdAudio(self):
        if self.__audioHeld:
            return
        try:
            if not base.AppHasAudioFocus:
                return
            base.SetAllSfxEnables(0)
            if base.musicManagerIsValid:
                base.musicManager.setActive(0)
            self.__audioHeld = True
        except:
            self.__audioHeld = False

    def __releaseAudio(self):
        if not self.__audioHeld:
            return
        self.__audioHeld = False
        try:
            if not base.AppHasAudioFocus:
                return
            base.SetAllSfxEnables(base.sfxActive)
            if base.musicManagerIsValid:
                base.musicManager.setActive(base.musicActive)
        except:
            pass

    def __releaseAudioTask(self, task):
        self.__releaseAudio()
        return Task.done

    def __hideWorldAvatar(self):
        self.__restoreWorldAvatar()
        try:
            avatar = base.localAvatar
        except:
            avatar = None
        if not avatar:
            return
        try:
            if avatar.isEmpty() or avatar.isHidden():
                return
            avatar.hide()
            self.__worldAvatarHidden = avatar
        except:
            self.__worldAvatarHidden = None

    def __restoreWorldAvatar(self):
        avatar = self.__worldAvatarHidden
        self.__worldAvatarHidden = None
        if not avatar:
            return
        try:
            if not avatar.isEmpty():
                avatar.show()
        except:
            pass

    def __makeToonRunner(self):
        try:
            avatar = base.localAvatar
        except:
            avatar = None
        if not avatar or not hasattr(avatar, 'getStyle'):
            return None
        from toontown.toon import Toon
        toon = Toon.Toon()
        toon.setDNA(avatar.getStyle())
        for getterName, setterName in (('getHat', 'setHat'),
         ('getGlasses', 'setGlasses'),
         ('getBackpack', 'setBackpack'),
         ('getShoes', 'setShoes')):
            if hasattr(avatar, getterName) and hasattr(toon, setterName):
                try:
                    getattr(toon, setterName)(*getattr(avatar, getterName)())
                except:
                    self.notify.warning('Unable to copy %s to loading-screen Toon' % getterName)
        toon.loop('run')
        return toon

    def __makeCogRunner(self):
        from toontown.suit import Suit, SuitDNA
        dna = SuitDNA.SuitDNA()
        dna.newSuit(random.choice(SuitDNA.suitHeadTypes))
        cog = Suit.Suit()
        cog.setDNA(dna)
        cog.loop('walk')
        return cog

    def __ensureRunner(self):
        if self.__startupMode or self.__runner or self.__creatingRunner or self.__runnerFailed or not self.__showing:
            return
        self.__creatingRunner = True
        runner = None
        try:
            if self.__cogTheme:
                runner = self.__makeCogRunner()
            else:
                runner = self.__makeToonRunner()
            if not runner:
                return
            runner.reparentTo(self.root)
            # Toons expose numeric LODs; Cogs use a single "lodRoot" and
            # Actor.useLOD(500) would fail before the Cog could be displayed.
            if not self.__cogTheme and hasattr(runner, 'useLOD'):
                runner.useLOD(500)
            runner.show()
            runner.setH(-90)
            height = runner.getHeight()
            if not height:
                height = 1.0
            runnerHeight = self.CogRunnerHeight if self.__cogTheme else self.RunnerHeight
            runner.setScale(runnerHeight / height)
            # Keep character geometry in front of the 2-D camera, matching
            # the placement used by the game's other animated Toon previews.
            runner.setPos(self.RunnerStartX, 10, self.RunnerZ)
            runner.setLightOff(1)
            runner.setDepthTest(0, 1)
            runner.setDepthWrite(0, 1)
            # The loading background is in Panda's late "unsorted" GUI bin.
            # Use the popup bin so the runner is not painted over by it.
            runner.setBin('gui-popup', 0, 1)
            if hasattr(runner, 'nametag3d'):
                runner.nametag3d.hide()
            if hasattr(runner, 'dropShadow'):
                runner.dropShadow.hide()
            self.__runner = runner
        except Exception as exception:
            if runner:
                try:
                    runner.delete()
                except:
                    runner.removeNode()
            self.__runnerFailed = True
            self.notify.warning('Unable to create loading-screen runner: %s' % exception)
        finally:
            self.__creatingRunner = False

    def __getProgress(self):
        elapsed = max(0.0, globalClock.getRealTime() - self.__startTime)
        if self.__startupMode:
            elapsed = max(0.0, elapsed - self.StartupBarRevealTime)
            duration = max(0.1, self.__minimumDuration - self.StartupBarRevealTime)
            progress = elapsed / duration
        else:
            progress = elapsed / self.__minimumDuration
        if not self.__loadComplete:
            progress = min(progress, 0.95)
        return min(progress, 1.0)

    def __updateProgress(self, renderFrame = False):
        progress = self.__getProgress()
        value = progress * 100.0
        if renderFrame:
            self.waitBar.update(value)
        else:
            self.waitBar['value'] = value
        if self.__startupMode:
            self.__updateStartupPresentation(progress)
        elif self.__runner:
            x = self.RunnerStartX + (self.RunnerEndX - self.RunnerStartX) * progress
            self.__runner.setX(x)
        return progress

    def __finishPresentation(self):
        self.__showing = False
        self.__completionFrameShown = False
        self.waitBar['value'] = 100
        self.__destroyRunner()
        self.__clearStartupGags()
        if self.__startupMode:
            self.startupLogo.hide()
            self.startupVersion.hide()
            self.startupLoadingText.hide()
            self.__releaseStartupGagTemplates()
            self.__startupMode = False
        self.waitBar.reparentTo(self.root)
        self.title.reparentTo(self.root)
        self.root.reparentTo(hidden)
        self.__restoreWorldAvatar()
        if self.__audioHeld:
            # The main renderer runs at task sort 50. Restore destination
            # audio immediately afterward so sound never leads the visual.
            taskMgr.remove(self.__audioReleaseTaskName)
            taskMgr.add(self.__releaseAudioTask, self.__audioReleaseTaskName, sort=51)
        messenger.send(self.__finishedEvent)

    def __progressTask(self, task):
        self.__ensureRunner()
        progress = self.__updateProgress()
        if self.__loadComplete and progress >= 1.0:
            if not self.__completionFrameShown:
                # Present one complete frame with the runner at the end of the
                # full bar before revealing the destination scene.
                self.__completionFrameShown = True
                return Task.cont
            self.__finishPresentation()
            return Task.done
        return Task.cont

    def begin(self, range, label, gui, tipCategory):
        taskMgr.remove(self.__progressTaskName)
        taskMgr.remove(self.__audioReleaseTaskName)
        self.__restoreWorldAvatar()
        if not gui:
            self.__releaseAudio()
        self.__destroyRunner()
        self.__loadComplete = False
        self.__completionFrameShown = False
        self.__showing = bool(gui)
        self.__runnerFailed = False
        self.__startTime = globalClock.getRealTime()
        if self.__startupMode:
            self.__minimumDuration = random.uniform(self.StartupMinimumLoadTime, self.StartupMaximumLoadTime)
        else:
            self.__minimumDuration = random.uniform(self.MinimumLoadTime, self.MaximumLoadTime)
        self.__clearStartupGags()
        self.__nextStartupGagProgress = 0.08
        self.waitBar['range'] = 100
        self.title['text'] = label
        self.__count = 0
        self.__expectedCount = range
        self.__setTheme(tipCategory)
        if gui:
            self.__holdAudio()
            self.waitBar.reparentTo(self.root)
            self.title.reparentTo(self.root)
            self.root.reparentTo(aspect2dp, DGG.NO_FADE_SORT_INDEX)
            self.__ensureRunner()
            self.__hideWorldAvatar()
            taskMgr.add(self.__progressTask, self.__progressTaskName)
        else:
            self.waitBar.reparentTo(aspect2dp, DGG.NO_FADE_SORT_INDEX)
            self.title.reparentTo(aspect2dp, DGG.NO_FADE_SORT_INDEX)
            self.root.reparentTo(hidden)
        self.waitBar.update(0)
        if self.__startupMode:
            self.__updateStartupPresentation(0.0)

    def end(self):
        self.__loadComplete = True
        if self.__showing:
            self.__updateProgress()
        else:
            self.waitBar.finish()
            self.__finishPresentation()
        return (self.__expectedCount, self.__count)

    def abort(self):
        taskMgr.remove(self.__progressTaskName)
        self.__loadComplete = True
        self.__finishPresentation()

    def tick(self):
        self.__count = self.__count + 1
        self.__updateProgress(renderFrame=True)
