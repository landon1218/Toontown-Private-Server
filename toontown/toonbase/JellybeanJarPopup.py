"""A small, self-dismissing jellybean jar that pops into the bottom-right
corner whenever a Toon is handed jellybeans outside the usual reward screens
(the Magic Lamp jellybean wish, the gag shop trolley reward, and fish sales).

The count on the jar ticks from 0 up to the awarded amount using the trolley
reward tick sound (phase_3.5/audio/sfx/tick_counter.ogg).  The whole count
always finishes in roughly the same short time, so bigger awards tick faster,
exactly like the post-minigame purchase screen.

Placement (measured aspect2d tight bounds):
    shticker book button   x [1.022 .. 1.327]   z [-0.982 .. -0.678]
    admin book button      x [1.022 .. 1.327]   z [-0.712 .. -0.407]
    battle toon panels     top edge z = -0.765
The jar sits at (0.90, 0, -0.60) with scale 0.5 (extents ~x [0.79 .. 1.01],
z [-0.73 .. -0.47]): inside the bottom-right corner but never covering the
book buttons, and clear of the battle toon panels.
"""

from panda3d.core import TextNode
from direct.gui.DirectGui import DirectFrame, DirectLabel
from direct.showbase import DirectObject
from direct.interval.IntervalGlobal import (Sequence, Parallel, Func, Wait,
                                            LerpScaleInterval, LerpColorScaleInterval)
from direct.directnotify import DirectNotifyGlobal
from direct.task.TaskManagerGlobal import taskMgr
from panda3d.core import Vec4

from toontown.toonbase import ToontownGlobals

notify = DirectNotifyGlobal.directNotify.newCategory('JellybeanJarPopup')

# Matches the trolley reward counter feel (toontown.minigame.Purchase).
COUNT_SFX_MIN_DELAY = 0.034
COUNT_SFX_START_T = 0.079
POP_IN_TIME = 0.22
PRE_COUNT_DELAY = 0.25
HOLD_AFTER_COUNT = 1.6
FADE_OUT_TIME = 0.45

JAR_POS = (0.90, 0, -0.60)
JAR_SCALE = 0.5


def _countDuration(amount):
    """Total tick-up time: short and snappy, capped so large awards just tick
    faster instead of dragging on."""
    return min(1.5, max(0.45, 0.055 * max(1, amount)))


class JellybeanJarPopup(DirectObject.DirectObject):

    def __init__(self):
        self.frame = None
        self.countLabel = None
        self.plusLabel = None
        self.countSound = None
        self.startMoney = 0
        self.amount = 0
        self.shownCount = 0
        self.lastSfxT = 0.0
        self.taskName = 'jellybeanJarPopupCount'
        self.dismissTrack = None
        self.__build()

    def __build(self):
        self.frame = DirectFrame(parent=aspect2d, relief=None,
                                 pos=JAR_POS, scale=JAR_SCALE)
        purchaseModels = loader.loadModel('phase_4/models/gui/purchase_gui')
        jarImage = purchaseModels.find('**/Jar')
        self.countLabel = DirectLabel(parent=self.frame, relief=None,
                                      text='0',
                                      text_align=TextNode.ACenter,
                                      text_pos=(0.0, -0.09),
                                      text_scale=0.22,
                                      text_fg=(0.95, 0.95, 0.0, 1.0),
                                      text_shadow=(0, 0, 0, 1),
                                      text_font=ToontownGlobals.getSignFont(),
                                      textMayChange=1,
                                      image=jarImage)
        purchaseModels.removeNode()
        self.plusLabel = DirectLabel(parent=self.frame, relief=None,
                                     text='',
                                     text_align=TextNode.ACenter,
                                     text_pos=(0.0, 0.0),
                                     text_scale=0.17,
                                     text_fg=(0.4, 1.0, 0.45, 1.0),
                                     text_shadow=(0, 0, 0, 1),
                                     text_font=ToontownGlobals.getSignFont(),
                                     textMayChange=1,
                                     pos=(0.0, 0.0, 0.42))
        self.countSound = base.loader.loadSfx('phase_3.5/audio/sfx/tick_counter.ogg')
        self.frame.hide()

    def show(self, amount):
        amount = max(0, int(amount))
        self.cancelPending()
        self.amount = amount
        self.shownCount = 0
        self.lastSfxT = 0.0
        self.countLabel['text'] = '0'
        self.plusLabel['text'] = '+%d' % amount
        try:
            self.startMoney = int(base.localAvatar.getMoney())
            self.accept(base.localAvatar.uniqueName('moneyChange'), self.__moneyChange)
        except Exception:
            self.startMoney = 0
        self.frame.show()
        self.frame.setColorScale(Vec4(1, 1, 1, 1))
        popIn = LerpScaleInterval(self.frame, POP_IN_TIME, JAR_SCALE,
                                  startScale=JAR_SCALE * 0.05, blendType='easeOut')
        popIn.start()
        taskMgr.doMethodLater(POP_IN_TIME + PRE_COUNT_DELAY, self.__countTask,
                              self.taskName)

    def __moneyChange(self, money):
        # The server's grant can differ from the design amount (jellybean
        # multiplier holidays, a nearly-full jar).  Retarget the tick to what
        # the Toon actually received once the authoritative update lands.
        granted = int(money) - self.startMoney
        if granted > 0 and granted != self.amount:
            self.amount = granted
            self.plusLabel['text'] = '+%d' % granted

    def __countTask(self, task):
        duration = _countDuration(self.amount)
        elapsed = task.time
        progress = 1.0 if duration <= 0 else min(1.0, elapsed / duration)
        newCount = int(round(progress * self.amount))
        if newCount != self.shownCount:
            self.shownCount = newCount
            self.countLabel['text'] = str(newCount)
            now = globalClock.getRealTime()
            if self.lastSfxT + COUNT_SFX_MIN_DELAY < now:
                self.lastSfxT = now
                base.playSfx(self.countSound, time=COUNT_SFX_START_T)
        if progress >= 1.0:
            self.__startDismiss()
            return task.done
        return task.cont

    def __startDismiss(self):
        self.dismissTrack = Sequence(
            Wait(HOLD_AFTER_COUNT),
            Parallel(
                LerpColorScaleInterval(self.frame, FADE_OUT_TIME, Vec4(1, 1, 1, 0)),
                LerpScaleInterval(self.frame, FADE_OUT_TIME, JAR_SCALE * 0.75,
                                  blendType='easeIn')),
            Func(self.__afterDismiss))
        self.dismissTrack.start()

    def __afterDismiss(self):
        self.frame.hide()
        self.ignoreAll()

    def cancelPending(self):
        taskMgr.remove(self.taskName)
        if self.dismissTrack:
            self.dismissTrack.pause()
            self.dismissTrack = None
        self.ignoreAll()

    def destroy(self):
        self.cancelPending()
        if self.frame:
            self.frame.destroy()
            self.frame = None
        self.countLabel = None
        self.plusLabel = None
        self.countSound = None


_popup = None


def showJellybeanReward(amount):
    """Pop (or re-pop) the corner jar and tick it up to ``amount``.

    Safe to call from movie Funcs; failures never break the caller.
    """
    global _popup
    try:
        if _popup is None or _popup.frame is None:
            _popup = JellybeanJarPopup()
        _popup.show(amount)
    except Exception as e:
        notify.warning('could not show jellybean reward jar: %s' % e)
