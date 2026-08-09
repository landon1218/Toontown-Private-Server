from panda3d.core import *
from toontown.toonbase import TTLocalizer
from toontown.toonbase import ToontownGlobals
ENDLESS_GAME = config.GetBool('endless-ring-game', 0)
NUM_RING_GROUPS = 16
MAX_TOONXZ = 10.0
CollisionRadius = 1.5
CollideMask = ToontownGlobals.CatchGameBitmask
RING_RADIUS = MAX_TOONXZ / 3.0 * 0.9
ringColors = ((TTLocalizer.ColorRed, VBase4(1.0, 0.4, 0.2, 1.0)),
 (TTLocalizer.ColorGreen, VBase4(0.0, 0.9, 0.2, 1.0)),
 (TTLocalizer.ColorOrange, VBase4(1.0, 0.5, 0.25, 1.0)),
 (TTLocalizer.ColorPurple, VBase4(1.0, 0.0, 1.0, 1.0)),
 (TTLocalizer.ColorWhite, VBase4(1.0, 1.0, 1.0, 1.0)),
 (TTLocalizer.ColorBlack, VBase4(0.0, 0.0, 0.0, 1.0)),
 (TTLocalizer.ColorYellow, VBase4(1.0, 1.0, 0.2, 1.0)))
ringColorSelection = [(0, 1, 2),
 3,
 4,
 5,
 6]

# The client and server-driven Toons must choose the same difficulty sequence
# before generating moving ring tracks.  Keep the source in globals so both
# sides consume the same deterministic RNG calls and cannot drift apart.
RingDifficultyPatterns = {
 ToontownGlobals.ToontownCentral: [
  [0] * 14 + [1] * 2,
  [0, 0, 0, 0, 0, 0, 0, 1] * 2,
  [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 1]],
 ToontownGlobals.DonaldsDock: [
  [0] * 10 + [1] * 6,
  [0, 0, 0, 0, 0, 1, 1, 1] * 2,
  [0, 0, 0, 1, 0, 0, 1, 1] * 2],
 ToontownGlobals.DaisyGardens: [
  [0] * 4 + [1] * 12,
  [0, 0, 1, 1, 1, 1, 1, 1] * 2,
  [0, 1, 1, 1, 0, 1, 1, 1] * 2],
 ToontownGlobals.MinniesMelodyland: [
  [0] * 4 + [1] * 8 + [2] * 4,
  [0, 0, 1, 1, 1, 1, 2, 2] * 2,
  [0, 1, 1, 1, 1, 0, 2, 2] * 2,
  [0, 1, 1, 2, 0, 1, 1, 2] * 2,
  [0, 1, 2, 1, 0, 1, 2, 1] * 2],
 ToontownGlobals.TheBrrrgh: [
  [0] * 4 + [1] * 6 + [2] * 6,
  [0, 0, 1, 1, 1, 2, 2, 2] * 2,
  [0, 1, 1, 1, 0, 2, 2, 2] * 2,
  [0, 1, 1, 2, 0, 1, 2, 2] * 2,
  [0, 1, 2, 1, 0, 1, 2, 2] * 2],
 ToontownGlobals.DonaldsDreamland: [
  [0] * 2 + [1] * 6 + [2] * 8,
  [0, 1, 1, 1, 2, 2, 2, 2] * 2,
  [0, 1, 1, 2, 2, 1, 2, 2] * 2,
  [0, 1, 2, 1, 2, 1, 2, 2] * 2]}


def getRingDifficultyPattern(safezoneId, rng):
    return rng.choice(RingDifficultyPatterns[safezoneId])
