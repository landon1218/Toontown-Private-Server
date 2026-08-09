from panda3d.core import *
from direct.fsm import StateData
from direct.gui.DirectGui import *
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownGlobals
from toontown.toon import ToonDNA
from toontown.toon import Toon
from .MakeAToonGlobals import *
from direct.directnotify import DirectNotifyGlobal
import random

class GenderShop(StateData.StateData):
    notify = DirectNotifyGlobal.directNotify.newCategory('GenderShop')

    def __init__(self, makeAToon, doneEvent):
        StateData.StateData.__init__(self, doneEvent)
        self.shopsVisited = []
        self.toon = None
        self.gender = 'm'
        self.makeAToon = makeAToon
        self.girlDisabledLabels = []
        return

    def enter(self):
        base.disableMouse()
        self.accept('next', self.__handleForward)
        return None

    def showButtons(self):
        return None

    def exit(self):
        self.ignore('next')

    def load(self):
        gui = loader.loadModel('phase_3/models/gui/tt_m_gui_mat_mainGui')
        guiBoyUp = gui.find('**/tt_t_gui_mat_boyUp')
        guiBoyDown = gui.find('**/tt_t_gui_mat_boyDown')
        guiGirlUp = gui.find('**/tt_t_gui_mat_girlUp')
        guiGirlDown = gui.find('**/tt_t_gui_mat_girlDown')
        self.boyButton = DirectButton(relief=None, image=(guiBoyUp,
         guiBoyDown,
         guiBoyUp,
         guiBoyDown), image_scale=halfButtonScale, image1_scale=halfButtonHoverScale, image2_scale=halfButtonHoverScale, pos=(-0.4, 0, -0.8), command=self.createRandomBoy, text=('',
         TTLocalizer.GenderShopBoyButtonText,
         TTLocalizer.GenderShopBoyButtonText,
         ''), text_font=ToontownGlobals.getInterfaceFont(), text_scale=0.08, text_pos=(0, 0.19), text_fg=(1, 1, 1, 1), text_shadow=(0, 0, 0, 1))
        self.boyButton.hide()
        self.girlButton = DirectButton(relief=None, image=(guiGirlUp,
         guiGirlDown,
         guiGirlUp,
         guiGirlUp), image_scale=halfButtonScale, image1_scale=halfButtonHoverScale, image2_scale=halfButtonHoverScale, image3_color=Vec4(0.35, 0.35, 0.35, 0.72), pos=(0.4, 0, -0.8), command=self.createRandomGirl, text=('',
         '',
         '',
         ''), text_font=ToontownGlobals.getInterfaceFont(), text_scale=0.08, text_pos=(0, 0.19), text_fg=(0.65, 0.65, 0.65, 1), text_shadow=(0, 0, 0, 1), state=DGG.DISABLED)
        self.girlDisabledLabels = [self.__makeGirlDisabledLabel(TTLocalizer.GenderShopNoGirlzNo, (-0.22, 0, 0.22), 0.105, 12),
         self.__makeGirlDisabledLabel(TTLocalizer.GenderShopNoGirlzGirlz, (0.19, 0, 0.23), 0.09, -8),
         self.__makeGirlDisabledLabel(TTLocalizer.GenderShopNoGirlzAllowed, (0, 0, -0.28), 0.078, 0)]
        self.girlButton.hide()
        gui.removeNode()
        del gui
        self.toon = None
        return

    def unload(self):
        for label in self.girlDisabledLabels:
            label.destroy()
        self.boyButton.destroy()
        self.girlButton.destroy()
        del self.girlDisabledLabels
        del self.boyButton
        del self.girlButton
        if self.toon:
            self.toon.delete()
        self.makeAToon = None
        return

    def setGender(self, choice):
        self.__setGender(choice)

    def __setGender(self, choice):
        self.gender = 'm'
        if self.toon:
            self.gender = self.toon.style.gender
        messenger.send(self.doneEvent)

    def hideButtons(self):
        self.boyButton.hide()
        self.girlButton.hide()

    def showButtons(self):
        self.boyButton.show()
        self.girlButton.show()
        self.girlButton['state'] = DGG.DISABLED

    def __makeGirlDisabledLabel(self, text, pos, scale, roll):
        label = DirectLabel(parent=self.girlButton, relief=None, text=text, text_font=ToontownGlobals.getSignFont(), text_scale=scale, text_pos=(0, 0), text_fg=(1, 0.92, 0.2, 1), text_shadow=(0.45, 0.25, 0, 1), pos=pos)
        label.setR(roll)
        label.setBin('fixed', 60)
        return label

    def createRandomBoy(self):
        self._createRandomToon('m')

    def createRandomGirl(self):
        # Girl Toon animation support is not implemented in this overhaul yet.
        # Keep the button disabled and refuse female DNA even if this method is
        # called directly from a script or hotkey.
        self.notify.info('Girl Toon creation is disabled: girl animations are not implemented.')
        return None

    def _createRandomToon(self, gender):
        if self.toon:
            self.toon.stopBlink()
            self.toon.stopLookAroundNow()
            self.toon.delete()
        self.dna = ToonDNA.ToonDNA()
        self.dna.newToonRandom(gender=gender, stage=1)
        self.toon = Toon.Toon()
        self.toon.setDNA(self.dna)
        self.toon.useLOD(1000)
        self.toon.setNameVisible(0)
        self.toon.startBlink()
        self.toon.startLookAround()
        self.toon.reparentTo(render)
        self.toon.setPos(self.makeAToon.toonPosition)
        self.toon.setHpr(self.makeAToon.toonHpr)
        self.toon.setScale(self.makeAToon.toonScale)
        self.toon.loop('neutral')
        self.makeAToon.setNextButtonState(DGG.NORMAL)
        self.makeAToon.setToon(self.toon)
        messenger.send('MAT-newToonCreated')

    def __handleForward(self):
        self.doneStatus = 'next'
        messenger.send(self.doneEvent)
