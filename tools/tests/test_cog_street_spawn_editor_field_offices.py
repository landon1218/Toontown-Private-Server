import json
import os
import sys
import tempfile
import unittest

TOOLS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if TOOLS_DIR not in sys.path:
    sys.path.insert(0, TOOLS_DIR)

import cog_street_spawn_editor as editor


class FieldOfficeConfigTests(unittest.TestCase):
    def setUp(self):
        self.row = [
            2100,
            3,
            10,
            1,
            4,
            15,
            4,
            (1, 5, 10, 40, 60, 80),
            (25, 25, 25, 25),
            (1, 2, 3),
            [],
        ]
        self.v2 = {
            2100: [
                editor.V2_DEFAULT_CHANCE,
                editor.V2_DEFAULT_MAX,
                editor.V2_DEFAULT_REVIVES,
                editor.V2_DEFAULT_INVASION_CHANCE,
                editor.V2_DEFAULT_BUILDING_BOSS_CHANCE,
                editor.V2_DEFAULT_BUILDING_BOSS_REVIVES,
            ]
        }

    def test_version_two_config_keeps_building_types_separate(self):
        config = editor.make_json_config(
            [self.row],
            {2100: [1, 2]},
            {},
            self.v2,
            {},
        )
        street = config["streets"]["2100"]
        self.assertEqual(config["version"], 2)
        self.assertEqual(street["normal"]["minBuildings"], 1)
        self.assertEqual(street["normal"]["maxBuildings"], 4)
        self.assertEqual(street["fieldOffices"]["minBuildings"], 1)
        self.assertEqual(street["fieldOffices"]["maxBuildings"], 2)

    def test_legacy_config_migrates_neighborhood_field_offices(self):
        legacy = editor.make_json_config([self.row], {}, {}, self.v2, {})
        legacy["version"] = 1
        legacy["streets"]["2100"].pop("fieldOffices")
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "cog_street_spawn_config.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(legacy, handle)
            spawn, field_offices, _exact, _v2, _v2_exact = editor.load_all_tables_from_json(path)
        self.assertEqual(spawn[0][editor.IDX_MIN_BUILDINGS], 1)
        self.assertEqual(spawn[0][editor.IDX_MAX_BUILDINGS], 4)
        self.assertEqual(field_offices[2100], [2, 3])


    def test_explicit_zero_field_office_range_is_preserved(self):
        config = editor.make_json_config(
            [self.row],
            {2100: [0, 0]},
            {},
            self.v2,
            {},
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "cog_street_spawn_config.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(config, handle)
            _spawn, field_offices, _exact, _v2, _v2_exact = editor.load_all_tables_from_json(path)
        self.assertEqual(field_offices[2100], [0, 0])

    def test_hq_zone_defaults_to_zero(self):
        hq_row = list(self.row)
        hq_row[editor.IDX_ZONE] = 11000
        field_offices = editor.normalize_field_office_table({}, [11000])
        self.assertEqual(field_offices[11000], [0, 0])

    def test_save_preserves_unrelated_custom_values(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "cog_street_spawn_config.json")
            current = editor.make_json_config([self.row], {2100: [0, 1]}, {}, self.v2, {})
            current["customRootFlag"] = "keep-me"
            current["streets"]["2100"]["customStreetFlag"] = 99
            current["streets"]["2100"]["normal"]["supportBotChance"] = 7.5
            current["streets"]["2100"]["fieldOffices"]["customFieldOfficeFlag"] = True
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(current, handle)

            editor.save_json_config(
                path,
                [self.row],
                {2100: [2, 3]},
                {},
                self.v2,
                {},
                make_backup=False,
            )
            with open(path, "r", encoding="utf-8") as handle:
                saved = json.load(handle)

        street = saved["streets"]["2100"]
        self.assertEqual(saved["customRootFlag"], "keep-me")
        self.assertEqual(street["customStreetFlag"], 99)
        self.assertEqual(street["normal"]["supportBotChance"], 7.5)
        self.assertTrue(street["fieldOffices"]["customFieldOfficeFlag"])
        self.assertEqual(street["fieldOffices"]["minBuildings"], 2)
        self.assertEqual(street["fieldOffices"]["maxBuildings"], 3)


if __name__ == "__main__":
    unittest.main()
