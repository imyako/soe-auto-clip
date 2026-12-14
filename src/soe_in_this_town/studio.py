"""The one Roblox Studio script SOE hands the creator for each video.

Pasted into Studio's Command Bar it builds the town (with the merged
TownBuilder), a bedroom set, the narrator and townspeople, and a LocalScript
"director". When the creator presses Play, the director shows a magenta slate,
then plays every shot for exactly as long as its narration line. SOE records
the screen and uses the slate to find the game view and the first frame.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from soe_paths import SOURCE_ROOT

TOWN_BUILDER = SOURCE_ROOT / "roblox" / "town_builder" / "TownBuilder.lua"
SLATE_SECONDS = 2.0
SLATE_RGB = (255, 0, 255)


def long_string(text: str) -> str:
    """Wrap text in a Lua long bracket that the text cannot close early."""
    level = 1
    while ("]" + "=" * level + "]") in text:
        level += 1
    eq = "=" * level
    return f"[{eq}[\n{text}]{eq}]"


SETUP = r'''
local HttpService = game:GetService("HttpService")
local Players = game:GetService("Players")
local StarterPlayer = game:GetService("StarterPlayer")
local PLAN = HttpService:JSONDecode(PLAN_JSON)

local town = TB.run({ STYLE = PLAN.style, SEED = PLAN.seed, CLEAR_OLD_TOWN = true, DISABLE_OTHER_SPAWNS = true })
workspace.StreamingEnabled = false -- the director needs the whole town on the client
Players.CharacterAutoLoads = false -- no player avatar walks into the shots

local oldCast = workspace:FindFirstChild("SOE_InThisTown_Cast")
if oldCast then
	oldCast:Destroy()
end
local cast = Instance.new("Folder")
cast.Name = "SOE_InThisTown_Cast"
local rng = Random.new(PLAN.seed)
local function pick(list)
	return list[rng:NextInteger(1, #list)]
end
local function rgb(r, g, b)
	return Color3.fromRGB(r, g, b)
end

local function block(parent, name, size, cf, color, material)
	local p = Instance.new("Part")
	p.Name = name
	p.Size = size
	p.CFrame = cf
	p.Color = color
	p.Material = material or Enum.Material.SmoothPlastic
	p.Anchored = true
	p.CanCollide = false
	p.TopSurface = Enum.SurfaceType.Smooth
	p.BottomSurface = Enum.SurfaceType.Smooth
	p.Parent = parent
	return p
end

-- A bedroom set floating far above the town, so it never shows in street shots.
local O = Vector3.new(0, 700, 0)
local set = Instance.new("Model")
set.Name = "Bedroom"
local function at(x, y, z)
	return CFrame.new(O + Vector3.new(x, y, z))
end
local wall = pick({ rgb(170, 190, 215), rgb(205, 190, 220), rgb(200, 220, 190), rgb(230, 215, 185) })
block(set, "Floor", Vector3.new(24, 1, 20), at(0, -0.5, 0), rgb(150, 110, 75), Enum.Material.WoodPlanks)
block(set, "Ceiling", Vector3.new(26, 1, 22), at(0, 12.5, 0), rgb(240, 240, 236))
block(set, "Wall", Vector3.new(24, 12, 1), at(0, 6, -10.5), wall)
block(set, "Wall", Vector3.new(24, 12, 1), at(0, 6, 10.5), wall)
block(set, "Wall", Vector3.new(1, 12, 22), at(-12.5, 6, 0), wall)
block(set, "Wall", Vector3.new(1, 12, 22), at(12.5, 6, 0), wall)
block(set, "Window", Vector3.new(6, 4, 0.2), at(4, 7, -9.9), rgb(170, 215, 245), Enum.Material.Neon)
block(set, "Door", Vector3.new(4, 8, 0.3), at(9, 4, -9.85), rgb(92, 62, 40), Enum.Material.Wood)
block(set, "BedFrame", Vector3.new(7, 1.5, 10), at(-6, 0.75, -4.5), rgb(105, 74, 46), Enum.Material.Wood)
block(set, "Headboard", Vector3.new(7, 4, 0.6), at(-6, 2, -9.7), rgb(105, 74, 46), Enum.Material.Wood)
block(set, "Mattress", Vector3.new(6.6, 1, 9.6), at(-6, 2, -4.5), rgb(245, 245, 245), Enum.Material.Fabric)
block(set, "Pillow", Vector3.new(4, 0.8, 2), at(-6, 2.8, -8), rgb(250, 250, 250), Enum.Material.Fabric)
block(set, "Blanket", Vector3.new(6.8, 0.4, 6), at(-6, 2.6, -2.5), pick({ rgb(170, 60, 60), rgb(60, 90, 160), rgb(80, 140, 90) }), Enum.Material.Fabric)
block(set, "Nightstand", Vector3.new(2.5, 2.5, 2.5), at(-1, 1.25, -8.5), rgb(120, 85, 55), Enum.Material.Wood)
block(set, "LampBase", Vector3.new(0.6, 1.4, 0.6), at(-1, 3.2, -8.5), rgb(60, 60, 60), Enum.Material.Metal)
local shade = block(set, "LampShade", Vector3.new(1.8, 1.2, 1.8), at(-1, 4.5, -8.5), rgb(255, 225, 170), Enum.Material.Neon)
local lampLight = Instance.new("PointLight")
lampLight.Color = rgb(255, 210, 150)
lampLight.Brightness = 1.6
lampLight.Range = 14
lampLight.Parent = shade
block(set, "Rug", Vector3.new(8, 0.1, 6), at(3, 0.05, 1), pick({ rgb(180, 70, 70), rgb(70, 90, 150), rgb(200, 170, 90) }), Enum.Material.Fabric)
local ceilingLamp = block(set, "CeilingLamp", Vector3.new(2, 0.4, 2), at(0, 11.8, 0), rgb(255, 250, 235), Enum.Material.Neon)
local roomLight = Instance.new("PointLight")
roomLight.Brightness = 1
roomLight.Range = 32
roomLight.Parent = ceilingLamp
set:SetAttribute("Stand", O + Vector3.new(1, 0, -3))
set:SetAttribute("Cam", O + Vector3.new(7, 6, 8))
set.Parent = cast

-- The narrator and five townspeople: Roblox avatars, or classic block figures if
-- Studio can't make avatars here. The director moves them for each shot.
local SKIN = { rgb(255, 204, 153), rgb(234, 184, 146), rgb(204, 142, 105), rgb(124, 92, 70), rgb(86, 66, 54), rgb(245, 205, 48) }
local SHIRT = { rgb(196, 40, 28), rgb(13, 105, 172), rgb(40, 127, 71), rgb(245, 205, 48), rgb(27, 42, 53), rgb(255, 255, 255), rgb(107, 50, 124) }
local PANTS = { rgb(27, 42, 53), rgb(13, 105, 172), rgb(99, 95, 98), rgb(105, 64, 40), rgb(17, 17, 17) }

local function classic(skin, shirt, pants)
	local m = Instance.new("Model")
	local torso = block(m, "Torso", Vector3.new(2, 2, 1), CFrame.new(0, 3, 0), shirt)
	local head = block(m, "Head", Vector3.new(2, 1, 1), CFrame.new(0, 4.5, 0), skin)
	local mesh = Instance.new("SpecialMesh")
	mesh.MeshType = Enum.MeshType.Head
	mesh.Scale = Vector3.new(1.25, 1.25, 1.25)
	mesh.Parent = head
	local face = Instance.new("Decal")
	face.Texture = "rbxasset://textures/face.png"
	face.Face = Enum.NormalId.Front
	face.Parent = head
	block(m, "Left Arm", Vector3.new(1, 2, 1), CFrame.new(-1.5, 3, 0), skin)
	block(m, "Right Arm", Vector3.new(1, 2, 1), CFrame.new(1.5, 3, 0), skin)
	block(m, "Left Leg", Vector3.new(1, 2, 1), CFrame.new(-0.5, 1, 0), pants)
	block(m, "Right Leg", Vector3.new(1, 2, 1), CFrame.new(0.5, 1, 0), pants)
	m.PrimaryPart = torso
	return m
end

local function actor(name)
	local skin, shirt, pants = pick(SKIN), pick(SHIRT), pick(PANTS)
	local model
	local ok = pcall(function()
		local d = Instance.new("HumanoidDescription")
		d.HeadColor = skin
		d.TorsoColor = shirt
		d.LeftArmColor = skin
		d.RightArmColor = skin
		d.LeftLegColor = pants
		d.RightLegColor = pants
		model = Players:CreateHumanoidModelFromDescription(d, Enum.HumanoidRigType.R15)
	end)
	if not ok or not model then
		model = classic(skin, shirt, pants)
	end
	model.Name = name
	for _, d in ipairs(model:GetDescendants()) do
		if d:IsA("BasePart") then
			d.Anchored = true
			d.CanCollide = false
		end
	end
	local humanoid = model:FindFirstChildOfClass("Humanoid")
	if humanoid then
		humanoid.DisplayDistanceType = Enum.HumanoidDisplayDistanceType.None
		humanoid.DisplayName = " "
	end
	model:PivotTo(CFrame.new(0, 1500, 0))
	model.Parent = cast
	return model
end
actor("Narrator")
for i = 1, 5 do
	actor("Extra" .. i)
end
cast.Parent = workspace

local scripts = StarterPlayer:FindFirstChildOfClass("StarterPlayerScripts")
if not scripts then
	scripts = Instance.new("StarterPlayerScripts")
	scripts.Parent = StarterPlayer
end
local oldDirector = scripts:FindFirstChild("SOE_Director")
if oldDirector then
	oldDirector:Destroy()
end
local director = Instance.new("LocalScript")
director.Name = "SOE_Director"
director.Source = DIRECTOR_SOURCE
director:SetAttribute("Plan", PLAN_JSON)
director.Parent = scripts
print(("SOE: %s town (seed %d) and %d shots are ready. Go back to SOE and press Record, then press Play here."):format(
	PLAN.style, PLAN.seed, #PLAN.shots
))
'''

DIRECTOR = r'''--!nocheck
-- SOE "In This Town" director. SOE made this for one video: press Play and it
-- shows a magenta slate, then plays every shot for as long as its narration line.
local Players = game:GetService("Players")
local RunService = game:GetService("RunService")
local Lighting = game:GetService("Lighting")
local StarterGui = game:GetService("StarterGui")
local HttpService = game:GetService("HttpService")

local plan = HttpService:JSONDecode(script:GetAttribute("Plan"))
local player = Players.LocalPlayer
local camera = workspace.CurrentCamera

local gui = Instance.new("ScreenGui")
gui.Name = "SOE_Slate"
gui.IgnoreGuiInset = true
gui.ResetOnSpawn = false
gui.DisplayOrder = 1000
pcall(function()
	gui.ScreenInsets = Enum.ScreenInsets.None
end)
local cover = Instance.new("Frame")
cover.Size = UDim2.fromScale(1, 1)
cover.BorderSizePixel = 0
cover.BackgroundColor3 = Color3.fromRGB(SLATE_R, SLATE_G, SLATE_B)
cover.Parent = gui
gui.Parent = player:WaitForChild("PlayerGui")

for _ = 1, 40 do
	local ok = pcall(function()
		StarterGui:SetCoreGuiEnabled(Enum.CoreGuiType.All, false)
	end)
	pcall(function()
		StarterGui:SetCore("TopbarEnabled", false)
	end)
	if ok then
		break
	end
	task.wait(0.1)
end

local cast = workspace:WaitForChild("SOE_InThisTown_Cast", 30)
local town
for _, child in ipairs(workspace:GetChildren()) do
	if child:GetAttribute("SOETown") == true then
		town = child
	end
end
local narrator = cast:WaitForChild("Narrator")
local extras = {}
for i = 1, 5 do
	extras[i] = cast:WaitForChild("Extra" .. i)
end
local set = cast:WaitForChild("Bedroom")

local skip = { cast }
local spawns, houses, others = {}, {}, {}
local center, size = Vector3.new(0, 10, 0), Vector3.new(300, 20, 300)
if town then
	local folder = town:FindFirstChild("Spawns")
	if folder then
		table.insert(skip, folder)
		for _, s in ipairs(folder:GetChildren()) do
			table.insert(spawns, s.Position)
		end
	end
	for _, d in ipairs(town:GetDescendants()) do
		if d:IsA("Model") and d:FindFirstChild("Door") and d:FindFirstChild("Walls") then
			table.insert(d.Name == "House" and houses or others, d)
		end
	end
	local cf, sz = town:GetBoundingBox()
	center, size = cf.Position, sz
end
if #houses == 0 then
	houses = others
end
if #spawns == 0 then
	spawns = { center }
end

local params = RaycastParams.new()
params.FilterType = Enum.RaycastFilterType.Exclude
params.FilterDescendantsInstances = skip
local function ground(pos)
	local hit = workspace:Raycast(pos + Vector3.new(0, 6, 0), Vector3.new(0, -60, 0), params)
	if hit then
		return Vector3.new(pos.X, hit.Position.Y, pos.Z)
	end
	return pos
end

local rng = Random.new(plan.seed or 1)
local function pickFrom(list)
	return list[rng:NextInteger(1, #list)]
end
local function flat(v)
	v = Vector3.new(v.X, 0, v.Z)
	if v.Magnitude < 0.01 then
		return Vector3.new(0, 0, 1)
	end
	return v.Unit
end
local function randomDir()
	return flat(Vector3.new(rng:NextNumber(-1, 1), 0, rng:NextNumber(-1, 1)))
end

local lift = {}
local function standHeight(model)
	local cf, sz = model:GetBoundingBox()
	return model:GetPivot().Position.Y - (cf.Position.Y - sz.Y / 2)
end
for _, m in ipairs({ narrator, unpack(extras) }) do
	lift[m] = standHeight(m)
end
local function place(model, spot, facing)
	local pos = spot + Vector3.new(0, lift[model], 0)
	model:PivotTo(CFrame.lookAt(pos, pos + flat(facing)))
end
local function park(model)
	model:PivotTo(CFrame.new(0, 1500, 0))
end
local function alone()
	for _, e in ipairs(extras) do
		park(e)
	end
end

local last -- where the narrator last stood, so a closeup stays in the same place
local SHOT = {}
function SHOT.aerial()
	alone()
	park(narrator)
	local r = math.max(size.X, size.Z) * 0.55
	local h = math.max(90, r * 0.6)
	local a = rng:NextNumber(0, math.pi * 2)
	local function orbit(angle)
		return CFrame.lookAt(center + Vector3.new(math.cos(angle) * r, h, math.sin(angle) * r), center)
	end
	return orbit(a), orbit(a + 0.25)
end
function SHOT.street()
	alone()
	local p, dir = ground(pickFrom(spawns)), randomDir()
	place(narrator, p, dir)
	last = { p, dir }
	local eye = p + Vector3.new(0, 4.5, 0)
	local side = dir:Cross(Vector3.new(0, 1, 0))
	return CFrame.lookAt(eye + dir * 16 + side * 3 + Vector3.new(0, 1.5, 0), eye),
		CFrame.lookAt(eye + dir * 11 + side * 2 + Vector3.new(0, 1, 0), eye)
end
function SHOT.house()
	if #houses == 0 then
		return SHOT.street()
	end
	alone()
	local h = pickFrom(houses)
	local out = flat(h.Door.Position - h.Walls.Position)
	local p = ground(h.Door.Position + out * 9)
	place(narrator, p, out)
	last = { p, out }
	local eye = p + Vector3.new(0, 4.5, 0)
	local side = out:Cross(Vector3.new(0, 1, 0))
	local aim = eye + Vector3.new(0, 1.5, 0)
	return CFrame.lookAt(eye + out * 20 + side * 5 + Vector3.new(0, 3, 0), aim),
		CFrame.lookAt(eye + out * 14 + side * 3 + Vector3.new(0, 2, 0), aim)
end
function SHOT.bedroom()
	alone()
	local stand, cam = set:GetAttribute("Stand"), set:GetAttribute("Cam")
	local facing = flat(cam - stand)
	place(narrator, stand, facing)
	last = { stand, facing }
	local eye = stand + Vector3.new(0, 4.3, 0)
	return CFrame.lookAt(cam, eye), CFrame.lookAt(cam:Lerp(eye, 0.25), eye)
end
function SHOT.crowd()
	local p, dir = ground(pickFrom(spawns)), randomDir()
	place(narrator, p, dir)
	last = { p, dir }
	local side = dir:Cross(Vector3.new(0, 1, 0))
	for i, e in ipairs(extras) do
		local spot = ground(p + side * ((i - 3) * 3.2) - dir * (3 + (i % 2) * 2.5))
		place(e, spot, dir + side * rng:NextNumber(-0.3, 0.3))
	end
	local eye = p + Vector3.new(0, 4.5, 0)
	return CFrame.lookAt(eye + dir * 24 + Vector3.new(0, 4, 0), eye - dir * 2),
		CFrame.lookAt(eye + dir * 18 + Vector3.new(0, 3, 0), eye - dir * 2)
end
function SHOT.closeup()
	alone()
	local p, dir
	if last then
		p, dir = last[1], last[2]
	else
		p, dir = ground(pickFrom(spawns)), randomDir()
	end
	place(narrator, p, dir)
	local head = narrator:FindFirstChild("Head")
	local face = head and head.Position or (p + Vector3.new(0, 4.5, 0))
	return CFrame.lookAt(face + dir * 5 + Vector3.new(0, 0.3, 0), face),
		CFrame.lookAt(face + dir * 3.4 + Vector3.new(0, 0.2, 0), face)
end

local function setTime(t)
	local night = t == "night"
	Lighting.ClockTime = night and 0.5 or 14
	Lighting.Brightness = night and 1.2 or 2.2
	Lighting.Ambient = night and Color3.fromRGB(70, 75, 100) or Color3.fromRGB(110, 110, 110)
	Lighting.OutdoorAmbient = night and Color3.fromRGB(80, 85, 115) or Color3.fromRGB(128, 128, 128)
	local lamp = set:FindFirstChild("CeilingLamp")
	local light = lamp and lamp:FindFirstChildOfClass("PointLight")
	if light then
		light.Enabled = not night
	end
	local window = set:FindFirstChild("Window")
	if window then
		window.Color = night and Color3.fromRGB(25, 30, 60) or Color3.fromRGB(170, 215, 245)
	end
end

local function ease(a)
	a = math.clamp(a, 0, 1)
	return a * a * (3 - 2 * a)
end

-- Slate: magenta for a moment, so SOE can find the game view and the first frame.
task.wait(1.5)
local t = os.clock() + (plan.slate or 2)
while os.clock() < t do
	RunService.RenderStepped:Wait()
end
for i, shot in ipairs(plan.shots or {}) do
	setTime(shot.time)
	local ok, from, to = pcall(SHOT[shot.shot] or SHOT.street)
	if not ok then
		warn("SOE shot " .. i .. " failed: " .. tostring(from))
		from = camera.CFrame
		to = from
	end
	local stop = t + shot.dur
	camera.CameraType = Enum.CameraType.Scriptable
	camera.CFrame = from
	cover.Visible = false
	while os.clock() < stop do
		camera.CameraType = Enum.CameraType.Scriptable
		camera.CFrame = from:Lerp(to, ease((os.clock() - t) / shot.dur))
		RunService.RenderStepped:Wait()
	end
	t = stop
end
cover.BackgroundColor3 = Color3.new(0, 0, 0)
cover.Visible = true
print("SOE: all shots played. You can stop the playtest.")
'''


def build_plan(story: dict[str, Any], lengths: list[float], seed: int) -> dict[str, Any]:
    shots = [{"shot": beat["shot"], "time": beat["time"], "dur": round(length, 3)}
             for beat, length in zip(story["beats"], lengths)]
    return {"style": story["town_style"], "seed": int(seed), "slate": SLATE_SECONDS, "shots": shots}


def build_script(plan: dict[str, Any], town_builder: Path | None = None) -> str:
    builder = Path(town_builder or TOWN_BUILDER).read_text(encoding="utf-8")
    director = DIRECTOR.replace("SLATE_R, SLATE_G, SLATE_B", ", ".join(str(c) for c in SLATE_RGB))
    plan_json = json.dumps(plan, ensure_ascii=False)
    return "\n".join([
        "-- SOE \"In This Town\" scene for one video. Paste all of it into Roblox Studio's",
        "-- View > Command Bar and press Enter. It replaces towns SOE built before.",
        "TOWN_BUILDER_TEST = true",
        "local TB = (function()",
        builder,
        "end)()",
        "TOWN_BUILDER_TEST = nil",
        "local PLAN_JSON = " + long_string(plan_json),
        "local DIRECTOR_SOURCE = " + long_string(director),
        SETUP,
    ])
