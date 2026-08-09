"""Regression checks for the fishing tasks sprinkled into custom-track training.

The custom animated gag tracks (Hammer, Magic, Boom) unlock one animation frame
at a time.  Each frame is normally a "defeat some Cogs" filler task, but has a
minority chance of instead being a "catch N <fish family> in <playground>" task.
This exercises the selection logic in Quests.chooseMatchingQuest and drives full
training arcs through the real chooseBestQuests offer path.

Run with the game's Panda Python; this starts no server or district::

    ppython tools/test_training_fish_tasks.py
"""
import sys, builtins

REPO = r'B:\open-toontown-develop'
sys.path.insert(0, REPO)


class _StubConfig:
    def GetBool(self, name, default=0): return default
    def GetInt(self, name, default=0): return default
    def GetFloat(self, name, default=0.0): return default
    def GetString(self, name, default=''): return default


class _StubSimBase:
    config = _StubConfig()


builtins.simbase = _StubSimBase()
builtins.config = _StubConfig()

from toontown.quest import Quests
from toontown.toonbase import ToontownBattleGlobals as TBG
from otp.otpbase import OTPGlobals


class Npc:
    def __init__(self, npcId, zoneId):
        self._id = npcId
        self.zoneId = zoneId

    def getNpcId(self): return self._id
    def getHq(self): return 1
    def getTailor(self): return 0


class Av:
    def __init__(self, tier, track):
        self.tier = tier
        self.history = []
        self.questHistory = []
        self.quests = []
        self.trackAccess = [0, 0, 0, 0, 1, 1, 0, 0, 0, 0]  # throw + squirt
        self.trackProgressId = track
        self.trackProgress = 0

    def getDoId(self): return 7777
    def getRewardTier(self): return self.tier
    def getRewardHistory(self): return (self.tier, list(self.history))
    def getQuestHistory(self): return list(self.questHistory)
    def getTrackProgress(self): return (self.trackProgressId, self.trackProgress)
    def getTrackAccess(self): return list(self.trackAccess)
    def getGameAccess(self): return OTPGlobals.AccessFull
    def hasCogPart(self, p, d): return 0


ALL_FISH_QIDS = set()
for _slots in Quests.TrainingFishQuestDict.values():
    ALL_FISH_QIDS.update(_slots.values())


def _applyOffered(av, rewardId):
    """Record + apply an already-transformed reward, like assign + turn-in."""
    av.history.append(rewardId)
    if 1000 < rewardId < 2000:                    # per-track animation frame
        track = (rewardId - 1000) // 100
        index = rewardId % 100
        assert track == av.trackProgressId, (track, av.trackProgressId)
        av.trackProgress |= 1 << (index - 1)
    elif 901 <= rewardId <= 910:                  # track complete
        track = rewardId - 901
        av.trackAccess[track] = 1
        av.trackProgressId = -1
        av.trackProgress = 0


# ---------------------------------------------------------------------------
# 1) Unit-level: chooseMatchingQuest weighting, gating and history behaviour
# ---------------------------------------------------------------------------
def test_selection():
    TIER = Quests.DG_TIER
    REWARD = 801
    fishId = Quests.TrainingFishQuestDict[TIER][REWARD]
    cogIds = Quests.Tier2Reward2QuestsDict[TIER][Quests.Any][:4]

    class SimpleAv:
        def __init__(self, track): self.track = track
        def getDoId(self): return 42
        def getTrackProgress(self): return (self.track, 0)

    def rate(track, poolHasFish, trials=4000):
        av = SimpleAv(track)
        fish = 0
        for s in range(trials):
            Quests.QuestRandGen.seed(s)
            pool = list(cogIds) + ([fishId] if poolHasFish else [])
            q = Quests.chooseMatchingQuest(TIER, pool, REWARD, None, av)
            if q == fishId:
                fish += 1
            else:
                assert q in cogIds, 'unexpected quest %s' % q
        return 100.0 * fish / trials

    # Custom tracks: minority (~30%) fishing, favouring the Cog task
    for tr in (TBG.HAMMER_TRACK, TBG.MAGIC_TRACK, TBG.BOOM_TRACK):
        pct = rate(tr, True)
        assert 25 <= pct <= 35, 'track %s fish%%=%.1f out of band' % (tr, pct)

    # Vanilla tracks: never fishing
    for tr in (TBG.HEAL_TRACK, TBG.TRAP_TRACK, TBG.LURE_TRACK,
               TBG.SOUND_TRACK, TBG.DROP_TRACK):
        assert rate(tr, True) == 0.0, 'fish leaked while training track %s' % tr

    # Already-finished fishing frame (absent from the pool): never re-offered
    assert rate(TBG.HAMMER_TRACK, False) == 0.0

    # Non-frame rewards are untouched
    av = SimpleAv(TBG.HAMMER_TRACK)
    for s in range(500):
        Quests.QuestRandGen.seed(s)
        pool = list(Quests.Tier2Reward2QuestsDict[TIER].get(100, [])) + [fishId]
        if pool[:-1]:
            assert Quests.chooseMatchingQuest(TIER, pool, 100, None, av) != fishId
    print('test_selection: PASS')


