import math


GAME_DURATION = 40.0
TIME_BONUS_MIN = 2
TIME_BONUS_MAX = 5
TIME_BONUS_RANGE = 3.0
SEND_UPDATE = 0.2
TARGET_RATE_SCHEDULE = ((8, 6),
                        (5, 7),
                        (6, 8),
                        (6, 10),
                        (7, 11),
                        (8, 12))
TOW_WIN = 0
TOW_TIE = 1
TOW_LOSS = 2
TOON_VS_TOON = 0
TOON_VS_COG = 1
WAIT_FOR_CLIENTS_TIMEOUT = 20
TUG_TIMEOUT = 45
WAIT_FOR_GO_TIMEOUT = 15
WIN_JELLYBEANS = 15
LOSS_JELLYBEANS = 4
TIE_WIN_JELLYBEANS = 12
TIE_LOSS_JELLYBEANS = 8
TIE_JELLYBEANS = 5


def computeForce(keyRate, idealRate, advantage, rateMatchAward, allOutMode):
    if allOutMode == 1:
        return 0.75 * keyRate

    stdDev = 0.25 * idealRate
    return advantage * (rateMatchAward + 4 + 0.4 * idealRate) * math.pow(
        math.e, -math.pow(keyRate - idealRate, 2) /
        (2.0 * math.pow(stdDev, 2)))
