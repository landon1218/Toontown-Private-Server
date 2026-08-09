"""Offscreen preview of the two gag purchase screens.

Rebuilds the DirectGui layout that InventoryNew.storePurchaseActivateButtons()
+ PurchaseBase.load() + ClerkPurchase.load() produce and writes it to a PNG, so
the panel and its children can be re-tuned without launching the client.
TROLLEY=1 swaps the clerk's chrome for the trolley reward screen's
(Purchase.load): Play Again, Exit and the row of player head frames.  Both
screens sit on the same widened panel, so anything moved on one has to be
checked against the other.

The layout constants are read straight out of the game code
(InventoryNew.StorePurchase*, PurchaseBase.Jar* / StatusLabelPos, and the
subclass button constants), so what this renders is what the client builds.
Edit those constants, re-run, look at the PNG.

    ppython tools/render_gag_shop.py                 # -> gag_shop_preview.png
    ppython tools/render_gag_shop.py out.png         # explicit output
    HOVER=1 ppython tools/render_gag_shop.py         # gag-detail state
    MEASURE=1 ppython tools/render_gag_shop.py       # print grid extents only
    TROLLEY=1 ppython tools/render_gag_shop.py       # trolley reward screen
    TROLLEY=1 TOONS=2 ppython tools/render_gag_shop.py   # 1..4 head frames

etc/Configrc.prc pins aspect-ratio to 1.333333, so aspect2d is always 2.6667
wide however wide the window is -- that is the budget the panel has to fit in,
and it is why the panel cannot simply be scaled up uniformly.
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
from direct.gui.DirectGui import DirectFrame, DirectButton, DirectLabel, DirectWaitBar, DGG
from panda3d.core import Filename, TextNode, TransparencyAttrib, Vec4

base = ShowBase()

from toontown.minigame.ClerkPurchase import ClerkPurchase
from toontown.minigame.Purchase import Purchase
from toontown.minigame.PurchaseBase import PurchaseBase
from toontown.toon.InventoryNew import InventoryNew
from toontown.toonbase import GagIconUtil, TTLocalizer, ToontownGlobals
from toontown.toonbase.ToontownBattleGlobals import Levels, TrackColors, Tracks

OUT = sys.argv[1] if len(sys.argv) > 1 else 'gag_shop_preview.png'
I = InventoryNew

buttonModels = base.loader.loadModel('phase_3.5/models/gui/inventory_gui')
rowModel = buttonModels.find('**/InventoryRow')
rowModel.setTexture(base.loader.loadTexture(I.RowTexturePath), 1)
upButton = buttonModels.find('**/InventoryButtonUp')
purchaseModels = base.loader.loadModel('phase_4/models/gui/purchase_gui')

# ---------------------------------------------------------------- shop chrome
frame = DirectFrame(relief=None, parent=base.aspect2d)
jarImage = purchaseModels.find('**/Jar')
jarImage.setTransparency(TransparencyAttrib.MAlpha, 1)
title = DirectLabel(parent=frame, relief=None, pos=(0.0, 0.0, 0.83), scale=1.2,
                    image=purchaseModels.find('**/Goofys_Sign'),
                    text=TTLocalizer.GagShopName, text_fg=(0.6, 0.2, 0, 1),
                    text_scale=0.09, text_wordwrap=10, text_pos=(0, 0.025, 0),
                    text_font=ToontownGlobals.getSignFont())
title.setTransparency(TransparencyAttrib.MAlpha, 1)

# ------------------------------------------------- inventory + purchase panel
inv = DirectFrame(relief=None, parent=base.aspect2d)
storeFrame = DirectFrame(relief=None, image=I.StorePurchasePanelImage,
                         image_scale=I.StorePurchasePanelScale,
                         image_pos=I.StorePurchasePanelPos, parent=inv)
storeFrame.component('image0').setTransparency(TransparencyAttrib.MAlpha, 1)
invFrame = DirectFrame(relief=None, parent=storeFrame)

adjustLeft = -0.065
for track in range(len(Tracks)):
    trackFrame = DirectFrame(parent=invFrame, image=rowModel,
                             image_scale=(I.RowImageXScale, 1.0, 1.0),
                             image_pos=(I.RowImageXOffset, 0, 0),
                             scale=(1.0, 1.0, 1.1),
                             pos=(0, 0.3, I.TrackYOffset + track * I.TrackYSpacing),
                             image_color=(TrackColors[track][0], TrackColors[track][1],
                                          TrackColors[track][2], 1),
                             relief=None)
    DirectLabel(text=Tracks[track].upper(), parent=trackFrame,
                pos=(-0.72 + adjustLeft, -0.1, 0.01), scale=TTLocalizer.INtrackNameLabels,
                relief=None, text_fg=(0.2, 0.2, 0.2, 1), text_align=TextNode.ALeft)
    DirectWaitBar(parent=trackFrame, pos=(-0.58 + adjustLeft, -0.1, -0.025),
                  relief=DGG.SUNKEN, frameSize=(-0.6, 0.6, -0.1, 0.1),
                  borderWidth=(0.02, 0.02), scale=0.25,
                  frameColor=(TrackColors[track][0] * 0.6, TrackColors[track][1] * 0.6,
                              TrackColors[track][2] * 0.6, 1),
                  barColor=(TrackColors[track][0] * 0.9, TrackColors[track][1] * 0.9,
                            TrackColors[track][2] * 0.9, 1),
                  text='100 / 200', text_scale=0.16, text_fg=(0, 0, 0, 0.8),
                  text_align=TextNode.ACenter, text_pos=(0, -0.015))
    for item in range(0, len(Levels[track])):
        DirectButton(parent=trackFrame, image=upButton, text='5', text_scale=0.04,
                     text_align=TextNode.ARight, text_fg=Vec4(1, 1, 1, 1),
                     text_pos=(0.07, -0.04), relief=None, image_color=(0, 0.6, 1, 1),
                     pos=(I.ButtonXOffset + item * I.ButtonXSpacing + adjustLeft, -0.1, 0))

# ------------------------------------------------- detail column + trash can
invIcons = base.loader.loadModel('phase_3.5/models/gui/inventory_icons')
detailFrame = DirectFrame(parent=invFrame, relief=None)
detailNameLabel = DirectLabel(parent=detailFrame, text=os.environ.get('NAME', 'Double Barrel Shotgun'),
                              text_scale=TTLocalizer.INdetailNameLabel * I.DetailNameScale / 0.045,
                              text_fg=(0.05, 0.14, 0.4, 1), scale=0.045, pos=I.DetailNamePos,
                              relief=None, image=GagIconUtil.getGagIcon(4, 2, invIcons),
                              image_scale=20, image_pos=(-0.2, 0, -2.2))
detailAmountLabel = DirectLabel(parent=detailFrame, text='3 / 15', text_fg=(0.05, 0.14, 0.4, 1),
                                scale=I.DetailTextScale, pos=I.DetailAmountPos,
                                text_align=TextNode.ARight, relief=None)
# Worst case by default: four data lines, and the widest lines of any gag.
DATA = os.environ.get('DATA', 'Random wish:\nHeal 30% Beans 25%\n'
                              'Daze 20% Revive 8%\nFizzle 17%')
detailDataLabel = DirectLabel(parent=detailFrame, text=DATA,
                              text_fg=(0.05, 0.14, 0.4, 1), scale=I.DetailTextScale,
                              pos=I.DetailDataPos, text_wordwrap=I.DetailWordWrap,
                              text_align=TextNode.ALeft, relief=None)
_lines = max(1, int(round(detailDataLabel.component('text0').textNode.getHeight())))
detailCreditLabel = DirectLabel(parent=detailFrame, text=TTLocalizer.InventorySkillCreditNone,
                                text_fg=(0.5, 0.0, 0.0, 1), scale=I.DetailTextScale,
                                text_wordwrap=I.DetailWordWrap, text_align=TextNode.ALeft,
                                relief=None,
                                pos=(I.DetailDataPos[0], 0,
                                     I.DetailDataPos[2] - (_lines - 1) * I.DetailTextScale
                                     - I.DetailCreditGap))
totalLabel = DirectLabel(parent=detailFrame, text='Total gags\n20 / 25', pos=(0, 0, -0.095),
                         scale=0.05, text_fg=(0.05, 0.14, 0.4, 1), relief=None)
for widget in (detailNameLabel, detailAmountLabel, detailDataLabel, detailCreditLabel):
    widget.show() if os.environ.get('HOVER') else widget.hide()
totalLabel.hide() if os.environ.get('HOVER') else totalLabel.show()

trashcanGui = base.loader.loadModel('phase_3/models/gui/trashcan_gui')
deleteEnterButton = DirectButton(parent=invFrame, image=trashcanGui.find('**/TrashCan_CLSD'),
                                 relief=None, scale=1.0)
deleteEnterButton.setTransparency(TransparencyAttrib.MAlpha, 1)

# --------------------------------------- storePurchaseActivateButtons() pose
inv.setPos(*I.StorePurchaseInventoryPos)
inv.setScale(1)
invFrame.setPos(*I.StorePurchaseInvFramePos)
invFrame.setScale(*I.StorePurchaseInvFrameScale)
detailFrame.setPos(*I.StorePurchaseDetailFramePos)
detailFrame.setScale(*I.StorePurchaseDetailFrameScale)
deleteEnterButton.setPos(*I.StorePurchaseDeleteButtonPos)
deleteEnterButton.setScale(*I.StorePurchaseDeleteButtonScale)

# ------------------------------------------------------- PurchaseBase.load()
TROLLEY = bool(os.environ.get('TROLLEY'))
pointDisplay = DirectLabel(parent=storeFrame, relief=None, pos=PurchaseBase.JarPos,
                           text='20', text_scale=0.2, text_fg=(0.95, 0.95, 0, 1),
                           text_shadow=(0, 0, 0, 1), text_pos=(0, -0.1, 0), image=jarImage,
                           image_scale=PurchaseBase.JarImageScale,
                           text_font=ToontownGlobals.getSignFont())
pointDisplay.setScale(PurchaseBase.JarScale)
pointDisplay.setTransparency(TransparencyAttrib.MAlpha, 1)
statusLabel = DirectLabel(parent=storeFrame, relief=None, pos=PurchaseBase.StatusLabelPos,
                          text=TTLocalizer.GagShopYouHave % 20,
                          text_scale=TTLocalizer.PBstatusLabel, text_fg=(0.05, 0.14, 0.4, 1))
chrome = []


def shopButton(pos, imageScale, textScale, label, color=(1, 1, 1, 1)):
    button = DirectButton(parent=storeFrame, relief=None, pos=pos,
                          image=purchaseModels.find('**/PurchScrn_BTN_UP'),
                          image_scale=imageScale, image_color=color, text=label,
                          text_fg=(0, 0.1, 0.7, 1), text_scale=textScale,
                          text_pos=(0, 0.015, 0))
    button.setTransparency(TransparencyAttrib.MAlpha, 1)
    chrome.append(button)
    return button


# Save / Buy My Usual live on PurchaseBase: both screens carry them.
shopButton(PurchaseBase.SaveUsualButtonPos, PurchaseBase.UsualButtonImageScale,
           PurchaseBase.UsualButtonTextScale, TTLocalizer.GagShopSaveUsual,
           (0.72, 0.95, 1.0, 1.0))
shopButton(PurchaseBase.BuyUsualButtonPos, PurchaseBase.UsualButtonImageScale,
           PurchaseBase.UsualButtonTextScale, TTLocalizer.GagShopBuyUsual,
           (0.72, 1.0, 0.72, 1.0))

if TROLLEY:
    # ------------------------------------------------- Purchase.enterPurchase
    shopButton(Purchase.BackToPlaygroundPos, Purchase.ButtonImageScale,
               Purchase.ButtonTextScale, TTLocalizer.GagShopBackToPlayground)
    shopButton(Purchase.PlayAgainPos, Purchase.ButtonImageScale,
               Purchase.ButtonTextScale, TTLocalizer.GagShopPlayAgain)
    charPnl = purchaseModels.find('**/Char_Pnl')
    numToons = int(os.environ.get('TOONS', 4))
    for slot, x in enumerate(Purchase.HeadFrameRows[min(numToons, 4) - 1]):
        headFrame = DirectFrame(relief=None, parent=storeFrame, image=charPnl,
                                pos=(x, 0, Purchase.HeadFrameZ),
                                scale=Purchase.HeadFrameScale)
        headFrame.setTransparency(TransparencyAttrib.MAlpha, 1)
        # PurchaseHeadFrame: head on the left, state text right of it -- except
        # for the exited/disconnected lines, which hide the head and re-centre.
        exited = slot == 1
        DirectLabel(parent=headFrame, relief=None, text_scale=TTLocalizer.PstatusLabel,
                    text_wordwrap=7.5, text_fg=(0.05, 0.14, 0.4, 1),
                    text=(TTLocalizer.GagShopPlayerExited % 'Weird Barney Lemoncrash'
                          if exited else TTLocalizer.GagShopPlayerBuying),
                    text_pos=((0.015, 0.072, 0) if exited else (0.1, -0.12, 0)))
        if not exited:
            head = DirectFrame(relief=None, parent=headFrame, image=jarImage,
                               image_scale=(0.28, 1, 0.34), pos=(-0.22, 0, -0.1))
            head.setTransparency(TransparencyAttrib.MAlpha, 1)
        chrome.append(headFrame)
else:
    # ------------------------------------------------ ClerkPurchase.load()
    shopButton(ClerkPurchase.DoneButtonPos, ClerkPurchase.DoneButtonImageScale,
               ClerkPurchase.DoneButtonTextScale, TTLocalizer.GagShopDoneShopping)

base.graphicsEngine.renderFrame()
base.graphicsEngine.renderFrame()

if os.environ.get('MEASURE'):
    # NodePath.getTightBounds() comes back empty for DirectGui subtrees, so
    # measure what actually rasterises: hide the chrome, render on black, and
    # take the bbox of the lit pixels.
    from panda3d.core import PNMImage

    base.setBackgroundColor(0, 0, 0, 1)
    for widget in [frame, detailFrame, deleteEnterButton,
                   pointDisplay, statusLabel] + chrome:
        widget.hide()
    storeFrame.component('image0').hide()
    base.graphicsEngine.renderFrame()
    base.graphicsEngine.renderFrame()

    img = PNMImage()
    base.win.getScreenshot(img)
    w, h = img.getXSize(), img.getYSize()
    x0, x1, y0, y1 = w, -1, h, -1
    for y in range(h):
        for x in range(w):
            if img.getBright(x, y) > 0.02:
                x0, x1 = min(x0, x), max(x1, x)
                y0, y1 = min(y0, y), max(y1, y)
    ar = base.getAspectRatio()
    ax0, ax1 = (x0 / w * 2 - 1) * ar, (x1 / w * 2 - 1) * ar
    az0, az1 = 1 - y1 / h * 2, 1 - y0 / h * 2
    print('gag grid, aspect2d:')
    print('  x %7.4f .. %7.4f  (w %.4f)' % (ax0, ax1, ax1 - ax0))
    print('  z %7.4f .. %7.4f  (h %.4f)' % (az0, az1, az1 - az0))
    print('  centre (%.4f, %.4f)' % ((ax0 + ax1) / 2, (az0 + az1) / 2))
    px, pz = I.StorePurchasePanelPos[0], I.StorePurchasePanelPos[2]
    hw, hz = I.StorePurchasePanelScale[0], I.StorePurchasePanelScale[2]
    ix, iz = I.StorePurchaseInventoryPos[0], I.StorePurchaseInventoryPos[2]
    print('panel card, aspect2d:')
    print('  x %7.4f .. %7.4f  (w %.4f)' % (ix + px - hw, ix + px + hw, 2 * hw))
    print('  z %7.4f .. %7.4f  (h %.4f)' % (iz + pz - hz, iz + pz + hz, 2 * hz))
    print('screen is x -%.4f .. %.4f, z -1.0 .. 1.0' % (ar, ar))
    sys.exit(0)

base.win.saveScreenshot(Filename.fromOsSpecific(os.path.abspath(OUT)))
print('wrote', os.path.abspath(OUT))
