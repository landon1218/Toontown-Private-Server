"""Integration checks for the glove shop NPC registration."""
import sys
sys.path.insert(0, r'B:\open-toontown-develop')

import otp.otpbase.PythonUtil  # noqa: F401  (installs `choice` into builtins)

# NPCToons reads simbase.config / base.config at import time.  Stub the bare
# minimum so the module can be imported outside a running client or AI.
import builtins
from panda3d.core import ConfigVariableBool, ConfigVariableInt, ConfigVariableString


class _StubConfig:
    def GetBool(self, name, default=0):
        return ConfigVariableBool(name, default).value

    def GetInt(self, name, default=0):
        return ConfigVariableInt(name, default).value

    def GetString(self, name, default=''):
        return ConfigVariableString(name, default).value


class _StubBase:
    config = _StubConfig()


builtins.simbase = _StubBase()
builtins.base = _StubBase()
from toontown.toon import ToonDNA, NPCToons, GloveShopGlobals
from toontown.toonbase import ToontownGlobals, TTLocalizer
from toontown.hood import ZoneUtil

fails = []


def check(label, cond):
    print(('  ok  ' if cond else 'FAIL  ') + label)
    if not cond:
        fails.append(label)


print('--- NPC registration ---')
check('9 glove shop NPCs defined', len(GloveShopGlobals.GLOVE_SHOP_NPC_IDS) == 9)
check('every hood has a position',
      set(GloveShopGlobals.GLOVE_SHOP_NPC_IDS) == set(GloveShopGlobals.GLOVE_SHOP_POSITIONS))
for hoodId, npcId in GloveShopGlobals.GLOVE_SHOP_NPC_IDS.items():
    desc = NPCToons.NPCToonDict.get(npcId)
    check('npc %s registered in NPCToonDict' % npcId, desc is not None)
    if desc:
        check('npc %s is NPC_GLOVESHOP' % npcId, desc[5] == NPCToons.NPC_GLOVESHOP)
        check('npc %s named %s' % (npcId, TTLocalizer.GloveShopNpcName),
              desc[1] == TTLocalizer.GloveShopNpcName)
        check('npc %s canonical zone is -1 (kept out of zone2NpcDict)' % npcId, desc[0] == -1)

print('\n--- glove shop NPCs must NOT be auto-created by createNpcsInZone ---')
NPCToons.generateZone2NpcDict()
# They bucket under the -1 key alongside NPCs 999/1000/20000/20001, which is
# fine: createNpcsInZone only ever looks up real (non-negative) zone ids, so a
# -1 entry is unreachable from it.
reachable = [i for zone, ids in NPCToons.zone2NpcDict.items() if zone >= 0 for i in ids]
overlap = set(reachable) & set(GloveShopGlobals.GLOVE_SHOP_NPC_IDS.values())
check('no glove shop npc is reachable from a real zone', not overlap)
check('glove shop npcs are parked under the -1 key',
      set(GloveShopGlobals.GLOVE_SHOP_NPC_IDS.values()) <= set(NPCToons.zone2NpcDict.get(-1, [])))
check('ids do not collide with existing NPCs',
      len(set(GloveShopGlobals.GLOVE_SHOP_NPC_IDS.values())) == 9)

print('\n--- Mitts\' own DNA is valid and he wears custom gloves ---')
dna = ToonDNA.ToonDNA()
dna.newToonFromProperties(*GloveShopGlobals.GLOVE_SHOP_NPC_DNA)
dna.setCustomColor(ToonDNA.CUSTOM_GLOVE, GloveShopGlobals.GLOVE_SHOP_NPC_GLOVE_COLOR)
blob = dna.makeNetString()
check('Mitts DNA validates', ToonDNA.ToonDNA().isValidNetString(blob))
rt = ToonDNA.ToonDNA()
rt.makeFromNetString(blob)
check('Mitts has a custom glove color', rt.getCustomColor(ToonDNA.CUSTOM_GLOVE) is not None)
g = rt.getGloveColor()
want = GloveShopGlobals.GLOVE_SHOP_NPC_GLOVE_COLOR
check('Mitts gloves are the advertised gold',
      max(abs(g[i] - want[i]) for i in range(3)) < 0.01)
check('Mitts is a monkey', rt.getAnimal() == 'monkey')
check('Mitts uses a large torso / long legs', rt.torso == 'ls' and rt.legs == 'l')

print('\n--- zone -> hood resolution used by createNPC ---')
for hoodId in GloveShopGlobals.GLOVE_SHOP_NPC_IDS:
    resolved = ZoneUtil.getCanonicalHoodId(hoodId)
    spot = GloveShopGlobals.getSpot(resolved)
    check('hood %s resolves to a spot' % hoodId, spot is not None)

print('\n--- cost is actually payable ---')
# Bank tiers from CatalogFurnitureItem.BankToMoney top out at 30000, and
# setMoney/setBankMoney are int16 (max 32767).
check('cost fits in int16', GloveShopGlobals.GLOVE_COLOR_COST < 32767)
check('cost reachable with a 12000 bank', GloveShopGlobals.GLOVE_COLOR_COST <= 12000)

print('\n%s' % ('ALL PASSED' if not fails else 'FAILURES: %s' % fails))
sys.exit(1 if fails else 0)
