from .PurchaseBase import *
from toontown.toonbase import ToontownTimer
COUNT_UP_RATE = 0.15
DELAY_BEFORE_COUNT_UP = 1.25
DELAY_AFTER_COUNT_UP = 1.75
COUNT_DOWN_RATE = 0.075
DELAY_AFTER_COUNT_DOWN = 0.0
DELAY_AFTER_CELEBRATE = 3.0

class ClerkPurchase(PurchaseBase):
    activateMode = 'storePurchase'

    def __init__(self, toon, remain, doneEvent):
        PurchaseBase.__init__(self, toon, doneEvent)
        self.remain = remain

    # Placed against the widened gag-shop panel (InventoryNew.StorePurchase*);
    # the jar, the status line and the two usual buttons come from PurchaseBase.
    # Done Shopping drops into the recessed slot in the panel's right column.
    #
    # The image scale is per-axis on purpose: aspect2d is pinned to 4:3 in
    # etc/Configrc.prc while the window is wider than that, so the button is
    # squeezed back into its slot independently of text_scale, which keeps the
    # label readable.
    DoneButtonPos = (1.06, 0, 0.0113)
    DoneButtonImageScale = (0.6613, 1, 0.894)
    DoneButtonTextScale = 0.045

    def load(self):
        # Use the same purchase GUI model as the trolley reward screen.
        # The old gag_shop_purchase_gui model can load with missing/white
        # texture cards in some interiors, which is why the direct clerk
        # shop looked like a giant white panel while the trolley shop did not.
        purchaseModels = loader.loadModel('phase_4/models/gui/purchase_gui')
        PurchaseBase.load(self, purchaseModels)
        self.backToPlayground = DirectButton(parent=self.frame, relief=None, pos=self.DoneButtonPos, image=(purchaseModels.find('**/PurchScrn_BTN_UP'), purchaseModels.find('**/PurchScrn_BTN_DN'), purchaseModels.find('**/PurchScrn_BTN_RLVR')), image_scale=self.DoneButtonImageScale, text=TTLocalizer.GagShopDoneShopping, text_fg=(0, 0.1, 0.7, 1), text_scale=self.DoneButtonTextScale, text_pos=(0, 0.015, 0), command=self.__handleBackToPlayground)
        self.timer = ToontownTimer.ToontownTimer()
        self.timer.reparentTo(self.frame)
        self.timer.posInTopRightCorner()
        purchaseModels.removeNode()
        return

    def unload(self):
        PurchaseBase.unload(self)
        del self.backToPlayground
        del self.timer

    def getPanelFrame(self):
        return self.toon.inventory.storePurchaseFrame

    def __handleBackToPlayground(self):
        self.toon.inventory.reparentTo(hidden)
        self.toon.inventory.hide()
        self.handleDone(0)

    def __timerExpired(self):
        self.handleDone(0)

    def enterPurchase(self):
        PurchaseBase.enterPurchase(self)
        self.backToPlayground.reparentTo(self.getPanelFrame())
        self.timer.countdown(self.remain, self.__timerExpired)

    def exitPurchase(self):
        PurchaseBase.exitPurchase(self)
        self.backToPlayground.reparentTo(self.frame)
        self.ignore('purchaseStateChange')
