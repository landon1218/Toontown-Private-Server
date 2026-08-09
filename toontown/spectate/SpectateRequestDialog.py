"""The accept/deny prompt a Toon sees when a friend asks to spectate them.

Times out on its own so an unanswered prompt does not sit on screen forever;
a silent timeout is a deny.
"""

from direct.directnotify import DirectNotifyGlobal
from direct.showbase.DirectObject import DirectObject

from toontown.spectate import SpectateGlobals as Globals
from toontown.toonbase import TTLocalizer
from toontown.toontowngui import TTDialog


class SpectateRequestDialog(DirectObject):
    notify = DirectNotifyGlobal.directNotify.newCategory('SpectateRequestDialog')

    TimeoutTaskName = 'spectate-request-timeout'

    def __init__(self, avId, avName, callback):
        DirectObject.__init__(self)
        self.avId = avId
        self.avName = avName
        self.callback = callback
        self.doneEvent = 'spectateRequestDone-%s' % avId
        self.dialog = TTDialog.TTGlobalDialog(
            doneEvent=self.doneEvent,
            message=TTLocalizer.SpectateRequestPrompt % avName,
            style=TTDialog.YesNo,
            text_wordwrap=18)
        self.acceptOnce(self.doneEvent, self.__handleAnswer)
        taskMgr.doMethodLater(Globals.REQUEST_TIMEOUT, self.__handleTimeout,
                              self.TimeoutTaskName)

    def __handleAnswer(self):
        doneStatus = getattr(self.dialog, 'doneStatus', 'cancel')
        callback = self.callback
        avId = self.avId
        self.cleanup()
        if callback:
            callback(avId, doneStatus == 'ok')

    def __handleTimeout(self, task):
        self.notify.debug('spectate request from %s timed out' % self.avId)
        self.__handleAnswer_denyOnTimeout()
        return task.done

    def __handleAnswer_denyOnTimeout(self):
        callback = self.callback
        avId = self.avId
        self.cleanup()
        if callback:
            callback(avId, False)

    def cleanup(self):
        taskMgr.remove(self.TimeoutTaskName)
        self.ignore(self.doneEvent)
        self.callback = None
        if self.dialog is not None:
            self.dialog.cleanup()
            self.dialog = None
