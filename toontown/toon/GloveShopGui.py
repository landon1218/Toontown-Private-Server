"""The panel Mitts Malone puts up when a Toon comes in for new gloves.

The panel is a live preview: as the sliders move, the local Toon's gloves
change immediately so the player is choosing against the real model rather than
a swatch.  Nothing is sent to the server until Buy is pressed, and the caller
is responsible for restoring the original gloves if the player backs out (see
DistributedNPCGloveShop.__restorePreview).
"""

from panda3d.core import TextNode
from direct.gui.DirectGui import DirectFrame, DirectButton, DirectLabel, DGG

from toontown.toon import ColorPickerGui
from toontown.toon import GloveShopGlobals
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownGlobals

PANEL_POS = (0.0, 0.0, 0.0)
PANEL_SCALE = 0.85


class GloveShopGui(DirectFrame):

    def __init__(self, color, changeCallback, buyCallback, cancelCallback, canAfford = True, parent = None, **kw):
        gui = loader.loadModel('phase_3/models/gui/dialog_box_gui')
        buttons = loader.loadModel('phase_3/models/gui/quit_button')
        optiondefs = (('relief', None, None),
                      ('image', gui, None),
                      ('image_scale', (1.1, 1.0, 1.5), None),
                      ('pos', PANEL_POS, None),
                      ('scale', PANEL_SCALE, None))
        self.defineoptions(kw, optiondefs)
        DirectFrame.__init__(self, parent if parent is not None else aspect2d)
        self.initialiseoptions(GloveShopGui)
        self.buyCallback = buyCallback
        self.cancelCallback = cancelCallback
        DirectLabel(parent=self,
                    relief=None,
                    text=TTLocalizer.GloveShopTitle,
                    text_scale=0.085,
                    text_font=ToontownGlobals.getSignFont(),
                    text_fg=(0.3, 0.15, 0.5, 1),
                    pos=(0, 0, 0.53))
        self.picker = ColorPickerGui.ColorPickerGui(parent=self,
                                                    color=color,
                                                    callback=changeCallback,
                                                    # Gloves may be any color at
                                                    # all, black and white included.
                                                    restrictBodyColor=False,
                                                    pos=(0, 0, 0.06))
        self.picker.activate()
        self.priceLabel = DirectLabel(parent=self,
                                      relief=None,
                                      text=TTLocalizer.GloveShopCost % GloveShopGlobals.GLOVE_COLOR_COST,
                                      text_scale=0.06,
                                      text_fg=(0.1, 0.1, 0.1, 1),
                                      pos=(0, 0, -0.42))
        buttonGeom = (buttons.find('**/QuitBtn_UP'),
                      buttons.find('**/QuitBtn_DN'),
                      buttons.find('**/QuitBtn_RLVR'))
        self.buyButton = DirectButton(parent=self,
                                      relief=None,
                                      image=buttonGeom,
                                      image_scale=(0.7, 1, 1),
                                      text=TTLocalizer.GloveShopBuy,
                                      text_scale=0.055,
                                      text_pos=(0, -0.015),
                                      pos=(-0.22, 0, -0.56),
                                      command=self.__handleBuy)
        self.cancelButton = DirectButton(parent=self,
                                         relief=None,
                                         image=buttonGeom,
                                         image_scale=(0.7, 1, 1),
                                         text=TTLocalizer.GloveShopCancel,
                                         text_scale=0.055,
                                         text_pos=(0, -0.015),
                                         pos=(0.22, 0, -0.56),
                                         command=self.__handleCancel)
        if not canAfford:
            self.buyButton['state'] = DGG.DISABLED
            self.priceLabel['text'] = TTLocalizer.GloveShopNotEnough % GloveShopGlobals.GLOVE_COLOR_COST
            self.priceLabel['text_fg'] = (0.6, 0.1, 0.1, 1)
        gui.removeNode()
        buttons.removeNode()

    def __handleBuy(self):
        if self.buyCallback:
            self.buyCallback(self.picker.getColorBytes())

    def __handleCancel(self):
        if self.cancelCallback:
            self.cancelCallback()

    def destroy(self):
        self.buyCallback = None
        self.cancelCallback = None
        if self.picker:
            self.picker.destroy()
            self.picker = None
        DirectFrame.destroy(self)
