"""FX alpha diagnostic.

Renders the 'blah' battle FX four different ways side by side so we can see
exactly where texture alpha stops working on THIS Panda3D runtime:

  A (far left)   : bare 'blah' card straight from suit-particles.bam
  B (mid left)   : vanilla ParticleEffect + fingerwag.ptf + setFromNode
                   (no ParticleTransparencyFix)
  C (mid right)  : the game's real path (BattleParticles.createParticleEffect
                   + setEffectTexture, with ParticleTransparencyFix active)
  D (far right)  : minimal hand-built point-sprite (same technique the
                   SpriteParticleRenderer uses internally, no particle code)

Run from the repo root with the game's own python:
  B:\\Panda3D-1.11.0-x64\\python\\ppython.exe tools\\fx_alpha_diagnostic.py
or just double-click run_fx_diagnostic.bat

It saves screenshots/fx_diag.png and tools/fx_diag_report.txt automatically.

How to read the result:
  A broken            -> texture/alpha not loading at all in this runtime
  A ok, D broken      -> engine/driver bug: point sprites ignore alpha blend
  A+D ok, B broken    -> ParticleEffect/.ptf path bug in this runtime
  B broken, C ok      -> the ParticleTransparencyFix is what saves it
  all ok here         -> problem is elsewhere (per-attack code path)
"""

import os
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
os.chdir(REPO_ROOT)
sys.path.insert(0, REPO_ROOT)

from panda3d.core import *

loadPrcFileData('fx-diag', '''
window-title FX Alpha Diagnostic
model-path resources
default-model-extension .bam
audio-library-name null
''')

from direct.showbase.ShowBase import ShowBase

report_lines = []


def log(msg):
    print(msg)
    report_lines.append(str(msg))


base = ShowBase()
base.setBackgroundColor(0.0, 0.35, 0.0, 1.0)
base.enableParticles()
base.disableMouse()
base.camera.setPos(0, -14, 1.5)

log('Panda version : %s' % PandaSystem.getVersionString())
log('Build date    : %s' % PandaSystem.getBuildDate())
log('Compiler      : %s' % PandaSystem.getCompiler())
log('Distributor   : %s' % PandaSystem.getDistributor())

# Dump every explicitly-set prc declaration that could affect textures/GL.
KEYWORDS = ('gl-', 'texture', 'shader', 'framebuffer', 'srgb', 'display',
            'bits', 'compress', 'cache')
log('--- explicitly set prc values (texture/GL related) ---')
try:
    cpm = ConfigPageManager.getGlobalPtr()
    for i in range(cpm.getNumImplicitPages()):
        pages = [cpm.getImplicitPage(i)]
        for page in pages:
            for d in range(page.getNumDeclarations()):
                name = page.getVariableName(d)
                if any(k in name for k in KEYWORDS):
                    log('prc %-30s = %s  [%s]' % (
                        name, page.getDeclaration(d).getStringValue(),
                        page.getName()))
except Exception as exc:
    log('(prc dump failed: %s)' % exc)


def check_texture_alpha(tex):
    """Report the texture's format and actual alpha range in RAM."""
    log('  texture name      : %s' % tex.getName())
    log('  texture file      : %s' % tex.getFilename())
    log('  format/components : %s / %s' % (tex.getFormat(), tex.getNumComponents()))
    try:
        p = PNMImage()
        tex.store(p)
        if not p.hasAlpha():
            log('  ALPHA CHANNEL     : MISSING after load  <-- problem!')
            return
        lo, hi = 1.0, 0.0
        for y in range(0, p.getYSize(), 4):
            for x in range(0, p.getXSize(), 4):
                a = p.getAlphaVal(x, y) / float(p.getMaxval())
                lo = min(lo, a)
                hi = max(hi, a)
        log('  alpha range in RAM: %.3f .. %.3f  (want 0.000 .. 1.000)' % (lo, hi))
        if lo > 0.9:
            log('  ALPHA IS OPAQUE EVERYWHERE  <-- problem is texture loading!')
    except Exception as exc:
        log('  (could not inspect ram image: %s)' % exc)


PURPLE = Vec4(0.55, 0.0, 0.55, 1.0)

# ---- A: bare card ----------------------------------------------------------
log('')
log('[A] bare blah card from suit-particles.bam')
model = loader.loadModel('phase_3.5/models/props/suit-particles')
blahSrc = model.find('**/blah')
cardA = blahSrc.copyTo(render)
cardA.setPos(-4.5, 0, 1.5)
cardA.setScale(1.5)
tex = cardA.findTexture('*')
if tex:
    check_texture_alpha(tex)
