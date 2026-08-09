from otp.otpbase import OTPBase
from otp.otpbase import OTPLauncherGlobals
from otp.otpbase import OTPGlobals
from otp.settings.Settings import Settings
from direct.showbase.PythonUtil import *
from . import ToontownGlobals
from . import KeybindManager
from . import AudioSettings
from direct.directnotify import DirectNotifyGlobal
from . import ToontownLoader
from . import FullDetailLOD
from . import HangWatchdog
from direct.gui import DirectGuiGlobals
from direct.gui.DirectGui import *
from panda3d.core import *
from panda3d.otp import *
import sys
import os
import math
import time
from toontown.toonbase import ToontownAccess
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import PandaSoundFix
from toontown.launcher import ToontownDownloadWatcher

# Sounds attached to a node that gets removed mid-interval (cog death tracks are
# the usual culprit) otherwise assert their way out of the interval loop and
# disconnect the client. Install before any sound can play.
PandaSoundFix.applyPatch()


def primaryScreenSize():
    """The primary monitor's size in pixels, or ``(0, 0)`` if it cannot be read.

    Asked of Windows directly rather than of ``base.pipe``, because this is
    needed to decide the window's properties *before* the window -- and
    therefore the pipe -- exists.  ``SM_CXSCREEN``/``SM_CYSCREEN`` are the
    primary monitor specifically, not the virtual desktop spanning every
    monitor, which is the whole point here.
    """
    if os.name != 'nt':
        return 0, 0
    try:
        import ctypes
        user32 = ctypes.windll.user32
        return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
    except (AttributeError, OSError, ValueError):
        return 0, 0


def fitWindowToPrimaryMonitor(res, fullscreen):
    """``(res, prcLines)`` placing the startup window on the primary monitor.

    A decorated window whose *client area* is the size of the screen does not
    fit on that screen -- the title bar and borders push it over the edge, and
    on a multi-monitor desktop "over the edge" means onto the next monitor.
    That is what made the game open sprawled across both screens and then snap
    back once something else re-applied the window properties.

    ``DisplayOptions.set`` already handles this for changes made in the
    Shticker Book; startup went straight from the saved resolution to
    ``win-size`` with nothing in between, so the very first window was the one
    window that never got it right.

    The fix is the same one: at exactly-screen-size or larger, go borderless at
    the origin, which is what a player means by fullscreen anyway. Anything
    larger than the monitor is clamped, so a resolution saved on a bigger
    display cannot strand the window off-screen either.
    """
    width, height = int(res[0]), int(res[1])
    screenWidth, screenHeight = primaryScreenSize()
    lines = []
    if screenWidth and screenHeight:
        if width > screenWidth or height > screenHeight:
            width, height = min(width, screenWidth), min(height, screenHeight)
        if not fullscreen and width >= screenWidth and height >= screenHeight:
            lines.append('undecorated #t')
            # Pin it to the primary monitor. Without an origin Windows is free
            # to place a borderless screen-sized window wherever it likes.
            lines.append('win-origin 0 0')
    return (width, height), lines


