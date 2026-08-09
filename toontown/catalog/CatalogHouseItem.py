from direct.gui import DirectGuiGlobals as DGG
from direct.showbase import PythonUtil
from toontown.estate import HouseGlobals
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownGlobals
from . import CatalogItem


class CatalogHouseItem(CatalogItem.CatalogItem):

    def makeNewItem(self, houseId):
        self.houseId = int(houseId)
        CatalogItem.CatalogItem.makeNewItem(self)

    def getPurchaseLimit(self):
        return 1

    def reachedPurchaseLimit(self, avatar):
        if avatar and hasattr(avatar, 'getHouseInventory'):
            return self.houseId in avatar.getHouseInventory()
        return 0

    def saveHistory(self):
        return 1

    def requestPurchase(self, phone, callback, optional=-1):
        from toontown.toontowngui import TTDialog
        self.requestPurchaseCleanup()
        buttonCallback = PythonUtil.Functor(
            self.__handlePurchaseDialog, phone, callback, optional)
        self.dialog = TTDialog.TTDialog(
            style=TTDialog.YesNo,
            text=TTLocalizer.CatalogPurchaseHouseType,
            text_wordwrap=15,
            command=buttonCallback)
        self.dialog.show()

    def requestPurchaseCleanup(self):
        if hasattr(self, 'dialog'):
            self.dialog.cleanup()
            del self.dialog

    def __handlePurchaseDialog(self, phone, callback, optional, buttonValue):
        self.requestPurchaseCleanup()
        if buttonValue == DGG.DIALOG_OK:
            CatalogItem.CatalogItem.requestPurchase(
                self, phone, callback, optional)
        else:
            callback(ToontownGlobals.P_UserCancelled, self)

    def getTypeName(self):
        return TTLocalizer.HouseTypeName

    def getName(self):
        return TTLocalizer.HouseNames[self.houseId]

    def getDeliveryTime(self):
        return 0

    def getBasePrice(self):
        return HouseGlobals.HousePrices[self.houseId]

    def getBackPrice(self):
        # A backorder markup would push these items over the bank tier they
        # were deliberately priced to fit beneath.
        return self.getBasePrice()

    def getPicture(self, avatar):
        model = loader.loadModel(HouseGlobals.houseModels[self.houseId])
        model.setBin('unsorted', 0, 1)
        self.hasPicture = True
        return self.makeFrameModel(model)

    def recordPurchase(self, avatar, optional):
        if avatar:
            if hasattr(avatar, 'addHouseType'):
                avatar.addHouseType(self.houseId)
            if hasattr(avatar, 'b_setHouseType'):
                avatar.b_setHouseType(self.houseId)
            house = simbase.air.doId2do.get(avatar.getHouseId())
            if house:
                if hasattr(house, 'b_setHouseType'):
                    house.b_setHouseType(self.houseId)
                else:
                    house.setHouseType(self.houseId)
        return ToontownGlobals.P_ItemAvailable

    def output(self, store=-1):
        return 'CatalogHouseItem(%s%s)' % (
            self.houseId, self.formatOptionalData(store))

    def compareTo(self, other):
        return self.houseId - other.houseId

    def getHashContents(self):
        return self.houseId

    def decodeDatagram(self, di, versionNumber, store):
        CatalogItem.CatalogItem.decodeDatagram(
            self, di, versionNumber, store)
        self.houseId = di.getUint8()

    def encodeDatagram(self, dg, store):
        CatalogItem.CatalogItem.encodeDatagram(self, dg, store)
        dg.addUint8(self.houseId)

    def isGift(self):
        return 0


def getAllHouses():
    return [
        CatalogHouseItem(HouseGlobals.HOUSE_CABIN),
        CatalogHouseItem(HouseGlobals.HOUSE_TIKI),
        CatalogHouseItem(HouseGlobals.HOUSE_TEEPEE),
        CatalogHouseItem(HouseGlobals.HOUSE_CASTLE),
        CatalogHouseItem(HouseGlobals.HOUSE_CUPCAKE),
    ]
