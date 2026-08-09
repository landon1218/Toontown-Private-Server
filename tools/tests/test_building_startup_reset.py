import importlib.util
import os
import sys
import types
import unittest


ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
MODULE_PATH = os.path.join(ROOT, "toontown", "building", "DistributedBuildingMgrAI.py")


class FakeConfig:
    """Stands in for simbase.config.

    ``reset=None`` means the config variable is unset, so the caller's own
    default decides -- that is what exercises the built-in behaviour.
    """

    def __init__(self, reset=None):
        self.reset = reset

    def GetBool(self, name, default):
        if name == "reset-buildings-on-startup" and self.reset is not None:
            return self.reset
        return default


class FakeBuilding:
    FieldOfficeNumFloors = 1

    def __init__(self, air, block, branch_id, trophy_mgr):
        self.air = air
        self.block = block
        self.zoneId = branch_id
        self.state = None

    def generateWithRequired(self, zone_id):
        pass

    def updateSavedBy(self, saved_by):
        self.savedBy = saved_by

    def setState(self, state):
        self.state = state


def install_stub(name, **attributes):
    module = types.ModuleType(name)
    for key, value in attributes.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def load_building_manager_module(config):
    class FakeNotify:
        def warning(self, message):
            pass

    class FakeDirectNotify:
        def newCategory(self, name):
            return FakeNotify()

    class FakeTask:
        done = "done"

    simbase = types.SimpleNamespace(
        config=config,
        air=types.SimpleNamespace(wantCogdominiums=True),
        wantPets=False,
        wantKarts=False,
    )

    install_stub("direct")
    install_stub("direct.task")
    install_stub("direct.task.Task", Task=FakeTask)
    install_stub("direct.directnotify")
    install_stub(
        "direct.directnotify.DirectNotifyGlobal",
        directNotify=FakeDirectNotify(),
    )
    install_stub("otp")
    install_stub("otp.ai")
    ai_globals = install_stub("otp.ai.AIBaseGlobal", simbase=simbase)
    ai_globals.__all__ = ["simbase"]

    install_stub("toontown")
    building_package = install_stub("toontown.building")
    building_package.__path__ = []
    install_stub(
        "toontown.building.DistributedBuildingAI",
        DistributedBuildingAI=FakeBuilding,
    )
    install_stub("toontown.building.HQBuildingAI", HQBuildingAI=type("HQ", (), {}))
    install_stub("toontown.building.GagshopBuildingAI", GagshopBuildingAI=object)
    install_stub("toontown.building.PetshopBuildingAI", PetshopBuildingAI=object)
    install_stub("toontown.building.KartShopBuildingAI", KartShopBuildingAI=object)
    install_stub(
        "toontown.building.DistributedAnimBuildingAI",
        DistributedAnimBuildingAI=FakeBuilding,
    )
    install_stub("toontown.hood")
    install_stub(
        "toontown.hood.ZoneUtil",
        getCanonicalZoneId=lambda zone_id: zone_id,
        isWelcomeValley=lambda zone_id: False,
    )

    module_name = "toontown.building.DistributedBuildingMgrAI"
    spec = importlib.util.spec_from_file_location(module_name, MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class BuildingPersistenceTests(unittest.TestCase):
    """Saved Cog Buildings and Field Offices must survive a restart.

    They must also survive a lazy district putting an empty hood to sleep and
    waking it again, which runs this exact load path.
    """

    def setUp(self):
        self.config = FakeConfig()
        module = load_building_manager_module(self.config)
        self.manager = object.__new__(module.DistributedBuildingMgrAI)
        self.manager.air = types.SimpleNamespace(wantCogdominiums=True)
        self.manager.branchID = 2100
        self.manager.trophyMgr = None
        self.manager._DistributedBuildingMgrAI__buildings = {}

    @staticmethod
    def saved_building(state, numFloors=1):
        return {
            "state": state,
            "track": "s",
            "difficulty": 3,
            "numFloors": numFloors,
            "savedBy": [],
            "becameSuitTime": 123,
        }

    def test_cog_building_is_restored_by_default(self):
        building = self.manager.newBuilding(1, self.saved_building("suit"))
        self.assertEqual(building.state, "suit")

    def test_support_bot_building_track_is_restored(self):
        saved = self.saved_building("suit")
        saved["track"] = "u"
        building = self.manager.newBuilding(13, saved)
        self.assertEqual(building.state, "suit")
        self.assertEqual(building.track, "u")

    def test_cogdo_is_restored_by_default(self):
        building = self.manager.newBuilding(2, self.saved_building("cogdo"))
        self.assertEqual(building.state, "cogdo")

    def test_animated_cog_building_is_restored(self):
        building = self.manager.newAnimBuilding(3, self.saved_building("suit"))
        self.assertEqual(building.state, "suit")

    def test_animated_building_restores_cogdos_too(self):
        # Animated buildings take Cogdo takeovers like any other block; the
        # restore path used to turn them back into Toon shops.
        building = self.manager.newAnimBuilding(4, self.saved_building("cogdo"))
        self.assertEqual(building.state, "cogdo")

    def test_toon_building_stays_toon(self):
        building = self.manager.newBuilding(5, self.saved_building("toon"))
        self.assertEqual(building.state, "toon")

    def test_block_with_no_saved_record_is_toon(self):
        building = self.manager.newBuilding(6, None)
        self.assertEqual(building.state, "toon")

    def test_transitional_states_resolve_to_their_committed_side(self):
        # save() dumps the whole branch whenever any one building finishes a
        # transition, so mid-transition records really do reach disk.
        for state in ("becomingSuit", "clearOutToonInterior"):
            self.assertEqual(self.manager.restoredState(state), "suit", state)
        for state in ("becomingCogdo", "becomingCogdoFromCogdo",
                      "clearOutToonInteriorForCogdo"):
            self.assertEqual(self.manager.restoredState(state), "cogdo", state)
        # Every path out of these ends at 'toon' -- the Toons had already won.
        for state in ("becomingToon", "becomingToonFromCogdo",
                      "waitForVictors", "waitForVictorsFromCogdo"):
            self.assertEqual(self.manager.restoredState(state), "toon", state)
        # Junk, 'off', and a missing key never resurrect a building.
        for state in ("off", "", None, "nonsense"):
            self.assertEqual(self.manager.restoredState(state), "toon", state)

    def test_becoming_suit_comes_back_as_a_cog_building(self):
        building = self.manager.newBuilding(7, self.saved_building("becomingSuit"))
        self.assertEqual(building.state, "suit")

    def test_num_floors_is_clamped_on_both_builders(self):
        suit = self.manager.newBuilding(8, self.saved_building("suit", numFloors=9))
        anim = self.manager.newAnimBuilding(9, self.saved_building("suit", numFloors=0))
        self.assertEqual(suit.numFloors, 5)
        self.assertEqual(anim.numFloors, 1)

    def test_cogdo_falls_back_to_toon_when_cogdos_are_off(self):
        self.manager.air.wantCogdominiums = False
        building = self.manager.newBuilding(10, self.saved_building("cogdo"))
        self.assertEqual(building.state, "toon")

    def test_option_can_restore_the_wipe_on_startup_behavior(self):
        self.config.reset = True
        suit = self.manager.newBuilding(11, self.saved_building("suit"))
        cogdo = self.manager.newBuilding(12, self.saved_building("cogdo"))
        anim = self.manager.newAnimBuilding(13, self.saved_building("suit"))
        self.assertEqual(suit.state, "toon")
        self.assertEqual(cogdo.state, "toon")
        self.assertEqual(anim.state, "toon")


if __name__ == "__main__":
    unittest.main()
