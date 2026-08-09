from panda3d.core import *
from panda3d.toontown import *
from direct.distributed.ClockDelta import *
import math
import random
from panda3d.core import Point3
from direct.directnotify import DirectNotifyGlobal
from toontown.battle import SuitBattleGlobals
from . import SuitTimings
from . import SuitDNA
from toontown.toonbase import TTLocalizer
TIME_BUFFER_PER_WPT = 0.25
TIME_DIVISOR = 100
DISTRIBUTE_TASK_CREATION = 0

class SuitBase:
    notify = DirectNotifyGlobal.directNotify.newCategory('SuitBase')

    def __init__(self):
        self.dna = None
        self.level = 0
        self.maxHP = 10
        self.currHP = 10
        self.isSkelecog = 0
        self.isV2Cog = 0
        self.hpVariation = 1.0
        return

    def delete(self):
        pass

    def getStyleName(self):
        if hasattr(self, 'dna') and self.dna:
            return self.dna.name
        else:
            self.notify.error('called getStyleName() before dna was set!')
            return 'unknown'

    def getStyleDept(self):
        if hasattr(self, 'dna') and self.dna:
            return SuitDNA.getDeptFullname(self.dna.dept)
        else:
            self.notify.error('called getStyleDept() before dna was set!')
            return 'unknown'

    def getLevel(self):
        return self.level

    def _getBaseHpForLevel(self, level=None):
        if level is None:
            level = self.level
        attributes = SuitBattleGlobals.SuitAttributes[self.dna.name]
        hpTable = attributes['hp']
        hpIndex = int(level)
        if not 0 <= hpIndex < len(hpTable):
            self.notify.warning('setLevel %s is outside the %s hp table; clamping'
                                % (level, self.dna.name))
            hpIndex = min(max(hpIndex, 0), len(hpTable) - 1)
        return int(hpTable[hpIndex])

    def calculateBalancedMaxHP(self, level=None, hpVariation=None):
        if hpVariation is None:
            hpVariation = getattr(self, 'hpVariation', 1.0)
        return SuitBattleGlobals.calculateCogMaxHp(
            self._getBaseHpForLevel(level),
            hpVariation,
            bool(self.getV2Cog()),
            bool(self.getSkelecog()))

    def recalculateBalancedHP(self, refill=False):
        if not getattr(self, 'dna', None):
            return
        oldMax = max(1, int(getattr(self, 'maxHP', 1)))
        oldHp = int(getattr(self, 'currHP', oldMax))
        damageTaken = max(0, oldMax - oldHp)
        self.maxHP = self.calculateBalancedMaxHP()
        if refill:
            self.currHP = self.maxHP
        else:
            self.currHP = max(1, self.maxHP - damageTaken)
        # setDisplayName / notifyHPChange are client-only (Avatar) methods; the
        # AI Cog has neither, so guard on the capability, not on the SuitBase
        # method we always define.  Guarding updateDisplayNameWithHP here (as it
        # used to) was a no-op check that always passed and crashed the AI.
        if hasattr(self, 'setDisplayName'):
            self.updateDisplayNameWithHP()
        if hasattr(self, 'notifyHPChange'):
            self.notifyHPChange(1)

    def setLevel(self, level):
        # Keep any damage already taken when the level changes mid-battle
        # (Counterfeit Promotion demotions re-send setLevelDist).  The same
        # per-Cog HP roll and V2/Skelecog modifier follow the Cog to its new
        # level instead of being discarded.
        self.level = level
        self.recalculateBalancedHP(refill=False)

    def getDisplayLevel(self):
        level = self.getActualLevel()
        if getattr(self, 'skeleRevives', 0) > 0:
            level = '%s%s' % (level, TTLocalizer.SkeleRevivePostFix)
        return level

    def getHPDisplayText(self):
        currHP = int(max(0, getattr(self, 'currHP', 0)))
        maxHP = int(max(0, getattr(self, 'maxHP', 0)))
        return '%s / %s  HP' % (currHP, maxHP)

    def getBaseDisplayName(self):
        return TTLocalizer.SuitBaseNameWithLevel % {'name': self._name,
         'dept': self.getStyleDept(),
         'level': self.getDisplayLevel()}

    def getDisplayNameWithHP(self):
        return '%s\n%s' % (self.getBaseDisplayName(), self.getHPDisplayText())

    def updateDisplayNameWithHP(self):
        # Nameplate text is a client-only concept; the AI Cog is not an Avatar
        # and has no setDisplayName, so this must be a no-op server-side.
        if not hasattr(self, 'setDisplayName'):
            return
        if getattr(self, '_showHpOnNameplate', 1):
            self.setDisplayName(self.getDisplayNameWithHP())
        else:
            self.setDisplayName(self.getBaseDisplayName())

    def getSkelecog(self):
        return self.isSkelecog

    def setSkelecog(self, flag):
        flag = int(bool(flag))
        changed = flag != self.isSkelecog
        self.isSkelecog = flag
        if changed:
            self.recalculateBalancedHP(refill=False)

    def setV2Cog(self, flag):
        flag = int(bool(flag))
        changed = flag != self.isV2Cog
        self.isV2Cog = flag
        if changed:
            self.recalculateBalancedHP(refill=False)

    def getV2Cog(self):
        return getattr(self, 'isV2Cog', 0)

    def getV2GagExpMultiplier(self):
        if self.getV2Cog() and not self.getSkelecog():
            return 2
        return 1

    def getActualLevel(self):
        if hasattr(self, 'dna'):
            return SuitBattleGlobals.getActualFromRelativeLevel(self.getStyleName(), self.level) + 1
        else:
            self.notify.warning('called getActualLevel with no DNA, returning 1 for level')
            return 1

    def isFireable(self):
        """False for Cogs a pink slip cannot remove.

        Derived from DNA the client already has, so the Fire panel and the
        battle calculator agree without a new distributed field.
        """
        if not getattr(self, 'dna', None):
            return True
        from toontown.cogdominium import CogdoFieldOfficeGlobals
        return not CogdoFieldOfficeGlobals.isFinalBoss(
            self.getStyleName(), self.getActualLevel())

    def setPath(self, path):
        self.path = path
        self.pathLength = self.path.getNumPoints()

    def getPath(self):
        return self.path

    def printPath(self):
        print('%d points in path' % self.pathLength)
        for currPathPt in range(self.pathLength):
            indexVal = self.path.getPointIndex(currPathPt)
            print('\t', self.sp.dnaStore.getSuitPointWithIndex(indexVal))

    def makeLegList(self):
        self.legList = SuitLegList(self.path, self.sp.dnaStore, self.sp.suitWalkSpeed, SuitTimings.fromSky, SuitTimings.toSky, SuitTimings.fromSuitBuilding, SuitTimings.toSuitBuilding, SuitTimings.toToonBuilding)
