from panda3d.core import *
from direct.interval.IntervalGlobal import *
from direct.gui.DirectGui import *
from panda3d.core import *
from direct.directtools.DirectGeometry import LineNodePath
from direct.distributed import DistributedObject
from direct.directnotify import DirectNotifyGlobal
from toontown.toonbase import ToontownGlobals
from toontown.fishing import FishGlobals
from toontown.fishing import FishSellGUI
from toontown.shtiker import FishPage
from toontown.toonbase import TTLocalizer
from toontown.quest import Quests
from direct.actor import Actor
from direct.showutil import Rope
import math
from direct.task.Task import Task
import random
import random
from toontown.fishing import FishingTargetGlobals
from toontown.fishing import FishBase
from toontown.fishing import FishPanel
from toontown.effects import Ripples
from toontown.toontowngui import TTDialog
from toontown.toonbase import ToontownTimer
from direct.fsm import ClassicFSM, State
from direct.fsm import State
from toontown.hood import ZoneUtil
from toontown.toontowngui import TeaserPanel

class DistributedFishingSpot(DistributedObject.DistributedObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedFishingSpot')
    vZeroMax = 25.0
    angleMax = 30.0
    # Rod selector layout, all in castGui space -- castGui is the fishingGui
    # model scaled to 0.67, so x runs to about +/-2.0 and z to about +/-1.5.
    # The wooden boards own the bottom strip and are already crowded: the
    # jellybean jar covers x -1.31..-0.86, the bucket x 0.86..1.46 and the exit
    # button x 1.65..1.85, while the Cast button and its label sit in x
    # -0.17..0.17 down to z -0.95.  That leaves the stretch just left of centre
    # for the button, with the menu opening upward over the pond.
    RodButtonPos = (-0.41, 0, -1.3)
    RodButtonSize = (0.86, 0.32)
    RodMenuCenterX = -0.8
    RodMenuBottomZ = -1.12
    RodRowSize = (1.12, 0.28)
    RodRowGap = 0.035
    RodPanelPad = (0.1, 0.085)
    RodTitleHeight = 0.17
    # Green rather than the obvious gold: a gold highlight on a list that
    # contains a rod called "Gold" reads as a label, not as a selection.
    RodSelectedColor = (0.6, 0.87, 0.53, 1)

    def __init__(self, cr):
        DistributedObject.DistributedObject.__init__(self, cr)
        self.lastAvId = 0
        self.lastFrame = 0
        self.avId = 0
        self.av = None
        self.placedAvatar = 0
        self.localToonFishing = 0
        self.nodePath = None
        self.collSphere = None
        self.collNode = None
        self.collNodePath = None
        self.castTrack = None
        self.pond = None
        self.guiTrack = None
        self.madeGui = 0
        self.castGui = None
        self.itemGui = None
        self.pole = None
        self.line = None
        self.poleNode = []
        self.ptop = None
        self.bob = None
        self.bobBobTask = None
        self.splashSounds = None
        self.ripples = None
        self.line = None
        self.lineSphere = None
        self.power = 0.0
        self.startAngleNP = 0
        self.firstCast = 1
        self.fishPanel = None
        self.activeRod = 0
        self.rodButton = None
        self.rodPreview = None
        self.rodMenu = None
        self.rodMenuTitle = None
        self.rodMenuClose = None
        self.rodMenuButtons = []
        self.rodMenuPreviews = []
        self.exitingReward = False
        self.fsm = ClassicFSM.ClassicFSM('DistributedFishingSpot', [State.State('off', self.enterOff, self.exitOff, ['waiting',
          'distCasting',
          'fishing',
          'reward',
          'leaving']),
         State.State('waiting', self.enterWaiting, self.exitWaiting, ['localAdjusting',
          'distCasting',
          'leaving',
          'sellFish']),
         State.State('localAdjusting', self.enterLocalAdjusting, self.exitLocalAdjusting, ['localCasting', 'leaving']),
         State.State('localCasting', self.enterLocalCasting, self.exitLocalCasting, ['localAdjusting', 'fishing', 'leaving']),
         State.State('distCasting', self.enterDistCasting, self.exitDistCasting, ['fishing', 'leaving', 'reward']),
         State.State('fishing', self.enterFishing, self.exitFishing, ['localAdjusting',
          'distCasting',
          'waitForAI',
          'reward',
          'leaving']),
         State.State('sellFish', self.enterSellFish, self.exitSellFish, ['waiting', 'leaving']),
         State.State('waitForAI', self.enterWaitForAI, self.exitWaitForAI, ['reward', 'leaving']),
         State.State('reward', self.enterReward, self.exitReward, ['localAdjusting',
          'distCasting',
          'leaving',
          'sellFish']),
         State.State('leaving', self.enterLeaving, self.exitLeaving, [])], 'off', 'off')
        self.fsm.enterInitialState()
        return

    def disable(self):
        self.ignore(self.uniqueName('enterFishingSpotSphere'))
        self.setOccupied(0)
        self.avId = 0
        if self.castTrack != None:
            if self.castTrack.isPlaying():
                self.castTrack.finish()
            self.castTrack = None
        if self.guiTrack != None:
            if self.guiTrack.isPlaying():
                self.guiTrack.finish()
            self.guiTrack = None
        self.__hideBob()
        self.nodePath.detachNode()
        self.__unmakeGui()
        self.pond.stopCheckingTargets()
        self.pond = None
        DistributedObject.DistributedObject.disable(self)
        return

    def delete(self):
        del self.pond
        del self.fsm
        if self.nodePath:
            self.nodePath.removeNode()
            del self.nodePath
        DistributedObject.DistributedObject.delete(self)
        if self.ripples:
            self.ripples.destroy()

    def generateInit(self):
        DistributedObject.DistributedObject.generateInit(self)
        self.nodePath = NodePath(self.uniqueName('FishingSpot'))
        self.angleNP = self.nodePath.attachNewNode(self.uniqueName('FishingSpotAngleNP'))
        self.collSphere = CollisionSphere(0, 0, 0, self.getSphereRadius())
        self.collSphere.setTangible(0)
        self.collNode = CollisionNode(self.uniqueName('FishingSpotSphere'))
        self.collNode.setCollideMask(ToontownGlobals.WallBitmask)
        self.collNode.addSolid(self.collSphere)
        self.collNodePath = self.nodePath.attachNewNode(self.collNode)
        self.bobStartPos = Point3(0.0, 3.0, 8.5)

    def generate(self):
        DistributedObject.DistributedObject.generate(self)

    def announceGenerate(self):
        DistributedObject.DistributedObject.announceGenerate(self)
        self.nodePath.reparentTo(self.getParentNodePath())
        self.accept(self.uniqueName('enterFishingSpotSphere'), self.__handleEnterSphere)

    def setPondDoId(self, pondDoId):
        self.pond = base.cr.doId2do[pondDoId]
        self.area = self.pond.getArea()
        self.waterLevel = FishingTargetGlobals.getWaterLevel(self.area)

    def allowedToEnter(self):
        # Fishing is enabled for this source.  The original premium-access gate
        # could leave local/private servers with a dock collision that never
        # opens the fishing GUI.
        return True

    def handleOkTeaser(self):
        self.dialog.destroy()
        del self.dialog
        place = base.cr.playGame.getPlace()
        if place:
            place.fsm.request('walk')

    def __handleEnterSphere(self, collEntry):
        if self.allowedToEnter():
            if base.localAvatar.doId == self.lastAvId and globalClock.getFrameCount() <= self.lastFrame + 1:
                self.notify.debug('Ignoring duplicate entry for avatar.')
                return
            if base.localAvatar.hp > 0 and base.cr.playGame.getPlace().fsm.getCurrentState().getName() != 'fishing':
                self.cr.playGame.getPlace().detectedFishingCollision()
                self.d_requestEnter()
        else:
            place = base.cr.playGame.getPlace()
            if place:
                place.fsm.request('stopped')
            self.dialog = TeaserPanel.TeaserPanel(pageName='fishing', doneFunc=self.handleOkTeaser)

    def d_requestEnter(self):
        self.sendUpdate('requestEnter', [])

    def rejectEnter(self):
        self.cr.playGame.getPlace().setState('walk')

    def d_requestExit(self):
        self.sendUpdate('requestExit', [])

    def d_selectRod(self, rodId):
        # Rod selection rides the pond's hitTarget update.  The spot dclass has
        # no field of its own for it, and the pond already forwards hits into
        # the spot the sender occupies.
        if self.pond is None:
            return
        self.pond.d_selectRod(rodId)

    def d_doCast(self, power, heading):
        # Keep rod selection and casting as two ordered updates.  The heading
        # field has a strict DC range and must contain only the real cast angle.
        self.d_selectRod(self.activeRod)
        self.sendUpdate('doCast', [power, heading])

    def getSphereRadius(self):
        return 1.5

    def getParentNodePath(self):
        return render

    def setPosHpr(self, x, y, z, h, p, r):
        self.nodePath.setPosHpr(x, y, z, h, p, r)
        self.angleNP.setH(render, self.nodePath.getH(render))

    def setOccupied(self, avId):
        if self.av != None:
            if not self.av.isEmpty():
                self.__dropPole()
                self.av.loop('neutral')
                self.av.setParent(ToontownGlobals.SPRender)
                self.av.startSmooth()
            self.ignore(self.av.uniqueName('disable'))
            self.__hideBob()
            self.fsm.requestFinalState()
            self.__removePole()
            self.av = None
            self.placedAvatar = 0
            self.angleNP.setH(render, self.nodePath.getH(render))
        self.__hideLine()
        wasLocalToon = self.localToonFishing
        self.lastAvId = self.avId
        self.lastFrame = globalClock.getFrameCount()
        self.avId = avId
        self.localToonFishing = 0
        if self.avId == 0:
            self.activeRod = 0
            self.collSphere.setTangible(0)
        else:
            self.collSphere.setTangible(1)
            if self.avId == base.localAvatar.doId:
                base.setCellsAvailable(base.bottomCells, 0)
                self.localToonFishing = 1
                if base.wantBingo:
                    self.pond.setLocalToonSpot(self)
            av = self.cr.doId2do.get(self.avId)
            if av:
                self.av = av
                maxOwnedRod = FishGlobals.clampRodId(self.av.getFishingRod())
                if self.localToonFishing:
                    preferredRod = getattr(self.av, '_fishingPreferredRod', maxOwnedRod)
                    preferredRod = FishGlobals.clampRodId(preferredRod)
                    self.activeRod = min(preferredRod, maxOwnedRod)
                else:
                    self.activeRod = maxOwnedRod
                self.__loadStuff()
                self.placedAvatar = 0
                self.firstCast = 1
                self.acceptOnce(self.av.uniqueName('disable'), self.__avatarGone)
                self.av.stopSmooth()
                self.av.wrtReparentTo(self.angleNP)
                self.av.setAnimState('neutral', 1.0)
                self.createCastTrack()
            else:
                self.notify.warning('Unknown avatar %d in fishing spot %d' % (self.avId, self.doId))
        if wasLocalToon and not self.localToonFishing:
            self.__hideCastGui()
            if base.wantBingo:
                self.pond.setLocalToonSpot()
            base.setCellsAvailable([base.bottomCells[1], base.bottomCells[2]], 1)
            base.setCellsAvailable(base.rightCells, 1)
            place = base.cr.playGame.getPlace()
            if place:
                place.setState('walk')
        return

    def __avatarGone(self):
        self.setOccupied(0)

    def setMovie(self, mode, code, itemDesc1, itemDesc2, itemDesc3, power, h):
        if self.av == None:
            return
        if mode == FishGlobals.NoMovie:
            pass
        elif mode == FishGlobals.EnterMovie:
            self.fsm.request('waiting')
        elif mode == FishGlobals.ExitMovie:
            self.fsm.request('leaving')
        elif mode == FishGlobals.CastMovie:
            rodId = min(FishGlobals.clampRodId(itemDesc3),
                        FishGlobals.clampRodId(self.av.getFishingRod()))
            self.__setActiveRod(rodId, rememberPreference=self.localToonFishing)
            if not self.localToonFishing:
                self.fsm.request('distCasting', [power, h])
        elif mode == FishGlobals.PullInMovie:
            self.fsm.request('reward', [code,
             itemDesc1,
             itemDesc2,
             itemDesc3])
        return

    def getStareAtNodeAndOffset(self):
        return (self.nodePath, Point3())

    def __loadStuff(self):
        self.pole = self.__makePole(self.activeRod)
        self.ptop = self.pole.find('**/joint_attachBill')
        if self.line == None:
            self.line = Rope.Rope(self.uniqueName('Line'))
            self.line.setColor(1, 1, 1, 0.4)
            self.line.setTransparency(1)
            self.lineSphere = BoundingSphere(Point3(-0.6, -2, -5), 5.5)
        if self.bob == None:
            self.bob = loader.loadModel('phase_4/models/props/fishing_bob')
            self.bob.setScale(1.5)
            self.ripples = Ripples.Ripples(self.nodePath)
            self.ripples.setScale(0.4)
            self.ripples.hide()
        if self.splashSounds == None:
            self.splashSounds = (base.loader.loadSfx('phase_4/audio/sfx/TT_splash1.ogg'), base.loader.loadSfx('phase_4/audio/sfx/TT_splash2.ogg'))
        return

    def __makePole(self, rodId):
        rodId = FishGlobals.clampRodId(rodId)
        rodPath = FishGlobals.RodFileDict.get(rodId, FishGlobals.RodFileDict[0])
        pole = Actor.Actor()
        pole.loadModel(rodPath)
        pole.loadAnims({'cast': 'phase_4/models/props/fishing-pole-chan'})
        pole.pose('cast', 0)
        return pole

    def __setActiveRod(self, rodId, rememberPreference=False):
        if self.av is None:
            return
        maxOwnedRod = FishGlobals.clampRodId(self.av.getFishingRod())
        rodId = min(FishGlobals.clampRodId(rodId), maxOwnedRod)
        if rememberPreference and self.localToonFishing:
            self.av._fishingPreferredRod = rodId
        if rodId == self.activeRod and self.pole is not None:
            self.__refreshRodButton()
            return

        oldScale = None
        if self.pole is not None:
            oldScale = self.pole.getScale()
            self.pole.detachNode()
            self.pole.cleanup()
            self.pole.removeNode()
        self.activeRod = rodId
        self.pole = self.__makePole(rodId)
        self.ptop = self.pole.find('**/joint_attachBill')
        if oldScale is not None:
            self.pole.setScale(oldScale)
        if self.poleNode:
            self.pole.reparentTo(self.poleNode[0])
        self.__refreshRodButton()

    def __dialogImageOptions(self, width, height):
        """DirectGui options that draw the standard dialog box at an exact size.

        The art is a single rounded-rect quad that neither measures 1x1 nor
        sits on its own centre, so a panel built from it has to be scaled *and*
        nudged; measuring it here rather than hard-coding the numbers keeps the
        layout honest if the texture is ever re-exported.
        """
        geom = DGG.getDefaultDialogGeom()
        scaleX, scaleZ = width, height
        offsetX, offsetZ = 0.0, 0.0
        bounds = geom.getTightBounds() if geom is not None else None
        if bounds:
            lower, upper = bounds
            scaleX = width / max(upper[0] - lower[0], 0.001)
            scaleZ = height / max(upper[2] - lower[2], 0.001)
            offsetX = -(lower[0] + upper[0]) * 0.5 * scaleX
            offsetZ = -(lower[2] + upper[2]) * 0.5 * scaleZ
        return {'image': geom,
                'image_scale': (scaleX, 1, scaleZ),
                'image_pos': (offsetX, 0, offsetZ)}

    def __clipToWindow(self, np, width, height):
        """Clip everything under np to a width x height window at its origin."""
        for normal in ((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1)):
            edge = Point3(normal[0] * width * 0.5, 0, normal[2] * height * 0.5)
            planeNode = PlaneNode('rod-preview-clip')
            # Panda keeps whatever lies on the side the normal points towards,
            # so each plane sits on an edge facing back into the window.
            planeNode.setPlane(Plane(Vec3(-normal[0], 0, -normal[2]), edge))
            np.setClipPlane(np.attachNewNode(planeNode))

    def __makeRodPreview(self, parent, rodId, width, height, pos):
        """A framed thumbnail of a rod, width x height, centred on pos.

        The rod models are about 6.7 units long down +Y, which points straight
        into the screen once they hang off a DirectGui node under aspect2d.
        Framing them on their longest axis therefore sized the preview by a
        dimension nobody can see and left the reel pointing at the camera at a
        twentieth of the intended size -- an invisible rod.  Swinging the
        length into the screen plane is what makes them show up at all.

        Fitting the *whole* rod then runs into its 7:1 silhouette: in a tile
        this shape the pole comes out a hairline however it is turned, because
        the width always binds first.  So the thumbnail is framed on the butt
        end instead -- grip, reel and lower shaft, which is where the material
        that tells the rods apart actually reads -- with the shaft running out
        of frame.  The window art is what makes that crop read as a photo
        rather than as a model that failed to draw.
        """
        holder = parent.attachNewNode('rod-preview-%s' % rodId)
        backing = DGG.getDefaultDialogGeom()
        if backing is not None:
            backing = backing.copyTo(holder)
            bounds = backing.getTightBounds()
            if bounds:
                lower, upper = bounds
                backing.setScale(width / max(upper[0] - lower[0], 0.001), 1,
                                 height / max(upper[2] - lower[2], 0.001))
                lower, upper = backing.getTightBounds()
                backing.setPos(-(lower[0] + upper[0]) * 0.5, 0,
                               -(lower[2] + upper[2]) * 0.5)
            backing.setColor(0.79, 0.89, 0.98, 1)

        window = holder.attachNewNode('rod-preview-window')
        tilt = window.attachNewNode('rod-preview-tilt')
        swing = tilt.attachNewNode('rod-preview-swing')
        rodPath = FishGlobals.RodFileDict.get(rodId, FishGlobals.RodFileDict[0])
        model = loader.loadModel(rodPath)
        model.reparentTo(swing)
        model.setLightOff(1)
        model.setTwoSided(True)
        # Depth on so the reel and line guides sort against the pole instead of
        # painting over it, exactly as the catalog's pole picture does.
        model.setDepthTest(True)
        model.setDepthWrite(True)
        # Heading brings the length out of depth and across the screen, with a
        # few degrees left over so it still reads as a 3D object; the tilt then
        # tips it within the screen plane.
        swing.setHpr(-101, 9, 0)
        # Shallow enough that the crop stays width-bound: any more tilt and the
        # rod's rise, not its thickness, decides the scale and it thins out.
        tilt.setR(-5)

        # Inset so the rod sits inside the window art rather than on its border.
        viewWidth, viewHeight = width * 0.84, height * 0.74
        # window is deliberately still at the origin here, so these bounds are
        # unambiguously the rod's own on-screen footprint.
        bounds = window.getTightBounds()
        if bounds:
            lower, upper = bounds
            spanX = max(abs(upper[0] - lower[0]), 0.0001)
            spanZ = max(abs(upper[2] - lower[2]), 0.0001)
            tilt.setScale(min(viewWidth / (spanX * 0.5), viewHeight / spanZ))
            lower, upper = window.getTightBounds()
            # Anchor the butt end -- the reel, and the lowest point of a rod
            # that rises to the right -- near the bottom left corner, and let
            # the rest of the shaft leave through the right of the window.
            tilt.setPos(-lower[0] - viewWidth * 0.4, 0,
                        -lower[2] - viewHeight * 0.42)
        else:
            tilt.setScale(viewWidth * 0.15)
        self.__clipToWindow(window, viewWidth, viewHeight)
        holder.setPos(*pos)
        return holder

    def __rodDetailText(self, rodId):
        minWeight, maxWeight = FishGlobals.getRodWeightRange(rodId)
        return TTLocalizer.FishingRodDetail % {'min': minWeight,
                                               'max': maxWeight,
                                               'cost': FishGlobals.getCastCost(rodId)}

    def __refreshRodButton(self):
        if not self.madeGui or self.rodButton is None:
            return
        rodName = TTLocalizer.FishingRodNameDict.get(self.activeRod,
                                                     TTLocalizer.FishingRodNameDict[0])
        self.rodButton['text'] = TTLocalizer.FishingCurrentRod % rodName
        if self.rodPreview is not None:
            self.rodPreview.removeNode()
        width, height = self.RodButtonSize
        self.rodPreview = self.__makeRodPreview(
            self.rodButton, self.activeRod, width * 0.26, height * 0.72,
            (-width * 0.27, -0.03, 0.0))
        self.__tintRodPreview()
        for rodId, button in enumerate(self.rodMenuButtons):
            selected = rodId == self.activeRod
            button['image_color'] = (self.RodSelectedColor if selected
                                     else ToontownGlobals.GlobalDialogColor)

    def __buildRodMenu(self):
        maxOwnedRod = FishGlobals.clampRodId(self.av.getFishingRod())
        ownedRods = list(range(maxOwnedRod + 1))
        rowWidth, rowHeight = self.RodRowSize
        padX, padZ = self.RodPanelPad
        panelWidth = rowWidth + padX * 2
        panelHeight = (rowHeight * len(ownedRods)
                       + self.RodRowGap * (len(ownedRods) - 1)
                       + self.RodTitleHeight + padZ * 2)
        self.rodMenu = DirectFrame(
            parent=self.castGui, relief=None,
            pos=(self.RodMenuCenterX, -0.04,
                 self.RodMenuBottomZ + panelHeight * 0.5),
            **self.__dialogImageOptions(panelWidth, panelHeight))
        titleZ = panelHeight * 0.5 - padZ - self.RodTitleHeight * 0.5
        self.rodMenuTitle = DirectLabel(
            parent=self.rodMenu, relief=None, text=TTLocalizer.FishingChooseRod,
            text_font=ToontownGlobals.getSignFont(), text_scale=0.088,
            text_fg=(0.28, 0.12, 0.02, 1), text_shadow=(1, 0.93, 0.72, 1),
            pos=(0, 0, titleZ - 0.03))
        self.rodMenuButtons = []
        self.rodMenuPreviews = []
        rowTop = titleZ - self.RodTitleHeight * 0.5
        for index, rodId in enumerate(ownedRods):
            rodName = TTLocalizer.FishingRodNameDict.get(
                rodId, TTLocalizer.FishingRodNameDict[0])
            rowZ = rowTop - rowHeight * (index + 0.5) - self.RodRowGap * index
            textX = -rowWidth * 0.06
            button = DirectButton(
                parent=self.rodMenu, relief=None,
                image_color=ToontownGlobals.GlobalDialogColor,
                image1_color=(1, 0.88, 0.5, 1),
                image2_color=(1, 0.97, 0.82, 1),
                frameSize=(-rowWidth * 0.5, rowWidth * 0.5,
                           -rowHeight * 0.5, rowHeight * 0.5),
                text=TTLocalizer.FishingRod % rodName,
                text_font=ToontownGlobals.getSignFont(),
                text_align=TextNode.ALeft, text_scale=0.068,
                text_fg=(0.12, 0.06, 0.01, 1), text_pos=(textX, 0.017),
                pos=(0, 0, rowZ), command=self.__chooseRod, extraArgs=[rodId],
                **self.__dialogImageOptions(rowWidth, rowHeight))
            DirectLabel(
                parent=button, relief=None, text=self.__rodDetailText(rodId),
                text_font=ToontownGlobals.getInterfaceFont(),
                text_align=TextNode.ALeft, text_scale=0.043,
                text_fg=(0.42, 0.28, 0.12, 1),
                pos=(textX, 0, -0.078))
            preview = self.__makeRodPreview(
                button, rodId, rowWidth * 0.36, rowHeight * 0.75,
                (-rowWidth * 0.28, -0.03, 0.0))
            self.rodMenuButtons.append(button)
            self.rodMenuPreviews.append(preview)
        closeGui = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        self.rodMenuClose = DirectButton(
            parent=self.rodMenu, relief=None,
            image=(closeGui.find('**/CloseBtn_UP'),
                   closeGui.find('**/CloseBtn_DN'),
                   closeGui.find('**/CloseBtn_Rllvr')),
            image_scale=(0.9, 1, 0.9),
            pos=(panelWidth * 0.5 - padX * 0.55, 0, titleZ - 0.01),
            command=self.__hideRodMenu)
        closeGui.removeNode()
        self.rodMenu.hide()
        self.__refreshRodButton()

    def __hideRodMenu(self):
        if self.rodMenu is not None:
            self.rodMenu.hide()

    def __toggleRodMenu(self):
        if self.rodButton is None or self.rodButton['state'] != DGG.NORMAL:
            return
        if self.rodMenu.isHidden():
            self.rodMenu.show()
        else:
            self.rodMenu.hide()

    def __chooseRod(self, rodId):
        if self.rodButton is None or self.rodButton['state'] != DGG.NORMAL:
            return
        self.__setActiveRod(rodId, rememberPreference=True)
        self.d_selectRod(self.activeRod)
        self.rodMenu.hide()

    def __tintRodPreview(self):
        """Grey the thumbnail with the button, so mid-cast it reads as off."""
        if self.rodPreview is None or self.rodButton is None:
            return
        if self.rodButton['state'] == DGG.NORMAL:
            self.rodPreview.clearColorScale()
        else:
            self.rodPreview.setColorScale(0.72, 0.7, 0.62, 1)

    def __setRodSelectorEnabled(self, enabled):
        if not self.madeGui or self.rodButton is None:
            return
        self.rodButton['state'] = DGG.NORMAL if enabled else DGG.DISABLED
        self.__tintRodPreview()
        if not enabled and self.rodMenu is not None:
            self.rodMenu.hide()

    def __rewardRodSelectorReady(self):
        if self.localToonFishing and not self.exitingReward:
            self.__setRodSelectorEnabled(True)

    def __placeAvatar(self):
        if not self.placedAvatar:
            self.placedAvatar = 1
            self.__holdPole()
            self.av.setPosHpr(0, 0, 0, 0, 0, 0)

    def __holdPole(self):
        if self.poleNode != []:
            self.__dropPole()
        np = NodePath('pole-holder')
        hands = self.av.getRightHands()
        for h in hands:
            self.poleNode.append(np.instanceTo(h))

        self.pole.reparentTo(self.poleNode[0])

    def __dropPole(self):
        self.__hideBob()
        self.__hideLine()
        if self.pole != None:
            self.pole.clearMat()
            self.pole.detachNode()
        for pn in self.poleNode:
            pn.removeNode()

        self.poleNode = []
        return

    def __removePole(self):
        if self.pole is not None:
            self.pole.cleanup()
            self.pole.removeNode()
        self.poleNode = []
        self.pole = None
        self.ptop = None
        return

    def __showLineWaiting(self):
        self.line.setup(4, ((None, (0, 0, 0)),
         (None, (0, -2, -4)),
         (self.bob, (0, -1, 0)),
         (self.bob, (0, 0, 0))))
        self.line.ropeNode.setBounds(self.lineSphere)
        self.line.reparentTo(self.ptop)
        return

    def __showLineCasting(self):
        self.line.setup(2, ((None, (0, 0, 0)), (self.bob, (0, 0, 0))))
        self.line.ropeNode.setBounds(self.lineSphere)
        self.line.reparentTo(self.ptop)
        return

    def __showLineReeling(self):
        self.line.setup(2, ((None, (0, 0, 0)), (self.bob, (0, 0, 0))))
        self.line.ropeNode.setBounds(self.lineSphere)
        self.line.reparentTo(self.ptop)
        return

    def __hideLine(self):
        if self.line:
            self.line.detachNode()

    def __showBobFloat(self):
        self.__hideBob()
        self.bob.reparentTo(self.angleNP)
        self.ripples.reparentTo(self.angleNP)
        self.ripples.setPos(self.bob.getPos())
        self.ripples.setZ(self.waterLevel + 0.025)
        self.ripples.play()
        splashSound = random.choice(self.splashSounds)
        base.playSfx(splashSound, volume=0.8, node=self.bob)
        self.bobBobTask = taskMgr.add(self.__doBobBob, self.taskName('bob'))

    def __hideBob(self):
        if self.bob:
            self.bob.detachNode()
        if self.bobBobTask:
            taskMgr.remove(self.bobBobTask)
            self.bobBobTask = None
        if self.ripples:
            self.ripples.stop()
            self.ripples.detachNode()
        return

    def __doBobBob(self, task):
        z = math.sin(task.time * 1.8) * 0.08
        self.bob.setZ(self.waterLevel + z)
        return Task.cont

    def __userExit(self, event = None):
        if self.localToonFishing:
            self.fsm.request('leaving')
            self.d_requestExit()

    def __sellFish(self, result = None):
        if self.localToonFishing:
            if result == DGG.DIALOG_OK:
                FishSellGUI.stagePendingFishSaleJellybeanReward()
                self.sendUpdate('sellFish', [])
                for button in self.sellFishDialog.buttonList:
                    button['state'] = DGG.DISABLED

            else:
                self.fsm.request('leaving')
                self.d_requestExit()

    def __sellFishConfirm(self, result = None):
        if self.localToonFishing:
            self.fsm.request('waiting', [False])

    def __showCastGui(self):
        self.__hideCastGui()
        self.__makeGui()
        self.castButton.show()
        self.arrow.hide()
        self.exitButton.show()
        self.timer.show()
        self.__updateFishTankGui()
        self.castGui.reparentTo(aspect2d)
        self.castButton['state'] = DGG.NORMAL
        self.jar['text'] = str(self.av.getMoney())
        self.accept(localAvatar.uniqueName('moneyChange'), self.__moneyChange)
        self.accept(localAvatar.uniqueName('fishTankChange'), self.__updateFishTankGui)
        target = base.cr.doFind('DistributedTarget')
        if target:
            target.hideGui()
        if base.wantBingo:
            self.__setBingoCastGui()

        def requestLocalAdjusting(mouseEvent):
            if self.av.isFishTankFull() and self.__allowSellFish():
                self.fsm.request('sellFish')
            else:
                self.fsm.request('localAdjusting')

        def requestLocalCasting(mouseEvent):
            if not (self.av.isFishTankFull() and self.__allowSellFish()):
                self.fsm.request('localCasting')

        self.castButton.bind(DGG.B1PRESS, requestLocalAdjusting)
        self.castButton.bind(DGG.B3PRESS, requestLocalAdjusting)
        self.castButton.bind(DGG.B1RELEASE, requestLocalCasting)
        self.castButton.bind(DGG.B3RELEASE, requestLocalCasting)
        if self.firstCast and len(self.av.fishCollection) == 0 and len(self.av.fishTank) == 0:
            self.__showHowTo(TTLocalizer.FishingHowToFirstTime)
        elif base.wantBingo and self.pond.hasPondBingoManager() and not self.av.bFishBingoTutorialDone:
            self.__showHowTo(TTLocalizer.FishBingoHelpMain)
            self.av.b_setFishBingoTutorialDone(True)

    def __moneyChange(self, money):
        self.jar['text'] = str(money)

    def __initCastGui(self):
        self.timer.countdown(FishGlobals.CastTimeout)

    def __showQuestItem(self, itemId):
        self.__makeGui()
        itemName = Quests.getItemName(itemId)
        self.itemLabel['text'] = itemName
        self.itemGui.reparentTo(aspect2d)
        self.itemPackage.show()
        self.itemJellybean.hide()
        self.itemBoot.hide()

    def __showBootItem(self):
        self.__makeGui()
        itemName = TTLocalizer.FishingBootItem
        self.itemLabel['text'] = itemName
        self.itemGui.reparentTo(aspect2d)
        self.itemBoot.show()
        self.itemJellybean.hide()
        self.itemPackage.hide()

    def __setItemLabel(self):
        if self.pond.hasPondBingoManager():
            self.itemLabel['text'] = str(itemName + '\n\n' + 'BINGO WILDCARD')
        else:
            self.itemLabel['text'] = itemName

    def __showJellybeanItem(self, amount):
        self.__makeGui()
        itemName = TTLocalizer.FishingJellybeanItem % amount
        self.itemLabel['text'] = itemName
        self.itemGui.reparentTo(aspect2d)
        self.jar['text'] = str(self.av.getMoney())
        self.itemJellybean.show()
        self.itemBoot.hide()
        self.itemPackage.hide()

    def __showFishItem(self, code, fish):
        self.fishPanel = FishPanel.FishPanel(fish)
        self.__setFishItemPos()
        self.fishPanel.setSwimBounds(-0.3, 0.3, -0.235, 0.25)
        self.fishPanel.setSwimColor(1.0, 1.0, 0.74901, 1.0)
        self.fishPanel.load()
        self.fishPanel.show(code)
        self.__updateFishTankGui()

    def __setFishItemPos(self):
        if base.wantBingo:
            if self.pond.hasPondBingoManager():
                self.fishPanel.setPos(0.65, 0, 0.4)
            else:
                self.fishPanel.setPos(0, 0, 0.5)
        else:
            self.fishPanel.setPos(0, 0, 0.5)

    def __updateFishTankGui(self):
        fishTank = self.av.getFishTank()
        lenFishTank = len(fishTank)
        maxFishTank = self.av.getMaxFishTank()
        self.bucket['text'] = '%s/%s' % (lenFishTank, maxFishTank)

    def __showFailureReason(self, code):
        self.__makeGui()
        reason = ''
        if code == FishGlobals.OverTankLimit:
            reason = TTLocalizer.FishingOverTankLimit
        self.failureDialog.setMessage(reason)
        self.failureDialog.show()

    def __showSellFishDialog(self):
        self.__makeGui()
        self.sellFishDialog.show()

    def __hideSellFishDialog(self):
        self.__makeGui()
        self.sellFishDialog.hide()

    def __showSellFishConfirmDialog(self, numFishCaught):
        self.__makeGui()
        msg = TTLocalizer.STOREOWNER_TROPHY % (numFishCaught, FishGlobals.getTotalNumFish())
        self.sellFishConfirmDialog.setMessage(msg)
        self.sellFishConfirmDialog.show()

    def __hideSellFishConfirmDialog(self):
        self.__makeGui()
        self.sellFishConfirmDialog.hide()

    def __showBroke(self):
        self.__makeGui()
        self.brokeDialog.show()
        self.castButton['state'] = DGG.DISABLED

    def __showHowTo(self, message):
        self.__makeGui()
        self.howToDialog.setMessage(message)
        self.howToDialog.show()

    def __hideHowTo(self, event = None):
        self.__makeGui()
        self.howToDialog.hide()

    def __showFishTankFull(self):
        self.__makeGui()
        self.__showFailureReason(FishGlobals.OverTankLimit)
        self.castButton['state'] = DGG.DISABLED

    def __hideCastGui(self):
        target = base.cr.doFind('DistributedTarget')
        if target:
            target.showGui()
        if self.madeGui:
            self.timer.hide()
            if self.rodMenu is not None:
                self.rodMenu.hide()
            self.castGui.detachNode()
            self.itemGui.detachNode()
            self.failureDialog.hide()
            self.sellFishDialog.hide()
            self.sellFishConfirmDialog.hide()
            self.brokeDialog.hide()
            self.howToDialog.hide()
            self.castButton.unbind(DGG.B1PRESS)
            self.castButton.unbind(DGG.B3PRESS)
            self.castButton.unbind(DGG.B1RELEASE)
            self.castButton.unbind(DGG.B3RELEASE)
            self.ignore(localAvatar.uniqueName('moneyChange'))
            self.ignore(localAvatar.uniqueName('fishTankChange'))

    def __itemGuiClose(self):
        self.itemGui.detachNode()

    def __makeGui(self):
        if base.config.GetBool('want-qa-regression', 0):
            self.notify.info('QA-REGRESSION: FISHING: ZoneId: %s' % self.pond.getArea())
        if self.madeGui:
            return
        self.timer = ToontownTimer.ToontownTimer()
        self.timer.posInTopRightCorner()
        self.timer.hide()
        self.castGui = loader.loadModel('phase_4/models/gui/fishingGui')
        self.castGui.setScale(0.67)
        self.castGui.setPos(0, 1, 0)
        for nodeName in ('bucket', 'jar', 'display_bucket', 'display_jar'):
            self.castGui.find('**/' + nodeName).reparentTo(self.castGui)

        self.exitButton = DirectButton(parent=self.castGui, relief=None, text=('', TTLocalizer.FishingExit, TTLocalizer.FishingExit), text_align=TextNode.ACenter, text_scale=0.1, text_fg=Vec4(1, 1, 1, 1), text_shadow=Vec4(0, 0, 0, 1), text_pos=(0.0, -0.12), pos=(1.75, 0, -1.33), textMayChange=0, image=(self.castGui.find('**/exit_buttonUp'), self.castGui.find('**/exit_buttonDown'), self.castGui.find('**/exit_buttonRollover')), command=self.__userExit)
        self.castGui.find('**/exitButton').removeNode()
        self.castButton = DirectButton(parent=self.castGui, relief=None, text=TTLocalizer.FishingCast, text_align=TextNode.ACenter, text_scale=(3, 3 * 0.75, 3 * 0.75), text_fg=Vec4(1, 1, 1, 1), text_shadow=Vec4(0, 0, 0, 1), text_pos=(0, -4), image=self.castGui.find('**/castButton'), image0_color=(1, 0, 0, 1), image1_color=(0, 1, 0, 1), image2_color=(1, 1, 0, 1), image3_color=(0.8, 0.5, 0.5, 1), pos=(0, -0.05, -0.666), scale=(0.036, 1, 0.048))
        self.castGui.find('**/castButton').removeNode()
        self.arrow = self.castGui.find('**/arrow')
        self.arrowTip = self.arrow.find('**/arrowTip')
        self.arrowTail = self.arrow.find('**/arrowTail')
        self.arrow.reparentTo(self.castGui)
        self.arrow.setColorScale(0.9, 0.9, 0.1, 0.7)
        self.arrow.hide()
        self.jar = DirectLabel(parent=self.castGui, relief=None, text=str(self.av.getMoney()), text_scale=0.16, text_fg=(0.95, 0.95, 0, 1), text_font=ToontownGlobals.getSignFont(), pos=(-1.12, 0, -1.3))
        self.bucket = DirectLabel(parent=self.castGui, relief=None, text='', text_scale=0.09, text_fg=(0.95, 0.95, 0, 1), text_shadow=(0, 0, 0, 1), pos=(1.14, 0, -1.33))
        rodButtonWidth, rodButtonHeight = self.RodButtonSize
        self.rodButton = DirectButton(
            parent=self.castGui, relief=None,
            image_color=ToontownGlobals.GlobalDialogColor,
            image1_color=(1, 0.88, 0.5, 1),
            image2_color=(1, 0.97, 0.82, 1),
            image3_color=(0.72, 0.7, 0.58, 1),
            frameSize=(-rodButtonWidth * 0.5, rodButtonWidth * 0.5,
                       -rodButtonHeight * 0.5, rodButtonHeight * 0.5),
            text='', text_font=ToontownGlobals.getSignFont(),
            text_align=TextNode.ALeft, text_scale=0.058,
            text_fg=(0.12, 0.06, 0.01, 1), text3_fg=(0.4, 0.38, 0.32, 1),
            text_pos=(-rodButtonWidth * 0.105, -0.022),
            pos=self.RodButtonPos, command=self.__toggleRodMenu,
            **self.__dialogImageOptions(rodButtonWidth, rodButtonHeight))
        self.__updateFishTankGui()
        self.itemGui = NodePath('itemGui')
        self.itemFrame = DirectFrame(parent=self.itemGui, relief=None, geom=DGG.getDefaultDialogGeom(), geom_color=ToontownGlobals.GlobalDialogColor, geom_scale=(1, 1, 0.6), text=TTLocalizer.FishingItemFound, text_pos=(0, 0.2), text_scale=0.08, pos=(0, 0, 0.587))
        self.itemLabel = DirectLabel(parent=self.itemFrame, text='', text_scale=0.06, pos=(0, 0, -0.25))
        buttons = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        self.itemGuiCloseButton = DirectButton(parent=self.itemFrame, pos=(0.44, 0, -0.24), relief=None, image=(buttons.find('**/CloseBtn_UP'), buttons.find('**/CloseBtn_DN'), buttons.find('**/CloseBtn_Rllvr')), image_scale=(0.7, 1, 0.7), command=self.__itemGuiClose)
        buttons.removeNode()
        jarGui = loader.loadModel('phase_3.5/models/gui/jar_gui')
        bootGui = loader.loadModel('phase_4/models/gui/fishing_boot')
        packageGui = loader.loadModel('phase_3.5/models/gui/stickerbook_gui').find('**/package')
        self.itemJellybean = DirectFrame(parent=self.itemFrame, relief=None, image=jarGui, scale=0.5)
        self.itemBoot = DirectFrame(parent=self.itemFrame, relief=None, image=bootGui, scale=0.2)
        self.itemPackage = DirectFrame(parent=self.itemFrame, relief=None, image=packageGui, scale=0.25)
        self.itemJellybean.hide()
        self.itemBoot.hide()
        self.itemPackage.hide()
        self.failureDialog = TTDialog.TTGlobalDialog(dialogName=self.uniqueName('failureDialog'), doneEvent=self.uniqueName('failureDialog'), command=self.__userExit, message=TTLocalizer.FishingFailure, style=TTDialog.CancelOnly, cancelButtonText=TTLocalizer.FishingExit)
        self.failureDialog.hide()
        self.sellFishDialog = TTDialog.TTGlobalDialog(dialogName=self.uniqueName('sellFishDialog'), doneEvent=self.uniqueName('sellFishDialog'), command=self.__sellFish, message=TTLocalizer.FishBingoOfferToSellFish, style=TTDialog.YesNo)
        self.sellFishDialog.hide()
        self.sellFishConfirmDialog = TTDialog.TTGlobalDialog(dialogName=self.uniqueName('sellFishConfirmDialog'), doneEvent=self.uniqueName('sellFishConfirmDialog'), command=self.__sellFishConfirm, message=TTLocalizer.STOREOWNER_TROPHY, style=TTDialog.Acknowledge)
        self.sellFishConfirmDialog.hide()
        self.brokeDialog = TTDialog.TTGlobalDialog(dialogName=self.uniqueName('brokeDialog'), doneEvent=self.uniqueName('brokeDialog'), command=self.__userExit, message=TTLocalizer.FishingBroke, style=TTDialog.CancelOnly, cancelButtonText=TTLocalizer.FishingExit)
        self.brokeDialog.hide()
        self.howToDialog = TTDialog.TTGlobalDialog(dialogName=self.uniqueName('howToDialog'), doneEvent=self.uniqueName('howToDialog'), fadeScreen=0, message=TTLocalizer.FishingHowToFailed, style=TTDialog.Acknowledge)
        self.howToDialog['command'] = self.__hideHowTo
        self.howToDialog.setPos(-0.3, 0, 0.5)
        self.howToDialog.hide()
        self.madeGui = 1
        self.__buildRodMenu()
        self.__setRodSelectorEnabled(True)
        return

    def __setBingoCastGui(self):
        if self.pond.hasPondBingoManager():
            self.notify.debug('__setBingoCastGui: Has PondBing Manager %s' % self.pond.getPondBingoManager().getDoId())
            bucket = self.castGui.find('**/bucket')
            self.castGui.find('**/display_bucket').reparentTo(bucket)
            self.bucket.reparentTo(bucket)
            jar = self.castGui.find('**/jar')
            self.castGui.find('**/display_jar').reparentTo(jar)
            self.jar.reparentTo(jar)
            base.setCellsAvailable(base.rightCells, 0)
            bucket.setScale(0.9)
            bucket.setX(-1.9)
            bucket.setZ(-.11)
            jar.setScale(0.9)
            jar.setX(-.375)
            jar.setZ(-.135)
        else:
            self.notify.debug('__setItemFramePos: Has No Pond Bingo Manager')
            bucket = self.castGui.find('**/bucket')
            bucket.setScale(1)
            bucket.setPos(0, 0, 0)
            jar = self.castGui.find('**/jar')
            jar.setScale(1)
            jar.setPos(0, 0, 0)

    def resetCastGui(self):
        self.notify.debug('resetCastGui: Bingo Night Ends - resetting Gui')
        bucket = self.castGui.find('**/bucket')
        jar = self.castGui.find('**/jar')
        bucketPosInt = bucket.posInterval(5.0, Point3(0, 0, 0), startPos=bucket.getPos(), blendType='easeInOut')
        bucketScaleInt = bucket.scaleInterval(5.0, VBase3(1.0, 1.0, 1.0), startScale=bucket.getScale(), blendType='easeInOut')
        bucketTrack = Parallel(bucketPosInt, bucketScaleInt)
        jarPosInt = jar.posInterval(5.0, Point3(0, 0, 0), startPos=jar.getPos(), blendType='easeInOut')
        jarScaleInt = jar.scaleInterval(5.0, VBase3(1.0, 1.0, 1.0), startScale=jar.getScale(), blendType='easeInOut')
        jarTrack = Parallel(jarPosInt, jarScaleInt)
        self.guiTrack = Parallel(bucketTrack, jarTrack)
        self.guiTrack.start()

    def setCastGui(self):
        self.notify.debug('setCastGui: Bingo Night Starts - setting Gui')
        bucket = self.castGui.find('**/bucket')
        self.castGui.find('**/display_bucket').reparentTo(bucket)
        self.bucket.reparentTo(bucket)
        jar = self.castGui.find('**/jar')
        self.castGui.find('**/display_jar').reparentTo(jar)
        self.jar.reparentTo(jar)
        bucketPosInt = bucket.posInterval(3.0, Point3(-1.9, 0, -.11), startPos=bucket.getPos(), blendType='easeInOut')
        bucketScaleInt = bucket.scaleInterval(3.0, VBase3(0.9, 0.9, 0.9), startScale=bucket.getScale(), blendType='easeInOut')
        bucketTrack = Parallel(bucketPosInt, bucketScaleInt)
        jarPosInt = jar.posInterval(3.0, Point3(-.375, 0, -.135), startPos=jar.getPos(), blendType='easeInOut')
        jarScaleInt = jar.scaleInterval(3.0, VBase3(0.9, 0.9, 0.9), startScale=jar.getScale(), blendType='easeInOut')
        jarTrack = Parallel(jarPosInt, jarScaleInt)
        self.guiTrack = Parallel(bucketTrack, jarTrack)
        self.guiTrack.start()

    def setJarAmount(self, amount):
        if self.madeGui:
            money = int(self.jar['text']) + amount
            pocketMoney = min(money, self.av.getMaxMoney())
            self.jar.setProp('text', str(pocketMoney))

    def __unmakeGui(self):
        if not self.madeGui:
            return
        self.timer.destroy()
        del self.timer
        self.exitButton.destroy()
        self.castButton.destroy()
        if self.rodPreview is not None:
            self.rodPreview.removeNode()
            self.rodPreview = None
        for preview in self.rodMenuPreviews:
            preview.removeNode()
        self.rodMenuPreviews = []
        for button in self.rodMenuButtons:
            button.destroy()
        self.rodMenuButtons = []
        if self.rodMenuClose is not None:
            self.rodMenuClose.destroy()
            self.rodMenuClose = None
        if self.rodMenuTitle is not None:
            self.rodMenuTitle.destroy()
            self.rodMenuTitle = None
        if self.rodMenu is not None:
            self.rodMenu.destroy()
            self.rodMenu = None
        if self.rodButton is not None:
            self.rodButton.destroy()
            self.rodButton = None
        self.jar.destroy()
        self.bucket.destroy()
        self.itemFrame.destroy()
        self.itemGui.removeNode()
        self.failureDialog.cleanup()
        self.sellFishDialog.cleanup()
        self.sellFishConfirmDialog.cleanup()
        self.brokeDialog.cleanup()
        self.howToDialog.cleanup()
        self.castGui.removeNode()
        self.madeGui = 0

    def localAdjustingCastTask(self, state):
        self.getMouse()
        deltaX = self.mouseX - self.initMouseX
        deltaY = self.mouseY - self.initMouseY
        if deltaY >= 0:
            if self.power == 0:
                self.arrowTail.setScale(0.075, 0.075, 0)
                self.arrow.setR(0)
            self.castTrack.pause()
            return Task.cont
        dist = math.sqrt(deltaX * deltaX + deltaY * deltaY)
        delta = dist / 0.5
        self.power = max(min(abs(delta), 1.0), 0.0)
        self.castTrack.setT(0.2 + self.power * 0.7)
        angle = rad2Deg(math.atan(deltaX / deltaY))
        if self.power < 0.25:
            angle = angle * math.pow(self.power * 4, 3)
        if delta < 0:
            angle += 180
        minAngle = -FishGlobals.FishingAngleMax
        maxAngle = FishGlobals.FishingAngleMax
        if angle < minAngle:
            self.arrow.setColorScale(1, 0, 0, 1)
            angle = minAngle
        elif angle > maxAngle:
            self.arrow.setColorScale(1, 0, 0, 1)
            angle = maxAngle
        else:
            self.arrow.setColorScale(1, 1 - math.pow(self.power, 3), 0.1, 0.7)
        self.arrowTail.setScale(0.075, 0.075, self.power * 0.2)
        self.arrow.setR(angle)
        self.angleNP.setH(-angle)
        return Task.cont

    def localAdjustingCastTaskIndAxes(self, state):
        self.getMouse()
        deltaX = self.mouseX - self.initMouseX
        deltaY = self.mouseY - self.initMouseY
        self.power = max(min(abs(deltaY) * 1.5, 1.0), 0.0)
        self.castTrack.setT(0.4 + self.power * 0.5)
        angle = deltaX * -180.0
        self.angleNP.setH(self.startAngleNP - angle)
        return Task.cont

    def getMouse(self):
        if base.mouseWatcherNode.hasMouse():
            self.mouseX = base.mouseWatcherNode.getMouseX()
            self.mouseY = base.mouseWatcherNode.getMouseY()
        else:
            self.mouseX = 0
            self.mouseY = 0

    def createCastTrack(self):
        self.castTrack = Sequence(ActorInterval(self.av, 'castlong', playRate=4), ActorInterval(self.av, 'cast', startFrame=20), Func(self.av.loop, 'fish-neutral'))

    def startMoveBobTask(self):
        self.__showBob()
        taskMgr.add(self.moveBobTask, self.taskName('moveBobTask'))

    def moveBobTask(self, task):
        g = 32.2
        t = task.time
        vZero = self.power * self.vZeroMax
        angle = deg2Rad(self.power * self.angleMax)
        deltaY = vZero * math.cos(angle) * t
        deltaZ = vZero * math.sin(angle) * t - g * t * t / 2.0
        deltaPos = Point3(0, deltaY, deltaZ)
        self.bobStartPos = Point3(0.0, 3.0, 8.5)
        pos = self.bobStartPos + deltaPos
        self.bob.setPos(pos)
        if pos[2] < self.waterLevel:
            self.fsm.request('fishing')
            return Task.done
        else:
            return Task.cont

    def __showBob(self):
        self.__hideBob()
        self.bob.reparentTo(self.angleNP)
        self.bob.setPos(self.ptop, 0, 0, 0)
        self.av.update(0)

    def hitTarget(self):
        self.fsm.request('waitForAI')

    def enterOff(self):
        pass

    def exitOff(self):
        pass

    def enterWaiting(self, doAnimation = True):
        self.av.stopLookAround()
        self.__hideLine()
        self.track = Parallel()
        if doAnimation:
            toonTrack = Sequence(Func(self.av.setPlayRate, 1.0, 'run'), Func(self.av.loop, 'run'), LerpPosHprInterval(self.av, 1.0, Point3(0, 0, 0), Point3(0, 0, 0)), Func(self.__placeAvatar), Parallel(ActorInterval(self.av, 'pole'), Func(self.pole.pose, 'cast', 0), LerpScaleInterval(self.pole, duration=0.5, scale=1.0, startScale=0.01)), Func(self.av.loop, 'pole-neutral'))
            if self.localToonFishing:
                camera.wrtReparentTo(render)
                self.track.append(LerpPosHprInterval(nodePath=camera, other=self.av, duration=1.5, pos=Point3(0, -12, 15), hpr=VBase3(0, -38, 0), blendType='easeInOut'))
                toonTrack.append(Func(self.__showCastGui))
                toonTrack.append(Func(self.__setRodSelectorEnabled, True))
                toonTrack.append(Func(self.__initCastGui))
                if base.wantBingo:
                    self.__appendBingoMethod(toonTrack, self.pond.showBingoGui)
            self.track.append(toonTrack)
        else:
            self.__showCastGui()
            self.__setRodSelectorEnabled(True)
        self.track.start()

    def __appendBingoMethod(self, interval, callback):
        interval.append(Func(callback))

    def exitWaiting(self):
        self.track.finish()
        self.track = None
        return

    def enterLocalAdjusting(self, guiEvent = None):
        self.__setRodSelectorEnabled(False)
        if self.track:
            self.track.pause()
        if self.castTrack:
            self.castTrack.pause()
        self.power = 0.0
        self.firstCast = 0
        self.castButton['image0_color'] = Vec4(0, 1, 0, 1)
        self.castButton['text'] = ''
        self.av.stopLookAround()
        self.__hideLine()
        self.__hideBob()
        self.howToDialog.hide()
        castCost = FishGlobals.getCastCost(self.activeRod)
        if self.av.getMoney() < castCost:
            self.__hideCastGui()
            self.__showBroke()
            self.av.loop('pole-neutral')
            return
        if self.av.isFishTankFull():
            self.__hideCastGui()
            self.__showFishTankFull()
            self.av.loop('pole-neutral')
            return
        self.arrow.show()
        self.arrow.setColorScale(1, 1, 0, 0.7)
        self.startAngleNP = self.angleNP.getH()
        self.getMouse()
        self.initMouseX = self.mouseX
        self.initMouseY = self.mouseY
        self.__hideBob()
        if config.GetBool('fishing-independent-axes', 0):
            taskMgr.add(self.localAdjustingCastTaskIndAxes, self.taskName('adjustCastTask'))
        else:
            taskMgr.add(self.localAdjustingCastTask, self.taskName('adjustCastTask'))
        if base.wantBingo:
            bingoMgr = self.pond.getPondBingoManager()
            if bingoMgr:
                bingoMgr.castingStarted()

    def exitLocalAdjusting(self):
        taskMgr.remove(self.taskName('adjustCastTask'))
        self.castButton['image0_color'] = Vec4(1, 0, 0, 1)
        self.castButton['text'] = TTLocalizer.FishingCast
        self.arrow.hide()

    def enterLocalCasting(self):
        if self.power == 0.0 and len(self.av.fishCollection) == 0:
            self.__showHowTo(TTLocalizer.FishingHowToFailed)
            if self.castTrack:
                self.castTrack.pause()
            self.av.loop('pole-neutral')
            self.track = None
            return
        castCost = FishGlobals.getCastCost(self.activeRod)
        self.jar['text'] = str(max(self.av.getMoney() - castCost, 0))
        if not self.castTrack:
            self.createCastTrack()
        self.castTrack.pause()
        startT = 0.7 + (1 - self.power) * 0.3
        self.castTrack.start(startT)
        self.track = Sequence(Wait(1.2 - startT), Func(self.startMoveBobTask), Func(self.__showLineCasting))
        self.track.start()
        heading = self.angleNP.getH()
        self.d_doCast(self.power, heading)
        self.timer.countdown(FishGlobals.CastTimeout)
        return

    def exitLocalCasting(self):
        taskMgr.remove(self.taskName('moveBobTask'))
        if self.track:
            self.track.pause()
            self.track = None
        if self.castTrack:
            self.castTrack.pause()
        self.__hideLine()
        self.__hideBob()
        return

    def enterDistCasting(self, power, h):
        self.av.stopLookAround()
        self.__placeAvatar()
        self.__hideLine()
        self.__hideBob()
        self.angleNP.setH(h)
        self.power = power
        self.track = Parallel(Sequence(ActorInterval(self.av, 'cast'), Func(self.pole.pose, 'cast', 0), Func(self.av.loop, 'fish-neutral')), Sequence(Wait(1.0), Func(self.startMoveBobTask), Func(self.__showLineCasting)))
        self.track.start()

    def exitDistCasting(self):
        self.track.finish()
        self.track = None
        taskMgr.remove(self.taskName('moveBobTask'))
        self.__hideLine()
        self.__hideBob()
        return

    def enterFishing(self):
        if self.localToonFishing:
            self.track = Sequence(ActorInterval(self.av, 'cast'), Func(self.pole.pose, 'cast', 0), Func(self.av.loop, 'fish-neutral'))
            self.track.start(self.castTrack.getT())
        else:
            self.track = None
            self.av.loop('fish-neutral')
        self.__showBobFloat()
        self.__showLineWaiting()
        if self.localToonFishing:
            self.pond.startCheckingTargets(self, self.bob.getPos(render))
        return

    def exitFishing(self):
        if self.localToonFishing:
            self.pond.stopCheckingTargets()
        if self.track:
            self.track.finish()
            self.track = None
        return

    def enterWaitForAI(self):
        self.castButton['state'] = DGG.DISABLED
        self.__setRodSelectorEnabled(False)

    def exitWaitForAI(self):
        self.castButton['state'] = DGG.NORMAL

    def enterReward(self, code, itemDesc1, itemDesc2, itemDesc3):
        self.exitingReward = False
        self.__placeAvatar()
        self.bob.reparentTo(self.angleNP)
        self.bob.setZ(self.waterLevel)
        self.__showLineReeling()
        self.castTrack.pause()
        if self.localToonFishing:
            self.__showCastGui()
            self.__setRodSelectorEnabled(False)
            if code == FishGlobals.QuestItem:
                self.__showQuestItem(itemDesc1)
            elif code in (FishGlobals.FishItem, FishGlobals.FishItemNewEntry, FishGlobals.FishItemNewRecord):
                genus, species, weight = itemDesc1, itemDesc2, itemDesc3
                fish = FishBase.FishBase(genus, species, weight)
                self.__showFishItem(code, fish)
                if base.wantBingo:
                    self.pond.handleBingoCatch((genus, species))
            elif code == FishGlobals.BootItem:
                self.__showBootItem()
                if base.wantBingo:
                    self.pond.handleBingoCatch(FishGlobals.BingoBoot)
            elif code == FishGlobals.JellybeanItem:
                amount = itemDesc1
                self.__showJellybeanItem(amount)
            elif code == FishGlobals.OverTankLimit:
                self.__hideCastGui()
            else:
                self.__showFailureReason(code)
        self.track = Sequence(Parallel(ActorInterval(self.av, 'reel'), ActorInterval(self.pole, 'cast', startFrame=63, endFrame=127)), ActorInterval(self.av, 'reel-neutral'), Func(self.__hideLine), Func(self.__hideBob), ActorInterval(self.av, 'fish-again'), Func(self.av.loop, 'pole-neutral'))
        if self.localToonFishing:
            self.track.append(Func(self.__rewardRodSelectorReady))
        self.track.start()

    def cleanupFishPanel(self):
        if self.fishPanel:
            self.fishPanel.hide()
            self.fishPanel.destroy()
            self.fishPanel = None
        return

    def hideBootPanel(self):
        if self.madeGui and self.itemBoot:
            self.__itemGuiClose()

    def exitReward(self):
        self.exitingReward = True
        if self.localToonFishing:
            self.itemGui.detachNode()
            self.cleanupFishPanel()
        self.track.finish()
        self.track = None
        return

    def enterLeaving(self):
        if self.localToonFishing:
            self.__setRodSelectorEnabled(False)
            self.__hideCastGui()
            if base.wantBingo:
                self.pond.cleanupBingoMgr()
        self.av.stopLookAround()
        self.av.startLookAround()
        self.__placeAvatar()
        self.__hideLine()
        self.__hideBob()
        self.track = Sequence(Parallel(ActorInterval(self.av, 'fish-end'), Func(self.pole.pose, 'cast', 0), LerpScaleInterval(self.pole, duration=0.5, scale=0.01, startScale=1.0)), Func(self.__dropPole), Func(self.av.loop, 'neutral'))
        if self.localToonFishing:
            self.track.append(Func(self.fsm.requestFinalState))
        self.track.start()

    def exitLeaving(self):
        self.track.pause()
        self.track = None
        return

    def enterSellFish(self):
        self.castButton['state'] = DGG.DISABLED
        self.__setRodSelectorEnabled(False)
        self.__showSellFishDialog()
        self.__hideHowTo()

    def exitSellFish(self):
        self.castButton['state'] = DGG.NORMAL
        self.__setRodSelectorEnabled(True)
        self.__hideSellFishDialog()
        self.__hideSellFishConfirmDialog()

    def sellFishComplete(self, trophyResult, numFishCaught):
        for button in self.sellFishDialog.buttonList:
            button['state'] = DGG.NORMAL

        if self.localToonFishing:
            if trophyResult:
                self.__hideSellFishDialog()
                FishSellGUI.showPendingFishSaleJellybeanReward(TTLocalizer.STOREOWNER_THANKSFISH)
                self.__showSellFishConfirmDialog(numFishCaught)
            else:
                FishSellGUI.showPendingFishSaleJellybeanReward(TTLocalizer.STOREOWNER_THANKSFISH)
                self.fsm.request('waiting', [False])

    def __allowSellFish(self):
        if base.wantBingo:
            if self.pond.hasPondBingoManager():
                hoodId = base.cr.playGame.getPlaceId()
                if hoodId == ToontownGlobals.MyEstate:
                    return True
        return False
