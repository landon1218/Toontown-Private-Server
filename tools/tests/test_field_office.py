"""Regression tests for Cogdominium Field Offices.

Covers the parts that are easy to break from a distance: the per-department
configuration, the wave shapes read out of config/boss_battle_waves.json, the
extended stat bands the level 15 final boss depends on, the pickup art each
department swaps in, and the state machines the battle-then-minigame floor
order walks through.

Run with the game's ppython -- SuitBattleGlobals reaches for `base.config`.
"""
import ast
import os
import sys
import types
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from panda3d.core import CSDefault, loadPrcFileData
from panda3d.toontown import DNAStorage, loadDNAFile

loadPrcFileData('', 'window-type none')
loadPrcFileData('', 'audio-library-name null')
loadPrcFileData('', 'model-path %s' % os.path.join(ROOT, 'resources').replace('\\', '/'))
loadPrcFileData('', 'default-model-extension .bam')

from direct.showbase.ShowBase import ShowBase

ShowBase()

# BossBattleWaveConfig only needs DistributedSuitAI to actually spawn Cogs,
# and importing it drags in the whole AI base (which wants a running server).
# These tests exercise the config side, so stand it in.
sys.modules.setdefault('toontown.suit.DistributedSuitAI',
                       types.ModuleType('toontown.suit.DistributedSuitAI'))

from toontown.battle import SuitBattleGlobals
from toontown.cogdominium import CogdoFieldOfficeGlobals as G
from toontown.cogdominium import CogdoUtil
from toontown.suit import BossBattleWaveConfig as W
from toontown.suit import SuitDNA


