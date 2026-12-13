# In This Town: Roblox town builder

`TownBuilder.lua` builds a whole town in Roblox Studio for SOE's "In This Town"
videos: roads, blocks, buildings, props and hidden spawn points. It uses plain
parts only, so it needs no Toolbox assets, plugins or paid services. It is
separate from SOE's GTA clipping code.

## Styles

| Style | What you get |
| --- | --- |
| `suburb` | Houses with driveways and gardens, parks, and a school or church |
| `downtown` | Glass towers, shops with awnings, plazas, street lights, and a city hall or clock tower |
| `farm` | Dirt roads, crop fields, a farmstead with barn and silo, pastures with cows, orchards, and a town centre with a water tower |
| `beach` | Pastel houses and shops with palms, an arcade, then a boardwalk, sand, sea, pier, lifeguard towers and a lighthouse |

Each style makes a different town for every seed: the number of blocks, what
goes on each block, building sizes and colours, and where props and spawns go.

## Run it in Studio

1. Open a place in Roblox Studio. The default Baseplate place is fine.
2. Open `TownBuilder.lua` and change `STYLE` (and `SEED` if you want a town back).
3. In Studio, open **View > Command Bar**, paste the whole file and press Enter.
4. The Output window prints the style, seed and part count. Press Play to walk it.

Running it again replaces the previous town. Keep the printed seed: the same
style and seed always rebuild the same town. To undo a town, delete the
`InThisTown_...` model from Workspace.

Settings at the top of the file:

- `STYLE`: `"suburb"`, `"downtown"`, `"farm"` or `"beach"`.
- `SEED`: a whole number to repeat a town, or `nil` for a new one.
- `CLEAR_OLD_TOWN`: removes towns this script built before (default on).
- `DISABLE_OTHER_SPAWNS`: turns off spawn points already in the place, such as
  the template's, so players start in the town (default on).

The town model carries the attributes `SOETown`, `Style`, `Seed` and `Parts`,
so a recording step can tell which town it is in.

## Tests

`tests/` runs the builder against a small stand-in for the Roblox API (Lua 5.1
through the `lupa` package). It checks that every style builds, that nothing
is placed on a road, that spawns are on roads, and that the same seed gives the
same town. It cannot show how the town looks: that needs Studio.

```
python -m pip install lupa
python -m unittest discover -s roblox/town_builder/tests -v
```