class ToonBase(OTPBase.OTPBase):
    notify = DirectNotifyGlobal.directNotify.newCategory('ToonBase')

    def __init__(self):
        self.settings = Settings()
        if not ConfigVariableInt('ignore-user-options', 0).value:
            self.settings.readSettings()
            KeybindManager.loadFromSettings(self.settings)
            mode = not self.settings.getSetting('windowed-mode', True)
            music = self.settings.getSetting('music', True)
            sfx = self.settings.getSetting('sfx', True)
            toonChatSounds = self.settings.getSetting('toon-chat-sounds', True)
            res = self.settings.getSetting('resolution', (1920, 1080))
            if mode == None:
                mode = 0
            if res == None:
                res = (1920, 1080)

            # Migrate installs that already had an older resolution saved before the
            # 1080p display update. This runs once, then respects future player choices.
            graphicsSettingsVersion = self.settings.getSetting('graphics-settings-version', 0)
            if graphicsSettingsVersion < 2:
                mode = 0
                res = (1920, 1080)
                self.settings.updateSetting('windowed-mode', True)
                self.settings.updateSetting('resolution', res)
                self.settings.updateSetting('graphics-settings-version', 2)
                self.settings.writeSettings()
            res, windowLines = fitWindowToPrimaryMonitor(res, mode)
            loadPrcFileData('toonBase Settings Window Res', 'win-size %s %s' % (res[0], res[1]))
            loadPrcFileData('toonBase Settings Window FullScreen', 'fullscreen %s' % mode)
            for line in windowLines:
                loadPrcFileData('toonBase Settings Window Placement', line)
            loadPrcFileData('toonBase Settings Music Active', 'audio-music-active %s' % music)
            loadPrcFileData('toonBase Settings Sound Active', 'audio-sfx-active %s' % sfx)
            loadPrcFileData('toonBase Settings Toon Chat Sounds', 'toon-chat-sounds %s' % toonChatSounds)
            # Keep the default renderer lightweight. Players can still choose a different
            # resolution or fullscreen mode from the Shticker Book.
            loadPrcFileData('Toontown Smooth Graphics Defaults',
                            'framebuffer-multisample 0\n'
                            'multisamples 0\n'
                            'texture-anisotropic-degree 2')
        else:
            KeybindManager.applyToGlobals()
        # Uncap the swap interval so the in-game "Max Frame Rate" limiter is the
        # single authority on frame pacing. With vsync on, the driver pins us to
        # the monitor refresh (and can halve FPS on a single missed frame), which
        # would make the 75/120/244/Uncapped targets unreachable. Players who
        # prefer a tear-free image can set want-vsync #t in Configrc.
        wantVsync = ConfigVariableBool('want-vsync', False).value
        loadPrcFileData('toonBase FrameRate', 'sync-video %d' % (1 if wantVsync else 0))
        OTPBase.OTPBase.__init__(self)
        if not self.isMainWindowOpen():
            try:
                launcher.setPandaErrorCode(7)
            except:
                pass

            sys.exit(1)
        self.disableShowbaseMouse()
        base.debugRunningMultiplier /= OTPGlobals.ToonSpeedFactor
        self.toonChatSounds = ConfigVariableBool('toon-chat-sounds', 1).value
        self.placeBeforeObjects = ConfigVariableBool('place-before-objects', 0).value
        self.endlessQuietZone = False
        self.wantDynamicShadows = 0
        self.exitErrorCode = 0
        camera.setPosHpr(0, 0, 0, 0, 0, 0)
        self.camLens.setFov(ToontownGlobals.DefaultCameraFov)
        self.camLens.setNearFar(ToontownGlobals.DefaultCameraNear, ToontownGlobals.DefaultCameraFar)
        AudioSettings.applyAudioSettings(self.settings, self)
        self.setBackgroundColor(ToontownGlobals.DefaultBackgroundColor)
        tpm = TextPropertiesManager.getGlobalPtr()
        candidateActive = TextProperties()
        candidateActive.setTextColor(0, 0, 1, 1)
        tpm.setProperties('candidate_active', candidateActive)
        candidateInactive = TextProperties()
        candidateInactive.setTextColor(0.3, 0.3, 0.7, 1)
        tpm.setProperties('candidate_inactive', candidateInactive)
        self.transitions.IrisModelName = 'phase_3/models/misc/iris'
        self.transitions.FadeModelName = 'phase_3/models/misc/fade'
        self.exitFunc = self.userExit
        if 'launcher' in __builtins__ and launcher:
            launcher.setPandaErrorCode(11)
        globalClock.setMaxDt(0.2)
        if ConfigVariableBool('want-particles', 1).value == 1:
            self.notify.debug('Enabling particles')
            self.enableParticles()
            from toontown.effects import ParticleTransparencyFix
            ParticleTransparencyFix.install()
        self.accept(ToontownGlobals.ScreenshotHotkey, self.takeScreenShot)
        self.accept('panda3d-render-error', self.panda3dRenderError)
        oldLoader = self.loader
        self.loader = ToontownLoader.ToontownLoader(self)
        __builtins__['loader'] = self.loader
        oldLoader.destroy()
        FullDetailLOD.install(self)
        self.accept('PandaPaused', self.disableAllAudio)
        self.accept('PandaRestarted', self.enableAllAudio)
        self.friendMode = ConfigVariableBool('switchboard-friends', 0).value
        self.wantPets = ConfigVariableBool('want-pets', 1).value
        self.wantBingo = ConfigVariableBool('want-fish-bingo', 1).value
        self.wantKarts = ConfigVariableBool('want-karts', 1).value
        self.wantNewSpecies = ConfigVariableBool('want-new-species', 0).value
        self.inactivityTimeout = ConfigVariableDouble('inactivity-timeout', ToontownGlobals.KeyboardTimeout).value
        if self.inactivityTimeout:
            self.notify.debug('Enabling Panda timeout: %s' % self.inactivityTimeout)
            self.mouseWatcherNode.setInactivityTimeout(self.inactivityTimeout)
        self.randomMinigameAbort = ConfigVariableBool('random-minigame-abort', 0).value
        self.randomMinigameDisconnect = ConfigVariableBool('random-minigame-disconnect', 0).value
        self.randomMinigameNetworkPlugPull = ConfigVariableBool('random-minigame-netplugpull', 0).value
        self.autoPlayAgain = ConfigVariableBool('auto-play-again', 0).value
        self.skipMinigameReward = ConfigVariableBool('skip-minigame-reward', 0).value
        self.wantMinigameDifficulty = ConfigVariableBool('want-minigame-difficulty', 0).value
        self.minigameDifficulty = ConfigVariableDouble('minigame-difficulty', -1.0).value
        if self.minigameDifficulty == -1.0:
            del self.minigameDifficulty
        self.minigameSafezoneId = ConfigVariableInt('minigame-safezone-id', -1).value
        if self.minigameSafezoneId == -1:
            del self.minigameSafezoneId
        cogdoGameSafezoneId = ConfigVariableInt('cogdo-game-safezone-id', -1).value
        cogdoGameDifficulty = ConfigVariableDouble('cogdo-game-difficulty', -1).value
        if cogdoGameDifficulty != -1:
            self.cogdoGameDifficulty = cogdoGameDifficulty
        if cogdoGameSafezoneId != -1:
            self.cogdoGameSafezoneId = cogdoGameSafezoneId
        ToontownBattleGlobals.SkipMovie = ConfigVariableBool('skip-battle-movies', 0).value
        self.creditCardUpFront = ConfigVariableInt('credit-card-up-front', -1).value
        if self.creditCardUpFront == -1:
            del self.creditCardUpFront
        else:
            self.creditCardUpFront = self.creditCardUpFront != 0
        self.housingEnabled = ConfigVariableBool('want-housing', 1).value
        self.cannonsEnabled = ConfigVariableBool('estate-cannons', 0).value
        self.fireworksEnabled = ConfigVariableBool('estate-fireworks', 0).value
        self.dayNightEnabled = ConfigVariableBool('estate-day-night', 0).value
        self.cloudPlatformsEnabled = ConfigVariableBool('estate-clouds', 0).value
        self.greySpacing = ConfigVariableBool('allow-greyspacing', 0).value
        self.goonsEnabled = ConfigVariableBool('estate-goon', 0).value
        self.restrictTrialers = ConfigVariableBool('restrict-trialers', 1).value
        self.roamingTrialers = ConfigVariableBool('roaming-trialers', 1).value
        self.slowQuietZone = ConfigVariableBool('slow-quiet-zone', 0).value
        self.slowQuietZoneDelay = ConfigVariableDouble('slow-quiet-zone-delay', 5).value
        self.killInterestResponse = ConfigVariableBool('kill-interest-response', 0).value
        tpMgr = TextPropertiesManager.getGlobalPtr()
        WLDisplay = TextProperties()
        WLDisplay.setSlant(0.3)
        WLEnter = TextProperties()
        WLEnter.setTextColor(1.0, 0.0, 0.0, 1)
        tpMgr.setProperties('WLDisplay', WLDisplay)
        tpMgr.setProperties('WLEnter', WLEnter)
        del tpMgr
        CullBinManager.getGlobalPtr().addBin('gui-popup', CullBinManager.BTUnsorted, 60)
        CullBinManager.getGlobalPtr().addBin('shadow', CullBinManager.BTFixed, 15)
        CullBinManager.getGlobalPtr().addBin('ground', CullBinManager.BTFixed, 14)
        self.lastScreenShotTime = globalClock.getRealTime()
        self.accept('InputState-forward', self.__walking)
        self.canScreenShot = 1
        self.glitchCount = 0
        self.walking = 0
        self.oldX = max(1, base.win.getXSize())
        self.oldY = max(1, base.win.getYSize())
        self.aspectRatio = float(self.oldX) / self.oldY
        # Frame-rate limiter + optional on-screen FPS counter (top-right). Both
        # are player-configurable from the Shticker Book > Options page and are
        # persisted in useropt.json.
        #
        # Do not use ClockObject.MLimited with this OpenToontown Panda build.
        # MLimited enters ClockObject::wait_until(), which calls Panda's
        # Thread::sleep() every time a light scene outruns the selected cap. On
        # this Windows build the task-loop thread is not registered in Panda's
        # thread-local table, so that sleep path repeatedly asserts in
        # threadWin32Impl.cxx and makes the client stop responding. The avatar
        # chooser and Make-a-Toon room reproduce it consistently because they
        # are light enough to reach the 244 FPS cap.
        #
        # Keep the global clock in normal real-time mode and pace frames at the
        # end of the normal Panda task loop with Python's OS sleep instead. This
        # preserves real dt, the existing FPS presets, and the FPS meter without
        # touching Panda's broken Thread::sleep path.
        self.fpsTarget = ToontownGlobals.DefaultFpsTarget
        self.fpsMeterEnabled = False
        self._fpsLimiterNextFrame = None
        self._fpsLimiterTaskName = 'toonbase-frame-rate-limiter'
        taskMgr.remove(self._fpsLimiterTaskName)
        taskMgr.add(self.__frameRateLimiterTask, self._fpsLimiterTaskName, sort=1000)
        savedTarget = self.settings.getSetting('fps-target', ToontownGlobals.DefaultFpsTarget)
        savedMeter = self.settings.getSetting('fps-meter', True)
        self.applyFrameRateLimit(savedTarget)
        self.setFpsMeter(savedMeter, writeSettings=False)
        HangWatchdog.install(self)
        return

    def __frameRateLimiterTask(self, task):
        # AvatarChooser and Make-a-Toon do not have a localAvatar yet.  Keep
        # those lightweight pre-game screens completely outside the custom
        # frame-pacing path; the saved cap is applied only during gameplay.
        localAvatar = getattr(self, 'localAvatar', None)
        if localAvatar is None:
            self._fpsLimiterNextFrame = None
            return task.cont

        target = getattr(self, 'fpsTarget', 0)
        if not target or target <= 0:
            self._fpsLimiterNextFrame = None
            return task.cont

        interval = 1.0 / float(target)
        now = time.perf_counter()
        deadline = self._fpsLimiterNextFrame

        # Reset stale or impossible deadlines instead of waiting on them.
        if deadline is None or deadline < now - interval * 4.0 or deadline > now + interval * 4.0:
            self._fpsLimiterNextFrame = now + interval
            return task.cont

        remaining = deadline - now
        if remaining > 0.0:
            # Use one bounded OS sleep.  Never precision-spin in Panda's task
            # thread, since that can monopolize the window message/render loop.
            time.sleep(min(remaining, interval))
            now = time.perf_counter()

        nextDeadline = deadline + interval
        if now - deadline > interval * 4.0:
            nextDeadline = now + interval
        self._fpsLimiterNextFrame = nextDeadline
        return task.cont

    def applyFrameRateLimit(self, target):
        """Apply an FPS target. 0 (or None) means uncapped."""
        try:
            target = int(target)
        except (TypeError, ValueError):
            target = ToontownGlobals.DefaultFpsTarget
        if target <= 0:
            target = 0

        # MNormal avoids ClockObject::wait_until()/Thread::sleep(). The task
        # above performs the cap safely at the end of each rendered frame.
        globalClock.setMode(ClockObject.MNormal)
        self.fpsTarget = target
        self._fpsLimiterNextFrame = None
        return target

    def setFrameRateLimit(self, target, writeSettings = True):
        target = self.applyFrameRateLimit(target)
        if writeSettings:
            self.settings.updateSetting('fps-target', target)
            self.settings.writeSettings()
        return target

    def getFpsTarget(self):
        return getattr(self, 'fpsTarget', ToontownGlobals.DefaultFpsTarget)

    def setFpsMeter(self, enabled, writeSettings = True):
        enabled = bool(enabled)
        # Rebind cleanly so the meter always attaches to the current main window.
        # A resolution or graphics-API change runs openMainWindow, which replaces
        # base.win and would otherwise leave the meter stuck on the dead window.
        self.setFrameRateMeter(False)
        if enabled:
            self.setFrameRateMeter(True)
        self.fpsMeterEnabled = enabled
        if writeSettings:
            self.settings.updateSetting('fps-meter', enabled)
            self.settings.writeSettings()
        return enabled

    def refreshFpsMeter(self):
        """Re-attach the FPS meter to the current window (after a display change)."""
        if self.isFpsMeterEnabled():
            self.setFpsMeter(True, writeSettings=False)

    def isFpsMeterEnabled(self):
        return getattr(self, 'fpsMeterEnabled', False)

    def windowEvent(self, win):
        OTPBase.OTPBase.windowEvent(self, win)
        if not ConfigVariableInt('keep-aspect-ratio', 0).value:
            return
        x = max(1, win.getXSize())
        y = max(1, win.getYSize())
        maxX = base.pipe.getDisplayWidth()
        maxY = base.pipe.getDisplayHeight()
        cwp = win.getProperties()
        originX = 0
        originY = 0
        if cwp.hasOrigin():
            originX = cwp.getXOrigin()
            originY = cwp.getYOrigin()
            if originX > maxX:
                originX = originX - maxX
            if originY > maxY:
                oringY = originY - maxY
        maxX -= originX
        maxY -= originY
        if math.fabs(x - self.oldX) > math.fabs(y - self.oldY):
            newY = x / self.aspectRatio
            newX = x
            if newY > maxY:
                newY = maxY
                newX = self.aspectRatio * maxY
        else:
            newX = self.aspectRatio * y
            newY = y
            if newX > maxX:
                newX = maxX
                newY = maxX / self.aspectRatio
        wp = WindowProperties()
        wp.setSize(newX, newY)
        base.win.requestProperties(wp)
        base.cam.node().getLens().setFilmSize(newX, newY)
        self.oldX = newX
        self.oldY = newY

    def disableShowbaseMouse(self):
        self.useDrive()
        self.disableMouse()
        if self.mouseInterface:
            self.mouseInterface.detachNode()
        if base.mouse2cam:
            self.mouse2cam.detachNode()

    def __walking(self, pressed):
        self.walking = pressed

    def takeScreenShot(self):
        if not os.path.exists('screenshots/'):
            os.mkdir('screenshots/')

        namePrefix = 'screenshot'
        namePrefix = 'screenshots/' + launcher.logPrefix + namePrefix
        timedif = globalClock.getRealTime() - self.lastScreenShotTime
        if self.glitchCount > 10 and self.walking:
            return
        if timedif < 1.0 and self.walking:
            self.glitchCount += 1
            return
        if not hasattr(self, 'localAvatar'):
            self.screenshot(namePrefix=namePrefix)
            self.lastScreenShotTime = globalClock.getRealTime()
            return
        coordOnScreen = ConfigVariableBool('screenshot-coords', 0).value
        self.localAvatar.stopThisFrame = 1
        ctext = self.localAvatar.getAvPosStr()
        self.screenshotStr = ''
        messenger.send('takingScreenshot')
        if coordOnScreen:
            coordTextLabel = DirectLabel(pos=(-0.81, 0.001, -0.87), text=ctext, text_scale=0.05, text_fg=VBase4(1.0, 1.0, 1.0, 1.0), text_bg=(0, 0, 0, 0), text_shadow=(0, 0, 0, 1), relief=None)
            coordTextLabel.setBin('gui-popup', 0)
            strTextLabel = None
            if len(self.screenshotStr):
                strTextLabel = DirectLabel(pos=(0.0, 0.001, 0.9), text=self.screenshotStr, text_scale=0.05, text_fg=VBase4(1.0, 1.0, 1.0, 1.0), text_bg=(0, 0, 0, 0), text_shadow=(0, 0, 0, 1), relief=None)
                strTextLabel.setBin('gui-popup', 0)
        self.graphicsEngine.renderFrame()
        self.screenshot(namePrefix=namePrefix, imageComment=ctext + ' ' + self.screenshotStr)
        self.lastScreenShotTime = globalClock.getRealTime()
        if coordOnScreen:
            if strTextLabel is not None:
                strTextLabel.destroy()
            coordTextLabel.destroy()
        return

    def addScreenshotString(self, str):
        if len(self.screenshotStr):
            self.screenshotStr += '\n'
        self.screenshotStr += str

    def initNametagGlobals(self):
        arrow = loader.loadModel('phase_3/models/props/arrow')
        card = loader.loadModel('phase_3/models/props/panel')
        speech3d = ChatBalloon(loader.loadModel('phase_3/models/props/chatbox').node())
        thought3d = ChatBalloon(loader.loadModel('phase_3/models/props/chatbox_thought_cutout').node())
        speech2d = ChatBalloon(loader.loadModel('phase_3/models/props/chatbox_noarrow').node())
        chatButtonGui = loader.loadModel('phase_3/models/gui/chat_button_gui')
        NametagGlobals.setCamera(self.cam)
        NametagGlobals.setArrowModel(arrow)
        NametagGlobals.setNametagCard(card, VBase4(-0.5, 0.5, -0.5, 0.5))
        if self.mouseWatcherNode:
            NametagGlobals.setMouseWatcher(self.mouseWatcherNode)
        NametagGlobals.setSpeechBalloon3d(speech3d)
        NametagGlobals.setThoughtBalloon3d(thought3d)
        NametagGlobals.setSpeechBalloon2d(speech2d)
        NametagGlobals.setThoughtBalloon2d(thought3d)
        NametagGlobals.setPageButton(PGButton.SReady, chatButtonGui.find('**/Horiz_Arrow_UP'))
        NametagGlobals.setPageButton(PGButton.SDepressed, chatButtonGui.find('**/Horiz_Arrow_DN'))
        NametagGlobals.setPageButton(PGButton.SRollover, chatButtonGui.find('**/Horiz_Arrow_Rllvr'))
        NametagGlobals.setQuitButton(PGButton.SReady, chatButtonGui.find('**/CloseBtn_UP'))
        NametagGlobals.setQuitButton(PGButton.SDepressed, chatButtonGui.find('**/CloseBtn_DN'))
        NametagGlobals.setQuitButton(PGButton.SRollover, chatButtonGui.find('**/CloseBtn_Rllvr'))
        rolloverSound = DirectGuiGlobals.getDefaultRolloverSound()
        if rolloverSound:
            NametagGlobals.setRolloverSound(rolloverSound)
        clickSound = DirectGuiGlobals.getDefaultClickSound()
        if clickSound:
            NametagGlobals.setClickSound(clickSound)
        NametagGlobals.setToon(self.cam)
        self.marginManager = MarginManager()
        self.margins = self.aspect2d.attachNewNode(self.marginManager, DirectGuiGlobals.MIDGROUND_SORT_INDEX + 1)
        mm = self.marginManager
        self.leftCells = [mm.addGridCell(0, 1, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop), mm.addGridCell(0, 2, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop), mm.addGridCell(0, 3, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop)]
        self.bottomCells = [mm.addGridCell(0.5, 0, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop),
         mm.addGridCell(1.5, 0, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop),
         mm.addGridCell(2.5, 0, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop),
         mm.addGridCell(3.5, 0, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop),
         mm.addGridCell(4.5, 0, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop)]
        self.rightCells = [mm.addGridCell(5, 2, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop), mm.addGridCell(5, 1, base.a2dLeft, base.a2dRight, base.a2dBottom, base.a2dTop)]

    def setCellsAvailable(self, cell_list, available):
        for cell in cell_list:
            self.marginManager.setCellAvailable(cell, available)

    def cleanupDownloadWatcher(self):
        self.downloadWatcher.cleanup()
        self.downloadWatcher = None
        return

    def startShow(self, cr, launcherServer = None):
        self.cr = cr
        base.graphicsEngine.renderFrame()
        self.downloadWatcher = ToontownDownloadWatcher.ToontownDownloadWatcher(TTLocalizer.LauncherPhaseNames)
        if launcher.isDownloadComplete():
            self.cleanupDownloadWatcher()
        else:
            self.acceptOnce('launcherAllPhasesComplete', self.cleanupDownloadWatcher)
        gameServer = ConfigVariableString('game-server', '').value
        if gameServer:
            self.notify.info('Using game-server from Configrc: %s ' % gameServer)
        elif launcherServer:
            gameServer = launcherServer
            self.notify.info('Using gameServer from launcher: %s ' % gameServer)
        else:
            gameServer = '127.0.0.1'
        serverPort = ConfigVariableInt('server-port', 7198).value
        serverList = []
        for name in gameServer.split(';'):
            url = URLSpec(name, 1)
            if ConfigVariableBool('server-want-ssl', False).value:
                url.setScheme('s')
            if not url.hasPort():
                url.setPort(serverPort)
            serverList.append(url)

        if len(serverList) == 1:
            failover = ConfigVariableString('server-failover', '').value
            serverURL = serverList[0]
            for arg in failover.split():
                try:
                    port = int(arg)
                    url = URLSpec(serverURL)
                    url.setPort(port)
                except:
                    url = URLSpec(arg, 1)

                if url != serverURL:
                    serverList.append(url)

        cr.loginFSM.request('connect', [serverList])
        self.ttAccess = ToontownAccess.ToontownAccess()

    def removeGlitchMessage(self):
        self.ignore('InputState-forward')
        print('ignoring InputState-forward')

    def exitShow(self, errorCode = None):
        self.notify.info('Exiting Toontown: errorCode = %s' % errorCode)
        if errorCode:
            launcher.setPandaErrorCode(errorCode)
        else:
            launcher.setPandaErrorCode(0)
        sys.exit()

    def setExitErrorCode(self, code):
        self.exitErrorCode = code
        if os.name == 'nt':
            exitCode2exitPage = {OTPLauncherGlobals.ExitEnableChat: 'chat',
             OTPLauncherGlobals.ExitSetParentPassword: 'setparentpassword',
             OTPLauncherGlobals.ExitPurchase: 'purchase'}
            if code in exitCode2exitPage:
                launcher.setRegistry('EXIT_PAGE', exitCode2exitPage[code])

    def getExitErrorCode(self):
        return self.exitErrorCode

    def userExit(self):
        try:
            self.localAvatar.d_setAnimState('TeleportOut', 1)
        except:
            pass

        if self.cr.timeManager:
            self.cr.timeManager.setDisconnectReason(ToontownGlobals.DisconnectCloseWindow)
        base.cr._userLoggingOut = False
        try:
            localAvatar
        except:
            pass
        else:
            messenger.send('clientLogout')
            self.cr.dumpAllSubShardObjects()

        self.cr.loginFSM.request('shutdown')
        self.notify.warning('Could not request shutdown; exiting anyway.')
        self.exitShow()

    def panda3dRenderError(self):
        launcher.setPandaErrorCode(14)
        if self.cr.timeManager:
            self.cr.timeManager.setDisconnectReason(ToontownGlobals.DisconnectGraphicsError)
        self.cr.sendDisconnect()
        sys.exit()

    def getShardPopLimits(self):
        if self.cr.productName == 'JP':
            return (ConfigVariableInt('shard-low-pop', ToontownGlobals.LOW_POP_JP).value, ConfigVariableInt('shard-mid-pop', ToontownGlobals.MID_POP_JP).value, ConfigVariableInt('shard-high-pop', ToontownGlobals.HIGH_POP_JP).value)
        elif self.cr.productName in ['BR', 'FR']:
            return (ConfigVariableInt('shard-low-pop', ToontownGlobals.LOW_POP_INTL).value, ConfigVariableInt('shard-mid-pop', ToontownGlobals.MID_POP_INTL).value, ConfigVariableInt('shard-high-pop', ToontownGlobals.HIGH_POP_INTL).value)
        else:
            return (ConfigVariableInt('shard-low-pop', ToontownGlobals.LOW_POP).value, ConfigVariableInt('shard-mid-pop', ToontownGlobals.MID_POP).value, ConfigVariableInt('shard-high-pop', ToontownGlobals.HIGH_POP).value)

    def playMusic(self, music, looping = 0, interrupt = 1, volume = None, time = 0.0):
        OTPBase.OTPBase.playMusic(self, music, looping, interrupt, volume, time)

    def applyAudioSettings(self):
        AudioSettings.applyAudioSettings(self.settings, self)

    def setMusicVolume(self, volumePercent):
        return AudioSettings.setMusicVolumePercent(self.settings, volumePercent, self)

    def setSfxVolume(self, volumePercent):
        return AudioSettings.setSfxVolumePercent(self.settings, volumePercent, self)
