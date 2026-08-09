from panda3d.core import CardMaker, Filename, NodePath, TransparencyAttrib, Vec4, getModelPath
from direct.gui.DirectGui import DirectFrame, DirectLabel
from toontown.toonbase import ToontownGlobals
from toontown.toonbase import ToontownIntervals
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import GagIconUtil
from toontown.toonbase import MultiplierEventGlobals

class LaffMeter(DirectFrame):
    deathColor = Vec4(0.58039216, 0.80392157, 0.34117647, 1.0)

    def __init__(self, avdna, hp, maxHp):
        DirectFrame.__init__(self, relief=None, sortOrder=50)
        self.initialiseoptions(LaffMeter)
        self.container = DirectFrame(parent=self, relief=None)
        self.style = avdna
        self.av = None
        self.hp = hp
        self.maxHp = maxHp
        self.__obscured = 0
        self.multiplierEventIconNodes = []
        if self.style.type == 't':
            self.isToon = 1
        else:
            self.isToon = 0
        self.load()
        return

    def obscure(self, obscured):
        self.__obscured = obscured
        if self.__obscured:
            self.hide()

    def isObscured(self):
        return self.__obscured

    def load(self):
        gui = loader.loadModel('phase_3/models/gui/laff_o_meter')
        if self.isToon:
            hType = self.style.getType()
            if hType == 'dog':
                headModel = gui.find('**/doghead')
            elif hType == 'cat':
                headModel = gui.find('**/cathead')
            elif hType == 'mouse':
                headModel = gui.find('**/mousehead')
            elif hType == 'horse':
                headModel = gui.find('**/horsehead')
            elif hType == 'rabbit':
                headModel = gui.find('**/bunnyhead')
            elif hType == 'duck':
                headModel = gui.find('**/duckhead')
            elif hType == 'monkey':
                headModel = gui.find('**/monkeyhead')
            elif hType == 'bear':
                headModel = gui.find('**/bearhead')
            elif hType == 'pig':
                headModel = gui.find('**/pighead')
            else:
                raise Exception('unknown toon species: ', hType)
            self.color = self.style.getHeadColor()
            self.container['image'] = headModel
            self.container['image_color'] = self.color
            self.resetFrameSize()
            self.setScale(0.1)
            self.frown = DirectFrame(parent=self.container, relief=None, image=gui.find('**/frown'))
            self.smile = DirectFrame(parent=self.container, relief=None, image=gui.find('**/smile'))
            self.eyes = DirectFrame(parent=self.container, relief=None, image=gui.find('**/eyes'))
            self.openSmile = DirectFrame(parent=self.container, relief=None, image=gui.find('**/open_smile'))
            self.tooth1 = DirectFrame(parent=self.openSmile, relief=None, image=gui.find('**/tooth_1'))
            self.tooth2 = DirectFrame(parent=self.openSmile, relief=None, image=gui.find('**/tooth_2'))
            self.tooth3 = DirectFrame(parent=self.openSmile, relief=None, image=gui.find('**/tooth_3'))
            self.tooth4 = DirectFrame(parent=self.openSmile, relief=None, image=gui.find('**/tooth_4'))
            self.tooth5 = DirectFrame(parent=self.openSmile, relief=None, image=gui.find('**/tooth_5'))
            self.tooth6 = DirectFrame(parent=self.openSmile, relief=None, image=gui.find('**/tooth_6'))
            self.maxLabel = DirectLabel(parent=self.eyes, relief=None, pos=(0.442, 0, 0.051), text='120', text_scale=0.4, text_font=ToontownGlobals.getInterfaceFont(), textMayChange=True)
            self.hpLabel = DirectLabel(parent=self.eyes, relief=None, pos=(-0.398, 0, 0.051), text='120', text_scale=0.4, text_font=ToontownGlobals.getInterfaceFont(), textMayChange=True)
            self.teeth = [self.tooth6,
             self.tooth5,
             self.tooth4,
             self.tooth3,
             self.tooth2,
             self.tooth1]
            self.fractions = [0.0,
             0.166666,
             0.333333,
             0.5,
             0.666666,
             0.833333]
        gui.removeNode()
        return

    def destroy(self):
        if self.av:
            # A meter is often destroyed precisely because its avatar left the
            # battle, so the avatar may already be part-deleted.  Guard the
            # uniqueName lookups: a throw here would abort the teardown and
            # orphan this meter's geometry under its parent panel.
            try:
                ToontownIntervals.cleanup(self.av.uniqueName('laffMeterBoing') + '-' + str(self.this))
                ToontownIntervals.cleanup(self.av.uniqueName('laffMeterBoing') + '-' + str(self.this) + '-play')
                self.ignore(self.av.uniqueName('hpChange'))
            except Exception:
                pass
        del self.style
        del self.av
        del self.hp
        del self.maxHp
        self.ignore('multiplierEventStatusChanged')
        self.__clearMultiplierEventIcons()
        if self.isToon:
            del self.frown
            del self.smile
            del self.openSmile
            del self.tooth1
            del self.tooth2
            del self.tooth3
            del self.tooth4
            del self.tooth5
            del self.tooth6
            del self.teeth
            del self.fractions
            del self.maxLabel
            del self.hpLabel
        DirectFrame.destroy(self)

    def adjustTeeth(self):
        if self.isToon:
            for i in range(len(self.teeth)):
                if self.hp > self.maxHp * self.fractions[i]:
                    self.teeth[i].show()
                else:
                    self.teeth[i].hide()

    def adjustText(self):
        if self.isToon:
            if self.maxLabel['text'] != str(self.maxHp) or self.hpLabel['text'] != str(self.hp):
                self.maxLabel['text'] = str(self.maxHp)
                self.hpLabel['text'] = str(self.hp)

    def animatedEffect(self, delta):
        if delta == 0 or self.av == None:
            return
        name = self.av.uniqueName('laffMeterBoing') + '-' + str(self.this)
        ToontownIntervals.cleanup(name)
        if delta > 0:
            ToontownIntervals.start(ToontownIntervals.getPulseLargerIval(self.container, name))
        else:
            ToontownIntervals.start(ToontownIntervals.getPulseSmallerIval(self.container, name))
        return

    def adjustFace(self, hp, maxHp, quietly = 0):
        if self.isToon and self.hp != None:
            self.frown.hide()
            self.smile.hide()
            self.openSmile.hide()
            self.eyes.hide()
            for tooth in self.teeth:
                tooth.hide()

            delta = hp - self.hp
            self.hp = hp
            self.maxHp = maxHp
            if self.hp < 1:
                self.frown.show()
                self.container['image_color'] = self.deathColor
            elif self.hp >= self.maxHp:
                self.smile.show()
                self.eyes.show()
                self.container['image_color'] = self.color
            else:
                self.openSmile.show()
                self.eyes.show()
                self.maxLabel.show()
                self.hpLabel.show()
                self.container['image_color'] = self.color
                self.adjustTeeth()
            self.adjustText()
            if not quietly:
                self.animatedEffect(delta)
        return

    def start(self):
        if self.av:
            self.hp = self.av.hp
            self.maxHp = self.av.maxHp
        if self.isToon:
            if not self.__obscured:
                self.show()
            self.adjustFace(self.hp, self.maxHp, 1)
            if self.av:
                self.accept(self.av.uniqueName('hpChange'), self.adjustFace)
            self.accept('multiplierEventStatusChanged', self.updateMultiplierEventIcons)
            self.__syncMultiplierEventIconsFromNewsManager()

    def stop(self):
        if self.isToon:
            self.hide()
            if self.av:
                self.ignore(self.av.uniqueName('hpChange'))
            self.ignore('multiplierEventStatusChanged')

    def updateMultiplierEventIcons(self, events):
        if not self.isToon:
            return
        self.__clearMultiplierEventIcons()
        if not events:
            return
        for index, event in enumerate(events):
            try:
                eventType, multiplier = event
            except Exception:
                continue
            self.__makeMultiplierEventIcon(eventType, multiplier, index)

    def __syncMultiplierEventIconsFromNewsManager(self):
        newsManager = getattr(base.cr, 'newsManager', None)
        if newsManager and hasattr(newsManager, 'getMultiplierEventStatus'):
            self.updateMultiplierEventIcons(newsManager.getMultiplierEventStatus())

    def __clearMultiplierEventIcons(self):
        for node in getattr(self, 'multiplierEventIconNodes', []):
            try:
                node.destroy()
            except Exception:
                try:
                    node.removeNode()
                except Exception:
                    pass
        self.multiplierEventIconNodes = []

    def __makeMultiplierEventIcon(self, eventType, multiplier, index):
        # The laff meter itself is scaled down to 0.1, so raw inventory/card
        # geometry looks microscopic here unless we normalize it.  Build each
        # active multiplier as a larger, fixed-size badge next to the meter.
        frame = DirectFrame(parent=self, relief=None, pos=(2.55 + index * 1.05, 0, 0.08), scale=0.78)
        self.__makeMultiplierIconBacking(frame)
        eventType = MultiplierEventGlobals.normalizeEventType(eventType)
        if eventType == MultiplierEventGlobals.EVENT_TYPE_GAG:
            icon = self.__makeGagExperienceIcon(frame)
        else:
            icon = self.__makeJellybeanIcon(frame)
        if icon:
            icon.reparentTo(frame)
            self.__fitMultiplierIcon(icon, 0.62)
        DirectLabel(parent=frame, relief=None, text='%sx' % int(multiplier), text_font=ToontownGlobals.getSignFont(), text_fg=(1, 1, 1, 1), text_shadow=(0, 0, 0, 1), text_scale=0.23, text_pos=(0, -0.06), pos=(0, 0, -0.56))
        self.multiplierEventIconNodes.append(frame)

    def __makeMultiplierIconBacking(self, parent):
        cm = CardMaker('multiplierEventIconBacking')
        cm.setFrame(-0.46, 0.46, -0.46, 0.46)
        card = NodePath(cm.generate())
        card.reparentTo(parent)
        card.setColor(0.0, 0.0, 0.0, 0.35)
        card.setTransparency(TransparencyAttrib.MAlpha)
        return card

    def __fitMultiplierIcon(self, icon, targetSize):
        try:
            icon.setPos(0, 0, 0)
            icon.setScale(1.0)
            bounds = icon.getTightBounds()
            if not bounds:
                icon.setScale(targetSize)
                return
            minPoint, maxPoint = bounds
            width = abs(maxPoint.getX() - minPoint.getX())
            height = abs(maxPoint.getZ() - minPoint.getZ())
            depth = abs(maxPoint.getY() - minPoint.getY())
            size = max(width, height, depth)
            if size <= 0.0001:
                icon.setScale(targetSize)
                return
            scale = targetSize / size
            centerX = (minPoint.getX() + maxPoint.getX()) * 0.5
            centerZ = (minPoint.getZ() + maxPoint.getZ()) * 0.5
            icon.setScale(scale)
            icon.setPos(-centerX * scale, 0, -centerZ * scale)
        except Exception:
            icon.setPos(0, 0, 0)
            icon.setScale(targetSize)

    def __makeGagExperienceIcon(self, parent):
        try:
            icon = GagIconUtil.getGagIcon(ToontownBattleGlobals.THROW_TRACK, 4)
            icon.reparentTo(parent)
            return icon
        except Exception:
            return self.__makeFallbackCard(parent, 'gagExperienceMultiplierIcon', (1.0, 0.9, 0.7, 1.0), 0.58, 0.58, 0)

    def __makeJellybeanIcon(self, parent):
        # Do not probe the old phase_3/models/gui/jellybean asset.  This source
        # tree does not include it, and Panda logs a loader(error) every time an
        # event icon refreshes.  Use the normal jellybean prop first, then fall
        # back to a generated blue bean-shaped card.
        for modelPath in ('phase_4/models/props/jellybean4', 'phase_3.5/models/gui/jar_gui'):
            model = self.__loadModelIfAvailable(modelPath)
            if not model:
                continue
            try:
                for pattern in ('**/jellybean', '**/jellybeans', '**/Jellybean', '**/bean', '**/Bean'):
                    geom = model.find(pattern)
                    if geom and not geom.isEmpty():
                        copy = geom.copyTo(parent)
                        copy.setColor(0.1, 0.45, 1.0, 1.0)
                        model.removeNode()
                        return copy
                model.removeNode()
            except Exception:
                try:
                    model.removeNode()
                except Exception:
                    pass
        return self.__makeFallbackCard(parent, 'jellybeanMultiplierIcon', (0.1, 0.45, 1.0, 1.0), 0.72, 0.42, 18)

    def __loadModelIfAvailable(self, modelPath):
        try:
            if not self.__modelPathExists(modelPath):
                return None
            return loader.loadModel(modelPath)
        except Exception:
            return None

    def __modelPathExists(self, modelPath):
        for suffix in ('', '.bam', '.egg'):
            try:
                filename = getModelPath().findFile(Filename(modelPath + suffix))
                if not filename.empty():
                    return True
            except Exception:
                pass
        return False

    def __makeFallbackCard(self, parent, name, color, width=0.72, height=0.48, rotation=18):
        cm = CardMaker(name)
        cm.setFrame(-width * 0.5, width * 0.5, -height * 0.5, height * 0.5)
        card = NodePath(cm.generate())
        card.reparentTo(parent)
        card.setColor(*color)
        card.setTransparency(TransparencyAttrib.MAlpha)
        card.setR(rotation)
        return card

    def setAvatar(self, av):
        if self.av:
            self.ignore(self.av.uniqueName('hpChange'))
        self.av = av
