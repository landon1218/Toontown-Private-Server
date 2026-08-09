import time


DefeatEventPrefix = 'CJ-DEFEAT:'
PresenceEventPrefix = 'CJ-PRESENCE:'
StateVersion = 1
SweepSeconds = 3600.0

MostVpReward = 'cj_leader_most_vps'
MostCjReward = 'cj_leader_most_cjs'
AwardRewards = (MostVpReward, MostCjReward)
AwardClothingTypes = {
    MostVpReward: 1764,
    MostCjReward: 1778,
}


def getPeriodKey(now=None):
    """Return the UTC year and two-month contest block for a timestamp."""
    if now is None:
        now = time.time()
    date = time.gmtime(now)
    block = ((date.tm_mon - 1) // 2) + 1
    return '%04d-%d' % (date.tm_year, block)


def getAwardCode(period, reward):
    suffix = 'VP' if reward == MostVpReward else 'CJ'
    return 'CJ-LEADER-%s-%s' % (period, suffix)
