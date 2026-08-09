"""Calculated jellybean task rewards.

This module keeps the normal ToonTask reward flow intact while giving every
completed task a small jellybean payout based on the work the task required.
The server calls ``grantQuestJellybeanReward`` when a task is turned in, and
client UI code calls the string helpers here so the displayed value matches the
server-side calculation.

Manual outliers belong in ``QuestJellybeanRewardOverrides``.  Put a quest id in
that table when the formula should be replaced completely for a special story
or tuning case.
"""

import math

from toontown.quest import ForFunTaskRewards
from toontown.toonbase import MultiplierEventGlobals


# Set a quest id here to fully replace the calculated reward.
# Example:
# QuestJellybeanRewardOverrides = {
#     101: 0,
#     5000: 250,
# }
QuestJellybeanRewardOverrides = {}

# Optional additive tuning.  This is useful when the formula is mostly right,
# but a quest deserves a small story/distance bonus or penalty.
QuestJellybeanRewardAdjustments = {}


COG_BASE_REWARD = 5
COG_LEVEL_OFFSET = 4
COG_SPECIFIC_TYPE_BONUS = 1
COG_TRACK_BONUS = 1

SKELECOG_BASE_REWARD = 7
SKELECOG_LEVEL_OFFSET = 6
SKELECOG_TRACK_BONUS = 1

SKELE_REVIVE_REWARD = 10
FOREMAN_REWARD = 12
SUPERVISOR_REWARD = 12
VP_REWARD = 150
CFO_REWARD = 200
RESCUE_REWARD = 35

BUILDING_FLOOR_REWARDS = {
    1: 25,
    2: 45,
    3: 70,
    4: 100,
    5: 135,
}
BUILDING_TRACK_BONUS = 5

FACTORY_REWARD = 125
MINT_REWARD = 200
COG_PART_REWARD = 40

FISH_RECOVERY_EXPECTED_DEFEAT_REWARD = 4
FISH_CATCH_REWARD = 4
VISIT_REWARD = 5
DELIVER_ITEM_REWARD = 5
DELIVER_GAG_BONUS = 3
FRIEND_REWARD = 5
TROLLEY_REWARD = 10
MAILBOX_REWARD = 5
PHONE_REWARD = 5
MINIGAME_REWARD = 10
TRACK_CHOICE_REWARD = 0


def _getQuestsModule():
    from toontown.quest import Quests
    return Quests


def _enabled():
    try:
        return config.GetBool('want-quest-jellybean-rewards', 1)
    except NameError:
        return 1


def _safeCount(value, default=1):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return default
    return max(default, value)


def _expectedKills(numItems, chance):
    numItems = _safeCount(numItems)
    try:
        chance = float(chance)
    except (TypeError, ValueError):
        chance = 100.0
    chance = max(1.0, min(100.0, chance))
    return int(math.ceil((numItems * 100.0) / chance))


def _normalCogValue(level=None, specificType=False, track=False):
    if level is None:
        value = COG_BASE_REWARD
    else:
        value = _safeCount(level) + COG_LEVEL_OFFSET
    if specificType:
        value += COG_SPECIFIC_TYPE_BONUS
    if track:
        value += COG_TRACK_BONUS
    return value


def _skeleCogValue(level=None, track=False):
    if level is None:
        value = SKELECOG_BASE_REWARD
    else:
        value = _safeCount(level) + SKELECOG_LEVEL_OFFSET
    if track:
        value += SKELECOG_TRACK_BONUS
    return value


def _holderValue(quest):
    Quests = _getQuestsModule()
    holder = quest.getHolder()
    holderType = quest.getHolderType()
    if holder == Quests.AnyFish:
        return FISH_RECOVERY_EXPECTED_DEFEAT_REWARD
    if holder == Quests.Any:
        return _normalCogValue()
    if holderType == 'level':
        return _normalCogValue(level=holder)
    if holderType == 'track':
        return _normalCogValue(track=True)
    return _normalCogValue(specificType=True)


