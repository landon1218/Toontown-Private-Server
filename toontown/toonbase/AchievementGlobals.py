"""Shared achievement identifiers and claim metadata.

Milestone progress is calculated from the Toon's existing persisted fields.
Claim tokens use the existing code-redemption round trip so reward requests
still reach the AI for validation without adding another distributed field.
"""

ID_INDEX = 0
PROGRESS_INDEX = 1
GOAL_INDEX = 2
REWARD_INDEX = 3
TOKEN_INDEX = 4

DD_TIER_GOAL = 'DD_TIER'
DL_TIER_GOAL = 'DL_TIER'
REDEMPTION_REWARD = 'achievement'

Definitions = (
    ('fish-10', 'fish', 10, 25, 'ACHV-00'),
    ('fish-50', 'fish', 50, 100, 'ACHV-01'),
    ('cogs-100', 'cogs', 100, 50, 'ACHV-02'),
    ('cogs-1000', 'cogs', 1000, 150, 'ACHV-03'),
    ('race-1', 'race', 1, 50, 'ACHV-04'),
    ('race-10', 'race', 10, 150, 'ACHV-05'),
    ('golf-1', 'golf', 1, 50, 'ACHV-06'),
    ('golf-10', 'golf', 10, 150, 'ACHV-07'),
    ('flowers-10', 'flowers', 10, 50, 'ACHV-08'),
    ('flowers-30', 'flowers', 30, 150, 'ACHV-09'),
    ('tasks-dd', 'tasks', DD_TIER_GOAL, 100, 'ACHV-10'),
    ('tasks-dl', 'tasks', DL_TIER_GOAL, 250, 'ACHV-11'),
)

DefinitionsById = dict(
    (definition[ID_INDEX], definition) for definition in Definitions)
DefinitionsByToken = dict(
    (definition[TOKEN_INDEX], definition) for definition in Definitions)


def getDefinition(achievementId):
    return DefinitionsById.get(achievementId)


def getDefinitionByToken(token):
    return DefinitionsByToken.get(str(token or '').strip().upper())


def getGoal(definition):
    goal = definition[GOAL_INDEX]
    if goal == DD_TIER_GOAL or goal == DL_TIER_GOAL:
        # Keep quest-tier values authoritative without loading the large quest
        # table in the UberDOG process just to recognize a claim token.
        from toontown.quest import Quests
        if goal == DD_TIER_GOAL:
            return Quests.DD_TIER
        return Quests.DL_TIER
    return goal
