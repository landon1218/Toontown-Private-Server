from direct.directnotify import DirectNotifyGlobal
from toontown.shtiker import CogPageGlobals
from toontown.suit import SuitDNA


class CogPageManagerAI:
    notify = DirectNotifyGlobal.directNotify.newCategory('CogPageManagerAI')

    def __init__(self, air):
        self.air = air

    def __makeDefaultStatusList(self):
        return [CogPageGlobals.COG_UNSEEN] * len(SuitDNA.cogGalleryHeadTypes)

    def __makeDefaultCountList(self):
        return [0] * len(SuitDNA.cogGalleryHeadTypes)

    def __getCogIndex(self, cogRecord):
        cogType = cogRecord.get('type')
        if cogType in SuitDNA.cogGalleryHeadTypes:
            return SuitDNA.getCogGalleryIndex(cogType)

        # Boss records may only carry a department. In the Cog Gallery these are
        # stored on the first cog slot of that department so the encounter is not
        # lost, but regular cogs keep their exact head type.
        dept = cogRecord.get('track')
        if dept in SuitDNA.suitDepts:
            return SuitDNA.suitDepts.index(dept) * SuitDNA.suitsPerDept

        self.notify.warning('Unknown cog page record: %s' % (cogRecord,))
        return None

    def __normalizeCogStatus(self, toon):
        statuses = list(toon.getCogStatus() or [])
        counts = list(toon.getCogCount() or [])
        targetLen = len(SuitDNA.cogGalleryHeadTypes)
        if len(statuses) < targetLen:
            statuses += [CogPageGlobals.COG_UNSEEN] * (targetLen - len(statuses))
        if len(counts) < targetLen:
            counts += [0] * (targetLen - len(counts))
        return statuses[:targetLen], counts[:targetLen]

    def __getCompleteStatus(self, count, cogIndex):
        cog = cogIndex % SuitDNA.suitsPerDept
        # COG_QUOTAS contains the first and second completion thresholds, not
        # per-department tables.  Every row, including Support Bots, uses the
        # same two tier-relative quota sets.
        quota = CogPageGlobals.COG_QUOTAS[0][cog]
        secondQuota = CogPageGlobals.COG_QUOTAS[1][cog]
        if count >= quota + secondQuota:
            return CogPageGlobals.COG_COMPLETE2
        if count >= quota:
            return CogPageGlobals.COG_COMPLETE1
        return CogPageGlobals.COG_DEFEATED

    def toonKilledCogs(self, toon, suitsKilled, zoneId):
        if toon is None:
            return
        statuses, counts = self.__normalizeCogStatus(toon)
        changed = False
        for cogRecord in suitsKilled:
            cogIndex = self.__getCogIndex(cogRecord)
            if cogIndex is None:
                continue
            counts[cogIndex] += 1
            newStatus = self.__getCompleteStatus(counts[cogIndex], cogIndex)
            if newStatus > statuses[cogIndex]:
                statuses[cogIndex] = newStatus
            changed = True

        if changed:
            toon.b_setCogStatus(statuses)
            toon.b_setCogCount(counts)

    def toonEncounteredCogs(self, toon, suitsEncountered, zoneId):
        if toon is None:
            return
        statuses, counts = self.__normalizeCogStatus(toon)
        changed = False
        for cogRecord in suitsEncountered:
            cogIndex = self.__getCogIndex(cogRecord)
            if cogIndex is None:
                continue
            if statuses[cogIndex] < CogPageGlobals.COG_BATTLED:
                statuses[cogIndex] = CogPageGlobals.COG_BATTLED
                changed = True

        if changed:
            toon.b_setCogStatus(statuses)
            toon.b_setCogCount(counts)
