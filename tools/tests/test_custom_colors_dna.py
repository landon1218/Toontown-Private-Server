"""Round-trip checks for the custom-color extension to ToonDNA."""
import sys
sys.path.insert(0, r'B:\open-toontown-develop')

# ToonDNA.isValidNetString uses `choice`, which otp.otpbase.PythonUtil installs
# into builtins as a side effect of being imported.  The real client/server
# always pull that module in; import it here so the test matches runtime.
import otp.otpbase.PythonUtil  # noqa: F401
from toontown.toon import ToonDNA

fails = []


def check(label, cond):
    print(('  ok  ' if cond else 'FAIL  ') + label)
    if not cond:
        fails.append(label)


print('--- classic DNA is untouched ---')
d = ToonDNA.ToonDNA()
d.newToon(('dll', 'ls', 'l', 'm'))
classic = d.makeNetString()
check('classic net string is still 15 bytes', len(classic) == 15)
check('classic string validates', ToonDNA.ToonDNA().isValidNetString(classic))

print('\n--- custom glove color round-trips ---')
d.setCustomColor(ToonDNA.CUSTOM_GLOVE, (1.0, 0.0, 0.0))
blob = d.makeNetString()
check('glove blob is 15 + 1 + 3 bytes', len(blob) == 19)
check('glove blob validates', ToonDNA.ToonDNA().isValidNetString(blob))
d2 = ToonDNA.ToonDNA()
d2.makeFromNetString(blob)
g = d2.getGloveColor()
check('glove color survives round-trip', abs(g[0] - 1.0) < 0.01 and g[1] == 0.0 and g[2] == 0.0)
check('body still uses palette', d2.getHeadColor() == ToonDNA.allColorsList[d2.headColor])

print('\n--- black gloves are allowed, black body is not ---')
check('black glove accepted', d2.setCustomColor(ToonDNA.CUSTOM_GLOVE, (0.0, 0.0, 0.0)))
blk = d2.makeNetString()
d3 = ToonDNA.ToonDNA()
d3.makeFromNetString(blk)
check('black glove round-trips as black (not treated as unset)',
      tuple(d3.getGloveColor())[:3] == (0.0, 0.0, 0.0))
check('black glove blob validates', ToonDNA.ToonDNA().isValidNetString(blk))
check('black body rejected', not d3.setCustomColor(ToonDNA.CUSTOM_HEAD, (0.0, 0.0, 0.0)))
check('near-black body rejected', not d3.setCustomColor(ToonDNA.CUSTOM_HEAD, (0.05, 0.05, 0.1)))
check('white body rejected', not d3.setCustomColor(ToonDNA.CUSTOM_HEAD, (1.0, 1.0, 1.0)))
check('near-white body rejected', not d3.setCustomColor(ToonDNA.CUSTOM_HEAD, (0.97, 0.95, 0.99)))

print('\n--- saturated colors must NOT be mistaken for black/white ---')
check('pure blue body allowed (dark but saturated)', d3.setCustomColor(ToonDNA.CUSTOM_HEAD, (0.0, 0.0, 1.0)))
check('pure yellow body allowed (bright but saturated)', d3.setCustomColor(ToonDNA.CUSTOM_ARM, (1.0, 1.0, 0.0)))
check('mid grey body allowed', d3.setCustomColor(ToonDNA.CUSTOM_LEG, (0.5, 0.5, 0.5)))

print('\n--- all four parts custom ---')
d3.setCustomColor(ToonDNA.CUSTOM_GLOVE, (0.2, 0.9, 0.4))
full = d3.makeNetString()
check('all-custom blob is 15 + 1 + 12 bytes', len(full) == 28)
check('all-custom blob validates', ToonDNA.ToonDNA().isValidNetString(full))
d4 = ToonDNA.ToonDNA()
d4.makeFromNetString(full)
for part, name in ((ToonDNA.CUSTOM_HEAD, 'head'), (ToonDNA.CUSTOM_ARM, 'arm'),
                   (ToonDNA.CUSTOM_LEG, 'leg'), (ToonDNA.CUSTOM_GLOVE, 'glove')):
    a = d3.getCustomColor(part)
    b = d4.getCustomColor(part)
    check('%s survives round-trip' % name,
          b is not None and max(abs(a[i] - b[i]) for i in range(3)) < 0.01)

print('\n--- clone / clearing ---')
c = d4.clone()
check('clone keeps custom colors', c.getCustomColor(ToonDNA.CUSTOM_GLOVE) is not None)
c.clearCustomColors()
check('cleared DNA is back to 15 bytes', len(c.makeNetString()) == 15)
check('cleared DNA falls back to palette', c.getGloveColor() == ToonDNA.allColorsList[c.gloveColor])
check('clearing did not leak into the original', d4.getCustomColor(ToonDNA.CUSTOM_GLOVE) is not None)

print('\n--- class default is never mutated ---')
fresh = ToonDNA.ToonDNA()
check('a brand new DNA has no custom colors', not fresh.hasAnyCustomColor())
check('ToonDNA.customColors class default still empty', ToonDNA.ToonDNA.customColors == {})

print('\n--- malformed tails are rejected ---')
check('unknown flag bits rejected', not ToonDNA.ToonDNA().isValidNetString(classic + bytes([0x80, 1, 2, 3])))
check('zero flag byte rejected', not ToonDNA.ToonDNA().isValidNetString(classic + bytes([0])))
check('truncated tail rejected', not ToonDNA.ToonDNA().isValidNetString(classic + bytes([ToonDNA.CUSTOM_GLOVE, 1, 2])))
check('trailing junk rejected', not ToonDNA.ToonDNA().isValidNetString(classic + bytes([ToonDNA.CUSTOM_GLOVE, 1, 2, 3, 99])))
check('illegal (black) body color in tail rejected',
      not ToonDNA.ToonDNA().isValidNetString(classic + bytes([ToonDNA.CUSTOM_HEAD, 0, 0, 0])))

print('\n--- clamping ---')
check('black clamps to legal', ToonDNA.isValidCustomBodyColor(*ToonDNA.clampCustomBodyColor(0.0, 0.0, 0.0)))
check('white clamps to legal', ToonDNA.isValidCustomBodyColor(*ToonDNA.clampCustomBodyColor(1.0, 1.0, 1.0)))
check('dark blue clamps to legal', ToonDNA.isValidCustomBodyColor(*ToonDNA.clampCustomBodyColor(0.0, 0.0, 0.05)))
clamped = ToonDNA.clampCustomBodyColor(0.0, 0.0, 0.05)
check('clamping dark blue preserves hue (blue stays dominant)', clamped[2] > clamped[0] and clamped[2] > clamped[1])

print('\n%s' % ('ALL PASSED' if not fails else 'FAILURES: %s' % fails))
sys.exit(1 if fails else 0)
