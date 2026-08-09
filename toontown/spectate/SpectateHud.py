"""On-screen furniture shown while spectating: a banner naming who you are
watching, a red Stop Spectating button, and a box for messaging them."""

from direct.gui.DirectGui import DGG, DirectButton, DirectEntry, DirectFrame, DirectLabel
from panda3d.core import TextNode, Vec4

from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownGlobals

# Sits under the top-centre of the screen, clear of the laff meter (top left)
# and the friends/book buttons (bottom right).
BANNER_POS = (0, 0, 0.86)
STOP_BUTTON_POS = (0, 0, -0.06)
MESSAGE_POS = (0, 0, -0.16)


class SpectateHud:

    def __init__(self, manager):
        self.manager = manager
        self.frame = None
        self.label = None
        self.stopButton = None
        self.entry = None
        self.__build()

    def __build(self):
        gui = loader.loadModel('phase_3/models/gui/dialog_box_buttons_gui')
        self.frame = DirectFrame(
            parent=base.a2dTopCenter, relief=None, pos=BANNER_POS,
            state=DGG.NORMAL)
        self.label = DirectLabel(
            parent=self.frame, relief=DGG.FLAT,
            frameColor=(0, 0, 0, 0.5), frameSize=(-0.62, 0.62, -0.05, 0.075),
            text='', text_fg=(1, 1, 1, 1), text_shadow=(0, 0, 0, 1),
            text_scale=0.055, text_align=TextNode.ACenter,
            text_font=ToontownGlobals.getInterfaceFont(), pos=(0, 0, 0))
        # Deliberately red: this is the one control that always gets you out.
        self.stopButton = DirectButton(
            parent=self.frame, relief=DGG.RAISED, borderWidth=(0.01, 0.01),
            frameColor=((0.75, 0.1, 0.1, 1), (0.95, 0.2, 0.2, 1),
                        (0.95, 0.3, 0.3, 1), (0.5, 0.5, 0.5, 1)),
            frameSize=(-0.26, 0.26, -0.045, 0.055),
            text=TTLocalizer.SpectateStopButton, text_fg=(1, 1, 1, 1),
            text_shadow=(0, 0, 0, 1), text_scale=0.05,
            text_pos=(0, 0), text_align=TextNode.ACenter,
            text_font=ToontownGlobals.getInterfaceFont(),
            pos=STOP_BUTTON_POS, command=self.__handleStop)
        self.entry = DirectEntry(
            parent=self.frame, relief=DGG.SUNKEN, borderWidth=(0.01, 0.01),
            frameColor=(0.9, 0.9, 0.9, 0.85), scale=0.045, width=22,
            numLines=1, focus=0, pos=MESSAGE_POS,
            text_align=TextNode.ALeft, cursorKeys=1,
            initialText=TTLocalizer.SpectateMessageHint,
            focusInCommand=self.__clearHint,
            command=self.__handleMessage)
        gui.removeNode()
        self.frame.hide()

    def __clearHint(self):
        if self.entry is not None and self.entry.get() == TTLocalizer.SpectateMessageHint:
            self.entry.enterText('')

    def __handleStop(self):
        self.manager.stopSpectating()

    def __handleMessage(self, text):
        text = (text or '').strip()
        self.entry.enterText('')
        if not text or text == TTLocalizer.SpectateMessageHint:
            return
        target = self.manager.getTarget()
        if target is None:
            return
        # Ordinary whisper: the spectator is still a normal Toon as far as
        # chat is concerned, so this goes through the usual filtering.
        base.localAvatar.chatMgr.sendWhisperString(text, self.manager.targetId)

    def show(self, targetName):
        if self.label is not None:
            self.label['text'] = TTLocalizer.SpectateBanner % targetName
        if self.frame is not None:
            self.frame.show()

    def setPaused(self, paused, targetName):
        """Waiting for the Toon to come back out of somewhere unfollowable."""
        if self.label is None:
            return
        if paused:
            self.label['text'] = TTLocalizer.SpectatePaused % targetName
        else:
            self.label['text'] = TTLocalizer.SpectateBanner % targetName

    def hide(self):
        if self.entry is not None:
            self.entry['focus'] = 0
        if self.frame is not None:
            self.frame.hide()

    def destroy(self):
        if self.frame is not None:
            self.frame.destroy()
        self.frame = None
        self.label = None
        self.stopButton = None
        self.entry = None
        self.manager = None