def _stringArg(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _isCallTo(node, module, name):
    return (isinstance(node, ast.Call) and
            isinstance(node.func, ast.Attribute) and
            node.func.attr == name and
            isinstance(node.func.value, ast.Name) and
            node.func.value.id == module)


def readStateMachines(relPath):
    """Return {fsmName: {stateName: set(allowed transitions)}} for a module.

    Read out of the source rather than by building the real objects: the place
    and the distributed object both want a live client to construct, and the
    only thing under test here is the wiring.
    """
    with open(os.path.join(ROOT, relPath)) as handle:
        tree = ast.parse(handle.read())
    machines = {}
    for node in ast.walk(tree):
        if not _isCallTo(node, 'ClassicFSM', 'ClassicFSM') or len(node.args) < 2:
            continue
        fsmName = _stringArg(node.args[0])
        stateList = node.args[1]
        if fsmName is None or not isinstance(stateList, ast.List):
            continue
        states = {}
        for element in stateList.elts:
            if not _isCallTo(element, 'State', 'State') or not element.args:
                continue
            stateName = _stringArg(element.args[0])
            if stateName is None:
                continue
            transitions = set()
            if len(element.args) > 3 and isinstance(element.args[3], ast.List):
                for item in element.args[3].elts:
                    name = _stringArg(item)
                    if name is not None:
                        transitions.add(name)
            states[stateName] = transitions
        machines[fsmName] = states
    return machines


def _entriesFor(track, phase, teamSize):
    config = W._loadConfig()
    spec = W._getPhaseSpec(config, G.getWaveKey(track), phase, teamSize)
    if spec is None:
        return None
    bossSpec, _phaseSpec, groupSpec = spec
    entries = []
    for entry in groupSpec['active'] + groupSpec['reserve']:
        suitName = entry.get('suit', 'random')
        level = W._asInt(entry.get('level'), 1, 1,
                         SuitBattleGlobals.COG_BATTLE_MAX_LEVEL)
        if suitName != 'random':
            level = W._clampNamedSuitLevel(suitName, level)
        entries.extend([(suitName, level)] * W._entryCount(entry))
    return bossSpec, entries


class FieldOfficeConfigTests(unittest.TestCase):
    def test_both_departments_are_configured(self):
        self.assertEqual(set(G.FieldOfficeTracks), {'s', 'l'})
        for track in G.FieldOfficeTracks:
            self.assertIn(track, SuitDNA.suitDepts)
            self.assertIn(G.getGameName(track), (G.MAZE_GAME, G.FLYING_GAME))

    def test_each_department_runs_its_own_minigame(self):
        self.assertEqual(G.getGameName('s'), G.MAZE_GAME)
        self.assertEqual(G.getGameName('l'), G.FLYING_GAME)

    def test_unknown_track_falls_back_instead_of_raising(self):
        for bogus in ('c', 'm', 'z', None, 0):
            self.assertEqual(G.getTrack(bogus), G.DefaultTrack)
            self.assertTrue(G.getPenthouseModel(bogus))

    def test_track_accepts_the_networked_int_form(self):
        # setFOType ships ord(track); getTrack has to understand both.
        for track in G.FieldOfficeTracks:
            self.assertEqual(G.getTrack(ord(track)), track)

    def test_each_exterior_is_registered_in_town_storage(self):
        storage = DNAStorage()
        loadDNAFile(storage, b'phase_5/dna/storage_town.dna', CSDefault, 0)
        for track in G.FieldOfficeTracks:
            modelName = G.getConfig(track)['exteriorModel']
            model = storage.findNode(modelName)
            self.assertFalse(model.isEmpty(), modelName)
            self.assertFalse(model.find('**/sign_origin').isEmpty(), modelName)
            self.assertFalse(model.find('**/*_door_origin').isEmpty(), modelName)
            front = model.find('**/*_front/+GeomNode')
            if front.isEmpty():
                front = model.find('**/*_front')
            self.assertFalse(front.isEmpty(), modelName)


class FinalBossTests(unittest.TestCase):
    def test_boss_cogs_reach_the_final_boss_level(self):
        for track in G.FieldOfficeTracks:
            name = G.getBossSuitName(track)
            self.assertGreaterEqual(
                SuitBattleGlobals.getCogMaxActualLevel(name), G.FinalBossLevel,
                '%s cannot reach level %s' % (name, G.FinalBossLevel))

    def test_boss_stats_are_real_at_the_final_level(self):
        for track in G.FieldOfficeTracks:
            name = G.getBossSuitName(track)
            attributes = SuitBattleGlobals.SuitAttributes[name]
            relative = G.FinalBossLevel - attributes['level'] - 1
            vitals = SuitBattleGlobals.getSuitVitals(name, relative)
            self.assertGreater(vitals['hp'], 0)
            self.assertTrue(vitals['attacks'])
            for attack in vitals['attacks']:
                self.assertGreater(attack['hp'], 0,
                                   '%s attack %s does no damage at level %s'
                                   % (name, attack['name'], G.FinalBossLevel))

    def test_every_stat_row_is_the_same_length(self):
        # A short attack row is an IndexError the moment the boss swings.
        for name in list(G.FieldOfficeTracks) and [G.getBossSuitName(t) for t in G.FieldOfficeTracks]:
            attributes = SuitBattleGlobals.SuitAttributes[name]
            width = len(attributes['hp'])
            for key in ('def', 'acc', 'freq'):
                self.assertEqual(len(attributes[key]), width, '%s %s' % (name, key))
            for attackName, damage, accuracy, frequency in attributes['attacks']:
                self.assertEqual(len(damage), width, '%s %s damage' % (name, attackName))
                self.assertEqual(len(accuracy), width, '%s %s accuracy' % (name, attackName))
                self.assertEqual(len(frequency), width, '%s %s frequency' % (name, attackName))

    def test_extended_levels_never_roll_on_their_own(self):
        # The stretched rows exist for the Field Office boss only; nothing
        # random may pick them.
        for track in G.FieldOfficeTracks:
            name = G.getBossSuitName(track)
            attributes = SuitBattleGlobals.SuitAttributes[name]
            stockWidth = 5
            for frequency in attributes['freq'][stockWidth:]:
                self.assertEqual(frequency, 0,
                                 '%s can still roll an extended level' % name)

    def test_random_spawns_cannot_produce_the_boss_at_its_top_level(self):
        # getRandomSuitType only picks the tier-8 Cog above level 11, so the
        # tier-7 Field Office bosses are unreachable there.
        for level in range(12, SuitBattleGlobals.COG_BATTLE_MAX_LEVEL + 1):
            for _ in range(200):
                self.assertEqual(SuitDNA.getRandomSuitType(level),
                                 SuitDNA.suitsPerDept)

    def test_only_the_boss_is_immune_to_being_fired(self):
        for track in G.FieldOfficeTracks:
            name = G.getBossSuitName(track)
            self.assertTrue(G.isFinalBoss(name, G.FinalBossLevel))
            self.assertFalse(G.isFinalBoss(name, G.FinalBossLevel - 1))
        self.assertFalse(G.isFinalBoss('tbc', G.FinalBossLevel))
        self.assertFalse(G.isFinalBoss('le', None))

    def test_support_bot_escort_is_available(self):
        self.assertGreaterEqual(len(SuitDNA.supportBotHeadTypes),
                                G.FinalBossSupportBots)
        for name in SuitDNA.supportBotHeadTypes:
            self.assertIn(name, SuitBattleGlobals.SuitAttributes,
                          '%s has no stat table' % name)


class WaveShapeTests(unittest.TestCase):
    def test_entry_wave_is_five_to_eight_cogs_of_level_eight_to_twelve(self):
        for track in G.FieldOfficeTracks:
            for teamSize in (1, 2, 3, 4):
                result = _entriesFor(track, 1, teamSize)
                self.assertIsNotNone(result, '%s phase 1 / %s toons' % (track, teamSize))
                _bossSpec, entries = result
                self.assertTrue(5 <= len(entries) <= 8,
                                '%s / %s toons: %d cogs' % (track, teamSize, len(entries)))
                for _suitName, level in entries:
                    self.assertTrue(8 <= level <= 12,
                                    '%s / %s toons: level %s' % (track, teamSize, level))

    def test_boss_wave_leans_on_the_department_cog(self):
        bossSuit = {track: G.getBossSuitName(track) for track in G.FieldOfficeTracks}
        for track in G.FieldOfficeTracks:
            for teamSize in (1, 2, 3, 4):
                result = _entriesFor(track, 2, teamSize)
                self.assertIsNotNone(result, '%s phase 2 / %s toons' % (track, teamSize))
                _bossSpec, entries = result
                named = [e for e in entries if e[0] == bossSuit[track]]
                self.assertGreaterEqual(len(entries), 7)
                self.assertGreaterEqual(
                    len(named), len(entries) // 3,
                    '%s / %s toons: only %d of %d are %s'
                    % (track, teamSize, len(named), len(entries), bossSuit[track]))

    def test_waves_use_the_field_office_department(self):
        for track in G.FieldOfficeTracks:
            for phase in (1, 2):
                bossSpec, _entries = _entriesFor(track, phase, 4)
                self.assertEqual(bossSpec.get('dept'), track)

    def test_named_boss_wave_levels_stay_below_the_final_boss(self):
        # The level 15 headliner has to be the hardest thing on the floor.
        for track in G.FieldOfficeTracks:
            for teamSize in (1, 2, 3, 4):
                _bossSpec, entries = _entriesFor(track, 2, teamSize)
                for _suitName, level in entries:
                    self.assertLess(level, G.FinalBossLevel)


class RewardTests(unittest.TestCase):
    def test_all_four_boss_rewards_are_reachable(self):
        seen = {G.rollRewardType() for _ in range(500)}
        self.assertEqual(seen, set(G.RewardTypes))

    def test_reward_types_have_stable_network_indexes(self):
        # The index is what crosses the wire in setFieldOfficeReward.
        for rewardType in G.RewardTypes:
            index = G.RewardTypes.index(rewardType)
            self.assertEqual(G.RewardTypes[index], rewardType)
            self.assertLess(index, 256)

    def test_summon_reward_stays_a_single_cog(self):
        self.assertEqual(G.SummonRewardType, 'single')

    def test_jellybean_rate_matches_the_design(self):
        self.assertEqual(G.JellybeansPerJoke, 5)

    def test_unfireable_cost_is_out_of_reach(self):
        self.assertGreater(G.UnfireableCost, 1000)


class PickupArtTests(unittest.TestCase):
    def test_each_department_loads_its_own_pickup(self):
        self.assertNotEqual(G.getPickupModel('s'), G.getPickupModel('l'))
        for track in G.FieldOfficeTracks:
            G.setActiveTrack(track)
            model = CogdoUtil.loadGatherableModel(G.getPickupModel(track))
            self.assertIsNotNone(model)
            self.assertFalse(model.isEmpty(), G.getPickupModel(track))
            # The memo's mesh is the returned node itself; the joke's hangs
            # underneath it.  Either way it has to carry real geometry.
            hasGeometry = (model.node().isGeomNode() or
                           model.findAllMatches('**/+GeomNode').getNumPaths())
            self.assertTrue(hasGeometry,
                            '%s has no geometry' % G.getPickupModel(track))
            self.assertFalse(model.getTightBounds() is None,
                             '%s has empty bounds' % G.getPickupModel(track))

    def test_each_department_loads_its_own_pickup_card(self):
        for track in G.FieldOfficeTracks:
            card = CogdoUtil.loadModel(G.getPickupCardModel(track),
                                       game='shared', group='gui')
            self.assertIsNotNone(card)
            self.assertFalse(card.isEmpty(), G.getPickupCardModel(track))

    def test_interior_art_loads_for_both_departments(self):
        for track in G.FieldOfficeTracks:
            for path in (G.getPenthouseModel(track), G.getPaintingModel(track)):
                model = loader.loadModel(path, okMissing=True)
                self.assertIsNotNone(model, path)
                self.assertFalse(model.isEmpty(), path)

    def test_boss_floor_penthouse_has_the_nodes_the_outro_needs(self):
        for track in G.FieldOfficeTracks:
            model = loader.loadModel(G.getPenthouseModel(track), okMissing=True)
            for node in ('**/cage', '**/cage_door', '**/elevatorIN_node',
                         '**/elevatorOUT_node', '**/loc_painting1'):
                self.assertFalse(model.find(node).isEmpty(),
                                 '%s is missing %s' % (G.getPenthouseModel(track), node))

    def test_exterior_sign_can_be_decalled_for_both_departments(self):
        # DistributedBuilding.setupCogdo reparents the sign onto the front wall
        # geometry.  The two exteriors nest that geometry differently -- Sellbot
        # wraps it in a ModelNode, Lawbot's *_front node is the GeomNode -- and
        # resolving only one shape handed wrtReparentTo an empty NodePath, which
        # asserted inside Panda and disconnected the client.
        from toontown.building.DistributedBuilding import DistributedBuilding
        for track in G.FieldOfficeTracks:
            path = ('phase_5/models/cogdominium/%s'
                    % G.FieldOffices[track]['exteriorModel'])
            model = loader.loadModel(path, okMissing=True)
            self.assertIsNotNone(model, path)
            self.assertFalse(model.isEmpty(), path)
            frontNP = DistributedBuilding.findCogdoSignFront(None, model)
            self.assertFalse(frontNP.isEmpty(),
                             '%s has no sign front geometry' % path)
            self.assertTrue(frontNP.node().isGeomNode(),
                            '%s front is %s, not a GeomNode'
                            % (path, frontNP.node().getClassType().getName()))
            self.assertFalse(model.find('**/sign_origin;+s').isEmpty(), path)
            self.assertFalse(model.find('**/*_door_origin').isEmpty(), path)

    def test_active_track_resets_cleanly(self):
        G.setActiveTrack('l')
        self.assertEqual(G.getActiveTrack(), 'l')
        G.setActiveTrack('nonsense')
        self.assertEqual(G.getActiveTrack(), G.DefaultTrack)


class FloorFlowTests(unittest.TestCase):
    """Pin the state machines a Field Office floor walks through.

    A Field Office floor runs elevator -> Cog wave -> minigame, where vanilla
    cogdos ran elevator -> minigame and only fought on the boss floor.  Every
    transition below is one the floor order actually asks for, and a missing
    one does not fail quietly: ClassicFSM logs a warning and carries on, so the
    next update to arrive lands on a state that was never entered.  That is how
    'TownBattle has no attribute creditMultiplier' happened.
    """

    @classmethod
    def setUpClass(cls):
        cls.place = readStateMachines(
            'toontown/cogdominium/CogdoInterior.py')['CogdoInterior']
        cls.interior = readStateMachines(
            'toontown/cogdominium/DistributedCogdoInterior.py')['DistributedCogdoInterior']
        cls.interiorAI = readStateMachines(
            'toontown/cogdominium/DistributedCogdoInteriorAI.py')['DistributedCogdoInteriorAI']

    def assertFlow(self, machine, label, flow):
        for fromState, toState in flow:
            self.assertIn(fromState, machine, '%s has no %s state' % (label, fromState))
            self.assertIn(toState, machine, '%s has no %s state' % (label, toState))
            self.assertIn(toState, machine[fromState],
                          '%s cannot go from %s to %s' % (label, fromState, toState))

    def test_place_reaches_the_first_battle_off_the_elevator(self):
        # The regression: a floor's Cog wave starts while the place is still in
        # 'entrance', so TownBattle.enter() never ran and the first
        # WaitForInput update killed the client.
        self.assertFlow(self.place, 'CogdoInterior place', [
            ('entrance', 'battle'),
            ('battle', 'Game'),
            ('battle', 'walk'),
            ('battle', 'died'),
            ('Game', 'walk'),
            ('Game', 'died'),
            ('walk', 'Game'),
            ('walk', 'battle'),
            ('walk', 'stopped'),
            ('stopped', 'walk')])

    def test_interior_walks_a_whole_minigame_floor(self):
        self.assertFlow(self.interior, 'DistributedCogdoInterior', [
            ('WaitForAllToonsInside', 'Elevator'),
            ('Elevator', 'Battle'),
            ('Battle', 'ReservesJoining'),
            ('ReservesJoining', 'Battle'),
            ('Battle', 'Game'),
            ('Game', 'Resting'),
            ('Game', 'Failed'),
            ('Resting', 'Elevator')])

    def test_interior_walks_the_boss_floor(self):
        self.assertFlow(self.interior, 'DistributedCogdoInterior', [
            ('Elevator', 'BattleIntro'),
            ('BattleIntro', 'Battle'),
            ('Battle', 'ReservesJoining'),
            ('Battle', 'Reward')])

    def test_ai_walks_the_same_floors(self):
        self.assertFlow(self.interiorAI, 'DistributedCogdoInteriorAI', [
            ('WaitForAllToonsInside', 'Elevator'),
            ('Elevator', 'Battle'),
            ('Elevator', 'BattleIntro'),
            ('BattleIntro', 'Battle'),
            ('Battle', 'ReservesJoining'),
            ('ReservesJoining', 'Battle'),
            ('Battle', 'BattleDone'),
            ('BattleDone', 'Game'),
            ('BattleDone', 'Reward'),
            ('Game', 'Resting'),
            ('Game', 'Failed'),
            ('Resting', 'Elevator')])

    def test_every_state_the_ai_broadcasts_exists_on_the_client(self):
        # b_setState/d_setState ship the AI's state name straight to the client
        # FSM, so any state the AI can broadcast needs a client counterpart.
        # BattleDone is the one AI-only state -- it is only ever reached with
        # fsm.request, never broadcast.
        broadcast = set(self.interiorAI) - {'BattleDone'}
        missing = broadcast - set(self.interior)
        self.assertEqual(missing, set(),
                         'client interior is missing %s' % sorted(missing))

    def test_place_states_the_interior_asks_for_all_exist(self):
        # DistributedCogdoInterior drives the place directly by name.
        for state in ('stopped', 'walk', 'Game', 'battle'):
            self.assertIn(state, self.place)


if __name__ == '__main__':
    unittest.main(verbosity=2)
