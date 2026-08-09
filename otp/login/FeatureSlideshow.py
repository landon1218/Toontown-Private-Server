import math

from panda3d.core import AudioSound, CompassEffect, ModelPool, NodePath, Point3, TexturePool, TransparencyAttrib
from panda3d.toontown import DNAStorage
from direct.gui.DirectGui import *
from direct.directnotify.DirectNotifyGlobal import directNotify
from direct.task.Task import Task


class FeatureSlideshow:
    notify = directNotify.newCategory('FeatureSlideshow')
    LogoImage = 'phase_3/maps/toontown-logo.png'
    MusicFile = 'phase_3/audio/bgm/tt_theme.ogg'
    SceneImage = 'phase_4/maps/background1.png'
    PanTaskName = 'loginTTC-pan-%s'

    _music = None
    _musicUsers = 0
    _musicBorrowed = False

    def __init__(self, parent=aspect2d):
        self.parent = parent
        self.isShown = 0
        self.logoTexture = loader.loadTexture(self.LogoImage)
        self.root = DirectFrame(parent=parent, relief=None, sortOrder=-20)
        self.root.setBin('fixed', 0)
        self.root.setDepthTest(False)
        self.root.setDepthWrite(False)
        self.root.setTransparency(TransparencyAttrib.MAlpha)
        self.root.hide()
        self.fallback = None
        self.sceneRoot = render.attachNewNode('loginTTC')
        self.sceneRoot.hide()
        self.scene = None
        self.sky = None
        self.dnaStore = None
        self.sceneReady = False
        self.cameraParent = None
        self.cameraTransform = None
        self.cameraNearFar = None
        self.panTaskName = self.PanTaskName % id(self)
        try:
            self.__loadTTC()
        except Exception as exception:
            self.notify.warning('Unable to load the TTC login scene: %s' % exception)
            self.__makeFallback()
        self.logo = DirectFrame(parent=self.root, relief=None,
                                image=self.logoTexture,
                                image_scale=(1.18, 1, 0.34),
                                pos=(0, 0, 0.67))
        self.logo.setBin('fixed', 4)
        self.logo.setTransparency(TransparencyAttrib.MAlpha)

    def __loadTTC(self):
        self.dnaStore = DNAStorage()
        loader.loadDNAFile(self.dnaStore, 'phase_4/dna/storage.dna')
        loader.loadDNAFile(self.dnaStore, 'phase_4/dna/storage_TT.dna')
        loader.loadDNAFile(self.dnaStore, 'phase_4/dna/storage_TT_sz.dna')
        node = loader.loadDNAFile(self.dnaStore, 'phase_4/dna/toontown_central_sz.dna')
        self.scene = self.sceneRoot.attachNewNode(node)
        self.scene.findAllMatches('**/+CollisionNode').hide()
        # DistributedDoor normally hides these doorway cutouts when its doors
        # are closed.  The login scene is intentionally not connected to the
        # game server, so reveal the closed-door artwork directly.
        self.scene.findAllMatches('**/doorFrameHole*').hide()
        self.sky = loader.loadModel('phase_3.5/models/props/TT_sky')
        self.sky.setDepthTest(0)
        self.sky.setDepthWrite(0)
        self.sky.setBin('background', 100)
        self.sky.hide()
        self.sceneReady = True

    def __makeFallback(self):
        sceneTexture = loader.loadTexture(self.SceneImage)
        self.fallback = DirectFrame(parent=self.root, relief=None,
                                    image=sceneTexture,
                                    image_scale=(1.85, 1, 1.08),
                                    image_color=(0.85, 0.95, 1.0, 1),
                                    pos=(0, 0, -0.02))
        self.fallback.setBin('fixed', 0)

    def __startTTC(self):
        if not self.sceneReady:
            return
        self.cameraParent = base.camera.getParent()
        self.cameraTransform = base.camera.getTransform()
        self.cameraNearFar = (base.camLens.getNear(), base.camLens.getFar())
        base.camera.reparentTo(render)
        base.camLens.setNearFar(1.0, 1500.0)
        self.sceneRoot.show()
        self.sky.reparentTo(base.camera)
        self.sky.setPosHpr(0, 0, 0, 0, 0, 0)
        self.sky.node().setEffect(CompassEffect.make(NodePath(), CompassEffect.PRot | CompassEffect.PZ))
        self.sky.show()
        taskMgr.remove(self.panTaskName)
        taskMgr.add(self.__panCamera, self.panTaskName)

    def __stopTTC(self):
        taskMgr.remove(self.panTaskName)
        if self.sky:
            self.sky.reparentTo(hidden)
        self.sceneRoot.hide()
        if self.cameraParent is not None:
            base.camera.reparentTo(self.cameraParent)
            base.camera.setTransform(self.cameraTransform)
            if self.cameraNearFar:
                base.camLens.setNearFar(self.cameraNearFar[0], self.cameraNearFar[1])
        self.cameraParent = None
        self.cameraTransform = None
        self.cameraNearFar = None

    def __panCamera(self, task):
        angle = math.radians(-18.0 + task.time * 2.25)
        radius = 82.0
        cameraPos = Point3(math.sin(angle) * radius,
                           -math.cos(angle) * radius,
                           19.0 + math.sin(angle * 0.7) * 2.5)
        base.camera.setPos(render, cameraPos)
        base.camera.lookAt(render, Point3(0, 0, 7.5))
        cloud1 = self.sky.find('**/cloud1')
        cloud2 = self.sky.find('**/cloud2')
        if not cloud1.isEmpty():
            cloud1.setH(task.time * 0.25)
        if not cloud2.isEmpty():
            cloud2.setH(task.time * -0.2)
        return Task.cont

    def destroy(self):
        self.hide()
        if self.sky:
            self.sky.removeNode()
            self.sky = None
        if self.sceneRoot:
            self.sceneRoot.removeNode()
            self.sceneRoot = None
        if self.dnaStore:
            self.dnaStore.resetHood()
            self.dnaStore = None
        self.root.destroy()
        self.logoTexture = None
        ModelPool.garbageCollect()
        TexturePool.garbageCollect()

    def show(self):
        if self.isShown:
            return
        self.isShown = 1
        self.root.show()
        self.__startTTC()
        self.__startMusic()

    def hide(self):
        if not self.isShown:
            return
        self.isShown = 0
        self.root.hide()
        self.__stopTTC()
        self.__stopMusic()

    def __getSharedMusic(self):
        cr = getattr(base, 'cr', None)
        if cr:
            return getattr(cr, 'music', None)
        return None

    def __startMusic(self):
        sharedMusic = self.__getSharedMusic()
        if sharedMusic:
            FeatureSlideshow._music = sharedMusic
            FeatureSlideshow._musicBorrowed = True
        elif FeatureSlideshow._music is None:
            FeatureSlideshow._music = loader.loadMusic(self.MusicFile)
            FeatureSlideshow._musicBorrowed = False
        FeatureSlideshow._musicUsers += 1
        if FeatureSlideshow._music and FeatureSlideshow._musicUsers == 1:
            FeatureSlideshow._music.setLoop(True)
            FeatureSlideshow._music.setVolume(0.65)
            if FeatureSlideshow._music.status() != AudioSound.PLAYING:
                FeatureSlideshow._music.play()

    def __stopMusic(self):
        if FeatureSlideshow._musicUsers > 0:
            FeatureSlideshow._musicUsers -= 1
        if FeatureSlideshow._musicUsers == 0 and FeatureSlideshow._music and not FeatureSlideshow._musicBorrowed:
            FeatureSlideshow._music.stop()
