from otp.ai.AIBaseGlobal import *
from direct.task.Task import Task
from panda3d.core import *
from .DistributedNPCToonBaseAI import *
from toontown.quest import Quests
from toontown.quest import ForFunTaskRewards

class DistributedNPCToonAI(DistributedNPCToonBaseAI):
    FourthGagVelvetRopeBan = config.GetBool('want-ban-fourth-gag-velvet-rope', 0)

    def __init__(self, air, npcId, questCallback = None, hq = 0):
        DistributedNPCToonBaseAI.__init__(self, air, npcId, questCallback)
        self.hq = hq
        self.tutorial = 0
        self.pendingAvId = None
        return

    QuestMovieValueMin = 0
    QuestMovieValueMax = 65535

    def _sendQuestMovie(self, movieType, avId, values):
        """Pack an NPC quest movie without allowing bad custom ids to kill AI.

        The variable quest payload in DistributedNPCToon.setMovie is a uint16
        array.  Custom quest, reward, NPC, status, and track values therefore
        must remain in the inclusive 0..65535 range.
        """
        safeValues = []
        for value in values:
            try:
                safeValue = int(value)
            except (TypeError, ValueError):
                safeValue = None
            if (safeValue is None or
                    safeValue < self.QuestMovieValueMin or
                    safeValue > self.QuestMovieValueMax):
                self.notify.error(
                    'Refusing quest movie %s for avatar %s: value %r is outside '
                    'the setMovie uint16 range.' % (movieType, avId, value))
                try:
                    self.air.writeServerEvent(
                        'quest-movie-range', avId,
                        'movie=%s invalidValue=%r npc=%s' %
                        (movieType, value, self.npcId))
                except Exception:
                    pass
                self.pendingAvId = None
                self.pendingQuests = None
                self.pendingTracks = None
                self.pendingTrackQuest = None
                self.busy = avId
                self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_REJECT,
                 self.npcId, avId, [],
                 ClockDelta.globalClockDelta.getRealNetworkTime()])
                if not self.tutorial:
                    taskMgr.doMethodLater(5.5, self.sendClearMovie,
                                          self.uniqueName('clearMovie'))
                return False
            safeValues.append(safeValue)

        try:
            self.sendUpdate('setMovie', [movieType, self.npcId, avId, safeValues,
             ClockDelta.globalClockDelta.getRealNetworkTime()])
        except ValueError as error:
            # Keep a malformed task definition from terminating readerPollTask
            # and taking the entire district down.
            self.notify.error(
                'Could not pack quest movie %s for avatar %s: %s' %
                (movieType, avId, error))
            try:
                self.air.writeServerEvent(
                    'quest-movie-pack', avId,
                    'movie=%s npc=%s error=%s' %
                    (movieType, self.npcId, error))
            except Exception:
                pass
            self.pendingAvId = None
            self.pendingQuests = None
            self.pendingTracks = None
            self.pendingTrackQuest = None
            self.busy = avId
            self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_REJECT,
             self.npcId, avId, [],
             ClockDelta.globalClockDelta.getRealNetworkTime()])
            if not self.tutorial:
                taskMgr.doMethodLater(5.5, self.sendClearMovie,
                                      self.uniqueName('clearMovie'))
            return False
        return True

    def getTutorial(self):
        return self.tutorial

    def setTutorial(self, val):
        self.tutorial = val

    def getHq(self):
        return self.hq

    def avatarEnter(self):
        avId = self.air.getAvatarIdFromSender()
        self.notify.debug('avatar enter ' + str(avId))
        self.air.questManager.requestInteract(avId, self)
        DistributedNPCToonBaseAI.avatarEnter(self)

    def chooseQuest(self, questId):
        avId = self.air.getAvatarIdFromSender()
        self.notify.debug('chooseQuest: avatar %s choseQuest %s' % (avId, questId))
        if not self.pendingAvId:
            self.notify.warning('chooseQuest: not expecting an answer from any avatar: %s' % avId)
            return
        if self.pendingAvId != avId:
            self.notify.warning('chooseQuest: not expecting an answer from this avatar: %s' % avId)
            return
        if self.pendingQuests is None:
            self.notify.warning('chooseQuest: not expecting a quest choice from this avatar: %s' % avId)
            self.air.writeServerEvent('suspicious', avId, 'unexpected chooseQuest')
            return
        if questId == 0:
            self.pendingAvId = None
            self.pendingQuests = None
            self.air.questManager.avatarCancelled(avId)
            self.cancelChoseQuest(avId)
            return
        if questId == ForFunTaskRewards.REROLL_CHOICE_ID:
            self.air.questManager.avatarRerolledQuestChoices(avId, self)
            return
        if questId == 401:
            av = self.air.getDo(avId)
            if not av:
                self.notify.warning('chooseQuest: av not present: %s' % avId)
                return
            if av.getGameAccess() != ToontownGlobals.AccessFull:
                simbase.air.writeServerEvent('suspicious', avId, 'NPCToonAI.chooseQuest: non-paid player choosing task beyond velvet rope')
                self.sendTimeoutMovie(None)
                if self.FourthGagVelvetRopeBan:
                    av.ban('fourth gag track velvet rope hacking')
                return
        for quest in self.pendingQuests:
            if questId == quest[0]:
                self.pendingAvId = None
                self.pendingQuests = None
                self.air.questManager.avatarChoseQuest(avId, self, *quest)
                return

        self.notify.warning('chooseQuest: avatar: %s chose a quest not offered: %s' % (avId, questId))
        self.pendingAvId = None
        self.pendingQuests = None
        return

    def chooseTrack(self, trackId):
        avId = self.air.getAvatarIdFromSender()
        self.notify.debug('chooseTrack: avatar %s choseTrack %s' % (avId, trackId))
        if not self.pendingAvId:
            self.notify.warning('chooseTrack: not expecting an answer from any avatar: %s' % avId)
            return
        if self.pendingAvId != avId:
            self.notify.warning('chooseTrack: not expecting an answer from this avatar: %s' % avId)
            return
        if self.pendingTracks is None:
            self.notify.warning('chooseTrack: not expecting a track choice from this avatar: %s' % avId)
            self.air.writeServerEvent('suspicious', avId, 'unexpected chooseTrack')
            return
        if trackId == -1:
            self.pendingAvId = None
            self.pendingTracks = None
            self.pendingTrackQuest = None
            self.air.questManager.avatarCancelled(avId)
            self.cancelChoseTrack(avId)
            return
        for track in self.pendingTracks:
            if trackId == track:
                self.air.questManager.avatarChoseTrack(avId, self, self.pendingTrackQuest, trackId)
                self.pendingAvId = None
                self.pendingTracks = None
                self.pendingTrackQuest = None
                return

        self.notify.warning('chooseTrack: avatar: %s chose a track not offered: %s' % (avId, trackId))
        self.pendingAvId = None
        self.pendingTracks = None
        self.pendingTrackQuest = None
        return

    def sendTimeoutMovie(self, task):
        self.pendingAvId = None
        self.pendingQuests = None
        self.pendingTracks = None
        self.pendingTrackQuest = None
        self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_TIMEOUT,
         self.npcId,
         self.busy,
         [],
         ClockDelta.globalClockDelta.getRealNetworkTime()])
        self.sendClearMovie(None)
        self.busy = 0
        return Task.done

    def sendClearMovie(self, task):
        self.pendingAvId = None
        self.pendingQuests = None
        self.pendingTracks = None
        self.pendingTrackQuest = None
        self.busy = 0
        self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_CLEAR,
         self.npcId,
         0,
         [],
         ClockDelta.globalClockDelta.getRealNetworkTime()])
        return Task.done

    def rejectAvatar(self, avId):
        self.busy = avId
        self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_REJECT,
         self.npcId,
         avId,
         [],
         ClockDelta.globalClockDelta.getRealNetworkTime()])
        if not self.tutorial:
            taskMgr.doMethodLater(5.5, self.sendClearMovie, self.uniqueName('clearMovie'))

    def rejectAvatarTierNotDone(self, avId):
        self.busy = avId
        self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_TIER_NOT_DONE,
         self.npcId,
         avId,
         [],
         ClockDelta.globalClockDelta.getRealNetworkTime()])
        if not self.tutorial:
            taskMgr.doMethodLater(5.5, self.sendClearMovie, self.uniqueName('clearMovie'))

    def completeQuest(self, avId, questId, rewardId, forFunMoviePayload=None):
        self.busy = avId
        if not self._sendQuestMovie(
                NPCToons.QUEST_MOVIE_COMPLETE, avId,
                [questId, rewardId, 0] + (forFunMoviePayload or [])):
            return
        if not self.tutorial:
            taskMgr.doMethodLater(60.0, self.sendTimeoutMovie, self.uniqueName('clearMovie'))

    def incompleteQuest(self, avId, questId, completeStatus, toNpcId):
        self.busy = avId
        if not self._sendQuestMovie(
                NPCToons.QUEST_MOVIE_INCOMPLETE, avId,
                [questId, completeStatus, toNpcId]):
            return
        if not self.tutorial:
            taskMgr.doMethodLater(60.0, self.sendTimeoutMovie, self.uniqueName('clearMovie'))

    def assignQuest(self, avId, questId, rewardId, toNpcId):
        self.busy = avId
        if self.questCallback:
            self.questCallback()
        if not self._sendQuestMovie(
                NPCToons.QUEST_MOVIE_ASSIGN, avId,
                [questId, rewardId, toNpcId]):
            return
        if not self.tutorial:
            taskMgr.doMethodLater(60.0, self.sendTimeoutMovie, self.uniqueName('clearMovie'))

    def presentQuestChoice(self, avId, quests):
        self.busy = avId
        self.pendingAvId = avId
        self.pendingQuests = quests
        flatQuests = []
        for quest in quests:
            flatQuests.extend(quest)

        if not self._sendQuestMovie(
                NPCToons.QUEST_MOVIE_QUEST_CHOICE, avId, flatQuests):
            return
        if not self.tutorial:
            taskMgr.doMethodLater(60.0, self.sendTimeoutMovie, self.uniqueName('clearMovie'))

    def presentTrackChoice(self, avId, questId, tracks):
        self.busy = avId
        self.pendingAvId = avId
        self.pendingTracks = tracks
        self.pendingTrackQuest = questId
        if not self._sendQuestMovie(
                NPCToons.QUEST_MOVIE_TRACK_CHOICE, avId, tracks):
            return
        if not self.tutorial:
            taskMgr.doMethodLater(60.0, self.sendTimeoutMovie, self.uniqueName('clearMovie'))

    def cancelChoseQuest(self, avId):
        self.busy = avId
        self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_QUEST_CHOICE_CANCEL,
         self.npcId,
         avId,
         [],
         ClockDelta.globalClockDelta.getRealNetworkTime()])
        if not self.tutorial:
            taskMgr.doMethodLater(60.0, self.sendTimeoutMovie, self.uniqueName('clearMovie'))

    def cancelChoseTrack(self, avId):
        self.busy = avId
        self.sendUpdate('setMovie', [NPCToons.QUEST_MOVIE_TRACK_CHOICE_CANCEL,
         self.npcId,
         avId,
         [],
         ClockDelta.globalClockDelta.getRealNetworkTime()])
        if not self.tutorial:
            taskMgr.doMethodLater(60.0, self.sendTimeoutMovie, self.uniqueName('clearMovie'))

    def setMovieDone(self):
        avId = self.air.getAvatarIdFromSender()
        self.notify.debug('setMovieDone busy: %s avId: %s' % (self.busy, avId))
        if self.busy == avId:
            taskMgr.remove(self.uniqueName('clearMovie'))
            self.sendClearMovie(None)
        elif self.busy:
            self.air.writeServerEvent('suspicious', avId, 'DistributedNPCToonAI.setMovieDone busy with %s' % self.busy)
            self.notify.warning('somebody called setMovieDone that I was not busy with! avId: %s' % avId)
        return
