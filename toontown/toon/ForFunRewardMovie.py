"""Battle-style reward movie used by gag-EXP For Fun ToonTasks."""

from panda3d.otp import NametagGlobals
from direct.interval.IntervalGlobal import Func, Parallel, Sequence, SoundInterval, Wait

from toontown.battle import MovieCamera
from toontown.battle import RewardPanel
from toontown.battle.BattleSounds import globalBattleSoundCache
from toontown.toonbase import ToontownBattleGlobals
from toontown.toonbase import TTLocalizer


class ForFunGagExpMovie(object):
    """Play one or more task gag-EXP awards like a battle victory reward."""

    def __init__(self, owner):
        self.owner = owner
        self.panel = None
        self.movieTrack = None
        self.doneCallback = None
        self.av = None
        self.isLocalToon = False
        self.finishing = False
        self.active = False

    @staticmethod
    def _decodePayload(payload):
        if not payload:
            return []
        try:
            payloadType = int(payload[0])
        except (TypeError, ValueError):
            return []

        entries = []
        if payloadType == 1 and len(payload) >= 4:
            entries.append((int(payload[1]), int(payload[2]), int(payload[3])))
        elif payloadType == 2 and len(payload) >= 2:
            try:
                count = max(0, int(payload[1]))
            except (TypeError, ValueError):
                return []
            offset = 2
            for unused in range(count):
                if offset + 2 >= len(payload):
                    break
                try:
                    entries.append((int(payload[offset]),
                                    int(payload[offset + 1]),
                                    int(payload[offset + 2])))
                except (TypeError, ValueError):
                    pass
                offset += 3

        cleanEntries = []
        seenTracks = set()
        for track, origExp, amount in entries:
            if track in seenTracks:
                continue
            if not 0 <= track < ToontownBattleGlobals.NUM_GAG_TRACKS:
                continue
            if amount <= 0:
                continue
            cleanEntries.append((track, max(0, origExp), amount))
            seenTracks.add(track)
        return cleanEntries

    def canPlay(self, payload):
        return bool(self._decodePayload(payload))

    def play(self, payload, av, isLocalToon, doneCallback):
        entries = self._decodePayload(payload)
        if not isLocalToon or not entries:
            return False

        self.cleanup(finishTrack=True)
        self.av = av
        self.isLocalToon = isLocalToon
        self.doneCallback = doneCallback

        expList = []
        for track in range(ToontownBattleGlobals.NUM_GAG_TRACKS):
            try:
                expList.append(base.localAvatar.experience.getExp(track))
            except Exception:
                expList.append(0)
        for track, origExp, amount in entries:
            expList[track] = origExp

        self.panel = RewardPanel.RewardPanel(TTLocalizer.ForFunRewardPanelTitle)
        self.panel.hide()

        summaryTrack = Sequence(
            Func(self._beginMovie),
            Func(self.panel.initGagFrame, base.localAvatar, expList, [0, 0, 0, 0], False),
            Func(self.panel.show),
            Wait(0.5))

        for track, origExp, amount in entries:
            hasUber = 0
            try:
                hasUber = base.localAvatar.inventory.numItem(
                    track, ToontownBattleGlobals.UBER_GAG_LEVEL_INDEX)
            except Exception:
                pass
            for interval in self.panel.getTrackIntervalList(
                    base.localAvatar, track, origExp, amount, hasUber):
                summaryTrack.append(interval)

        summaryTrack.append(Wait(0.8))
        summaryTrack.append(Func(self._completeMovie))

        duration = max(0.1, summaryTrack.getDuration())
        cameraTrack = MovieCamera.chooseRewardShot(
            base.localAvatar, duration, allowGroupShot=0)
        tracks = [summaryTrack, cameraTrack]
        danceSound = globalBattleSoundCache.getSound('ENC_Win.ogg')
        if danceSound:
            tracks.append(SoundInterval(danceSound, duration=duration, loop=1))

        self.movieTrack = Parallel(*tracks)
        self.active = True
        self.owner.accept('escape', self.skip)
        self.owner.accept(RewardPanel.RewardPanel.SkipBattleMovieEvent, self.skip)
        self.movieTrack.start()
        return True

    def _beginMovie(self):
        camera.wrtReparentTo(render)
        try:
            base.localAvatar.stopLookAround()
        except Exception:
            pass
        try:
            base.localAvatar.stopUpdateSmartCamera()
        except Exception:
            pass
        base.localAvatar.loop('victory')
        NametagGlobals.setOnscreenChatForced(1)

    def skip(self):
        track = self.movieTrack
        if track and not self.finishing:
            track.finish()

    def _teardown(self):
        if not self.active and self.panel is None:
            return
        self.active = False
        self.owner.ignore('escape')
        self.owner.ignore(RewardPanel.RewardPanel.SkipBattleMovieEvent)
        NametagGlobals.setOnscreenChatForced(0)
        if self.panel:
            self.panel.destroy()
            self.panel = None
        try:
            base.localAvatar.loop('neutral')
        except Exception:
            pass
        try:
            base.localAvatar.startUpdateSmartCamera()
        except Exception:
            pass

    def _completeMovie(self):
        if self.finishing:
            return
        self.finishing = True
        callback = self.doneCallback
        av = self.av
        isLocalToon = self.isLocalToon
        self.movieTrack = None
        self.doneCallback = None
        self.av = None
        self.isLocalToon = False
        self._teardown()
        try:
            if callback:
                callback(av, isLocalToon)
        finally:
            self.finishing = False

    def cleanup(self, finishTrack=True):
        track = self.movieTrack
        if track and finishTrack and not self.finishing:
            track.finish()
            return
        self.movieTrack = None
        self.doneCallback = None
        self.av = None
        self.isLocalToon = False
        self._teardown()
