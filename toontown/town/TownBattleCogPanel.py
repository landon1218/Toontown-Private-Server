from panda3d.core import *
from direct.directnotify import DirectNotifyGlobal
from direct.gui.DirectGui import *
from toontown.battle import CogStatusEffects
from toontown.toonbase import GagIconUtil
from toontown.toonbase import ToontownBattleGlobals


# Solid category colors shared by every Cog status tile.  Future support-Cog
# buffs use the blue tile; harmful Cog effects use the red tile.
STATUS_BUFF_BACKGROUND = Vec4(0.12, 0.42, 0.72, 1.0)
STATUS_DEBUFF_BACKGROUND = Vec4(0.68, 0.18, 0.24, 1.0)
STATUS_TILE_BORDER = Vec4(0.055, 0.055, 0.07, 1.0)


class TownBattleCogPanel(DirectFrame):
    notify = DirectNotifyGlobal.directNotify.newCategory('TownBattleCogPanel')

    def __init__(self, id):
        gui = loader.loadModel('phase_3.5/models/gui/battle_gui')
        self.gui = gui
        DirectFrame.__init__(self,
            relief=None,
            image=gui.find('**/ToonBtl_Status_BG'),
            image_color=Vec4(0.65, 0.65, 0.65, 0.82))
        # Same panel art as the toon plate, just slightly larger.
        self.setScale(0.88)
        self.initialiseoptions(TownBattleCogPanel)
        self.id = id
        self.avatar = None
        self.hpChangeEvent = None
        self.head = None

        # Plate art bounds: x [-0.214583, 0.214583], z [-0.135417, 0.135417].
        # Keep the contents inset from those rounded edges; glyph bearings can
        # extend slightly beyond the width reported by TextNode.calcWidth().
        self.textLeft = -0.165
        self.leftTextWidth = 0.195
        self.bottomTextWidth = 0.35

        # Blue face box in the art: x [0.034, 0.167], z [-0.008, 0.100].
        self.headHolder = self.attachNewNode('cog-head-holder')
        self.headHolder.setPos(0.1, 0, 0.046)
        # The scissor is only a final guard against stray geometry.  The head
        # itself is fitted inside a slightly padded version of this box below.
        self.headBoxHalfW = 0.056
        self.headBoxHalfH = 0.044
        self.headBoxPadding = 0.004
        self.headHolder.setScissor(
            Point3(-self.headBoxHalfW, 0, -self.headBoxHalfH),
            Point3(self.headBoxHalfW, 0, self.headBoxHalfH))

        # Type and level stack in the left column beside the blue box;
        # the name/HP line gets the full width underneath it.
        self.typeText = DirectLabel(
            parent=self,
            relief=None,
            text='',
            pos=(self.textLeft, 0, 0.072),
            text_scale=0.05,
            text_align=TextNode.ALeft,
            text_fg=(0, 0, 0, 1),
            text_mayChange=1)

        self.levelText = DirectLabel(
            parent=self,
            relief=None,
            text='',
            pos=(self.textLeft, 0, 0.01),
            text_scale=0.048,
            text_align=TextNode.ALeft,
            text_fg=(0, 0, 0, 1),
            text_mayChange=1)

        self.nameText = DirectLabel(
            parent=self,
            relief=None,
            text='',
            pos=(0.018, 0, -0.082),
            text_scale=0.046,
            text_align=TextNode.ACenter,
            text_fg=(0, 0, 0, 1),
            text_mayChange=1)

        # Status icons live in a centered row directly below the custom plate.
        # The row is generic so later Magic debuffs and support-Cog buffs can
        # be added without rebuilding the nameplate layout.
        self.statusEffectRoot = self.attachNewNode('cog-status-effects')
        # Slightly overlap the square tile with the plate's lower edge so
        # the status row visually hugs the custom nameplate.
        self.statusEffectRoot.setPos(0, 0, -0.192)
        self.statusEffectRoot.hide()
        self.statusEffectWidgets = []
        self.statusEffects = {}

        self.hide()
        return

    def setCog(self, avatar):
        self.notify.debug('setCog: new avatar %s' % avatar.doId)
        if self.avatar != avatar:
            if self.avatar:
                self.cleanupCog()
            self.avatar = avatar
            self.hpChangeEvent = self.avatar.uniqueName('hpChange')
            self.accept(self.hpChangeEvent, self.setHealthText)
        self.refreshDisplay(forceHead=1)
        self.setHealthText(avatar.currHP, avatar.maxHP)
        return None

    def refreshDisplay(self, forceHead=0):
        if not self.avatar:
            return
        if forceHead or self.head is None:
            self.__buildHeadPreview()
        self.setTypeText()
        self.setLevelText()
        self.setHealthText(getattr(self.avatar, 'currHP', 0), getattr(self.avatar, 'maxHP', 0))

    def __safeGetCogName(self):
        if not self.avatar:
            return ''
        if hasattr(self.avatar, 'getName'):
            try:
                return self.avatar.getName()
            except Exception:
                pass
        return getattr(self.avatar, '_name', 'Cog')

    def __safeGetCogType(self):
        if not self.avatar:
            return ''
        prefixes = []
        try:
            if hasattr(self.avatar, 'getV2Cog') and self.avatar.getV2Cog():
                prefixes.append('V2.0')
        except Exception:
            pass
        try:
            if hasattr(self.avatar, 'getSkelecog') and self.avatar.getSkelecog():
                prefixes.append('Skelecog')
            elif getattr(self.avatar, 'isSkelecog', 0):
                prefixes.append('Skelecog')
        except Exception:
            pass
        cogType = ''
        try:
            if hasattr(self.avatar, 'getStyleDept'):
                cogType = self.avatar.getStyleDept()
        except Exception:
            cogType = ''
        if not cogType:
            cogType = 'Cog'
        if prefixes:
            return '%s %s' % (' '.join(prefixes), cogType)
        return cogType

    def __safeGetCogLevel(self):
        if not self.avatar:
            return '1'
        try:
            return str(self.avatar.getActualLevel())
        except Exception:
            return str(getattr(self.avatar, 'level', 0))

    def __buildHeadPreview(self):
        if self.head:
            self.head.removeNode()
            self.head = None
        self.head = self.headHolder.attachNewNode('head')
        headParts = list(getattr(self.avatar, 'headParts', []))
        if not headParts:
            self.notify.warning('Avatar %s has no head parts for cog battle panel.' % getattr(self.avatar, 'doId', 'unknown'))
            return
        for part in headParts:
            try:
                copyPart = part.copyTo(self.head)
                copyPart.setDepthTest(1)
                copyPart.setDepthWrite(1)
            except Exception:
                continue

        p1 = Point3()
        p2 = Point3()
        self.head.calcTightBounds(p1, p2)
        d = p2 - p1
        center = Point3((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5, (p1[2] + p2[2]) * 0.5)
        width = d[0] if d[0] > 0 else 1.0
        height = d[2] if d[2] > 0 else 1.0
        boxW = (self.headBoxHalfW - self.headBoxPadding) * 2
        boxH = (self.headBoxHalfH - self.headBoxPadding) * 2
        # Fit the complete model bounds on both axes.  The old height factor
        # deliberately showed only about 45 percent of tall heads, which cut
        # off long faces such as the Bean Counter at the bottom of the box.
        scale = min(boxW / width, boxH / height)
        self.head.setH(180)
        self.head.setScale(scale)
        # The 180 heading negates local x/y, so cancel the rotated center.
        xOff = center[0] * scale
        zOff = -center[2] * scale
        self.head.setPos(xOff, center[1] * scale, zOff)

    def __setFittedText(self, label, text, baseScale, maxWidth):
        # Shrink the text scale just enough to keep the line inside the plate.
        scale = baseScale
        textNode = label.component('text0').textNode
        width = textNode.calcWidth(text)
        if width > 0 and width * scale > maxWidth:
            scale = maxWidth / width
        label['text_scale'] = scale
        label['text'] = text

    def setTypeText(self):
        # Left column ends at the blue box (x 0.034), so cap width there.
        self.__setFittedText(self.typeText, self.__safeGetCogType(), 0.05, self.leftTextWidth)

    def setLevelText(self):
        self.__setFittedText(self.levelText, 'Level: %s' % self.__safeGetCogLevel(), 0.048, self.leftTextWidth)

    def setHealthText(self, hp, maxHp, quietly=0):
        # The hpChange event is this plate's only live signal, and the level /
        # type can change in the same beat (demotion, shrink, promotion), so
        # refresh the whole plate rather than just the HP line.
        self.setTypeText()
        self.setLevelText()
        name = self.__safeGetCogName()
        bottomText = '%s : %s / %s' % (
            name,
            int(max(0, hp)),
            int(max(0, maxHp)))
        self.__setFittedText(self.nameText, bottomText, 0.046, self.bottomTextWidth)

        self.__refreshStatusEffects()

    def setStatusEffects(self, effects):
        self.statusEffects = dict(effects or {})
        self.__refreshStatusEffects()

    def __clearStatusEffectWidgets(self):
        for slot, label in self.statusEffectWidgets:
            if label is not None:
                label.destroy()
            slot.removeNode()
        self.statusEffectWidgets = []

    def __refreshStatusEffects(self):
        self.__clearStatusEffectWidgets()
        if not self.avatar or int(max(0, getattr(self.avatar, 'currHP', 0))) <= 0:
            self.statusEffectRoot.hide()
            return

        effectSpecs = []
        try:
            lureRounds = max(0, int(self.statusEffects.get(
                CogStatusEffects.EFFECT_LURE, 0)))
        except (TypeError, ValueError):
            lureRounds = 0
        if lureRounds > 0:
            effectSpecs.append((
                CogStatusEffects.EFFECT_LURE,
                ToontownBattleGlobals.LURE_TRACK,
                1,
                str(lureRounds)))

        gagEffectIcons = (
            (CogStatusEffects.EFFECT_SOAKED,
             ToontownBattleGlobals.SQUIRT_TRACK),
            (CogStatusEffects.EFFECT_SPLATTERED,
             ToontownBattleGlobals.THROW_TRACK),
            (CogStatusEffects.EFFECT_RINGING,
             ToontownBattleGlobals.SOUND_TRACK),
            (CogStatusEffects.EFFECT_DAZED,
             ToontownBattleGlobals.DROP_TRACK),
            (CogStatusEffects.EFFECT_SCORCHED,
             ToontownBattleGlobals.BOOM_TRACK),
        )
        for effectName, track in gagEffectIcons:
            effectData = self.statusEffects.get(effectName)
            if CogStatusEffects.getEffectValue(effectData) <= 0:
                continue
            effectSpecs.append((
                effectName,
                track,
                CogStatusEffects.getEffectLevel(effectData),
                None))

        if not effectSpecs:
            self.statusEffectRoot.hide()
            return

        # Center every active effect beneath the plate.  Dynamically shrink a
        # crowded row so all six possible statuses remain side by side without
        # colliding with the neighboring Cog's row in four-Cog battles.
        baseSlotSpacing = 0.132
        maxRowWidth = 0.42
        rowScale = min(1.0, maxRowWidth /
                       max(baseSlotSpacing, len(effectSpecs) * baseSlotSpacing))
        slotSpacing = baseSlotSpacing * rowScale
        startX = -0.5 * slotSpacing * (len(effectSpecs) - 1)
        for effectIndex, (effectName, track, level, labelText) in enumerate(effectSpecs):
            slot = self.statusEffectRoot.attachNewNode(
                'cog-status-effect-%d' % effectIndex)
            slot.setX(startX + effectIndex * slotSpacing)
            slot.setScale(rowScale)

            category = CogStatusEffects.getEffectCategory(effectName)
            if category == CogStatusEffects.EFFECT_CATEGORY_BUFF:
                backgroundColor = STATUS_BUFF_BACKGROUND
            else:
                backgroundColor = STATUS_DEBUFF_BACKGROUND

            # Two flat frames create a crisp dark outline and a completely
            # opaque category-colored square behind transparent gag artwork.
            DirectFrame(
                parent=slot,
                relief=DGG.FLAT,
                frameColor=STATUS_TILE_BORDER,
                frameSize=(-0.066, 0.066, -0.066, 0.066),
                pos=(0, 0.04, 0))
            DirectFrame(
                parent=slot,
                relief=DGG.FLAT,
                frameColor=backgroundColor,
                frameSize=(-0.0605, 0.0605, -0.0605, 0.0605),
                pos=(0, 0.03, 0))

            icon = GagIconUtil.getGagIcon(track, level)
            icon.reparentTo(slot)
            icon.setScale(0.82)

            countdownLabel = None
            if labelText is not None:
                # Lure keeps its remaining-round counter.  The five one-shot
                # gag debuffs need only their exact source-gag icon.
                countdownLabel = DirectLabel(
                    parent=slot,
                    relief=None,
                    text=labelText,
                    pos=(0.040, -0.03, -0.043),
                    text_scale=0.047,
                    text_align=TextNode.ACenter,
                    text_fg=(1, 1, 1, 1),
                    text_shadow=(0, 0, 0, 1),
                    text_shadowOffset=(0.0025, 0.0025),
                    text_mayChange=0)
            self.statusEffectWidgets.append((slot, countdownLabel))

        self.statusEffectRoot.show()

    def show(self):
        DirectFrame.show(self)
        self.refreshDisplay(forceHead=self.head is None)

    def hide(self):
        DirectFrame.hide(self)

    def cleanup(self):
        self.ignoreAll()
        self.cleanupCog()
        self.__clearStatusEffectWidgets()
        self.statusEffectRoot.removeNode()
        del self.statusEffectRoot
        del self.statusEffectWidgets
        del self.statusEffects
        self.headHolder.removeNode()
        del self.headHolder
        if getattr(self, 'gui', None):
            self.gui.removeNode()
            del self.gui
        DirectFrame.destroy(self)

    def cleanupCog(self):
        if self.hpChangeEvent:
            self.ignore(self.hpChangeEvent)
            self.hpChangeEvent = None
        if self.head:
            self.head.removeNode()
            self.head = None
        self.typeText['text'] = ''
        self.levelText['text'] = ''
        self.nameText['text'] = ''
        self.statusEffects = {}
        self.__clearStatusEffectWidgets()
        self.statusEffectRoot.hide()
        self.avatar = None
