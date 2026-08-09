from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectButton, DirectFrame, DirectLabel
from direct.showbase.DirectObject import DirectObject
from toontown.estate import HouseGlobals
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownGlobals


class HouseInventoryGUI(DirectObject):

    def __init__(self, doneCallback):
        DirectObject.__init__(self)
        self.doneCallback = doneCallback
        self.buttons = {}
        self.frame = DirectFrame(
            parent=aspect2d,
            relief=DGG.RAISED,
            frameColor=(0.82, 0.72, 0.52, 1),
            frameSize=(-0.78, 0.78, -0.68, 0.68),
            pos=(0, 0, 0))
        DirectLabel(
            parent=self.frame,
            relief=None,
            text=TTLocalizer.HouseInventoryTitle,
            text_font=ToontownGlobals.getSignFont(),
            text_scale=0.09,
            pos=(0, 0, 0.56))
        self.status = DirectLabel(
            parent=self.frame,
            relief=None,
            text='',
            text_font=ToontownGlobals.getInterfaceFont(),
            text_scale=0.055,
            text_wordwrap=24,
            pos=(0, 0, -0.49))
        self.closeButton = DirectButton(
            parent=self.frame,
            relief=DGG.RAISED,
            text=TTLocalizer.lClose,
            text_scale=0.055,
            frameSize=(-1.2, 1.2, -0.45, 0.65),
            pos=(0, 0, -0.61),
            command=self.destroy)
        self.accept('houseEquipResponse', self.__handleEquipResponse)
        self.accept('exitHouse', self.destroy)
        self.__makeButtons()

    def __makeButtons(self):
        houseOrder = (
            HouseGlobals.HOUSE_DEFAULT,
            HouseGlobals.HOUSE_CABIN,
            HouseGlobals.HOUSE_TIKI,
            HouseGlobals.HOUSE_TEEPEE,
            HouseGlobals.HOUSE_CASTLE,
            HouseGlobals.HOUSE_CUPCAKE)
        inventory = base.localAvatar.getHouseInventory()
        row = 0
        for houseType in houseOrder:
            if houseType not in inventory:
                continue
            button = DirectButton(
                parent=self.frame,
                relief=DGG.RAISED,
                text='',
                text_scale=0.06,
                frameSize=(-5.5, 5.5, -0.55, 0.65),
                pos=(0, 0, 0.38 - row * 0.145),
                command=self.__equipHouse,
                extraArgs=[houseType])
            self.buttons[houseType] = button
            row += 1
        self.refresh()

    def refresh(self):
        equippedType = base.localAvatar.getHouseType()
        for houseType, button in self.buttons.items():
            houseName = TTLocalizer.HouseNames[houseType]
            if houseType == equippedType:
                button['text'] = TTLocalizer.HouseInventoryEquipped % houseName
                button['state'] = DGG.DISABLED
            else:
                button['text'] = TTLocalizer.HouseInventoryEquip % houseName
                button['state'] = DGG.NORMAL

    def __equipHouse(self, houseType):
        catalogManager = getattr(base.cr, 'catalogManager', None)
        if not catalogManager:
            self.status['text'] = TTLocalizer.HouseInventoryUnavailable
            return
        for button in self.buttons.values():
            button['state'] = DGG.DISABLED
        self.status['text'] = TTLocalizer.HouseInventoryEquipping
        catalogManager.d_equipHouse(houseType)

    def __handleEquipResponse(self, success, houseType):
        if success:
            base.localAvatar.setHouseType(houseType)
            self.status['text'] = TTLocalizer.HouseInventoryEquippedMessage
        else:
            self.status['text'] = TTLocalizer.HouseInventoryEquipFailed
        self.refresh()

    def destroy(self):
        self.ignoreAll()
        if self.frame:
            self.frame.destroy()
            self.frame = None
        callback = self.doneCallback
        self.doneCallback = None
        if callback:
            callback()
