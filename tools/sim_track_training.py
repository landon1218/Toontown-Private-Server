"""Simulate the full storyline reward flow through the real Quests.py logic.

Drives getNextRewards / transformReward / chooseTrackChoiceQuest /
avatarHasAllRequiredRewards for every combination of track choices (2^7 arcs)
and asserts every run ends the storyline (tier 18) with exactly 9 of 10 tracks.
"""
import sys, itertools, builtins
sys.path.insert(0, r'B:\open-toontown-develop')


class _StubConfig:
    def GetBool(self, name, default=0):
        return default

    def GetInt(self, name, default=0):
        return default

    def GetFloat(self, name, default=0.0):
        return default

    def GetString(self, name, default=''):
        return default


class _StubSimBase:
    config = _StubConfig()


builtins.simbase = _StubSimBase()
builtins.config = _StubConfig()

from toontown.quest import Quests
from toontown.toonbase import ToontownBattleGlobals as TBG
from otp.otpbase import OTPGlobals

STORYLINE_END_TIER = 18  # LAWBOT_HQ_TIER
TRAINABLE = (0, 1, 2, 3, 6, 7, 8, 9)  # heal trap lure sound drop hammer magic boom


class FakeAv:
    def __init__(self):
        self.tier = 0
        self.history = []
        self.questHistory = []
        self.quests = []
        self.trackAccess = [0, 0, 0, 0, 1, 1, 0, 0, 0, 0]
        self.trackProgressId = -1
        self.trackProgress = 0

    def getDoId(self):
        return 42

    def getRewardTier(self):
        return self.tier

    def getRewardHistory(self):
        return (self.tier, list(self.history))

    def getQuestHistory(self):
        return list(self.questHistory)

    def getTrackProgress(self):
        return (self.trackProgressId, self.trackProgress)

    def getTrackAccess(self):
        return list(self.trackAccess)

    def getGameAccess(self):
        return OTPGlobals.AccessFull

    def hasCogPart(self, part, dept):
        return 0

    def fixTrackAccess(self):
        return 0


def applyReward(av, genericRewardId):
    """Replicate assignment-time transform + sendRewardAI bookkeeping."""
    actual = Quests.transformReward(genericRewardId, av)
    av.history.append(actual)
    reward = Quests.getReward(actual)
    name = reward.__class__.__name__
    if name == 'TrackProgressReward':
        assert av.trackProgressId == reward.getTrack(), (
            'progress for track %s while training %s' % (reward.getTrack(), av.trackProgressId))
        av.trackProgress |= 1 << (reward.getProgressIndex() - 1)
    elif name == 'TrackCompleteReward':
        track = reward.getTrack()
        assert av.trackProgress == 0b111111111111111, (
            'track %s completed with partial progress %s' % (track, bin(av.trackProgress)))
        av.trackAccess[track] = 1
        av.trackProgressId = -1
        av.trackProgress = 0
    elif name == 'TrackTrainingReward':
        raise AssertionError('400 should be handled via choice path')


def run(bits):
    av = FakeAv()
    arcs = []  # (tier, questId, chosenTrack)
    steps = 0
    while av.tier < STORYLINE_END_TIER:
        steps += 1
        assert steps < 5000, 'runaway at tier %s' % av.tier
        if Quests.avatarHasAllRequiredRewards(av, av.tier):
            assert Quests.rewardTierExists(av.tier + 1), 'no tier after %s' % av.tier
            av.tier += 1
            av.history = []
            continue
        numChoices = Quests.getNumChoices(av.tier)
        rewards = Quests.getNextRewards(numChoices, av.tier, av)
        assert rewards, 'STUCK: tier %s, training %s, progress %s, history %s' % (
            av.tier, av.trackProgressId, bin(av.trackProgress), av.history)
        r = rewards[0]
        if r == 400:
            questId = Quests.chooseTrackChoiceQuest(av.tier, av)
            assert questId is not None, 'no choice quest at tier %s (%s)' % (av.tier, av.trackAccess)
            # Multi-part chains (TTC style) end in the actual TrackChoiceQuest.
            hops = 0
            while Quests.QuestDict[questId][Quests.QuestDictNextQuestIndex] != Quests.NA:
                nxt = Quests.QuestDict[questId][Quests.QuestDictNextQuestIndex]
                questId = nxt[0] if isinstance(nxt, tuple) else nxt
                hops += 1
                assert hops < 50
            quest = Quests.getQuest(questId)
            choices = quest.getChoices()
            for c in choices:
                assert not av.trackAccess[c], (
                    'tier %s quest %s offers already-owned track %s' % (av.tier, questId, c))
            chosen = choices[bits[len(arcs)]]
            arcs.append((av.tier, questId, chosen))
            av.history.append(400)  # recorded at assignment (generic)
            av.trackProgressId = chosen  # TrackTrainingReward.sendRewardAI
            av.trackProgress = 0
        else:
            applyReward(av, r)
    return av, arcs


allMissing = set()
allTrained = set()
arcTierSets = set()
for bits in itertools.product((0, 1), repeat=7):
    av, arcs = run(bits)
    assert av.tier == STORYLINE_END_TIER
    assert len(arcs) == 7, 'expected 7 arcs, got %s: %s' % (len(arcs), arcs)
    arcTierSets.add(tuple(a[0] for a in arcs))
    total = sum(av.trackAccess)
    assert total == 9, 'bits %s ended with %s tracks: %s' % (bits, total, av.trackAccess)
    missing = [t for t in range(10) if not av.trackAccess[t]]
    assert len(missing) == 1 and missing[0] in TRAINABLE
    allMissing.add(missing[0])
    allTrained.update(t for t in TRAINABLE if av.trackAccess[t])

print('arc tier layouts seen:', sorted(arcTierSets))
print('missable tracks:', sorted(allMissing), '->', [TBG.Tracks[t] for t in sorted(allMissing)])
print('trainable tracks:', sorted(allTrained), '->', [TBG.Tracks[t] for t in sorted(allTrained)])
assert allMissing == set(TRAINABLE), 'some track can never be skipped: %s' % (set(TRAINABLE) - allMissing)
assert allTrained == set(TRAINABLE), 'some track can never be trained: %s' % (set(TRAINABLE) - allTrained)
print('ALL 128 STRATEGIES PASS: storyline ends at tier 18 with 9/10 tracks')
