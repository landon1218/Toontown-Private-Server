from direct.directnotify import DirectNotifyGlobal
from direct.distributed.DistributedObjectAI import DistributedObjectAI
from direct.showbase.MessengerGlobal import messenger


class DistributedTrophyMgrAI(DistributedObjectAI):
    notify = DirectNotifyGlobal.directNotify.newCategory('DistributedTrophyMgrAI')
    MaxLeaders = 10

    def __init__(self, air):
        DistributedObjectAI.__init__(self, air)
        self.trophiesByAvId = {}
        self.leaderInfo = ([], [], [])

    def announceGenerate(self):
        DistributedObjectAI.announceGenerate(self)
        self.__rebuildLeaderInfo()

    def requestTrophyScore(self):
        avId = self.air.getAvatarIdFromSender()
        score = self.__getScore(avId)
        toon = self.air.doId2do.get(avId)
        if toon and hasattr(toon, 'd_setTrophyScore'):
            toon.d_setTrophyScore(score)

    def getLeaderInfo(self):
        return self.leaderInfo

    def __getScore(self, avId):
        record = self.trophiesByAvId.get(avId)
        if record:
            return record.get('score', 0)
        return 0

    def __updateOnlineToonScore(self, avId):
        toon = self.air.doId2do.get(avId)
        if toon and hasattr(toon, 'd_setTrophyScore'):
            toon.d_setTrophyScore(self.__getScore(avId))

    def __rebuildLeaderInfo(self):
        leaders = list(self.trophiesByAvId.values())
        leaders.sort(key=lambda record: (-record.get('score', 0), str(record.get('name', '')).lower(), record.get('avId', 0)))
        leaders = leaders[:self.MaxLeaders]
        avIds = [record.get('avId', 0) for record in leaders]
        names = [record.get('name', '') for record in leaders]
        scores = [record.get('score', 0) for record in leaders]
        self.leaderInfo = (avIds, names, scores)

    def __markChanged(self):
        self.__rebuildLeaderInfo()
        messenger.send('leaderboardChanged')
        messenger.send('leaderboardFlush')

    def addTrophy(self, avId, name, numFloors):
        if not avId:
            return
        numFloors = max(1, int(numFloors or 1))
        record = self.trophiesByAvId.setdefault(avId, {'avId': avId, 'name': name, 'score': 0, 'buildings': {}})
        record['name'] = name
        record['buildings'][numFloors] = record['buildings'].get(numFloors, 0) + 1
        record['score'] += numFloors
        self.__updateOnlineToonScore(avId)
        self.__markChanged()

    def removeTrophy(self, avId, numFloors):
        record = self.trophiesByAvId.get(avId)
        if not record:
            return
        numFloors = max(1, int(numFloors or 1))
        buildings = record.get('buildings', {})
        if buildings.get(numFloors, 0) > 1:
            buildings[numFloors] -= 1
        else:
            buildings.pop(numFloors, None)
        record['score'] = max(0, record.get('score', 0) - numFloors)
        if record['score'] <= 0 or not buildings:
            self.trophiesByAvId.pop(avId, None)
        self.__updateOnlineToonScore(avId)
        self.__markChanged()
