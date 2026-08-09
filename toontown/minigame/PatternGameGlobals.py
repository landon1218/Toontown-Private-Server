from . import MinigameGlobals
INITIAL_ROUND_LENGTH = 2
ROUND_LENGTH_INCREMENT = 2
NUM_ROUNDS = 4
TOONTOWN_WORK = 1
InputTime = 10
ClientsReadyTimeout = 5 + MinigameGlobals.latencyTolerance
InputTimeout = InputTime + MinigameGlobals.latencyTolerance

# Minnie and the Toons use a normalized 31-frame ping-pong dance step at 24
# frames per second.  Keep the presentation timing here because both the
# visible client and non-client participants must agree on when "GO!" begins.
DANCE_STEP_PING_PONG_FRAMES = 31.0
DANCE_FRAME_RATE = 24.0
INITIAL_ANIM_PLAY_RATE = 1.4
ANIM_PLAY_RATE_MULT = 1.06
SERVER_PATTERN_LEAD_IN = 0.5
SERVER_PATTERN_LEAD_OUT = 0.2


def getDanceStepDuration(roundNumber):
    roundIndex = max(0, int(roundNumber) - 1)
    playRate = INITIAL_ANIM_PLAY_RATE * ANIM_PLAY_RATE_MULT ** roundIndex
    return DANCE_STEP_PING_PONG_FRAMES / (DANCE_FRAME_RATE * playRate)


def getServerPatternDuration(roundNumber, patternLength):
    """Seconds from setPattern until clients enter their input state."""
    return (SERVER_PATTERN_LEAD_IN
            + max(0, int(patternLength)) * getDanceStepDuration(roundNumber)
            + SERVER_PATTERN_LEAD_OUT)