def _calculateQuestObjectReward(quest):
    Quests = _getQuestsModule()

    # Boss/facility/special Cog objectives first because many inherit from CogQuest.
    if isinstance(quest, Quests.RescueQuest):
        return quest.getNumToons() * RESCUE_REWARD
    if isinstance(quest, Quests.VPQuest):
        return quest.getNumCogs() * VP_REWARD
    if isinstance(quest, Quests.CFOQuest):
        return quest.getNumCogs() * CFO_REWARD
    if isinstance(quest, Quests.ForemanQuest):
        return quest.getNumCogs() * FOREMAN_REWARD
    if isinstance(quest, Quests.SupervisorQuest):
        return quest.getNumCogs() * SUPERVISOR_REWARD
    if isinstance(quest, Quests.SkeleReviveQuest):
        return quest.getNumCogs() * SKELE_REVIVE_REWARD
    if isinstance(quest, Quests.V2CogLevelQuest):
        perCog = max(SKELE_REVIVE_REWARD,
                     _skeleCogValue(level=quest.getCogLevel()))
        return quest.getNumCogs() * perCog
    if isinstance(quest, Quests.V2CogTrackQuest):
        return quest.getNumCogs() * (SKELE_REVIVE_REWARD +
                                     SKELECOG_TRACK_BONUS)
    if isinstance(quest, Quests.V2CogQuest):
        return quest.getNumCogs() * SKELE_REVIVE_REWARD

    if isinstance(quest, Quests.BuildingQuest):
        perBuilding = BUILDING_FLOOR_REWARDS.get(quest.getNumFloors(), BUILDING_FLOOR_REWARDS[1])
        if quest.getBuildingTrack() != Quests.Any:
            perBuilding += BUILDING_TRACK_BONUS
        return quest.getNumBuildings() * perBuilding

    if isinstance(quest, Quests.FactoryQuest):
        return quest.getNumFactories() * FACTORY_REWARD
    if isinstance(quest, Quests.MintQuest):
        return quest.getNumMints() * MINT_REWARD
    if isinstance(quest, Quests.CogPartQuest):
        return quest.getNumParts() * COG_PART_REWARD

    # Standard Cog objectives.
    if isinstance(quest, Quests.SkelecogLevelQuest):
        return quest.getNumCogs() * _skeleCogValue(level=quest.getCogLevel())
    if isinstance(quest, Quests.SkelecogTrackQuest):
        return quest.getNumCogs() * _skeleCogValue(track=True)
    if isinstance(quest, Quests.SkelecogQuest):
        return quest.getNumCogs() * _skeleCogValue()
    if isinstance(quest, Quests.CogLevelQuest):
        return quest.getNumCogs() * _normalCogValue(level=quest.getCogLevel())
    if isinstance(quest, Quests.CogTrackQuest):
        return quest.getNumCogs() * _normalCogValue(track=True)
    if isinstance(quest, Quests.CogQuest):
        return quest.getNumCogs() * _normalCogValue(specificType=(quest.getCogType() != Quests.Any))

    if isinstance(quest, Quests.FishQuest):
        return quest.getNumFish() * FISH_CATCH_REWARD

    # Recoveries use expected defeats/catches so low drop-rate tasks pay fairly.
    if isinstance(quest, Quests.RecoverItemQuest):
        return _expectedKills(quest.getNumItems(), quest.getPercentChance()) * _holderValue(quest)

    if isinstance(quest, Quests.VisitQuest):
        return VISIT_REWARD
    if isinstance(quest, Quests.DeliverItemQuest):
        return DELIVER_ITEM_REWARD
    if isinstance(quest, Quests.DeliverGagQuest):
        track, level = quest.getGagType()
        return quest.getNumGags() * (level + 1) + DELIVER_GAG_BONUS
    if isinstance(quest, Quests.TrackChoiceQuest):
        return TRACK_CHOICE_REWARD
    if isinstance(quest, Quests.FriendNewbieQuest):
        return quest.getNumFriends() * FRIEND_REWARD
    if isinstance(quest, Quests.FriendQuest):
        return FRIEND_REWARD
    if isinstance(quest, Quests.TrolleyQuest):
        return TROLLEY_REWARD
    if isinstance(quest, Quests.MailboxQuest):
        return MAILBOX_REWARD
    if isinstance(quest, Quests.PhoneQuest):
        return PHONE_REWARD
    if isinstance(quest, Quests.MinigameNewbieQuest):
        return quest.getNumMinigames() * MINIGAME_REWARD

    return 0


def _isForFunTaskReward(rewardId):
    return rewardId is not None and ForFunTaskRewards.isForFunRewardId(rewardId)


def getQuestJellybeanReward(questId, rewardId=None):
    if not _enabled():
        return 0
    # Gag-EXP For Fun tasks still receive their normal task-effort jellybean
    # bonus; the EXP is an additional reward rather than a replacement for it.
    if (_isForFunTaskReward(rewardId) and
            not ForFunTaskRewards.isGagExpRewardId(rewardId)):
        return 0
    if questId in QuestJellybeanRewardOverrides:
        return max(0, int(QuestJellybeanRewardOverrides[questId]))

    Quests = _getQuestsModule()
    quest = Quests.getQuest(questId)
    if quest is None:
        return 0

    amount = _calculateQuestObjectReward(quest)
    amount += QuestJellybeanRewardAdjustments.get(questId, 0)
    return max(0, int(amount))


def getDisplayedQuestJellybeanReward(questId, rewardId=None, av=None):
    amount = getQuestJellybeanReward(questId, rewardId)
    if amount <= 0:
        return 0
    if av is not None and hasattr(av, 'air'):
        return MultiplierEventGlobals.applyJellybeanEventMultiplier(av.air, amount)
    return MultiplierEventGlobals.applyClientJellybeanEventMultiplier(amount)


def grantQuestJellybeanReward(av, questId, rewardId=None):
    amount = getQuestJellybeanReward(questId, rewardId)
    if amount > 0:
        amount = av.addMoney(amount)
    return amount


def getTaskRewardPosterString(questId, rewardId=None):
    amount = getDisplayedQuestJellybeanReward(questId, rewardId)
    if amount <= 0:
        return ''
    try:
        from toontown.toonbase import TTLocalizer
        if amount == 1:
            return TTLocalizer.QuestJellybeanTaskBonusPosterSingular
        return TTLocalizer.QuestJellybeanTaskBonusPosterPlural % amount
    except (AttributeError, ImportError):
        if amount == 1:
            return 'Task Bonus: 1 jellybean'
        return 'Task Bonus: %s jellybeans' % amount


def getTaskRewardMovieString(questId, rewardId=None):
    amount = getDisplayedQuestJellybeanReward(questId, rewardId)
    if amount <= 0:
        return ''
    try:
        from toontown.toonbase import TTLocalizer
        if amount == 1:
            return TTLocalizer.QuestJellybeanTaskBonusMovieSingular
        return TTLocalizer.QuestJellybeanTaskBonusMoviePlural % amount
    except (AttributeError, ImportError):
        if amount == 1:
            return 'Task Bonus: You earned 1 jellybean.'
        return 'Task Bonus: You earned %s jellybeans.' % amount
