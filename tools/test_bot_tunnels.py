"""Offline checks for bot tunnel crossings.

Run with the game's Panda python; starts no server, socket, or district:

    B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\test_bot_tunnels.py

Covers the geometry bots used to get wrong.  Tunnel POIs were anchored on the
linktunnel group node, which sits 112 feet away at the far, street-side end of
the tunnel, and were then snapped up to 130 feet to "nearby" walkable ground.
In Toontown Central that put the tunnel to street 2300 on the Goofy Speedway
tunnel's apron -- an identical position for two different destinations -- so
bots walked to the wrong place, failed, and were moved onto the street instead
of walking into it.  POIs now anchor on tunnel_origin, the near mouth, which is
also the frame the client plays the tunnel movie in.
"""

import json
import math
import os
import sys

REPO = 'B:/open-toontown-develop'
os.chdir(REPO)
sys.path.insert(0, REPO)

from panda3d.core import loadPrcFileData

loadPrcFileData('', 'window-type none')

import builtins
from panda3d.core import ClockObject

builtins.globalClock = ClockObject.getGlobalClock()

from toontown.bots import BotTunnels

FAILURES = []


def check(label, condition, detail=''):
    status = 'ok  ' if condition else 'FAIL'
    print('  [%s] %s%s' % (status, label, ('  -- %s' % detail) if detail else ''))
    if not condition:
        FAILURES.append(label)


# --------------------------------------------------------------------- #
print('Frame conversion')

for origin in ((0.0, 0.0, 0.0, 0.0), (-144.67, 4.08, 0.49, -90.0),
               (31.98, -152.11, 3.09, -31.0), (-46.48, 92.03, 0.49, 171.0)):
    x, y = BotTunnels.tunnelToWorld(origin, 3.0, 9.0)[:2]
    back = BotTunnels.worldToTunnel(origin, x, y)
    check('round trip through h=%.0f' % origin[3],
          abs(back[0] - 3.0) < 1e-6 and abs(back[1] - 9.0) < 1e-6,
          '(got %.4f, %.4f)' % back)

# +Y in tunnel space must point out of the tunnel, into the playground.  The
# client's emergence movie ends at y=+5 and its entry movie runs to y=-6, so a
# sign error here would march bots into the back wall of every tunnel.
origin = (-144.67, 4.08, 0.49, -90.0)   # TTC -> street 2200, faces due west
out = BotTunnels.tunnelToWorld(origin, 0.0, 9.0)
check('+Y leaves the tunnel toward the playground middle',
      out[0] > origin[0], 'mouth x=%.1f, 9ft out x=%.1f' % (origin[0], out[0]))


# --------------------------------------------------------------------- #
print('\nGenerated tunnel POIs agree with the movie frame')

data = json.load(open('config/bot_waypoints_auto.json', encoding='utf-8'))
tunnels = []
for hood, config in data.items():
    if hood == '__comment':
        continue
    for name, poi in config.get('pois', {}).items():
        if poi.get('kind') == 'tunnel':
            tunnels.append((hood, name, poi))

check('every hood tunnel POI carries a movie origin',
      all('origin' in poi for _h, _n, poi in tunnels),
      '%d POIs' % len(tunnels))

worstOffset = 0.0
worstName = ''
for hood, name, poi in tunnels:
    origin = tuple(poi['origin'])
    localX, localY = BotTunnels.worldToTunnel(origin, poi['pos'][0],
                                              poi['pos'][1])
    offset = math.hypot(localX, localY - 9.0)
    if offset > worstOffset:
        worstOffset, worstName = offset, '%s/%s' % (hood, name)
check('every POI stands squarely outside its own mouth',
      worstOffset < 0.01, 'worst %s off by %.3f ft' % (worstName, worstOffset))

# The bug that started this: two destinations sharing one position.
positions = {}
duplicates = []
for hood, name, poi in tunnels:
    key = (hood, round(poi['pos'][0], 1), round(poi['pos'][1], 1))
    if key in positions:
        duplicates.append('%s == %s' % (name, positions[key]))
    positions[key] = name
check('no two tunnels in a hood share a position',
      not duplicates, ', '.join(duplicates))

# Every hood with streets must offer every one of them.
expected = {'1000': 3, '2000': 3, '3000': 3, '4000': 3, '5000': 3, '9000': 2}
counts = {}
for hood, name, poi in tunnels:
    branch = poi['branch']
    if str(branch).endswith('00') and branch % 1000 != 0:
        counts[hood] = counts.get(hood, 0) + 1
missing = {h: (counts.get(h, 0), n) for h, n in expected.items()
           if counts.get(h, 0) != n}
check('every hood reaches all of its streets', not missing,
      'got/expected %s' % missing)


# --------------------------------------------------------------------- #
print('\nMovie durations match what the clients play')

# DistributedToon: straight run to the pivot at y=-6, then a 2s pivot.
outDur = BotTunnels.tunnelOutDuration(9.0)
check('walking in from 9ft out takes the straight run plus the pivot',
      abs(outDur - (15.0 / 20.0 + 2.0)) < 1e-6, '%.2fs' % outDur)

inDur = BotTunnels.tunnelInDuration()
check('walking out takes the lead, the pivot, and the straight run',
      abs(inDur - (0.8 + 2.0 + 11.0 / 20.0)) < 1e-6, '%.2fs' % inDur)
check('both movies are short enough not to strand a bot',
      outDur < 4.0 and inDur < 4.0)


# --------------------------------------------------------------------- #
print('\nField arguments')


class FakeToon(object):
    def __init__(self, x, y):
        self.x, self.y = x, y
        self.sent = []

    def getPos(self):
        return (self.x, self.y, 0.0)

    def sendUpdate(self, name, args):
        self.sent.append((name, args))


origin = (-144.67, 4.08, 0.49, -90.0)
standing = BotTunnels.tunnelToWorld(origin, 2.0, 9.0)
toon = FakeToon(standing[0], standing[1])
duration, entryX = BotTunnels.sendTunnelOut(toon, origin)
name, args = toon.sent[0]
check('tunnelOut sends the documented field', name == 'setTunnelOut')
check('tunnelOut reports the Toon in the tunnel frame',
      abs(args[1] - 2.0 * 0.95) < 1e-4 and abs(args[2] - 9.0) < 1e-4,
      'startX=%.3f startY=%.3f' % (args[1], args[2]))
check('tunnelOut passes the origin through unchanged',
      tuple(round(a, 3) for a in args[3:7]) == tuple(round(o, 3) for o in origin))
check('the entry lane is reported for the far side',
      abs(entryX - 2.0) < 1e-4, '%.3f' % entryX)

toon2 = FakeToon(0.0, 0.0)
duration, endPos = BotTunnels.sendTunnelIn(toon2, origin, entryX)
name, args = toon2.sent[0]
check('tunnelIn sends the documented field', name == 'setTunnelIn')
check('tunnelIn keeps the Toon in the lane it entered on',
      abs(args[1] - 2.0 * 0.8) < 1e-4, 'endX=%.3f' % args[1])
localEnd = BotTunnels.worldToTunnel(origin, endPos[0], endPos[1])
check('the emergence point is where the movie actually stops',
      abs(localEnd[1] - 5.0) < 1e-4, 'endY=%.3f' % localEnd[1])

check('a Toon walking in faces the tunnel',
      abs(BotTunnels.facingInto(origin) - (origin[3] + 180.0)) < 1e-9)


# --------------------------------------------------------------------- #
print()
if FAILURES:
    print('%d check(s) FAILED: %s' % (len(FAILURES), ', '.join(FAILURES)))
    sys.exit(1)
print('all tunnel checks passed')
