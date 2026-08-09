"""Offscreen preview of the fishing cast GUI and its rod selector.

Builds the *real* DistributedFishingSpot GUI (``__makeGui`` / ``__buildRodMenu``)
against a synthetic avatar and writes a PNG, so the rod-selector layout can be
re-tuned without launching the client.  Nothing here re-implements the layout:
if it looks right in the PNG it looks right in the game.

    ppython tools/render_fishing_rod_selector.py             # every view
    ppython tools/render_fishing_rod_selector.py open out.png

Views:
    closed   cast GUI with the rod button collapsed
    open     rod menu dropped down, all five rods owned
    two      rod menu with only two rods owned
    three    rod menu with three rods owned
    disabled rod button greyed out (mid-cast)

etc/Configrc.prc pins aspect-ratio to 1.333333, so aspect2d is always 2.6667
wide however wide the window is -- that is the budget the GUI has to fit in.
The cast GUI itself is a 0.67-scaled model, so its own coordinates run to about
x +/-2.0, z +/-1.5.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from panda3d.core import loadPrcFileData

loadPrcFileData('', 'window-type offscreen')
loadPrcFileData('', 'win-size 1600 1200')
loadPrcFileData('', 'aspect-ratio 1.333333')
loadPrcFileData('', 'audio-library-name null')
loadPrcFileData('', 'default-model-extension .bam')
loadPrcFileData('', 'framebuffer-multisample 1')
loadPrcFileData('', 'multisamples 4')

from direct.showbase.ShowBase import ShowBase
from direct.gui import DirectGuiGlobals as DGG
from panda3d.core import Filename, Vec4

base = ShowBase()
base.wantBingo = 0
# ToontownStart.py installs this at boot; without it every DirectGui panel that
# asks for getDefaultDialogGeom() comes back empty and the render lies to us.
DGG.setDefaultDialogGeom(base.loader.loadModel('phase_3/models/gui/dialog_box_gui'))


class FakePlayGame:
    def getPlaceId(self):
        return 0

    def getPlace(self):
        return None


class FakeCR:
    """Just enough client repository for the GUI to build."""

    def __init__(self):
        self.playGame = FakePlayGame()
        self.doId2do = {}

    def doFind(self, name):
        return None


class FakeFishTank(list):
    pass


class FakeAvatar:
    """Just enough local Toon for the cast GUI to render."""

    doId = 100000001

    def __init__(self, rodId=4):
        self.rodId = rodId
        self.fishTank = FakeFishTank()
        self.fishCollection = []
        self._fishingPreferredRod = rodId

    def getMoney(self):
        return 137

    def getMaxMoney(self):
        return 12000

    def getFishingRod(self):
        return self.rodId

    def getFishTank(self):
        return self.fishTank

    def getMaxFishTank(self):
        return 20

    def isFishTankFull(self):
        return False

    def uniqueName(self, name):
        return '%s-%s' % (name, self.doId)

    def sendUpdate(self, *args, **kwargs):
        pass


class FakePond:
    def getArea(self):
        return 2000

    def hasPondBingoManager(self):
        return False


base.localAvatar = FakeAvatar()
import builtins

builtins.localAvatar = base.localAvatar
base.cr = FakeCR()

from toontown.safezone import DistributedFishingSpot


def makeSpot(rodId):
    """A DistributedFishingSpot far enough along to own a cast GUI."""
    spot = DistributedFishingSpot.DistributedFishingSpot(base.cr)
    spot.doId = 12345678
    spot.av = FakeAvatar(rodId)
    spot.pond = FakePond()
    spot.localToonFishing = 1
    spot.activeRod = rodId
    base.localAvatar = spot.av
    builtins.localAvatar = spot.av
    return spot


def backdrop():
    """The TTC pond behind the GUI, roughly at fishing-camera framing.

    Worth the trouble: a real 3D scene puts real values in the depth buffer,
    which is exactly what a 3D model parented into aspect2d has to survive.
    A flat clear colour would hide depth bugs.
    """
    base.setBackgroundColor(0.35, 0.61, 0.71, 1)
    pond = base.loader.loadModel('phase_4/models/modules/TT_pond')
    if pond is None or pond.isEmpty():
        return None
    pond.reparentTo(base.render)
    pond.setPosHpr(6, 42, -14, 20, 0, 0)
    base.camera.setPosHpr(0, 0, 4, 0, -14, 0)
    return pond


def extent(np, other):
    """(left, right, bottom, top) of everything under np, in other's space."""
    bounds = np.getTightBounds(other)
    if not bounds:
        return None
    lower, upper = bounds
    return (lower[0], upper[0], lower[2], upper[2])


def report(spot):
    """Does the selector actually fit where the layout says it does?

    Eyeballing a PNG hides a preview poking two pixels past its tile, and the
    boards are crowded enough that "close enough" collides with the jar.
    """
    gui = spot.castGui
    print('--- castGui space (x +/-2.0, z +/-1.5) ---')
    for name, node in (('jar', spot.jar), ('bucket', spot.bucket),
                       ('cast button', spot.castButton),
                       ('exit button', spot.exitButton),
                       ('rod button', spot.rodButton),
                       ('rod menu', spot.rodMenu)):
        box = extent(node, gui)
        if box:
            print('  %-12s x %6.2f..%6.2f   z %6.2f..%6.2f'
                  % ((name,) + box))
    print('--- rod previews vs their own tile ---')
    tiles = [(spot.rodButton, spot.rodPreview, 'button')]
    tiles += [(b, p, 'row %d' % i) for i, (b, p)
              in enumerate(zip(spot.rodMenuButtons, spot.rodMenuPreviews))]
    for tile, preview, label in tiles:
        frame = tile['frameSize']
        box = extent(preview, tile)
        if not box:
            print('  %-8s preview has NO geometry' % label)
            continue
        overflow = max(frame[0] - box[0], box[1] - frame[1],
                       frame[2] - box[2], box[3] - frame[3])
        print('  %-8s preview x %6.3f..%6.3f z %6.3f..%6.3f  '
              'tile x %6.3f..%6.3f z %6.3f..%6.3f  %s'
              % ((label,) + box + tuple(frame)
                 + ('OVERFLOWS by %.3f' % overflow if overflow > 0
                    else 'inside',)))


def renderView(view, out, verbose=False):
    rodId = {'two': 1, 'three': 2}.get(view, 4)
    spot = makeSpot(rodId)
    spot._DistributedFishingSpot__makeGui()
    spot.castGui.reparentTo(base.aspect2d)
    spot.castButton.show()
    spot.arrow.hide()
    spot.exitButton.show()

    if view == 'disabled':
        spot._DistributedFishingSpot__setRodSelectorEnabled(False)
    elif view != 'closed':
        spot._DistributedFishingSpot__toggleRodMenu()

    if verbose:
        report(spot)
    shoot(out)
    spot._DistributedFishingSpot__unmakeGui()


def shoot(out):
    for unused in range(3):
        base.graphicsEngine.renderFrame()
    base.win.saveScreenshot(Filename.fromOsSpecific(os.path.abspath(out)))
    print('wrote %s' % out)


VIEWS = ('closed', 'open', 'two', 'three', 'disabled')

if __name__ == '__main__':
    views = [sys.argv[1]] if len(sys.argv) > 1 else list(VIEWS)
    explicitOut = sys.argv[2] if len(sys.argv) > 2 else None
    backdrop()
    for name in views:
        renderView(name, explicitOut or 'rod_selector_%s.png' % name,
                   verbose=bool(os.environ.get('REPORT')))
