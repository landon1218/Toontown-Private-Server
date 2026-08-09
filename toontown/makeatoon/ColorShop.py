from panda3d.core import *
from toontown.toon import ToonDNA
from toontown.toon import ColorPickerGui
from direct.fsm import StateData
from direct.gui.DirectGui import *
from panda3d.core import *
from .MakeAToonGlobals import *
from toontown.toonbase import TTLocalizer
from . import ShuffleButton
import random
from direct.directnotify import DirectNotifyGlobal

# Which ToonDNA parts each Custom Color target paints.  'Body' means the arms,
# matching what the preset Body arrows already control.
CUSTOM_TARGETS = (('all', TTLocalizer.ColorShopCustomTargetAll,
                   (ToonDNA.CUSTOM_HEAD, ToonDNA.CUSTOM_ARM, ToonDNA.CUSTOM_LEG)),
                  ('head', TTLocalizer.ColorShopCustomTargetHead, (ToonDNA.CUSTOM_HEAD,)),
                  ('body', TTLocalizer.ColorShopCustomTargetBody, (ToonDNA.CUSTOM_ARM,)),
                  ('legs', TTLocalizer.ColorShopCustomTargetLegs, (ToonDNA.CUSTOM_LEG,)))

class ColorShop(StateData.StateData):
    notify = DirectNotifyGlobal.directNotify.newCategory('ColorShop')

    def __init__(self, doneEvent):
        StateData.StateData.__init__(self, doneEvent)
        # The GUI is loaded before this shop is entered.  Keep the active
        # Toon state explicit so delayed slider events cannot operate on a
        # DNA object that has not been assigned yet (or belongs to a shop that
        # has already exited).
        self.toon = None
        self.dna = None
        self.colorAll = 1
        return

    def getGenderColorList(self, dna):
        if dna.getGender() == 'm':
            return ToonDNA.defaultBoyColorList
        else:
            return ToonDNA.defaultGirlColorList

    def enter(self, toon, shopsVisited = []):
        base.disableMouse()
        self.toon = toon
        self.dna = toon.getStyle()
        # ColorPickerGui exists for the lifetime of Make-a-Toon, but its live
        # preview callback should only be connected while this shop owns a
        # valid Toon and DNA.
        self.customPicker.callback = self.__customColorChanged
        self.customPicker.deactivate()
        colorList = self.getGenderColorList(self.dna)
        try:
            self.headChoice = colorList.index(self.dna.headColor)
            self.armChoice = colorList.index(self.dna.armColor)
            self.legChoice = colorList.index(self.dna.legColor)
        except:
            self.headChoice = random.choice(colorList)
            self.armChoice = self.headChoice
            self.legChoice = self.headChoice
            self.__swapHeadColor(0)
            self.__swapArmColor(0)
            self.__swapLegColor(0)

        self.startColor = 0
        self.acceptOnce('last', self.__handleBackward)
        self.acceptOnce('next', self.__handleForward)
        choicePool = [self.getGenderColorList(self.dna), self.getGenderColorList(self.dna), self.getGenderColorList(self.dna)]
        self.shuffleButton.setChoicePool(choicePool)
        self.accept(self.shuffleFetchMsg, self.changeColor)
        self.acceptOnce('MAT-newToonCreated', self.shuffleButton.cleanHistory)
        # Always open on the preset arrows; any custom colors already on the
        # DNA stay applied, they're just not being edited yet.
        self.__setCustomMode(False)

    def showButtons(self):
        self.parentFrame.show()

    def hideButtons(self):
        self.parentFrame.hide()

    def exit(self):
        self.ignore('last')
        self.ignore('next')
        self.ignore('enter')
        self.ignore(self.shuffleFetchMsg)
        # Disconnect first so queued DirectSlider work cannot race the state
        # cleanup below.
        self.customPicker.deactivate()
        self.customPicker.callback = None
        self.toon = None
        self.dna = None
        self.hideButtons()

    def load(self):
        self.gui = loader.loadModel('phase_3/models/gui/tt_m_gui_mat_mainGui')
        guiRArrowUp = self.gui.find('**/tt_t_gui_mat_arrowUp')
        guiRArrowRollover = self.gui.find('**/tt_t_gui_mat_arrowUp')
        guiRArrowDown = self.gui.find('**/tt_t_gui_mat_arrowDown')
        guiRArrowDisabled = self.gui.find('**/tt_t_gui_mat_arrowDisabled')
        shuffleFrame = self.gui.find('**/tt_t_gui_mat_shuffleFrame')
        shuffleArrowUp = self.gui.find('**/tt_t_gui_mat_shuffleArrowUp')
        shuffleArrowDown = self.gui.find('**/tt_t_gui_mat_shuffleArrowDown')
        shuffleArrowRollover = self.gui.find('**/tt_t_gui_mat_shuffleArrowUp')
        shuffleArrowDisabled = self.gui.find('**/tt_t_gui_mat_shuffleArrowDisabled')
        self.parentFrame = DirectFrame(relief=DGG.RAISED, pos=(0.98, 0, 0.416), frameColor=(1, 0, 0, 0))
        self.toonFrame = DirectFrame(parent=self.parentFrame, image=shuffleFrame, image_scale=halfButtonInvertScale, relief=None, pos=(0, 0, -0.073), hpr=(0, 0, 0), scale=1.3, frameColor=(1, 1, 1, 1), text=TTLocalizer.ColorShopToon, text_scale=TTLocalizer.CStoonFrame, text_pos=(-0.001, -0.015), text_fg=(1, 1, 1, 1))
        self.allLButton = DirectButton(parent=self.toonFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonScale, image1_scale=halfButtonHoverScale, image2_scale=halfButtonHoverScale, pos=(-0.2, 0, 0), command=self.__swapAllColor, extraArgs=[-1])
        self.allRButton = DirectButton(parent=self.toonFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonInvertScale, image1_scale=halfButtonInvertHoverScale, image2_scale=halfButtonInvertHoverScale, pos=(0.2, 0, 0), command=self.__swapAllColor, extraArgs=[1])
        self.headFrame = DirectFrame(parent=self.parentFrame, image=shuffleFrame, image_scale=halfButtonInvertScale, relief=None, pos=(0, 0, -0.3), hpr=(0, 0, 2), scale=0.9, frameColor=(1, 1, 1, 1), text=TTLocalizer.ColorShopHead, text_scale=0.0625, text_pos=(-0.001, -0.015), text_fg=(1, 1, 1, 1))
        self.headLButton = DirectButton(parent=self.headFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonScale, image1_scale=halfButtonHoverScale, image2_scale=halfButtonHoverScale, pos=(-0.2, 0, 0), command=self.__swapHeadColor, extraArgs=[-1])
        self.headRButton = DirectButton(parent=self.headFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonInvertScale, image1_scale=halfButtonInvertHoverScale, image2_scale=halfButtonInvertHoverScale, pos=(0.2, 0, 0), command=self.__swapHeadColor, extraArgs=[1])
        self.bodyFrame = DirectFrame(parent=self.parentFrame, image=shuffleFrame, image_scale=halfButtonScale, relief=None, pos=(0, 0, -0.5), hpr=(0, 0, -2), scale=0.9, frameColor=(1, 1, 1, 1), text=TTLocalizer.ColorShopBody, text_scale=0.0625, text_pos=(-0.001, -0.015), text_fg=(1, 1, 1, 1))
        self.armLButton = DirectButton(parent=self.bodyFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonScale, image1_scale=halfButtonHoverScale, image2_scale=halfButtonHoverScale, pos=(-0.2, 0, 0), command=self.__swapArmColor, extraArgs=[-1])
        self.armRButton = DirectButton(parent=self.bodyFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonInvertScale, image1_scale=halfButtonInvertHoverScale, image2_scale=halfButtonInvertHoverScale, pos=(0.2, 0, 0), command=self.__swapArmColor, extraArgs=[1])
        self.legsFrame = DirectFrame(parent=self.parentFrame, image=shuffleFrame, image_scale=halfButtonInvertScale, relief=None, pos=(0, 0, -0.7), hpr=(0, 0, 3), scale=0.9, frameColor=(1, 1, 1, 1), text=TTLocalizer.ColorShopLegs, text_scale=0.0625, text_pos=(-0.001, -0.015), text_fg=(1, 1, 1, 1))
        self.legLButton = DirectButton(parent=self.legsFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonScale, image1_scale=halfButtonHoverScale, image2_scale=halfButtonHoverScale, pos=(-0.2, 0, 0), command=self.__swapLegColor, extraArgs=[-1])
        self.legRButton = DirectButton(parent=self.legsFrame, relief=None, image=(shuffleArrowUp,
         shuffleArrowDown,
         shuffleArrowRollover,
         shuffleArrowDisabled), image_scale=halfButtonInvertScale, image1_scale=halfButtonInvertHoverScale, image2_scale=halfButtonInvertHoverScale, pos=(0.2, 0, 0), command=self.__swapLegColor, extraArgs=[1])
        self.__loadCustomGui()
        self.parentFrame.hide()
        self.shuffleFetchMsg = 'ColorShopShuffle'
        self.shuffleButton = ShuffleButton.ShuffleButton(self, self.shuffleFetchMsg)
        return

    def __loadCustomGui(self):
        """Build the Custom Color view that swaps in for the preset arrows."""
        buttons = loader.loadModel('phase_3/models/gui/quit_button')
        buttonGeom = (buttons.find('**/QuitBtn_UP'),
                      buttons.find('**/QuitBtn_DN'),
                      buttons.find('**/QuitBtn_RLVR'))
        self.customToggle = DirectButton(parent=self.parentFrame,
                                         relief=None,
                                         image=buttonGeom,
                                         image_scale=(0.9, 1, 1.1),
                                         text=TTLocalizer.ColorShopCustomColor,
                                         text_scale=0.05,
                                         text_pos=(0, -0.015),
                                         pos=(0, 0, -0.88),
                                         command=self.__toggleCustomMode)
        self.customFrame = DirectFrame(parent=self.parentFrame,
                                       relief=None,
                                       pos=(0, 0, -0.16))
        self.targetButtons = {}
        for i, (key, label, parts) in enumerate(CUSTOM_TARGETS):
            self.targetButtons[key] = DirectButton(parent=self.customFrame,
                                                   relief=None,
                                                   image=buttonGeom,
                                                   image_scale=(0.42, 1, 0.85),
                                                   text=label,
                                                   text_scale=0.042,
                                                   text_pos=(0, -0.012),
                                                   pos=(-0.24 + i * 0.16, 0, 0),
                                                   command=self.__setCustomTarget,
                                                   extraArgs=[key])
        self.customPicker = ColorPickerGui.ColorPickerGui(parent=self.customFrame,
                                                          color=(1.0, 1.0, 1.0),
                                                          # Connected in enter() only after
                                                          # a valid Toon/DNA is available.
                                                          callback=None,
                                                          # Make-A-Toon bodies may
                                                          # not be black or white.
                                                          restrictBodyColor=True,
                                                          pos=(0, 0, -0.22))
        self.customFrame.hide()
        self.customMode = False
        self.customTarget = 'all'
        buttons.removeNode()

    def unload(self):
        self.gui.removeNode()
        del self.gui
        self.customPicker.destroy()
        for button in list(self.targetButtons.values()):
            button.destroy()
        self.targetButtons = {}
        self.customFrame.destroy()
        self.customToggle.destroy()
        del self.customPicker
        del self.customFrame
        del self.customToggle
        self.parentFrame.destroy()
        self.toonFrame.destroy()
        self.headFrame.destroy()
        self.bodyFrame.destroy()
        self.legsFrame.destroy()
        self.headLButton.destroy()
        self.headRButton.destroy()
        self.armLButton.destroy()
        self.armRButton.destroy()
        self.legLButton.destroy()
        self.legRButton.destroy()
        self.allLButton.destroy()
        self.allRButton.destroy()
        del self.parentFrame
        del self.toonFrame
        del self.headFrame
        del self.bodyFrame
        del self.legsFrame
        del self.headLButton
        del self.headRButton
        del self.armLButton
        del self.armRButton
        del self.legLButton
        del self.legRButton
        del self.allLButton
        del self.allRButton
        self.shuffleButton.unload()
        self.ignore('MAT-newToonCreated')

    def __swapAllColor(self, offset):
        colorList = self.getGenderColorList(self.dna)
        length = len(colorList)
        choice = (self.headChoice + offset) % length
        self.__updateScrollButtons(choice, length, self.allLButton, self.allRButton)
        self.__swapHeadColor(offset)
        oldArmColorIndex = colorList.index(self.toon.style.armColor)
        oldLegColorIndex = colorList.index(self.toon.style.legColor)
        self.__swapArmColor(choice - oldArmColorIndex)
        self.__swapLegColor(choice - oldLegColorIndex)

    def __swapHeadColor(self, offset):
        colorList = self.getGenderColorList(self.dna)
        length = len(colorList)
        self.headChoice = (self.headChoice + offset) % length
        self.__updateScrollButtons(self.headChoice, length, self.headLButton, self.headRButton)
        newColor = colorList[self.headChoice]
        self.dna.headColor = newColor
        self.__clearCustomColor(ToonDNA.CUSTOM_HEAD)
        self.toon.swapToonColor(self.dna)

    def __swapArmColor(self, offset):
        colorList = self.getGenderColorList(self.dna)
        length = len(colorList)
        self.armChoice = (self.armChoice + offset) % length
        self.__updateScrollButtons(self.armChoice, length, self.armLButton, self.armRButton)
        newColor = colorList[self.armChoice]
        self.dna.armColor = newColor
        self.__clearCustomColor(ToonDNA.CUSTOM_ARM)
        self.toon.swapToonColor(self.dna)

    def __swapLegColor(self, offset):
        colorList = self.getGenderColorList(self.dna)
        length = len(colorList)
        self.legChoice = (self.legChoice + offset) % length
        self.__updateScrollButtons(self.legChoice, length, self.legLButton, self.legRButton)
        newColor = colorList[self.legChoice]
        self.dna.legColor = newColor
        self.__clearCustomColor(ToonDNA.CUSTOM_LEG)
        self.toon.swapToonColor(self.dna)

    # --- custom color ------------------------------------------------------

    def __presetFrames(self):
        return (self.toonFrame, self.headFrame, self.bodyFrame, self.legsFrame)

    def __toggleCustomMode(self):
        self.__setCustomMode(not self.customMode)

    def __setCustomMode(self, on):
        self.customMode = on
        if on:
            for frame in self.__presetFrames():
                frame.hide()
            self.customFrame.show()
            self.customToggle['text'] = TTLocalizer.ColorShopPresetColors
            self.__setCustomTarget(self.customTarget)
            self.customPicker.activate()
        else:
            self.customPicker.deactivate()
            self.customFrame.hide()
            for frame in self.__presetFrames():
                frame.show()
            self.customToggle['text'] = TTLocalizer.ColorShopCustomColor

    def __setCustomTarget(self, key):
        self.customTarget = key
        for otherKey, button in list(self.targetButtons.items()):
            # Selected target is called out in yellow.
            button['text_fg'] = (1, 0.9, 0.3, 1) if otherKey == key else (1, 1, 1, 1)
        self.__syncPicker()

    def __syncPicker(self):
        """Point the picker at whatever the current target is wearing."""
        if not self.customMode:
            return
        parts = dict([(k, p) for k, _l, p in CUSTOM_TARGETS])[self.customTarget]
        # For 'all' the head is representative of the group.
        part = parts[0]
        color = self.dna.getCustomColor(part)
        if color is None:
            color = {ToonDNA.CUSTOM_HEAD: self.dna.getHeadColor,
                     ToonDNA.CUSTOM_ARM: self.dna.getArmColor,
                     ToonDNA.CUSTOM_LEG: self.dna.getLegColor}[part]()
        self.customPicker.setColor(color, notify=False)

    def __customColorChanged(self, color):
        # DirectSlider commands are messenger-driven and may already be queued
        # while Make-a-Toon is changing states.  Ignore any stale command once
        # this shop no longer owns a Toon.
        if self.toon is None or self.dna is None:
            return
        parts = dict([(k, p) for k, _l, p in CUSTOM_TARGETS])[self.customTarget]
        for part in parts:
            self.dna.setCustomColor(part, color)
        self.toon.swapToonColor(self.dna)

    def __clearCustomColor(self, part):
        """Preset arrows and shuffle take a part back off its custom color."""
        self.dna.setCustomColor(part, None)

    def __updateScrollButtons(self, choice, length, lButton, rButton):
        if choice == (self.startColor - 1) % length:
            rButton['state'] = DGG.DISABLED
        else:
            rButton['state'] = DGG.NORMAL
        if choice == self.startColor % length:
            lButton['state'] = DGG.DISABLED
        else:
            lButton['state'] = DGG.NORMAL

    def __handleForward(self):
        self.doneStatus = 'next'
        messenger.send(self.doneEvent)

    def __handleBackward(self):
        self.doneStatus = 'last'
        messenger.send(self.doneEvent)

    def changeColor(self):
        self.notify.debug('Entering changeColor')
        colorList = self.getGenderColorList(self.dna)
        newChoice = self.shuffleButton.getCurrChoice()
        newHeadColorIndex = colorList.index(newChoice[0])
        newArmColorIndex = colorList.index(newChoice[1])
        newLegColorIndex = colorList.index(newChoice[2])
        oldHeadColorIndex = colorList.index(self.toon.style.headColor)
        oldArmColorIndex = colorList.index(self.toon.style.armColor)
        oldLegColorIndex = colorList.index(self.toon.style.legColor)
        self.__swapHeadColor(newHeadColorIndex - oldHeadColorIndex)
        if self.colorAll:
            self.__swapArmColor(newHeadColorIndex - oldArmColorIndex)
            self.__swapLegColor(newHeadColorIndex - oldLegColorIndex)
        else:
            self.__swapArmColor(newArmColorIndex - oldArmColorIndex)
            self.__swapLegColor(newLegColorIndex - oldLegColorIndex)
        # Shuffling assigns preset colors, so the picker's swatch would
        # otherwise be showing a color the Toon is no longer wearing.
        self.__syncPicker()

    def getCurrToonSetting(self):
        return [self.dna.headColor, self.dna.armColor, self.dna.legColor]
