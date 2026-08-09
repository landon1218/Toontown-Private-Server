"""Offscreen preview of the jellybean jar + jellybean bank readouts.

Rebuilds the two DirectLabels that InventoryPage.load() creates (the jar total
and the bank total that sit under the gag grid, both in the sticker book and in
the on-screen inventory preview) and writes them to a PNG, so their placement
can be re-tuned without launching the client.

The layout constants are read straight out of InventoryPage, so what this
renders is what the client builds.  Edit those constants, re-run, look at the
PNG.

    ppython tools/render_inventory_money.py              # -> inventory_money_preview.png
    ppython tools/render_inventory_money.py out.png      # explicit output
    GRID=1 ppython tools/render_inventory_money.py       # overlay a coordinate grid
    RAW=1 ppython tools/render_inventory_money.py        # bean_bank art alone, unshifted
    ONSCREEN=1 ppython tools/render_inventory_money.py   # hotkey preview instead of the book

etc/Configrc.prc pins aspect-ratio to 1.333333, so aspect2d is always 2.6667
wide however wide the window is -- x runs -1.333..1.333, z runs -1..1.  Art that
lands outside that box is simply not on screen, which is the whole reason this
tool exists: the `bean_bank` node's geometry is not centred on its own origin.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from panda3d.core import loadPrcFileData

loadPrcFileData('', 'window-type offscreen')
loadPrcFileData('', 'win-size 1600 900')
loadPrcFileData('', 'aspect-ratio 1.333333')
loadPrcFileData('', 'audio-library-name null')
loadPrcFileData('', 'default-model-extension .bam')
loadPrcFileData('', 'framebuffer-multisample 1')
loadPrcFileData('', 'multisamples 4')

from direct.showbase.ShowBase import ShowBase
from direct.gui.DirectGui import DirectFrame, DirectLabel
from panda3d.core import Filename, LineSegs, TextNode, TransparencyAttrib

base = ShowBase()

from toontown.shtiker.InventoryPage import InventoryPage
from toontown.toonbase import TTLocalizer, ToontownGlobals

OUT = sys.argv[1] if len(sys.argv) > 1 else 'inventory_money_preview.png'
GRID = os.environ.get('GRID')
RAW = os.environ.get('RAW')
ONSCREEN = os.environ.get('ONSCREEN')
P = InventoryPage

# The sticker book page these labels actually live on, so collisions with the
# page-turn arrows show up here instead of in the client.  InventoryPage IS the
# gag page (ShtikerBook.__isGagPage matches on its title), so it gets the
# enlarged GagPage* book layout, not the plain StickerBook* one -- rendering it
# against the plain layout makes the jar look like it hangs off the page.
from toontown.shtiker.ShtikerBook import ShtikerBook as B

bookModel = base.loader.loadModel('phase_3.5/models/gui/stickerbook_gui')

if ONSCREEN:
    # showInventoryOnscreen() reparents the page straight to aspect2d at
    # OnscreenPagePos with no book behind it (the hotkey preview).
    book = DirectFrame(parent=base.aspect2d, relief=None, pos=P.OnscreenPagePos)
    DirectFrame(parent=base.aspect2d, relief=None,
                frameSize=(-1.34, 1.34, -1.0, 1.0),
                frameColor=(0.45, 0.5, 0.55, 1), state='normal',
                sortOrder=-10)
    bookIcon = DirectFrame(parent=base.aspect2d, relief=None, scale=0.305,
                           pos=(B.StickerBookButtonPos[0], 0,
                                B.StickerBookButtonPos[2] + B.GagPageHudZOffset),
                           image=bookModel.find('**/BookIcon_CLSD'))
    bookIcon.setTransparency(TransparencyAttrib.MAlpha, 1)
else:
    book = DirectFrame(parent=base.aspect2d, relief=None,
                       image=bookModel.find('**/big_book'),
                       image_scale=B.GagPageImageScale,
                       image_pos=B.GagPageImagePos)
    book.setTransparency(TransparencyAttrib.MAlpha, 1)
    for arrowPos, arrowScale in ((B.GagPageNextArrowPos, (0.1, 0.1, 0.1)),
                                 (B.GagPagePrevArrowPos, (-0.1, 0.1, 0.1))):
        arrow = DirectFrame(parent=book, relief=None, scale=arrowScale, pos=arrowPos,
                            image=bookModel.find('**/arrow_button'))
        arrow.setTransparency(TransparencyAttrib.MAlpha, 1)


def report(name, node, parent):
    """Print where a gui node's geometry actually sits relative to its origin.

    getTightBounds() returns None on a DirectGui widget whose own node holds no
    geometry, so callers get a skipped line rather than a traceback.
    """
    bounds = node.getTightBounds(parent)
    if bounds is None:
        print('%-10s (no tight bounds -- DirectGui wrapper node)' % name)
        return
    mn, mx = bounds
    print('%-10s bounds x[%7.4f %7.4f] z[%7.4f %7.4f]  centre (%7.4f, %7.4f)  size (%.4f, %.4f)'
          % (name, mn[0], mx[0], mn[2], mx[2],
             (mn[0] + mx[0]) / 2.0, (mn[2] + mx[2]) / 2.0, mx[0] - mn[0], mx[2] - mn[2]))


jarGui = base.loader.loadModel('phase_3.5/models/gui/jar_gui')
jarImage = jarGui.find('**/Jar')
report('Jar', jarImage, jarGui)

catalogGui = base.loader.loadModel('phase_5.5/models/gui/catalog_gui')
bankImage = catalogGui.find('**/bean_bank')
report('bean_bank', bankImage, catalogGui)

if RAW:
    # The bug, reproduced: drop bean_bank in with no image_pos and watch the art
    # land off the bottom-right of the screen while the text stays at the origin.
    DirectLabel(parent=book, relief=None, pos=P.BankDisplayPos, scale=0.8,
                text='40297', text_align=TextNode.ACenter, text_scale=0.18,
                text_fg=(0.95, 0.95, 0, 1), text_shadow=(0, 0, 0, 1),
                text_pos=(0.0, -0.145, 0), image=bankImage,
                text_font=ToontownGlobals.getSignFont())
else:
    money = DirectLabel(parent=book, relief=None, pos=P.MoneyDisplayPos, scale=0.8,
                        text='40', text_scale=0.18, text_fg=(0.95, 0.95, 0, 1),
                        text_shadow=(0, 0, 0, 1), text_pos=(0, -0.1, 0),
                        image=jarImage, text_font=ToontownGlobals.getSignFont())
    money.setTransparency(TransparencyAttrib.MAlpha, 1)

    bank = DirectLabel(parent=book, relief=None, pos=P.BankDisplayPos,
                       scale=P.BankDisplayScale,
                       text=os.environ.get('BANK', '40297'),
                       text_align=TextNode.ACenter, text_scale=P.BankTextScale,
                       text_fg=(0.95, 0.95, 0, 1), text_shadow=(0, 0, 0, 1),
                       text_pos=P.BankTextPos,
                       image=bankImage, image_pos=P.BankImagePos,
                       text_font=ToontownGlobals.getSignFont())
    bank.setTransparency(TransparencyAttrib.MAlpha, 1)

    report('jar label', money, base.aspect2d)
    report('bank label', bank, base.aspect2d)

if os.environ.get('DETAIL'):
    # The gag-detail block in its Shticker-book home: the cream gagFrame box
    # from InventoryPage.load(), with InventoryNew's detail widgets posed the
    # way bookActivateButtons() poses them.  Same widgets the gag shop uses, so
    # this is the other half of what tools/measure_gag_details.py checks.
    from direct.gui import DirectGuiGlobals as DGG

    from toontown.toon.InventoryNew import InventoryNew as I

    DGG.setDefaultDialogGeom(base.loader.loadModel('phase_3/models/gui/dialog_box_gui'))
    gagFrame = DirectFrame(parent=book, relief=None, pos=P.GagFramePos,
                           scale=(0.35, 0.35, 0.35), geom=DGG.getDefaultDialogGeom(),
                           geom_color=ToontownGlobals.GlobalDialogColor)
    trackInfo = DirectFrame(parent=book, relief=None, pos=P.TrackInfoPos,
                            scale=(0.35, 0.35, 0.35), geom=DGG.getDefaultDialogGeom(),
                            geom_scale=(1.4, 1, 1), geom_color=ToontownGlobals.GlobalDialogColor,
                            text='You will get a new SQUIRT gag when you get '
                                 '311 more SQUIRT points.',
                            text_wordwrap=11, text_align=TextNode.ALeft, text_scale=0.12,
                            text_pos=(-0.65, 0.3), text_fg=(0.05, 0.14, 0.4, 1))

    inv = DirectFrame(parent=book, relief=None, pos=I.BookInventoryPos)
    detail = DirectFrame(parent=inv, relief=None, pos=I.BookDetailFramePos, scale=0.75)
    invIcons = base.loader.loadModel('phase_3.5/models/gui/inventory_icons')
    from toontown.toonbase import GagIconUtil

    DirectLabel(parent=detail, text=os.environ.get('NAME', 'Double Barrel Shotgun'),
                text_scale=I.DetailNameScale / 0.045, text_fg=(0.05, 0.14, 0.4, 1),
                scale=0.045, pos=I.DetailNamePos, relief=None,
                image=GagIconUtil.getGagIcon(4, 2, invIcons),
                image_scale=20, image_pos=(-0.2, 0, -2.2)).setTransparency(
        TransparencyAttrib.MAlpha, 1)
    DirectLabel(parent=detail, text='3 / 15', text_fg=(0.05, 0.14, 0.4, 1),
                scale=I.DetailTextScale, pos=I.DetailAmountPos,
                text_align=TextNode.ARight, relief=None)
    data = os.environ.get('DATA', 'Random wish:\nHeal 30% Beans 25%\n'
                                  'Daze 20% Revive 8%\nFizzle 17%')
    dataLabel = DirectLabel(parent=detail, text=data, text_fg=(0.05, 0.14, 0.4, 1),
                            scale=I.DetailTextScale, pos=I.DetailDataPos,
                            text_wordwrap=I.DetailWordWrap, text_align=TextNode.ALeft,
                            relief=None)
    lines = max(1, int(round(dataLabel.component('text0').textNode.getHeight())))
    DirectLabel(parent=detail, text=TTLocalizer.InventorySkillCreditNone,
                text_fg=(0.5, 0.0, 0.0, 1), scale=I.DetailTextScale,
                text_wordwrap=I.DetailWordWrap, text_align=TextNode.ALeft, relief=None,
                pos=(I.DetailDataPos[0], 0,
                     I.DetailDataPos[2] - (lines - 1) * I.DetailTextScale - I.DetailCreditGap))
    report('gagFrame', gagFrame, base.aspect2d)
    report('detail', detail, base.aspect2d)

if GRID:
    ls = LineSegs()
    ls.setThickness(1.0)
    x = -1.25
    while x <= 1.2501:
        ls.setColor(0, 0, 0, 1) if abs(x) < 1e-6 else ls.setColor(1, 0, 0, 0.6)
        ls.moveTo(x, 0, -1.0)
        ls.drawTo(x, 0, 1.0)
        x += 0.25
    z = -1.0
    while z <= 1.0001:
        ls.setColor(0, 0, 0, 1) if abs(z) < 1e-6 else ls.setColor(1, 0, 0, 0.6)
        ls.moveTo(-1.34, 0, z)
        ls.drawTo(1.34, 0, z)
        z += 0.25
    base.aspect2d.attachNewNode(ls.create())
    for gx in (0.25, 0.5, 0.75, 1.0):
        for gz in (-1.0, -0.75, -0.5):
            DirectLabel(parent=base.aspect2d, relief=None, pos=(gx, 0, gz),
                        text='%.2f,%.2f' % (gx, gz), text_scale=0.03,
                        text_fg=(0, 0, 0, 1))

base.graphicsEngine.renderFrame()
base.graphicsEngine.renderFrame()
base.win.saveScreenshot(Filename.fromOsSpecific(os.path.abspath(OUT)))
print('wrote', os.path.abspath(OUT))
