from direct.gui.DirectGui import *
from panda3d.core import *
from direct.directnotify import DirectNotifyGlobal
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import TTLocalizer
from toontown.toonbase import MultiplierEventGlobals
from direct.task import Task
from . import FishBase
from . import FishPicker

class FishSellGUI(DirectFrame):
    notify = DirectNotifyGlobal.directNotify.newCategory('FishGui')

    def __init__(self, doneEvent):
        DirectFrame.__init__(self, relief=None, state='normal', geom=DGG.getDefaultDialogGeom(), geom_color=ToontownGlobals.GlobalDialogColor, geom_scale=(2.0, 1, 1.5), frameSize=(-1, 1, -1, 1), pos=(0, 0, 0), text='', text_wordwrap=26, text_scale=0.06, text_pos=(0, 0.65))
        self.initialiseoptions(FishSellGUI)
        self.doneEvent = doneEvent
        self.displayedFishValue = 0
        self.picker = FishPicker.FishPicker(self)
        self.picker.load()
        self.picker.setPos(-0.59, 0, 0.03)
        self.picker.setScale(0.93)
        newTankFish = base.localAvatar.fishTank.getFish()
        self.picker.update(newTankFish)
        self.picker.show()
        buttons = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        okImageList = (buttons.find('**/ChtBx_OKBtn_UP'), buttons.find('**/ChtBx_OKBtn_DN'), buttons.find('**/ChtBx_OKBtn_Rllvr'))
        cancelImageList = (buttons.find('**/CloseBtn_UP'), buttons.find('**/CloseBtn_DN'), buttons.find('**/CloseBtn_Rllvr'))
        self.cancelButton = DirectButton(parent=self, relief=None, image=cancelImageList, pos=(0.3, 0, -0.58), text=TTLocalizer.FishGuiCancel, text_scale=TTLocalizer.FSGUIcancelButton, text_pos=(0, -0.1), command=self.__cancel)
        self.okButton = DirectButton(parent=self, relief=None, image=okImageList, pos=(0.6, 0, -0.58), text=TTLocalizer.FishGuiOk, text_scale=TTLocalizer.FSGUIokButton, text_pos=(0, -0.1), command=self.__sellFish)
        self.rewardDoubledJellybeanLabel = DirectLabel(text='', text_fg=(1.0, 0.125, 0.125, 1.0), relief=None, pos=(0.45, 0, -0.48), scale=0.07)
        buttons.removeNode()
        self.__updateFishValue()
        return

    def destroy(self):
        DirectFrame.destroy(self)
        self.rewardDoubledJellybeanLabel.removeNode()
        del self.rewardDoubledJellybeanLabel

    def __cancel(self):
        messenger.send(self.doneEvent, [0])

    def __sellFish(self):
        stagePendingFishSaleJellybeanReward(self.displayedFishValue)
        messenger.send(self.doneEvent, [1])

    def __updateFishValue(self):
        self.rewardDoubledJellybeanLabel.hide()
        if hasattr(base.cr, 'newsManager') and base.cr.newsManager and (base.cr.newsManager.isHolidayRunning(ToontownGlobals.JELLYBEAN_FISHING_HOLIDAY) or base.cr.newsManager.isHolidayRunning(ToontownGlobals.JELLYBEAN_FISHING_HOLIDAY_MONTH)):
            self.rewardDoubledJellybeanLabel['text'] = TTLocalizer.PartyRewardDoubledJellybean
            self.rewardDoubledJellybeanLabel.show()
        eventMultiplier = MultiplierEventGlobals.getClientJellybeanMultiplier()
        if eventMultiplier > 1:
            self.rewardDoubledJellybeanLabel['text'] = MultiplierEventGlobals.getMultiplierLabel(eventMultiplier)
            self.rewardDoubledJellybeanLabel.show()
        fishTank = base.localAvatar.getFishTank()
        num = len(fishTank)
        value = fishTank.getTotalValue()
        self.displayedFishValue = MultiplierEventGlobals.applyClientJellybeanEventMultiplier(value)
        self['text'] = TTLocalizer.FishTankValue % {'name': base.localAvatar.getName(),
         'num': num,
         'value': self.displayedFishValue}
        self.setText()


def stagePendingFishSaleJellybeanReward(amount=None):
    try:
        av = base.localAvatar
        if amount is None:
            fishTank = av.getFishTank()
            amount = MultiplierEventGlobals.applyClientJellybeanEventMultiplier(fishTank.getTotalValue())
        amount = int(round(amount))
        av._pendingFishSaleJellybeanReward = amount
        av._pendingFishSaleStartMoney = av.getMoney()
        av._pendingFishSaleStartBankMoney = av.getBankMoney()
    except Exception:
        pass


def showPendingFishSaleJellybeanReward(message=None):
    try:
        av = base.localAvatar
        amount = int(getattr(av, '_pendingFishSaleJellybeanReward', 0))
        startMoney = int(getattr(av, '_pendingFishSaleStartMoney', av.getMoney()))
        startBankMoney = int(getattr(av, '_pendingFishSaleStartBankMoney', av.getBankMoney()))
        receivedAmount = (int(av.getMoney()) - startMoney +
                          int(av.getBankMoney()) - startBankMoney)
        if receivedAmount > 0:
            amount = receivedAmount
        if hasattr(av, '_pendingFishSaleJellybeanReward'):
            del av._pendingFishSaleJellybeanReward
        if hasattr(av, '_pendingFishSaleStartMoney'):
            del av._pendingFishSaleStartMoney
        if hasattr(av, '_pendingFishSaleStartBankMoney'):
            del av._pendingFishSaleStartBankMoney
        if amount <= 0:
            return
        from toontown.toonbase import JellybeanJarPopup
        JellybeanJarPopup.showJellybeanReward(amount)
    except Exception:
        pass
