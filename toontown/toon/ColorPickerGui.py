"""A small RGB slider widget, shared by Make-A-Toon and the glove shop.

The widget owns nothing but the sliders and a preview swatch -- whoever embeds
it supplies the surrounding buttons, because Make-A-Toon drives it as a live
preview with no confirm step while the glove shop needs an explicit Buy.

When `restrictBodyColor` is set the widget refuses to hand back a color that
ToonDNA considers illegal for a Toon's body.  Rather than freezing the slider
it reports the nearest legal color, so dragging toward black simply stops
getting darker and a hint appears explaining why.
"""

from panda3d.core import *
from direct.gui.DirectGui import *
from direct.task import Task
from toontown.toon import ToonDNA
from toontown.toonbase import TTLocalizer


class ColorPickerGui(DirectFrame):

    @staticmethod
    def _getRgbTuple(color):
        """Return the first three channels from tuples or Panda vector types.

        Panda3D's VBase3/VBase4 types support integer indexing but do not
        support Python slices such as color[:3].
        """
        try:
            return (float(color[0]), float(color[1]), float(color[2]))
        except (TypeError, IndexError, AttributeError):
            raise TypeError('Color must provide at least three numeric channels: %r' % (color,))

    # (label, index into the r/g/b triple, bar color)
    CHANNELS = ((TTLocalizer.ColorPickerRed, 0, (0.85, 0.2, 0.2, 1.0)),
                (TTLocalizer.ColorPickerGreen, 1, (0.2, 0.75, 0.25, 1.0)),
                (TTLocalizer.ColorPickerBlue, 2, (0.25, 0.4, 0.9, 1.0)))

    def __init__(self, parent, color = (1.0, 1.0, 1.0), callback = None, restrictBodyColor = True, **kw):
        optiondefs = (('relief', None, None),)
        self.defineoptions(kw, optiondefs)
        DirectFrame.__init__(self, parent)
        self.initialiseoptions(ColorPickerGui)
        self.callback = callback
        self.restrictBodyColor = restrictBodyColor
        # DirectSlider emits messenger events while it is being constructed.
        # Make-a-Toon creates this picker while it is still hidden, so those
        # startup events must not be allowed to mutate DirectGUI frame styles
        # from inside EventManager's dispatch.
        self.updating = False
        self.inputEnabled = False
        self.destroyed = False
        self.pendingColor = None
        self.applyTaskName = 'ColorPickerGui-apply-%s' % id(self)
        self.enableTaskName = 'ColorPickerGui-enable-%s' % id(self)
        self.color = self._getRgbTuple(color)
        self.sliders = []
        self.__build()
        self.setColor(self.color, notify=False)

    def __build(self):
        self.swatch = DirectFrame(parent=self,
                                  relief=DGG.RIDGE,
                                  borderWidth=(0.008, 0.008),
                                  frameColor=(1, 1, 1, 1),
                                  frameSize=(-0.13, 0.13, -0.085, 0.085),
                                  pos=(0, 0, 0.13))
        for i, (label, index, barColor) in enumerate(self.CHANNELS):
            z = -0.02 - i * 0.105
            DirectLabel(parent=self,
                        relief=None,
                        text=label,
                        text_scale=0.052,
                        text_align=TextNode.ARight,
                        text_fg=(1, 1, 1, 1),
                        text_shadow=(0, 0, 0, 1),
                        pos=(-0.22, 0, z - 0.016))
            slider = DirectSlider(parent=self,
                                  pos=(0.03, 0, z),
                                  scale=0.22,
                                  range=(0, 255),
                                  value=int(round(self.color[index] * 255)),
                                  pageSize=8,
                                  thumb_frameColor=barColor,
                                  thumb_relief=DGG.RAISED,
                                  command=self.__sliderChanged)
            self.sliders.append(slider)
        self.hint = DirectLabel(parent=self,
                                relief=None,
                                text='',
                                text_scale=0.04,
                                text_align=TextNode.ACenter,
                                text_fg=(1, 0.9, 0.4, 1),
                                text_shadow=(0, 0, 0, 1),
                                text_wordwrap=12,
                                pos=(0, 0, -0.36))

    def activate(self):
        """Enable user input after the current DirectGUI event pass finishes."""
        if self.destroyed:
            return
        taskMgr.remove(self.enableTaskName)
        self.inputEnabled = False
        # EventManager runs at sort 0.  Enabling at a later sort guarantees
        # queued construction events are discarded before live input begins.
        taskMgr.doMethodLater(0.0, self.__enableInputTask,
                              self.enableTaskName, sort=10)

    def __enableInputTask(self, task):
        if not self.destroyed:
            self.inputEnabled = True
        return Task.done

    def deactivate(self):
        """Stop slider processing and discard queued work."""
        taskMgr.remove(self.enableTaskName)
        taskMgr.remove(self.applyTaskName)
        self.inputEnabled = False
        self.pendingColor = None

    def __sliderChanged(self):
        if self.updating or not self.inputEnabled or self.destroyed:
            return
        raw = tuple([self.sliders[i]['value'] / 255.0 for i in range(3)])

        # Programmatic slider synchronization can emit a delayed command.
        # Ignore it when it represents the color we already applied.
        if max([abs(raw[i] - self.color[i]) for i in range(3)]) <= 0.5 / 255.0:
            return

        # Never modify another DirectGUI frame from inside DirectSlider's
        # messenger callback.  Panda 1.11 can deadlock in updateFrameStyle()
        # on Windows in that re-entrant path.
        self.pendingColor = raw
        taskMgr.remove(self.applyTaskName)
        taskMgr.doMethodLater(0.0, self.__applyPendingColorTask,
                              self.applyTaskName, sort=10)

    def __applyPendingColorTask(self, task):
        if self.destroyed or not self.inputEnabled:
            self.pendingColor = None
            return Task.done
        color = self.pendingColor
        self.pendingColor = None
        if color is not None:
            self.setColor(color)
        return Task.done

    def setColor(self, color, notify = True):
        """Adopt `color`, snapping it to the nearest legal one if restricted."""
        color = tuple([min(1.0, max(0.0, c))
                       for c in self._getRgbTuple(color)])
        clamped = color
        if self.restrictBodyColor:
            clamped = ToonDNA.clampCustomBodyColor(*color)
        # Only nag when the clamp actually moved the color somewhere the player
        # can see; rounding noise shouldn't trip the hint.
        wasClamped = max([abs(clamped[i] - color[i]) for i in range(3)]) > 1.0 / 255.0
        self.hint['text'] = TTLocalizer.ColorPickerNoBlackOrWhite if wasClamped else ''
        self.color = clamped
        self.swatch['frameColor'] = (clamped[0], clamped[1], clamped[2], 1.0)
        self.updating = True
        try:
            for i in range(3):
                value = int(round(clamped[i] * 255))
                if int(round(self.sliders[i]['value'])) != value:
                    self.sliders[i]['value'] = value
        finally:
            self.updating = False
        if notify and self.callback:
            self.callback(self.getColor())

    def getColor(self):
        """The current color as a VBase4, ready to hand to ToonDNA."""
        return VBase4(self.color[0], self.color[1], self.color[2], 1.0)

    def getColorBytes(self):
        return ToonDNA.colorToBytes(self.color)

    def destroy(self):
        if self.destroyed:
            return
        self.deactivate()
        self.destroyed = True
        for slider in self.sliders:
            slider.destroy()
        self.sliders = []
        self.callback = None
        DirectFrame.destroy(self)
