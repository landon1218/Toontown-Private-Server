"""Check that every gag's detail block fits the panels that display it.

The gag-detail widgets (name / icon + amount / data lines / skill credit) are a
single set reused by the gag shop, the trolley reward screen and the Shticker
book gag page, so they have to be sized for the tightest panel of the three.
This walks every track and level, builds the detail text exactly the way
InventoryNew.showDetail does, and reports anything that would render outside the
panel bounds.

    ppython tools/measure_gag_details.py
    ppython tools/measure_gag_details.py -v      # list every gag, not just fails

Run it after editing any Inventory*Data string in TTLocalizerEnglish, or after
changing InventoryNew.Detail* -- the failure mode is silent, the text just draws
over the panel art.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from panda3d.core import loadPrcFileData

loadPrcFileData('', 'window-type none')
loadPrcFileData('', 'audio-library-name null')
loadPrcFileData('', 'default-model-extension .bam')

from direct.showbase.ShowBase import ShowBase

base = ShowBase()

from direct.gui import DirectGuiGlobals as DGG
from panda3d.core import TextNode

from toontown.shtiker.InventoryPage import InventoryPage
from toontown.toon.InventoryNew import InventoryNew as I
from toontown.toonbase import TTLocalizer
from toontown.toonbase.ToontownBattleGlobals import *
from toontown.toonbase.ToontownGlobals import getInterfaceFont

VERBOSE = '-v' in sys.argv
# Sweep experience: the buff/odds gags interpolate their numbers, and a value
# going from one digit to three is exactly what pushes a line over the wrap.
EXP_SWEEP = (0, 20, 200, 1000, 2500, 6000, 10000, 16500)

_text = TextNode('measure')
_text.setFont(getInterfaceFont())
_text.setWordwrap(I.DetailWordWrap)


def measure(s):
    """(width, lines) of a string as the detail labels would lay it out."""
    _text.setText(s)
    return _text.getWidth(), max(1, int(round(_text.getHeight())))


# ---------------------------------------------------------------- the panels
# Both expressed in detailFrame-local units so they can be compared directly.
DGG.setDefaultDialogGeom(base.loader.loadModel('phase_3/models/gui/dialog_box_gui'))
_lo, _hi = DGG.getDefaultDialogGeom().getTightBounds()

_gs = 0.35
_gx, _gz = InventoryPage.GagFramePos[0], InventoryPage.GagFramePos[2]
_ox = I.BookInventoryPos[0] + I.BookDetailFramePos[0]
_oz = I.BookInventoryPos[2] + I.BookDetailFramePos[2]
BOOK = ((_gx + _lo[0] * _gs - _ox) / 0.75, (_gx + _hi[0] * _gs - _ox) / 0.75,
        (_gz + _lo[2] * _gs - _oz) / 0.75, (_gz + _hi[2] * _gs - _oz) / 0.75)

# yellow detail tab in gagShopPanelV2, measured off the art (aspect2d)
_tab = (0.9067, 1.2200, 0.0908, 0.5423)
_sx, _sz = I.StorePurchaseInvFrameScale[0], I.StorePurchaseInvFrameScale[2]
_ox = I.StorePurchaseInventoryPos[0] + I.StorePurchaseInvFramePos[0] + _sx * I.StorePurchaseDetailFramePos[0]
_oz = I.StorePurchaseInventoryPos[2] + I.StorePurchaseInvFramePos[2] + _sz * I.StorePurchaseDetailFramePos[2]
_net = _sx * I.StorePurchaseDetailFrameScale[0]
SHOP = ((_tab[0] - _ox) / _net, (_tab[1] - _ox) / _net,
        (_tab[2] - _oz) / _net, (_tab[3] - _oz) / _net)

PANELS = (('gag shop tab', SHOP), ('book gag box', BOOK))
for name, p in PANELS:
    print('%-14s x %7.4f..%7.4f (w %.4f)   z %7.4f..%7.4f (h %.4f)'
          % (name, p[0], p[1], p[1] - p[0], p[2], p[3], p[3] - p[2]))
print()


def detail_text(track, level, exp):
    """Mirror of InventoryNew.showDetail's data-text construction."""
    if isWizardHatGag(track, level):
        r, d, a = getWizardHatBuff(exp)
        return TTLocalizer.InventoryWizardHatData % {
            'rounds': r, 'damageBonus': d, 'accuracyBonus': a,
            'singleOrGroup': TTLocalizer.InventoryAffectsOneToon}
    if isProtectionSpellGag(track, level):
        r, red = getProtectionSpellBuff(exp)
        return TTLocalizer.InventoryProtectionSpellData % {'rounds': r, 'reduction': red}
    if isMagicLampGag(track, level):
        return TTLocalizer.InventoryMagicLampData % getMagicLampOdds(exp)
    if isMagicMirrorGag(track, level):
        r, c = getMagicMirrorBuff(exp)
        return TTLocalizer.InventoryMagicMirrorData % {'rounds': r, 'chance': c}
    if isShrinkRayGag(track, level):
        ti, r, red, sp = getShrinkRayDebuff(exp)
        return TTLocalizer.InventoryShrinkRayData % {'rounds': r, 'reduction': red}
    damage = getAvPropDamage(track, level, exp)
    effect = getGagEffectPercent(track, level)
    effectLine = ('\n' + TTLocalizer.InventoryEffectString % effect) if effect > 0 else ''
    return TTLocalizer.InventoryDetailData % {
        'accuracy': AvTrackAccStrings[track],
        'damageString': (TTLocalizer.InventoryHealString if track == HEAL_TRACK
                         else TTLocalizer.InventoryDamageString),
        'damage': damage,
        'bonus': TTLocalizer.InventoryDamageBonus % getDamageBonus(damage),
        'effectLine': effectLine,
        'singleOrGroup': (TTLocalizer.InventoryAffectsAllCogs if isGroup(track, level)
                          else TTLocalizer.InventoryAffectsOneCog)}