# ---------------------------------------------------------------------------
# 2) Whole-genus matching (no sub-species), right pond only
# ---------------------------------------------------------------------------
def test_genus_matching():
    from toontown.toonbase import ToontownGlobals as TTG
    q = Quests.getQuest(Quests.TrainingFishQuestDict[Quests.DG_TIER][801])
    assert q.getFishType() == (2, Quests.AnySpecies)      # Cat Fish family
    for species in range(5):
        assert q.doesFishCount(1, 2, species, TTG.DaisyGardens)
    assert not q.doesFishCount(1, 12, 0, TTG.DaisyGardens)  # a Dog Fish
    assert not q.doesFishCount(1, 2, 0, TTG.MinniesMelodyland)  # wrong pond
    print('test_genus_matching: PASS')


# ---------------------------------------------------------------------------
# 3) End-to-end: full training arcs complete via the real offer path
# ---------------------------------------------------------------------------
def run_arc(tier, track, expect_zone, expect_genus, prefer_fish=True):
    av = Av(tier, track)
    npc = Npc(1001, expect_zone)
    fish_frames = cog_frames = steps = 0
    while steps < 600:
        steps += 1
        if av.trackAccess[track] == 1:
            break
        if (Quests.avatarHasAllRequiredRewards(av, av.tier) and
                not Quests.avatarWorkingOnRequiredRewards(av)):
            assert Quests.rewardTierExists(av.tier + 1)
            av.tier += 1
            av.history = []
            av.questHistory = []
            continue
        offers = Quests.chooseBestQuests(av.tier, npc, av)
        assert offers, ('STUCK at step %d tier %d hist %s' %
                        (steps, av.tier, av.history))
        chosen = None
        if prefer_fish:
            for o in offers:
                if o[0] in ALL_FISH_QIDS:
                    chosen = o
                    break
        if chosen is None:
            chosen = offers[0]
        qid, rewardId, toNpc = chosen
        if qid in ALL_FISH_QIDS:
            fish_frames += 1
            fq = Quests.getQuest(qid)
            assert fq.getLocation() == expect_zone, (qid, fq.getLocation())
            assert fq.getFishType() == (expect_genus, Quests.AnySpecies)
        elif 1000 < rewardId < 2000:
            cog_frames += 1
        av.quests.append([qid, Quests.ToonHQ, toNpc, rewardId, 0])
        av.quests.pop()                # accept + instantly complete + turn in
        _applyOffered(av, rewardId)
        av.questHistory.append(qid)
    else:
        raise AssertionError('arc did not finish (tier %d)' % av.tier)
    return fish_frames, cog_frames, av


def test_arcs():
    # Packed hammer arc (Daisy Gardens, Cat Fish)
    f, c, av = run_arc(Quests.DG_TIER, TBG.HAMMER_TRACK, 5000, 2)
    assert av.trackAccess[TBG.HAMMER_TRACK] == 1
    assert f + c == 15 and f >= 1
    print('test_arcs: DG hammer  fish=%d cog=%d (unlocked)' % (f, c))

    # Packed final boom arc (Donald's Dreamland, Cat Fish)
    f, c, av = run_arc(Quests.DL_TIER + 3, TBG.BOOM_TRACK, 9000, 2)
    assert av.trackAccess[TBG.BOOM_TRACK] == 1 and f + c == 15
    print('test_arcs: DDL boom   fish=%d cog=%d (unlocked)' % (f, c))

    # Three-tier magic arc that spans a frame tier + a completion tier
    f, c, av = run_arc(Quests.TT_TIER + 2, TBG.MAGIC_TRACK, 2000, 4)
    assert av.trackAccess[TBG.MAGIC_TRACK] == 1 and f >= 1
    print('test_arcs: TTC magic  fish=%d cog=%d (unlocked)' % (f, c))

    # Vanilla arc must never offer a fishing task
    f, c, av = run_arc(Quests.MM_TIER + 1, TBG.SOUND_TRACK, 4000, 8)
    assert f == 0 and av.trackAccess[TBG.SOUND_TRACK] == 1
    print('test_arcs: MM sound   fish=%d (no fishing leaked, unlocked)' % f)


if __name__ == '__main__':
    test_selection()
    test_genus_matching()
    test_arcs()
    print('\nALL TRAINING-FISH-TASK CHECKS PASS')
