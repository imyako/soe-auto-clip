"""The Studio script SOE builds for each In This Town video must parse as Lua.

Runs the whole script (TownBuilder, plan, setup and director) through a Lua 5.1
parser, which Luau extends. It can't show the shots: that needs Studio.
"""

import sys
import unittest
from pathlib import Path

try:
    from lupa.lua51 import LuaRuntime
except ImportError:  # pragma: no cover - CI installs lupa
    LuaRuntime = None

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))
from soe_in_this_town import studio  # noqa: E402

PLAN = {"style": "beach", "seed": 7, "slate": 2.0, "shots": [
    {"shot": shot, "time": "night" if i % 2 else "day", "dur": 2.5}
    for i, shot in enumerate(["aerial", "street", "house", "bedroom", "crowd", "closeup"])]}


@unittest.skipIf(LuaRuntime is None, "lupa is not installed")
class SceneScriptTests(unittest.TestCase):
    def parse(self, code):
        result = LuaRuntime(unpack_returned_tuples=True).globals().loadstring(code)
        if isinstance(result, tuple):
            self.fail(result[1])

    def test_whole_scene_script_parses(self):
        self.parse(studio.build_script(PLAN))

    def test_director_parses_on_its_own(self):
        self.parse(studio.DIRECTOR)

    def test_director_has_a_shot_for_every_story_shot(self):
        for shot in ["aerial", "street", "house", "bedroom", "crowd", "closeup"]:
            self.assertIn(f"function SHOT.{shot}()", studio.DIRECTOR)


if __name__ == "__main__":
    unittest.main()