CREDIT = max(TTLocalizer.InventorySkillCreditNone, TTLocalizer.InventorySkillCredit % '3.5', key=len)
fails = []
worst_w, worst_bottom = 0.0, 0.0

for track in range(len(Tracks)):
    for level in range(len(Levels[track])):
        name = AvPropStrings[track][level]
        # keep the worst case across the sweep
        text, dataW, lines = '', 0.0, 1
        for exp in EXP_SWEEP:
            t = detail_text(track, level, exp)
            w, n = measure(t)
            if (n, w) > (lines, dataW):
                text, dataW, lines = t, w, n
        nameW, _ = measure(name)
        creditW, _ = measure(CREDIT)

        # rendered extents in detailFrame-local units
        left = I.DetailDataPos[0]
        right = left + max(dataW, creditW) * I.DetailTextScale
        nameHalf = nameW * I.DetailNameScale / 2.0
        creditZ = I.DetailDataPos[2] - (lines - 1) * I.DetailTextScale - I.DetailCreditGap
        bottom = creditZ - 0.35 * I.DetailTextScale        # descender allowance
        top = I.DetailNamePos[2] + 0.8 * I.DetailNameScale

        worst_w = max(worst_w, max(dataW, creditW))
        worst_bottom = min(worst_bottom, bottom) if worst_bottom else bottom

        problems = []
        for pname, p in PANELS:
            if left < p[0] - 1e-4:
                problems.append('%s: data starts %.4f left of panel' % (pname, p[0] - left))
            if right > p[1] + 1e-4:
                problems.append('%s: data runs %.4f past right' % (pname, right - p[1]))
            nameL = I.DetailNamePos[0] - nameHalf
            nameR = I.DetailNamePos[0] + nameHalf
            if nameL < p[0] - 1e-4 or nameR > p[1] + 1e-4:
                problems.append('%s: name overhangs by %.4f'
                                % (pname, max(p[0] - nameL, nameR - p[1])))
            if bottom < p[2] - 1e-4:
                problems.append('%s: credit line %.4f below panel' % (pname, p[2] - bottom))
            if top > p[3] + 1e-4:
                problems.append('%s: name %.4f above panel' % (pname, top - p[3]))
        if problems:
            fails.append((name, lines, problems))
        elif VERBOSE:
            print('  ok   %-24s %d lines  w %.2f' % (name, lines, max(dataW, creditW)))

print('widest line across all gags: %.2f font units (wrap is %.1f)' % (worst_w, I.DetailWordWrap))
print('lowest credit baseline:      %.4f' % worst_bottom)
print()
if fails:
    print('%d gag(s) do not fit:' % len(fails))
    for name, lines, problems in fails:
        print('  FAIL %-24s (%d lines)' % (name, lines))
        for p in problems:
            print('        %s' % p)
    sys.exit(1)
print('all %d gags fit both panels.' % sum(len(Levels[t]) for t in range(len(Tracks))))