else:
    log('  no texture found on card!?')

# ---- B: vanilla particle path ---------------------------------------------
log('')
log('[B] vanilla ParticleEffect + fingerwag.ptf + setFromNode (no fix)')
from direct.particles.ParticleEffect import ParticleEffect

sp = DSearchPath()
for d in ('resources/phase_5/etc', 'resources/phase_3.5/etc', 'resources/phase_4/etc'):
    sp.appendDirectory(Filename(d))
fn = Filename('fingerwag.ptf')
if not VirtualFileSystem.getGlobalPtr().resolveFilename(fn, sp):
    log('  could not find fingerwag.ptf!')
else:
    effectB = ParticleEffect()
    # NOTE: BattleParticles may already be imported by C below; import order
    # here keeps B clean of the monkeypatch by loading config FIRST.
    effectB.loadConfig(fn)
    pB = effectB.getParticlesNamed('particles-1')
    pB.renderer.setColor(PURPLE)
    pB.renderer.setFromNode(blahSrc)
    effectB.start(parent=render)
    effectB.setPos(-1.5, 0, 0)

# ---- C: the game's real path (with ParticleTransparencyFix) ---------------
log('')
log('[C] BattleParticles.createParticleEffect + setEffectTexture (game path)')
try:
    from toontown.battle import BattleParticles
    BattleParticles.loadParticles()
    effectC = BattleParticles.createParticleEffect('FingerWag')
    BattleParticles.setEffectTexture(effectC, 'blah', color=PURPLE)
    effectC.start(parent=render)
    effectC.setPos(1.5, 0, 0)
    log('  ok (ParticleTransparencyFix active)')
except Exception as exc:
    log('  FAILED to build game path: %r' % exc)

# ---- D: minimal point sprite, no particle system at all -------------------
log('')
log('[D] minimal hand-built point sprite (engine-level test)')
try:
    vformat = GeomVertexFormat.getV3c4()
    vdata = GeomVertexData('diag', vformat, Geom.UHStatic)
    vw = GeomVertexWriter(vdata, 'vertex')
    cw = GeomVertexWriter(vdata, 'color')
    vw.addData3(0, 0, 0)
    cw.addData4(PURPLE)
    pts = GeomPoints(Geom.UHStatic)
    pts.addVertex(0)
    geom = Geom(vdata)
    geom.addPrimitive(pts)
    gnode = GeomNode('diag-sprite')

    texD = blahSrc.findTexture('*')
    state = RenderState.make(
        TextureAttrib.make(texD),
        TexGenAttrib.make(TextureStage.getDefault(), TexGenAttrib.MPointSprite),
        RenderModeAttrib.make(RenderModeAttrib.MUnchanged, 2.5, True),
        TransparencyAttrib.make(TransparencyAttrib.MAlpha),
        ColorAttrib.makeVertex())
    gnode.addGeom(geom, state)
    npD = render.attachNewNode(gnode)
    npD.setPos(4.5, 0, 1.5)
    log('  ok')
except Exception as exc:
    log('  FAILED to build point sprite: %r' % exc)

# ---- labels ----------------------------------------------------------------
from direct.gui.OnscreenText import OnscreenText
for label, x in (('A bare card', -0.85), ('B vanilla ptf', -0.35),
                 ('C game path', 0.25), ('D point sprite', 0.75)):
    OnscreenText(text=label, pos=(x, -0.9), scale=0.05, fg=(1, 1, 1, 1))
OnscreenText(text='If a box/rectangle shows around any BLAH, that path is broken.',
             pos=(0, 0.9), scale=0.05, fg=(1, 1, 0, 1))

# ---- run, screenshot, report -----------------------------------------------
snapped = [False]


def snap(task):
    if not snapped[0] and task.time > 3.0:
        snapped[0] = True
        os.makedirs('screenshots', exist_ok=True)
        shot = Filename('screenshots/fx_diag.png')
        base.screenshot(shot, defaultFilename=False)
        gsg = base.win.getGsg()
        log('')
        log('GSG driver    : %s' % gsg.getDriverRenderer())
        log('GL version    : %s' % gsg.getDriverVersion())
        log('shader gen    : %s' % gsg.getSupportsBasicShaders())
        log('screenshot    : %s' % shot)
        with open(os.path.join('tools', 'fx_diag_report.txt'), 'w') as f:
            f.write('\n'.join(report_lines) + '\n')
        log('report saved  : tools/fx_diag_report.txt')
        log('Window stays open - close it when done looking.')
    return task.cont


base.taskMgr.add(snap, 'snap')
base.run()
