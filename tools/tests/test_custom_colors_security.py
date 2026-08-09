"""Custom colors must only be settable through authorized paths.

The clothing shops hand a DNA blob to the client and take it back; these check
that a modified client can't use that round-trip to grant itself a free recolor.
"""
import sys
sys.path.insert(0, r'B:\open-toontown-develop')

import otp.otpbase.PythonUtil  # noqa: F401
from toontown.toon import ToonDNA

fails = []


def check(label, cond):
    print(('  ok  ' if cond else 'FAIL  ') + label)
    if not cond:
        fails.append(label)


def makeToon():
    d = ToonDNA.ToonDNA()
    d.newToon(('dll', 'ls', 'l', 'm'))
    return d


print('--- adoptCustomColors discards what the client sent ---')
# What the Toon actually owns: gold gloves, nothing else.
onFile = makeToon()
onFile.setCustomColor(ToonDNA.CUSTOM_GLOVE, (1.0, 0.82, 0.15))

# What a modified client sends back from a clothes fitting: a full custom body
# plus fancier gloves it never paid for.
hacked = makeToon()
hacked.setCustomColor(ToonDNA.CUSTOM_HEAD, (1.0, 0.0, 0.5))
hacked.setCustomColor(ToonDNA.CUSTOM_ARM, (0.0, 1.0, 0.5))
hacked.setCustomColor(ToonDNA.CUSTOM_LEG, (0.2, 0.2, 1.0))
hacked.setCustomColor(ToonDNA.CUSTOM_GLOVE, (0.0, 0.0, 1.0))
hacked.topTex = 12  # a legitimate clothing change in the same blob

# What the AI does with it.
result = ToonDNA.ToonDNA()
result.makeFromNetString(hacked.makeNetString())
result.adoptCustomColors(onFile)

check('smuggled head color is dropped', result.getCustomColor(ToonDNA.CUSTOM_HEAD) is None)
check('smuggled arm color is dropped', result.getCustomColor(ToonDNA.CUSTOM_ARM) is None)
check('smuggled leg color is dropped', result.getCustomColor(ToonDNA.CUSTOM_LEG) is None)
gloves = result.getCustomColor(ToonDNA.CUSTOM_GLOVE)
check('paid-for gloves are preserved, not the smuggled pair',
      gloves is not None and abs(gloves[0] - 1.0) < 0.01 and abs(gloves[2] - 0.15) < 0.01)
check('the legitimate clothing change still goes through', result.topTex == 12)

print('\n--- a Toon with no custom colors stays that way ---')
plain = makeToon()
result2 = ToonDNA.ToonDNA()
result2.makeFromNetString(hacked.makeNetString())
result2.adoptCustomColors(plain)
check('all smuggled colors dropped', not result2.hasAnyCustomColor())
check('net string returns to the classic 15 bytes', len(result2.makeNetString()) == 15)

print('\n--- adopting does not alias the source dict ---')
src = makeToon()
src.setCustomColor(ToonDNA.CUSTOM_GLOVE, (1.0, 0.0, 0.0))
dst = makeToon()
dst.adoptCustomColors(src)
dst.setCustomColor(ToonDNA.CUSTOM_GLOVE, (0.0, 1.0, 0.0))
srcGlove = src.getCustomColor(ToonDNA.CUSTOM_GLOVE)
check('mutating the copy leaves the source alone', abs(srcGlove[0] - 1.0) < 0.01)

print('\n--- illegal body colors cannot be smuggled in either ---')
# Hand-craft a tail the client could never get past setCustomColor.
classic = makeToon().makeNetString()
blackBody = classic + bytes([ToonDNA.CUSTOM_HEAD, 0, 0, 0])
whiteBody = classic + bytes([ToonDNA.CUSTOM_ARM, 255, 255, 255])
check('black body blob fails validation', not ToonDNA.ToonDNA().isValidNetString(blackBody))
check('white body blob fails validation', not ToonDNA.ToonDNA().isValidNetString(whiteBody))
check('black gloves blob passes validation (gloves are unrestricted)',
      ToonDNA.ToonDNA().isValidNetString(classic + bytes([ToonDNA.CUSTOM_GLOVE, 0, 0, 0])))

print('\n--- setTemporary (Spooky Black Cat) overrides custom colors ---')
spooky = makeToon()
spooky.setCustomColor(ToonDNA.CUSTOM_HEAD, (1.0, 0.0, 0.5))
spooky.setCustomColor(ToonDNA.CUSTOM_GLOVE, (1.0, 0.82, 0.15))
spooky.setTemporary('cll', 26, 26, 26)
check('custom head color is suppressed while temporary',
      spooky.getCustomColor(ToonDNA.CUSTOM_HEAD) is None)
check('head actually renders black', spooky.getHeadColor() == ToonDNA.allColorsList[26])
check('gloves are untouched by the body effect',
      spooky.getCustomColor(ToonDNA.CUSTOM_GLOVE) is not None)
spooky.restoreTemporary(spooky)
restored = spooky.getCustomColor(ToonDNA.CUSTOM_HEAD)
check('custom head color comes back afterwards',
      restored is not None and abs(restored[0] - 1.0) < 0.01)

print('\n%s' % ('ALL PASSED' if not fails else 'FAILURES: %s' % fails))
sys.exit(1 if fails else 0)
