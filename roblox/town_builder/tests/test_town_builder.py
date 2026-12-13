"""Tests for the Roblox town builder, run against a stand-in Roblox API.

They check the layout (roads, blocks, spawns, seeds), not how it looks in
Studio. Needs the lupa package for a Lua 5.1 runtime, which Luau builds on.
"""

from pathlib import Path
import unittest

try:
    from lupa.lua51 import LuaRuntime
except ImportError:  # pragma: no cover - CI installs lupa
    LuaRuntime = None

HERE = Path(__file__).resolve().parent
BUILDER = HERE.parent / "TownBuilder.lua"
MOCK = HERE / "roblox_mock.lua"
STYLES = ["suburb", "downtown", "farm", "beach"]
EPS = 0.01


def load():
    lua = LuaRuntime(unpack_returned_tuples=True)
    mock = lua.execute(MOCK.read_text(encoding="utf-8"))
    lua.globals().TOWN_BUILDER_TEST = True
    builder = lua.execute(BUILDER.read_text(encoding="utf-8"))
    return lua, mock, builder


def parts_of(mock, model):
    return [dict(p) for p in mock.parts(model).values()]


def overlap_xz(a, b):
    return (
        a["minx"] < b["maxx"] - EPS and b["minx"] < a["maxx"] - EPS
        and a["minz"] < b["maxz"] - EPS and b["minz"] < a["maxz"] - EPS
    )


def signature(parts):
    return [(p["path"], round(p["minx"], 3), round(p["maxy"], 3), round(p["maxz"], 3)) for p in parts]


@unittest.skipIf(LuaRuntime is None, "lupa is not installed")
class TownBuilderTests(unittest.TestCase):
    def setUp(self):
        self.lua, self.mock, self.tb = load()

    def build(self, style, seed):
        self.mock.reset()
        model, count = self.tb.build(style, seed, self.lua.globals().workspace)
        return model, count, parts_of(self.mock, model)

    def test_every_style_builds_a_town(self):
        for style in STYLES:
            for seed in (1, 42, 9001, 123456):
                with self.subTest(style=style, seed=seed):
                    model, count, parts = self.build(style, seed)
                    self.assertEqual(count, len(parts))
                    self.assertGreater(count, 150)
                    self.assertLess(count, 6000)
                    self.assertTrue(all(p["anchored"] for p in parts))
                    self.assertTrue(model.GetAttribute(model, "SOETown"))
                    self.assertEqual(model.GetAttribute(model, "Style"), style)
                    self.assertEqual(model.GetAttribute(model, "Seed"), seed)

    def test_nothing_is_built_on_the_roads(self):
        for style in STYLES:
            for seed in (3, 77, 5150):
                with self.subTest(style=style, seed=seed):
                    _, _, parts = self.build(style, seed)
                    roads = [p for p in parts if p["path"].startswith("/Roads/Road")]
                    blocks = [p for p in parts if p["path"].startswith("/Block_")]
                    self.assertTrue(roads and blocks)
                    for b in blocks:
                        for r in roads:
                            self.assertFalse(overlap_xz(b, r), f"{b['path']} is on a road")

    def test_spawns_sit_on_roads_and_clear_of_buildings(self):
        for style in STYLES:
            with self.subTest(style=style):
                _, _, parts = self.build(style, 8)
                spawns = [p for p in parts if p["class"] == "SpawnLocation"]
                self.assertGreaterEqual(len(spawns), 4)
                blocks = [p for p in parts if p["path"].startswith("/Block_")]
                for s in spawns:
                    self.assertFalse(any(overlap_xz(s, b) for b in blocks))

    def test_same_seed_same_town_new_seed_new_town(self):
        for style in STYLES:
            with self.subTest(style=style):
                a = signature(self.build(style, 2024)[2])
                b = signature(self.build(style, 2024)[2])
                c = signature(self.build(style, 2025)[2])
                self.assertEqual(a, b)
                self.assertNotEqual(a, c)

    def test_beach_has_a_shore(self):
        _, _, parts = self.build("beach", 11)
        names = {p["path"].split("/")[2] for p in parts if p["path"].startswith("/Beach/")}
        self.assertTrue({"Boardwalk", "Sand", "Sea", "Pier", "Lighthouse"} <= names)
        sea = next(p for p in parts if p["path"] == "/Beach/Sea")
        self.assertGreater(sea["miny"], 0)  # above a default Baseplate

    def test_unknown_style_is_refused(self):
        with self.assertRaises(Exception):
            self.tb.build("moon", 1, self.lua.globals().workspace)

    def test_run_replaces_old_towns_and_turns_off_other_spawns(self):
        g = self.lua.globals()
        self.mock.reset()
        old_spawn = self.mock.addSpawn()
        config = self.lua.table_from({
            "STYLE": "farm", "SEED": 5, "CLEAR_OLD_TOWN": True, "DISABLE_OTHER_SPAWNS": True,
        })
        self.tb.run(config)
        self.tb.run(config)
        towns = [c for c in g.workspace.GetChildren(g.workspace).values() if c.GetAttribute(c, "SOETown")]
        self.assertEqual(len(towns), 1)
        self.assertFalse(old_spawn.Enabled)
        spawns = [p for p in parts_of(self.mock, towns[0]) if p["class"] == "SpawnLocation"]
        self.assertTrue(all(p["enabled"] for p in spawns))

    def test_run_without_a_seed_picks_one(self):
        self.mock.reset()
        config = self.lua.table_from({"STYLE": "suburb", "CLEAR_OLD_TOWN": True})
        model = self.tb.run(config)
        seed = model.GetAttribute(model, "Seed")
        self.assertEqual(seed, int(seed))
        self.assertGreaterEqual(seed, 1)


if __name__ == "__main__":
    unittest.main()
