"""Shared rules for ToonTask-to-NPC paid teleporting.

Both the client and AI use this module so the button and the server agree on
which ToonTasks currently point at an NPC and how much the trip costs.  The AI
still revalidates everything before taking any jellybeans.
"""

from toontown.hood import ZoneUtil
from toontown.quest import Quests
from toontown.toon import NPCToons
from toontown.toon import TeleporterGlobals

BUTTON_TEXT = 'Teleport'
CONFIRM_TEXT = 'Do you want to teleport to %s for %s jellybeans?'
NOT_ENOUGH_TEXT = 'You need %s jellybeans to teleport to %s.'
BUSY_TEXT = 'You cannot use ToonTask teleport right now.'
INVALID_TASK_TEXT = 'That ToonTask no longer needs a visit to that NPC.'
ALREADY_THERE_TEXT = 'You are already in the same place as %s.'
FAILED_TEXT = 'The ToonTask teleport could not be completed.'
WAIT_TEXT = 'Please wait a moment before teleporting again.'

DEFAULT_TELEPORT_COST = 25

# These tasks are represented on the poster as an immediate visit/delivery to
# their destination NPC even though getCompletionStatus() needs an actual NPC
# object and therefore cannot report COMPLETE while merely viewing the poster.
DIRECT_NPC_QUEST_TYPES = (
    Quests.VisitQuest,
    Quests.DeliverGagQuest,
    Quests.DeliverItemQuest,
    Quests.TrackChoiceQuest,
)


def normalizeQuestDesc(questDesc):
    """Return one canonical five-int quest descriptor, or None."""
    if not isinstance(questDesc, (list, tuple)) or len(questDesc) != 5:
        return None
    try:
        return [int(value) for value in questDesc]
    except (TypeError, ValueError):
        return None


def getTaskNpcId(avatar, questDesc):
    """Return the NPC currently shown as this task's destination.

    Ordinary progress tasks point at their destination only after completion.
    Visit/delivery/track-choice tasks point at it for their whole lifetime.
    Special pseudo destinations such as Toon HQ and the tailor are intentionally
    excluded because they do not identify one concrete NPC and zone.
    """
    questDesc = normalizeQuestDesc(questDesc)
    if questDesc is None or avatar is None:
        return None

    quest = Quests.getQuest(questDesc[0])
    if quest is None:
        return None

    try:
        isNpcStage = (quest.getType() in DIRECT_NPC_QUEST_TYPES or
                      quest.getCompletionStatus(avatar, questDesc) == Quests.COMPLETE)
    except Exception:
        return None
    if not isNpcStage:
        return None

    npcId = questDesc[2]
    if npcId not in NPCToons.NPCToonDict:
        return None
    zoneId = NPCToons.getNPCZone(npcId)
    try:
        zoneId = int(zoneId)
    except (TypeError, ValueError):
        return None
    if zoneId < 1000 or ZoneUtil.isDynamicZone(zoneId):
        return None
    return npcId


def getTaskTeleportCostForZone(zoneId):
    """Use the existing Rosie teleporter hood pricing for an NPC's zone."""
    hoodId = ZoneUtil.getCanonicalHoodId(zoneId)
    cost = TeleporterGlobals.getCost(hoodId)
    if cost is None:
        cost = DEFAULT_TELEPORT_COST
    return max(0, int(cost))


def getTaskTeleportInfo(avatar, questDesc):
    """Return validated display/teleport data for the task, or None."""
    npcId = getTaskNpcId(avatar, questDesc)
    if npcId is None:
        return None
    zoneId = int(NPCToons.getNPCZone(npcId))
    npcName = NPCToons.getNPCName(npcId)
    if not npcName:
        return None
    return {
        'npcId': npcId,
        'npcName': npcName,
        'zoneId': zoneId,
        'hoodId': ZoneUtil.getHoodId(zoneId),
        'cost': getTaskTeleportCostForZone(zoneId),
    }
