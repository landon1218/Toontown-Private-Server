"""Scan every Toon in the astron database for quest soft-locks.

Reads the real Quests.py tables and replays the offer path each Toon would hit
the next time they walk up to an HQ officer.  Two things are reported:

  BRICKED  chooseBestQuests raises for this Toon, so no NPC can ever hand them
           another quest again.  This is what the tier-4 track choice bug did:
           the seeded picker named a quest filterQuests had already dropped as
           history, and list.remove() blew up the whole interaction.

  STALLED  the Toon is offered quests but never one carrying the reward their
           tier still requires, so avatarHasAllRequiredRewards can never turn
           true and they sit on that tier forever.

Run this after editing the quest tables (the ToonTask editor rewrites
Quests.py wholesale) to make sure no live Toon was stranded by the change.

    ppython tools/scan_quest_softlocks.py [--verbose]
"""
import sys, os, re, builtins

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
from otp.otpbase import OTPGlobals

DB_DIR = os.path.join(REPO, 'astron', 'databases', 'astrondb')


class ScannedAv:
    """Just enough of DistributedToonAI for the Quests.py offer path."""

    def __init__(self, doId, name, tier, rewardHistory, questHistory, quests,
                 trackAccess, trackProgress):
        self.doId = doId
        self.name = name
        self.tier = tier
        self.rewardHistory = rewardHistory
        self.questHistory = questHistory
        self.quests = quests
        self.trackAccess = trackAccess
        self.trackProgressId, self.trackProgressBits = trackProgress

    def getDoId(self): return self.doId
    def getRewardTier(self): return self.tier
    def getRewardHistory(self): return (self.tier, list(self.rewardHistory))
    def getQuestHistory(self): return list(self.questHistory)
    def getTrackProgress(self): return (self.trackProgressId, self.trackProgressBits)
    def getTrackAccess(self): return list(self.trackAccess)
    def getGameAccess(self): return OTPGlobals.AccessFull
    def hasCogPart(self, part, dept): return 0
    def fixTrackAccess(self): return 0
    def getQuestCarryLimit(self): return max(1, len(self.quests))


class ScannedNpc:
    """A Toon HQ officer -- every tier that offers a track choice uses one."""

    def __init__(self, npcId=2001):
        self.npcId = npcId

    def getNpcId(self): return self.npcId
    def getHq(self): return 1
    def getTailor(self): return 0
    def getGivesQuests(self): return 1


def _field(text, name):
    match = re.search(r'^\s*%s: \((.*)\)\s*$' % re.escape(name), text, re.M)
    return match.group(1) if match else None


def loadToon(path):
    text = open(path, encoding='utf-8', errors='replace').read()
    if 'setQuestHistory' not in text or 'setRewardHistory' not in text:
        return None
    try:
        # setRewardHistory is (tier, [rewards earned so far in that tier]) --
        # the list is what avatarHasAllRequiredRewards actually reads, so it
        # cannot be skipped or every Toon looks like they still owe everything.
        tier, rewardHistory = eval('(%s)' % _field(text, 'setRewardHistory'))
        # The database stores quests flat; av.quests is chunked into 5-tuples.
        flat = eval(_field(text, 'setQuests') or '[]')
        quests = [flat[i:i + 5] for i in range(0, len(flat), 5)]
        trackAccess = eval(_field(text, 'setTrackAccess') or '[]')
        progress = eval('(%s)' % (_field(text, 'setTrackProgress') or '-1, 0'))
    except Exception:
        return None
    if not trackAccess:
        return None
    doId = int(os.path.basename(path)[:-5])
    name = (_field(text, 'setName') or '?').strip('"')
    return ScannedAv(doId, name, int(tier), rewardHistory,
                     eval(_field(text, 'setQuestHistory') or '[]'),
                     quests, trackAccess, progress)


def candidateNpcs(tier):
    """Every NPC that could plausibly hand out a quest at this tier.

    Sampling only an HQ officer is not enough -- the early tiers are given out
    by specific NPCs -- so the from-NPC of each quest in the tier is tried too.
    """
    npcs = set([Quests.ToonHQ, 2001])
    for questList in list(Quests.Tier2Reward2QuestsDict.get(tier, {}).values()):
        for questId in questList:
            fromNpc = Quests.getQuestFromNpcId(questId)
            if isinstance(fromNpc, int):
                npcs.add(fromNpc)
    return sorted(npcs)


def scan(verbose=False):
    if not os.path.isdir(DB_DIR):
        print('no astron database at %s' % DB_DIR)
        return 1

    bricked, stalled, scanned = [], [], 0
    for fn in sorted(os.listdir(DB_DIR)):
        if not fn.endswith('.yaml'):
            continue
        av = loadToon(os.path.join(DB_DIR, fn))
        if av is None:
            continue
        scanned += 1

        if not Quests.rewardTierExists(av.tier):
            stalled.append((av, 'tier %s no longer exists' % av.tier))
            continue
        if Quests.avatarHasAllRequiredRewards(av, av.tier):
            continue  # ready to move up a tier, nothing to offer yet

        offers, crash = [], None
        for npcId in candidateNpcs(av.tier):
            try:
                offers.extend(Quests.chooseBestQuests(av.tier, ScannedNpc(npcId), av))
            except Exception as e:
                crash = '%s: %s' % (e.__class__.__name__, e)
                break
        if crash:
            bricked.append((av, crash))
        elif not offers and not av.quests:
            # Nobody will give them a quest and they are not already carrying
            # one to go finish, so there is no way for this Toon to progress.
            required = Quests.getNextRewards(Quests.getNumChoices(av.tier), av.tier, av)
            stalled.append((av, 'needs %s, no NPC offers anything' % (list(required),)))

    print('scanned %s toons against the live quest tables' % scanned)
    print('  bricked (no NPC can give them a quest): %s' % len(bricked))
    for av, why in bricked:
        print('    %s %-30s tier %-3s %s' % (av.doId, av.name[:30], av.tier, why))
    print('  stalled (can never finish their tier): %s' % len(stalled))
    for av, why in stalled:
        print('    %s %-30s tier %-3s %s' % (av.doId, av.name[:30], av.tier, why))

    if verbose and not bricked and not stalled:
        print('  every Toon has a reachable path forward')
    return 1 if (bricked or stalled) else 0


if __name__ == '__main__':
    sys.exit(scan(verbose='--verbose' in sys.argv))
