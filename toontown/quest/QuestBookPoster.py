import time

from .QuestPoster import *
from . import TaskTeleportGlobals
from . import TaskTeleportProtocol

IMAGE_SCALE_LARGE = 0.15
IMAGE_SCALE_SMALL = 0.1
POSTER_WIDTH = 0.7
TEXT_SCALE = TTLocalizer.QPtextScale * 0.7
TEXT_WORDWRAP = TTLocalizer.QPtextWordwrap * 0.8


class QuestBookPoster(QuestPoster):
    notify = DirectNotifyGlobal.directNotify.newCategory('QuestPoster')
    colors = {'white': (1, 1, 1, 1),
     'blue': (0.45, 0.45, 0.8, 1),
     'lightBlue': (0.42, 0.671, 1.0, 1.0),
     'green': (0.45, 0.8, 0.45, 1),
     'lightGreen': (0.784, 1, 0.863, 1),
     'red': (0.8, 0.45, 0.45, 1),
     'rewardRed': (0.8, 0.3, 0.3, 1),
     'brightRed': (1.0, 0.16, 0.16, 1.0),
     'brown': (0.52, 0.42, 0.22, 1)}
    normalTextColor = (0.3, 0.25, 0.2, 1)
    confirmDeleteButtonEvent = 'confirmDeleteButtonEvent'

    def __init__(self, parent = aspect2d, **kw):
        bookModel = loader.loadModel('phase_3.5/models/gui/stickerbook_gui')
        questCard = bookModel.find('**/questCard')
        optiondefs = (('relief', None, None),
         ('reverse', 0, None),
         ('mapIndex', 0, None),
         ('image', questCard, None),
         ('image_scale', (0.8, 1.0, 0.58), None),
         ('state', DGG.NORMAL, None))
        self.defineoptions(kw, optiondefs)
        QuestPoster.__init__(self, relief=None)
        self.initialiseoptions(QuestBookPoster)
        self._deleteCallback = None
        self._taskTeleportQuestDesc = None
        self._taskTeleportInfo = None
        self._taskTeleportRequestId = None
        self._taskTeleportConfirmEvent = self.uniqueName('taskTeleportConfirm')

        gui = loader.loadModel('phase_4/models/parties/schtickerbookHostingGUI')
        icon = gui.find('**/startPartyButton_inactive')
        iconNP = aspect2d.attachNewNode('iconNP')
        icon.reparentTo(iconNP)
        icon.setX((-12.0792 + 0.2) / 30.48)
        icon.setZ((-9.7404 + 1) / 30.48)
        self.mapIndex = DirectLabel(parent=self.questFrame, relief=None, text='%s' % self['mapIndex'], text_fg=(1, 1, 1, 1), text_scale=0.035, text_align=TextNode.ACenter, image=iconNP, image_scale=0.3, image_color=(1, 0, 0, 1), pos=(-0.3, 0, 0.15))
        self.mapIndex.hide()
        iconNP.removeNode()
        gui.removeNode()

        # The stock dialog OK artwork is a round green Toontown button and is
        # already available in every client phase used by the quest page.
        buttonGui = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        buttonImages = (buttonGui.find('**/ChtBx_OKBtn_UP'),
         buttonGui.find('**/ChtBx_OKBtn_DN'),
         buttonGui.find('**/ChtBx_OKBtn_Rllvr'))
        self.teleportButton = DirectButton(
            parent=self.questFrame,
            relief=None,
            image=buttonImages,
            image_color=(0.65, 1.0, 0.65, 1.0),
            pos=(0.285, 0, 0.15),
            scale=0.43,
            text=TaskTeleportGlobals.BUTTON_TEXT,
            text_font=ToontownGlobals.getSignFont(),
            text_fg=(1, 1, 1, 1),
            text_shadow=(0, 0, 0, 1),
            text_scale=0.085,
            text_pos=(0, -0.018),
            command=self.__askTaskTeleport)
        self.teleportButton.hide()
        buttonGui.removeNode()

        self.accept('taskTeleportResult', self.__handleTaskTeleportResult)
        bookModel.removeNode()
        self.reverseBG(self['reverse'])
        self.laffMeter = None
        return

    def destroy(self):
        self.ignore('taskTeleportResult')
        self.__cleanupTaskTeleportDialog()
        if hasattr(self, 'teleportButton'):
            self.teleportButton.destroy()
            del self.teleportButton
        QuestPoster.destroy(self)

    def clear(self):
        self.__cleanupTaskTeleportDialog()
        self._taskTeleportQuestDesc = None
        self._taskTeleportInfo = None
        self._taskTeleportRequestId = None
        if hasattr(self, 'teleportButton'):
            self.teleportButton.hide()
            self.teleportButton['state'] = DGG.NORMAL
        QuestPoster.clear(self)

    def update(self, questDesc):
        QuestPoster.update(self, questDesc)
        self._taskTeleportQuestDesc = tuple(questDesc)
        self._taskTeleportInfo = TaskTeleportGlobals.getTaskTeleportInfo(
            base.localAvatar, questDesc)

        try:
            sameZone = (self._taskTeleportInfo is not None and
                        int(base.localAvatar.zoneId) == self._taskTeleportInfo['zoneId'])
        except Exception:
            sameZone = False

        if self._taskTeleportInfo is not None and not sameZone:
            self.teleportButton.show()
        else:
            self.teleportButton.hide()

        # A just-for-fun task can have both controls.  Keep the trash can on the
        # opposite side instead of stacking it underneath Teleport.
        if hasattr(self, 'deleteButton'):
            if self.teleportButton.isHidden():
                self.deleteButton.setPos(0.3, 0, 0.145)
            else:
                self.deleteButton.setPos(-0.3, 0, 0.145)
        return

    def __showSystemMessage(self, text):
        try:
            base.localAvatar.setSystemMessage(0, text)
        except Exception:
            pass

    def __canRequestTaskTeleport(self):
        info = self._taskTeleportInfo
        if info is None or self._taskTeleportQuestDesc is None:
            return False
        try:
            place = base.cr.playGame.getPlace()
            if place is None or place.getState() not in ('walk', 'stickerBook'):
                self.__showSystemMessage(TaskTeleportGlobals.BUSY_TEXT)
                return False
            if base.localAvatar.hasActiveBoardingGroup():
                self.__showSystemMessage(TaskTeleportGlobals.BUSY_TEXT)
                return False
            totalMoney = base.localAvatar.getTotalMoney()
        except Exception:
            self.__showSystemMessage(TaskTeleportGlobals.BUSY_TEXT)
            return False
        if totalMoney < info['cost']:
            self.__showSystemMessage(TaskTeleportGlobals.NOT_ENOUGH_TEXT %
                                     (info['cost'], info['npcName']))
            return False
        return True

    def __askTaskTeleport(self):
        messenger.send('wakeup')
        if not self.__canRequestTaskTeleport():
            return
        self.teleportButton['state'] = DGG.DISABLED
        self.__cleanupTaskTeleportDialog()
        self.accept(self._taskTeleportConfirmEvent, self.__confirmedTaskTeleport)
        info = self._taskTeleportInfo
        self.confirmTaskTeleport = TTDialog.TTGlobalDialog(
            dialogName=self.uniqueName('confirmTaskTeleport'),
            doneEvent=self._taskTeleportConfirmEvent,
            message=TaskTeleportGlobals.CONFIRM_TEXT %
                    (info['npcName'], info['cost']),
            style=TTDialog.YesNo,
            okButtonText=TTLocalizer.QuestPosterDialogYes,
            cancelButtonText=TTLocalizer.QuestPosterDialogNo)
        self.confirmTaskTeleport.doneStatus = ''
        self.confirmTaskTeleport.show()

    def __confirmedTaskTeleport(self):
        dialog = getattr(self, 'confirmTaskTeleport', None)
        doneStatus = getattr(dialog, 'doneStatus', '')
        self.__cleanupTaskTeleportDialog()
        if doneStatus != 'ok':
            self.teleportButton['state'] = DGG.NORMAL
            return
        if not self.__canRequestTaskTeleport():
            self.teleportButton['state'] = DGG.NORMAL
            return

        # Milliseconds plus the poster identity keep simultaneous quest-card
        # requests distinct while remaining a plain JSON integer.
        self._taskTeleportRequestId = int(time.time() * 1000) * 1000 + id(self) % 1000
        if not TaskTeleportProtocol.sendRequest(
                self._taskTeleportQuestDesc, self._taskTeleportRequestId):
            self._taskTeleportRequestId = None
            self.teleportButton['state'] = DGG.NORMAL
            self.__showSystemMessage(TaskTeleportGlobals.FAILED_TEXT)

    def __handleTaskTeleportResult(self, payload):
        try:
            requestId = int(payload.get('requestId', 0))
        except (AttributeError, TypeError, ValueError):
            return
        if self._taskTeleportRequestId != requestId:
            return
        self._taskTeleportRequestId = None
        if hasattr(self, 'teleportButton'):
            self.teleportButton['state'] = DGG.NORMAL

    def __cleanupTaskTeleportDialog(self):
        self.ignore(self._taskTeleportConfirmEvent)
        if hasattr(self, 'confirmTaskTeleport'):
            self.confirmTaskTeleport.cleanup()
            del self.confirmTaskTeleport

    def reverseBG(self, reverse = 0):
        try:
            self.initImageScale
        except AttributeError:
            self.initImageScale = self['image_scale']
            if reverse:
                self.initImageScale.setX(-abs(self.initImageScale[0]))
                self.questFrame.setX(0.015)
            else:
                self.initImageScale.setX(abs(self.initImageScale[0]))
            self['image_scale'] = self.initImageScale
