from direct.gui.DirectGui import DGG, DirectFrame, DirectLabel
from direct.task.Task import Task
from panda3d.core import TextNode
from toontown.toonbase import TTLocalizer


class FacilityProgressRibbon:
    """Small client HUD backed by the facility's distributed suit roster."""

    def __init__(self, facility, currentFloor, totalFloors, totalBattles):
        self.facility = facility
        self.currentFloor = max(1, int(currentFloor))
        self.totalFloors = max(1, int(totalFloors))
        self.totalBattles = max(0, int(totalBattles))
        self.baselineReady = False
        self.lastRemaining = self.totalBattles
        self.taskName = 'facility-progress-%s' % id(self)
        self.frame = DirectFrame(
            parent=aspect2d, relief=DGG.FLAT,
            frameColor=(0.055, 0.15, 0.27, 0.91),
            frameSize=(-0.42, 0.42, -0.055, 0.055),
            pos=(0, 0, 0.91), sortOrder=DGG.FOREGROUND_SORT_INDEX)
        self.label = DirectLabel(
            parent=self.frame, relief=None, text='',
            text_scale=0.043, text_fg=(1, 1, 1, 1),
            text_shadow=(0, 0, 0, 0.6), text_align=TextNode.ACenter,
            textMayChange=1, pos=(0, 0, -0.014))
        self.__update()
        taskMgr.doMethodLater(0.5, self.__updateTask, self.taskName)

    def destroy(self):
        taskMgr.remove(self.taskName)
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None
        self.label = None
        self.facility = None

    def setFloor(self, currentFloor, totalFloors=None):
        self.currentFloor = max(1, int(currentFloor))
        if totalFloors is not None:
            self.totalFloors = max(1, int(totalFloors))
        self.__update()

    def __getLevels(self):
        rooms = getattr(self.facility, 'rooms', None)
        if rooms:
            return [room for room in rooms if hasattr(room, 'suitIds')]
        if hasattr(self.facility, 'suitIds'):
            return [self.facility]
        return []

    def __getRemainingBattles(self):
        levels = self.__getLevels()
        if not levels:
            return self.lastRemaining

        allSuitIds = []
        for level in levels:
            allSuitIds.extend(getattr(level, 'suitIds', []) or [])
            allSuitIds.extend(getattr(level, 'reserveSuitIds', []) or [])

        if not self.baselineReady:
            if not allSuitIds:
                if self.totalBattles == 0:
                    self.baselineReady = True
                return self.lastRemaining
            for suitId in allSuitIds:
                suit = base.cr.doId2do.get(suitId)
                if suit is None or not hasattr(suit, 'spec'):
                    return self.lastRemaining
            self.baselineReady = True

        activeCells = set()
        for level in levels:
            levelId = getattr(level, 'doId', id(level))
            suitIds = (
                list(getattr(level, 'suitIds', []) or []) +
                list(getattr(level, 'reserveSuitIds', []) or []))
            for suitId in suitIds:
                suit = base.cr.doId2do.get(suitId)
                if suit is None or not hasattr(suit, 'spec'):
                    continue
                cellId = suit.spec.get('battleCell')
                if cellId is not None:
                    activeCells.add((levelId, cellId))

        remaining = min(self.totalBattles, len(activeCells))
        # Facility fights do not respawn, so transient object-generation
        # order must never make the displayed count climb back upward.
        self.lastRemaining = min(self.lastRemaining, remaining)
        return self.lastRemaining

    def __updateTask(self, task):
        self.__update()
        task.delayTime = 0.5
        return Task.again

    def __update(self):
        if self.label is None:
            return
        remaining = self.__getRemainingBattles()
        if remaining == 1:
            battleText = TTLocalizer.FacilityProgressOneBattle
        elif remaining == 0:
            battleText = TTLocalizer.FacilityProgressClear
        else:
            battleText = TTLocalizer.FacilityProgressBattles % remaining
        self.label['text'] = TTLocalizer.FacilityProgressRibbon % (
            self.currentFloor, self.totalFloors, battleText)
