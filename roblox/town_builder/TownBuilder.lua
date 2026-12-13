--!nocheck
-- SOE "In This Town" town builder for Roblox Studio.
--
-- Run it once in Studio: View > Command Bar, paste this whole file, press Enter.
-- It builds one town (roads, buildings, props, spawn points) into Workspace.
-- Pick the style and seed below first. The same seed and style always make the
-- same town; a new seed makes a new one. See README.md in this folder.
--
-- Everything is built from plain parts, so it needs no Toolbox assets.

local CONFIG = {
	STYLE = "suburb", -- "suburb", "downtown", "farm" or "beach"
	SEED = nil, -- a whole number repeats a town; nil makes a new one
	CLEAR_OLD_TOWN = true, -- remove towns this script built before
	DISABLE_OTHER_SPAWNS = true, -- so players start inside the town
}

local TB = {}
TB.STYLES = { "suburb", "downtown", "farm", "beach" }

-- Top of the ground. The ground is solid from y = 0 up, so the sea can sit
-- below street level and still above a default Baseplate.
local GROUND = 10
local M = Enum.Material

local function rgb(r, g, b)
	return Color3.fromRGB(r, g, b)
end

local WHITE = rgb(240, 240, 236)
local TRIM = rgb(250, 250, 248)
local WINDOW = rgb(120, 170, 205)
local DOOR = rgb(92, 62, 40)
local TRUNK = rgb(105, 74, 46)
local CONCRETE = rgb(178, 178, 172)
local DARK = rgb(55, 55, 58)
local LEAVES = { rgb(64, 128, 58), rgb(80, 145, 62), rgb(52, 110, 50), rgb(98, 150, 70) }
local PASTELS = {
	rgb(245, 190, 190), rgb(190, 225, 245), rgb(250, 230, 160), rgb(195, 235, 200),
	rgb(230, 205, 245), rgb(255, 210, 170), rgb(245, 245, 235),
}
local HOUSE_COLORS = {
	rgb(214, 200, 170), rgb(170, 185, 200), rgb(200, 170, 150), rgb(230, 225, 210),
	rgb(160, 175, 150), rgb(215, 190, 160), rgb(185, 160, 140),
}
local ROOF_COLORS = { rgb(70, 70, 75), rgb(110, 60, 50), rgb(60, 75, 95), rgb(90, 85, 80) }
local TOWER_COLORS = { rgb(95, 125, 150), rgb(70, 90, 110), rgb(130, 150, 160), rgb(80, 110, 120), rgb(150, 160, 170) }
local BRICK_COLORS = { rgb(150, 75, 60), rgb(170, 110, 80), rgb(120, 70, 60), rgb(190, 160, 120) }

local function pick(rng, list)
	return list[rng:NextInteger(1, #list)]
end

local function chance(rng, p)
	return rng:NextNumber() < p
end

-- One part. Parent is set last, which is faster in Studio.
local function part(ctx, parent, name, size, cf, color, material, opts)
	local p = Instance.new(opts and opts.class or "Part")
	if opts and opts.shape then
		p.Shape = opts.shape
	end
	p.Name = name
	p.Anchored = true
	p.Size = size
	p.CFrame = cf
	p.Color = color
	p.Material = material
	if opts and opts.transparency then
		p.Transparency = opts.transparency
	end
	if opts and opts.collide == false then
		p.CanCollide = false
	end
	p.Parent = parent
	ctx.parts = ctx.parts + 1
	return p
end

-- A box placed by the centre of its bottom face.
local function box(ctx, parent, name, x, y, z, sx, sy, sz, color, material, opts)
	return part(ctx, parent, name, Vector3.new(sx, sy, sz), CFrame.new(x, y + sy / 2, z), color, material, opts)
end

-- An upright cylinder placed by the centre of its bottom face.
local function cylinder(ctx, parent, name, x, y, z, height, diameter, color, material, opts)
	local o = { shape = Enum.PartType.Cylinder }
	if opts then
		o.transparency = opts.transparency
		o.collide = opts.collide
	end
	return part(
		ctx, parent, name, Vector3.new(height, diameter, diameter),
		CFrame.new(x, y + height / 2, z) * CFrame.Angles(0, 0, math.pi / 2), color, material, o
	)
end

local function ball(ctx, parent, name, x, y, z, d, color, material)
	return part(ctx, parent, name, Vector3.new(d, d, d), CFrame.new(x, y, z), color, material, { shape = Enum.PartType.Ball })
end

local function group(parent, name)
	local m = Instance.new("Model")
	m.Name = name
	m.Parent = parent
	return m
end

-- Gable roof whose ridge runs along X. Each wedge's tall face meets in the middle.
local function gableRoof(ctx, parent, x, y, z, w, d, h, color)
	local half = d / 2
	local wedge = { class = "WedgePart" }
	part(ctx, parent, "Roof", Vector3.new(w, h, half), CFrame.new(x, y + h / 2, z - half / 2), color, M.Slate, wedge)
	part(
		ctx, parent, "Roof", Vector3.new(w, h, half),
		CFrame.new(x, y + h / 2, z + half / 2) * CFrame.Angles(0, math.pi, 0), color, M.Slate, wedge
	)
end

-- A building body with a door and windows on the side that faces the street.
-- fz is -1 when the front faces -Z and 1 when it faces +Z.
local function building(ctx, parent, name, x, y, z, w, d, h, fz, color, material)
	local b = group(parent, name)
	box(ctx, b, "Walls", x, y, z, w, h, d, color, material)
	local face = z + fz * (d / 2 + 0.1)
	box(ctx, b, "Door", x, y, face, 4, 7, 0.2, DOOR, M.Wood)
	local floors = math.max(1, math.floor(h / 10))
	local cols = math.max(1, math.floor((w - 4) / 8))
	local step = w / (cols + 1)
	for f = 0, floors - 1 do
		for c = 1, cols do
			local wx = x - w / 2 + c * step
			if f > 0 or math.abs(wx - x) > 4.5 then
				box(ctx, b, "Window", wx, y + f * 10 + 3.5, face, 3, 3.5, 0.2, WINDOW, M.Glass)
			end
		end
	end
	return b
end

local function tree(ctx, parent, x, y, z, rng, scale)
	local s = scale or 1
	local t = group(parent, "Tree")
	local h = rng:NextNumber(7, 12) * s
	cylinder(ctx, t, "Trunk", x, y, z, h, 1.6 * s, TRUNK, M.Wood)
	local d = rng:NextNumber(8, 12) * s
	ball(ctx, t, "Leaves", x, y + h + d * 0.25, z, d, pick(rng, LEAVES), M.Grass)
	return t
end

local function palm(ctx, parent, x, y, z, rng)
	local t = group(parent, "PalmTree")
	local h = rng:NextNumber(16, 24)
	cylinder(ctx, t, "Trunk", x, y, z, h, 1.2, rgb(150, 120, 80), M.Wood)
	local green = pick(rng, LEAVES)
	box(ctx, t, "Leaves", x, y + h, z, 14, 0.4, 3, green, M.Grass)
	box(ctx, t, "Leaves", x, y + h, z, 3, 0.4, 14, green, M.Grass)
	ball(ctx, t, "Coconuts", x, y + h - 0.5, z, 2.2, rgb(110, 80, 45), M.Wood)
	return t
end

local function bench(ctx, parent, x, y, z, alongX)
	local b = group(parent, "Bench")
	local sx, sz = 6, 2
	if not alongX then
		sx, sz = 2, 6
	end
	box(ctx, b, "Seat", x, y + 1.5, z, sx, 0.4, sz, rgb(120, 85, 55), M.WoodPlanks)
	box(ctx, b, "Legs", x, y, z, sx * 0.8, 1.5, sz * 0.8, DARK, M.Metal)
	return b
end

-- dx, dz point from the pole towards the road.
local function streetLight(ctx, parent, x, y, z, dx, dz)
	local l = group(parent, "StreetLight")
	cylinder(ctx, l, "Pole", x, y, z, 14, 0.6, DARK, M.Metal)
	local ax, az = 1.6, 0.4
	if dx == 0 then
		ax, az = 0.4, 1.6
	end
	box(ctx, l, "Arm", x + dx * 1.2, y + 13.6, z + dz * 1.2, ax * 2, 0.4, az * 2, DARK, M.Metal)
	box(ctx, l, "Lamp", x + dx * 2.4, y + 12.9, z + dz * 2.4, 1.2, 0.7, 1.2, rgb(255, 240, 200), M.Neon)
	return l
end

local function cornerLights(ctx, parent, blk)
	local o = blk.size / 2 - 4
	for _, sx in ipairs({ -1, 1 }) do
		for _, sz in ipairs({ -1, 1 }) do
			if (sx + sz) % 4 == 0 then
				streetLight(ctx, parent, blk.x + sx * o, blk.top, blk.z + sz * o, sx, 0)
			else
				streetLight(ctx, parent, blk.x + sx * o, blk.top, blk.z + sz * o, 0, sz)
			end
		end
	end
end

local function fenceLine(ctx, parent, x1, z1, x2, z2, y, color)
	local f = group(parent, "Fence")
	local len = math.max(math.abs(x2 - x1), math.abs(z2 - z1))
	local alongX = math.abs(x2 - x1) >= math.abs(z2 - z1)
	local cx, cz = (x1 + x2) / 2, (z1 + z2) / 2
	for _, ry in ipairs({ 1.4, 3 }) do
		if alongX then
			box(ctx, f, "Rail", cx, y + ry, cz, len, 0.4, 0.3, color, M.Wood)
		else
			box(ctx, f, "Rail", cx, y + ry, cz, 0.3, 0.4, len, color, M.Wood)
		end
	end
	local posts = math.max(1, math.floor(len / 16))
	for i = 0, posts do
		local t = i / posts
		box(ctx, f, "Post", x1 + (x2 - x1) * t, y, z1 + (z2 - z1) * t, 0.6, 4, 0.6, color, M.Wood)
	end
	return f
end

local function fenceAround(ctx, parent, a, color)
	local x1, x2 = a.x - a.w / 2 + 2, a.x + a.w / 2 - 2
	local z1, z2 = a.z - a.d / 2 + 2, a.z + a.d / 2 - 2
	fenceLine(ctx, parent, x1, z1, x2, z1, a.y, color)
	fenceLine(ctx, parent, x1, z2, x2, z2, a.y, color)
	fenceLine(ctx, parent, x1, z1, x1, z2, a.y, color)
	fenceLine(ctx, parent, x2, z1, x2, z2, a.y, color)
end

-- Short white lines along a road between two points on one axis.
local function laneDashes(ctx, parent, alongX, fixed, from, to)
	local pos = from + 4
	while pos + 6 <= to - 4 do
		if alongX then
			box(ctx, parent, "Line", pos + 3, GROUND + 0.2, fixed, 6, 0.1, 0.6, WHITE, M.SmoothPlastic)
		else
			box(ctx, parent, "Line", fixed, GROUND + 0.2, pos + 3, 0.6, 0.1, 6, WHITE, M.SmoothPlastic)
		end
		pos = pos + 14
	end
end

-- Roads around a grid of blocks. Returns the blocks and the crossings.
local function buildGrid(ctx, s)
	local rng = ctx.rng
	local cols = rng:NextInteger(s.cols[1], s.cols[2])
	local rows = rng:NextInteger(s.rows[1], s.rows[2])
	local B, R = s.block, s.road
	local W = cols * B + (cols + 1) * R
	local D = rows * B + (rows + 1) * R
	local x0, z0 = -W / 2, -D / 2
	local margin = s.margin or 24

	box(ctx, ctx.model, "Ground", 0, 0, 0, W + 2 * margin, GROUND, D + 2 * margin, s.groundColor, s.groundMaterial)

	local roads = group(ctx.model, "Roads")
	-- North-south roads run the full length; east-west roads fill the gaps
	-- between them, so no two road parts overlap.
	for i = 0, cols do
		local x = x0 + i * (B + R) + R / 2
		box(ctx, roads, "Road", x, GROUND, 0, R, 0.2, D, s.roadColor, s.roadMaterial)
		if s.laneLines then
			for j = 0, rows - 1 do
				local zs = z0 + R + j * (B + R)
				laneDashes(ctx, roads, false, x, zs, zs + B)
			end
		end
	end
	for j = 0, rows do
		local z = z0 + j * (B + R) + R / 2
		for i = 0, cols - 1 do
			local xs = x0 + R + i * (B + R)
			box(ctx, roads, "Road", xs + B / 2, GROUND, z, B, 0.2, R, s.roadColor, s.roadMaterial)
			if s.laneLines then
				laneDashes(ctx, roads, true, z, xs, xs + B)
			end
		end
	end

	local blocks, crossings = {}, {}
	for j = 0, rows - 1 do
		for i = 0, cols - 1 do
			table.insert(blocks, {
				i = i, j = j, size = B,
				x = x0 + R + i * (B + R) + B / 2,
				z = z0 + R + j * (B + R) + B / 2,
				edge = (i == 0 or j == 0 or i == cols - 1 or j == rows - 1),
			})
		end
	end
	for j = 0, rows do
		for i = 0, cols do
			table.insert(crossings, { x = x0 + i * (B + R) + R / 2, z = z0 + j * (B + R) + R / 2 })
		end
	end
	return { blocks = blocks, crossings = crossings, W = W, D = D, x0 = x0, z0 = z0, margin = margin, cols = cols, rows = rows }
end

-- Sidewalk and lawn for a block. Returns the area that buildings may use.
local function blockBase(ctx, blk, s)
	local m = group(ctx.model, "Block_" .. blk.i .. "_" .. blk.j)
	blk.model = m
	local sw = s.sidewalk
	if sw > 0 then
		box(ctx, m, "Sidewalk", blk.x, GROUND, blk.z, blk.size, 0.5, blk.size, CONCRETE, M.Concrete)
		box(ctx, m, "Lawn", blk.x, GROUND + 0.5, blk.z, blk.size - 2 * sw, 0.1, blk.size - 2 * sw, s.lawnColor, M.Grass)
		blk.top = GROUND + 0.5
		return { x = blk.x, z = blk.z, w = blk.size - 2 * sw, d = blk.size - 2 * sw, y = GROUND + 0.6 }
	end
	blk.top = GROUND
	return { x = blk.x, z = blk.z, w = blk.size, d = blk.size, y = GROUND }
end

-- Trees scattered in an area, kept away from the given clear zones.
local function scatterTrees(ctx, parent, a, count, clear, palms)
	local rng = ctx.rng
	for _ = 1, count do
		for _ = 1, 8 do
			local x = rng:NextNumber(a.x - a.w / 2 + 7, a.x + a.w / 2 - 7)
			local z = rng:NextNumber(a.z - a.d / 2 + 7, a.z + a.d / 2 - 7)
			local ok = true
			for _, c in ipairs(clear or {}) do
				if math.abs(x - c.x) < c.w / 2 + 6 and math.abs(z - c.z) < c.d / 2 + 6 then
					ok = false
					break
				end
			end
			if ok then
				if palms then
					palm(ctx, parent, x, a.y, z, rng)
				else
					tree(ctx, parent, x, a.y, z, rng)
				end
				break
			end
		end
	end
end

local function park(ctx, blk, a)
	local rng = ctx.rng
	local p = group(blk.model, "Park")
	local pathX = { x = a.x, z = a.z, w = a.w, d = 5 }
	local pathZ = { x = a.x, z = a.z, w = 5, d = a.d }
	box(ctx, p, "Path", pathX.x, a.y, pathX.z, pathX.w, 0.1, pathX.d, CONCRETE, M.Concrete)
	box(ctx, p, "Path", pathZ.x, a.y + 0.1, pathZ.z, pathZ.w, 0.1, pathZ.d, CONCRETE, M.Concrete)
	local clear = { pathX, pathZ }
	if chance(rng, 0.5) then
		local pond = { x = a.x + a.w / 4, z = a.z + a.d / 4, w = 26, d = 26 }
		cylinder(ctx, p, "Pond", pond.x, a.y, pond.z, 0.3, 24, rgb(70, 140, 190), M.Glass, { transparency = 0.2 })
		table.insert(clear, pond)
	end
	for k = 1, rng:NextInteger(2, 4) do
		local side = (k % 2 == 0) and 1 or -1
		bench(ctx, p, a.x + side * 6, a.y, a.z + rng:NextNumber(-a.d / 3, a.d / 3), false)
	end
	scatterTrees(ctx, p, a, rng:NextInteger(6, 11), clear, false)
end

-- Houses in two rows: one facing the road on each side of the block.
local function houseRows(ctx, blk, a, colors, roofs, palms)
	local rng = ctx.rng
	local ld = a.d / 2
	box(ctx, blk.model, "BackFence", a.x, a.y, a.z, a.w - 2, 4, 0.5, rgb(190, 170, 140), M.WoodPlanks)
	for _, fz in ipairs({ -1, 1 }) do
		local n = rng:NextInteger(2, 3)
		local lw = a.w / n
		local frontEdge = (fz < 0) and (a.z - a.d / 2) or (a.z + a.d / 2)
		for k = 1, n do
			local lx = a.x - a.w / 2 + (k - 0.5) * lw
			local side = chance(rng, 0.5) and 1 or -1
			local hw = math.min(lw - 14, 24)
			local hd = rng:NextNumber(16, math.min(22, ld - 22))
			local floors = rng:NextInteger(1, 2)
			local hx = lx - side * (lw / 2 - 3 - hw / 2)
			local hz = frontEdge - fz * (10 + hd / 2)
			local h = building(ctx, blk.model, "House", hx, a.y, hz, hw, hd, floors * 10, fz, pick(rng, colors), M.SmoothPlastic)
			gableRoof(ctx, h, hx, a.y + floors * 10, hz, hw + 2, hd + 2, 6, pick(rng, roofs))
			-- Driveway on the open side of the lot.
			local dx = hx + side * (hw / 2 + 5)
			local dlen = 10 + hd
			box(ctx, h, "Driveway", dx, a.y, frontEdge - fz * dlen / 2, 7, 0.1, dlen, CONCRETE, M.Concrete)
			box(ctx, h, "Mailbox", dx - side * 5, a.y, frontEdge - fz * 1.5, 0.4, 3, 0.4, DARK, M.Metal)
			box(ctx, h, "Mailbox", dx - side * 5, a.y + 3, frontEdge - fz * 1.5, 1, 1, 1.6, rgb(40, 60, 120), M.Metal)
			local tx = lx + rng:NextNumber(-lw / 2 + 7, lw / 2 - 7)
			local tz = frontEdge - fz * (ld - 8)
			if palms then
				palm(ctx, h, tx, a.y, tz, rng)
			else
				tree(ctx, h, tx, a.y, tz, rng)
			end
		end
	end
end

------------------------------------------------------------------------
-- Suburb
------------------------------------------------------------------------

local function suburbLandmark(ctx, blk, a)
	local rng = ctx.rng
	if chance(rng, 0.5) then
		-- School with a car park and a flag.
		local s = building(ctx, blk.model, "School", a.x, a.y, a.z - a.d / 4, a.w * 0.75, 34, 20, -1, pick(rng, BRICK_COLORS), M.Brick)
		box(ctx, s, "Sign", a.x, a.y + 20, a.z - a.d / 4 - 17.2, 24, 4, 0.4, WHITE, M.SmoothPlastic)
		box(ctx, blk.model, "CarPark", a.x, a.y, a.z + a.d / 4, a.w * 0.8, 0.1, a.d / 3, DARK, M.Asphalt)
		cylinder(ctx, blk.model, "Flagpole", a.x + a.w * 0.42, a.y, a.z - a.d / 2 + 6, 26, 0.5, rgb(200, 200, 200), M.Metal)
		box(ctx, blk.model, "Flag", a.x + a.w * 0.42 + 3, a.y + 21, a.z - a.d / 2 + 6, 6, 4, 0.2, rgb(200, 50, 50), M.Fabric)
	else
		-- Church with a steeple.
		local c = building(ctx, blk.model, "Church", a.x, a.y, a.z, 30, 50, 18, -1, WHITE, M.SmoothPlastic)
		gableRoof(ctx, c, a.x, a.y + 18, a.z, 32, 52, 12, pick(rng, ROOF_COLORS))
		box(ctx, c, "Steeple", a.x, a.y, a.z - 29, 10, 34, 10, WHITE, M.SmoothPlastic)
		box(ctx, c, "Spire", a.x, a.y + 34, a.z - 29, 4, 14, 4, pick(rng, ROOF_COLORS), M.Slate)
		scatterTrees(ctx, blk.model, a, 6, { { x = a.x, z = a.z - 2, w = 36, d = 66 } }, false)
	end
end

local function suburbBlock(ctx, blk, a)
	if chance(ctx.rng, 0.18) then
		park(ctx, blk, a)
	else
		houseRows(ctx, blk, a, HOUSE_COLORS, ROOF_COLORS, false)
	end
end

------------------------------------------------------------------------
-- Downtown
------------------------------------------------------------------------

local function tower(ctx, parent, x, y, z, w, d, h, fz, rng)
	local t = group(parent, "Tower")
	box(ctx, t, "Lobby", x, y, z, w, 10, d, CONCRETE, M.Concrete)
	box(ctx, t, "Door", x, y, z + fz * (d / 2 + 0.1), 6, 8, 0.2, rgb(40, 50, 60), M.Glass)
	box(ctx, t, "Body", x, y + 10, z, w - 1, h - 10, d - 1, pick(rng, TOWER_COLORS), M.Glass)
	local band = 20
	while y + 10 + band < y + h - 4 do
		box(ctx, t, "Band", x, y + 10 + band, z, w, 1, d, CONCRETE, M.Concrete)
		band = band + 20
	end
	box(ctx, t, "RoofTop", x, y + h, z, w, 1, d, DARK, M.Concrete)
	box(ctx, t, "AirCon", x + w / 6, y + h + 1, z, w / 4, 3, d / 4, rgb(150, 150, 150), M.Metal)
	if h > 110 then
		cylinder(ctx, t, "Antenna", x, y + h + 1, z, 20, 0.6, rgb(200, 200, 200), M.Metal)
	end
	return t
end

local function shop(ctx, parent, x, y, z, w, d, fz, rng, colors)
	local h = 10 * rng:NextInteger(1, 2)
	local s = building(ctx, parent, "Shop", x, y, z, w, d, h, fz, pick(rng, colors), M.Brick)
	box(ctx, s, "Awning", x, y + 8, z + fz * (d / 2 + 2), w - 2, 0.4, 4, pick(rng, PASTELS), M.Fabric)
	box(ctx, s, "Sign", x, y + h, z + fz * (d / 2 - 0.5), w * 0.6, 2.5, 0.6, pick(rng, PASTELS), M.Neon)
	return s
end

local function plaza(ctx, blk, a)
	local rng = ctx.rng
	local p = group(blk.model, "Plaza")
	box(ctx, p, "Paving", a.x, a.y, a.z, a.w, 0.1, a.d, rgb(200, 195, 185), M.Concrete)
	cylinder(ctx, p, "Fountain", a.x, a.y, a.z, 2, 24, CONCRETE, M.Concrete)
	cylinder(ctx, p, "Water", a.x, a.y, a.z, 2.2, 21, rgb(80, 160, 210), M.Glass, { transparency = 0.2 })
	cylinder(ctx, p, "Spout", a.x, a.y, a.z, 6, 2, CONCRETE, M.Concrete)
	for k = 1, 4 do
		local sx = (k <= 2) and -1 or 1
		local sz = (k % 2 == 0) and -1 or 1
		box(ctx, p, "Planter", a.x + sx * a.w / 3, a.y, a.z + sz * a.d / 3, 8, 2, 8, CONCRETE, M.Concrete)
		tree(ctx, p, a.x + sx * a.w / 3, a.y + 2, a.z + sz * a.d / 3, rng, 0.8)
		bench(ctx, p, a.x + sx * 16, a.y, a.z + sz * 18, true)
	end
end

local function downtownLandmark(ctx, blk, a)
	local rng = ctx.rng
	if chance(rng, 0.5) then
		local w, d = a.w * 0.8, 46
		local hall = building(ctx, blk.model, "CityHall", a.x, a.y + 3, a.z, w, d, 26, -1, rgb(225, 220, 205), M.Marble)
		box(ctx, hall, "Steps", a.x, a.y, a.z - d / 2 - 4, w * 0.6, 3, 8, rgb(200, 195, 185), M.Marble)
		for k = 0, 5 do
			cylinder(ctx, hall, "Column", a.x - w * 0.25 + k * w * 0.1, a.y + 3, a.z - d / 2 - 2, 22, 2, WHITE, M.Marble)
		end
		box(ctx, hall, "Portico", a.x, a.y + 25, a.z - d / 2 - 2, w * 0.6, 2, 6, rgb(225, 220, 205), M.Marble)
		ball(ctx, hall, "Dome", a.x, a.y + 29, a.z, 22, rgb(110, 150, 140), M.Metal)
		box(ctx, blk.model, "Lawn", a.x, a.y, a.z + d / 2 + 8, a.w, 0.1, a.d / 2 - d / 2 - 8, rgb(90, 150, 70), M.Grass)
	else
		local t = group(blk.model, "ClockTower")
		box(ctx, t, "Base", a.x, a.y, a.z, 20, 80, 20, pick(rng, BRICK_COLORS), M.Brick)
		box(ctx, t, "Top", a.x, a.y + 80, a.z, 16, 12, 16, rgb(200, 190, 170), M.Concrete)
		box(ctx, t, "Spire", a.x, a.y + 92, a.z, 8, 14, 8, rgb(70, 90, 80), M.Metal)
		box(ctx, t, "ClockFace", a.x, a.y + 63, a.z - 10.2, 12, 12, 0.4, WHITE, M.SmoothPlastic)
		box(ctx, t, "ClockFace", a.x, a.y + 63, a.z + 10.2, 12, 12, 0.4, WHITE, M.SmoothPlastic)
		box(ctx, t, "ClockFace", a.x - 10.2, a.y + 63, a.z, 0.4, 12, 12, WHITE, M.SmoothPlastic)
		box(ctx, t, "ClockFace", a.x + 10.2, a.y + 63, a.z, 0.4, 12, 12, WHITE, M.SmoothPlastic)
		box(ctx, blk.model, "Paving", a.x, a.y, a.z, a.w, 0.05, a.d, rgb(200, 195, 185), M.Concrete)
		scatterTrees(ctx, blk.model, a, 6, { { x = a.x, z = a.z, w = 24, d = 24 } }, false)
	end
	cornerLights(ctx, blk.model, blk)
end

local function downtownBlock(ctx, blk, a)
	local rng = ctx.rng
	cornerLights(ctx, blk.model, blk)
	if chance(rng, 0.12) then
		plaza(ctx, blk, a)
		return
	end
	-- Taller buildings near the middle of town.
	local dist = math.sqrt(blk.x * blk.x + blk.z * blk.z)
	local tall = math.max(0.25, 1 - dist / 420)
	local layout = rng:NextInteger(1, 3)
	local gap = 4
	if layout == 1 then
		tower(ctx, blk.model, a.x, a.y, a.z, a.w - 2 * gap, a.d - 2 * gap, math.floor(rng:NextNumber(60, 170) * tall + 30), -1, rng)
		return
	end
	local qw, qd = a.w / 2 - gap, a.d / 2 - gap
	for _, sx in ipairs({ -1, 1 }) do
		for _, sz in ipairs({ -1, 1 }) do
			local x, z = a.x + sx * a.w / 4, a.z + sz * a.d / 4
			if layout == 2 or chance(rng, 0.5) then
				tower(ctx, blk.model, x, a.y, z, qw, qd, math.floor(rng:NextNumber(30, 130) * tall + 20), sz, rng)
			else
				-- Shops sit back from the edge so their awnings stay on the block.
				shop(ctx, blk.model, x, a.y, z - sz * 3, qw, qd - 6, sz, rng, BRICK_COLORS)
			end
		end
	end
end

------------------------------------------------------------------------
-- Farm town
------------------------------------------------------------------------

local function barn(ctx, parent, x, y, z, rng)
	local b = building(ctx, parent, "Barn", x, y, z, 40, 30, 18, -1, rgb(160, 40, 35), M.WoodPlanks)
	box(ctx, b, "BarnDoor", x, y, z - 15.2, 14, 14, 0.3, WHITE, M.WoodPlanks)
	gableRoof(ctx, b, x, y + 18, z, 42, 32, 10, rgb(70, 70, 72))
	return b
end

local function silo(ctx, parent, x, y, z)
	local s = group(parent, "Silo")
	cylinder(ctx, s, "Body", x, y, z, 34, 12, rgb(190, 195, 200), M.Metal)
	ball(ctx, s, "Dome", x, y + 34, z, 12, rgb(170, 175, 180), M.Metal)
	return s
end

local function hayBales(ctx, parent, a, rng, count)
	for _ = 1, count do
		local x = rng:NextNumber(a.x - a.w / 2 + 8, a.x + a.w / 2 - 8)
		local z = rng:NextNumber(a.z - a.d / 2 + 8, a.z + a.d / 2 - 8)
		-- A Roblox cylinder lies along X, which is how a bale lies.
		part(ctx, parent, "HayBale", Vector3.new(4, 4, 4), CFrame.new(x, a.y + 2, z), rgb(215, 185, 95), M.Grass, { shape = Enum.PartType.Cylinder })
	end
end

local function cow(ctx, parent, x, y, z, rng)
	local c = group(parent, "Cow")
	local color = chance(rng, 0.5) and rgb(245, 245, 240) or rgb(90, 60, 45)
	box(ctx, c, "Body", x, y + 2.2, z, 6, 3, 2.6, color, M.SmoothPlastic)
	box(ctx, c, "Legs", x, y, z, 5, 2.2, 2, DARK, M.SmoothPlastic)
	box(ctx, c, "Head", x + 3.6, y + 3.2, z, 1.8, 1.8, 1.6, color, M.SmoothPlastic)
	return c
end

local function field(ctx, blk, a)
	local rng = ctx.rng
	local f = group(blk.model, "Field")
	box(ctx, f, "Soil", a.x, a.y, a.z, a.w - 10, 0.2, a.d - 10, rgb(110, 80, 55), M.Ground)
	local corn = chance(rng, 0.5)
	local h = corn and 4 or 1.6
	local color = corn and rgb(90, 150, 60) or rgb(215, 190, 100)
	local z = a.z - a.d / 2 + 10
	while z <= a.z + a.d / 2 - 10 do
		box(ctx, f, "Crops", a.x, a.y + 0.2, z, a.w - 18, h, 2.4, color, M.Grass)
		z = z + 8
	end
	if chance(rng, 0.5) then
		local s = group(f, "Scarecrow")
		local sx, sz = a.x + rng:NextNumber(-30, 30), a.z + 4
		box(ctx, s, "Post", sx, a.y, sz, 0.6, 7, 0.6, TRUNK, M.Wood)
		box(ctx, s, "Arms", sx, a.y + 5, sz, 5, 0.5, 0.5, TRUNK, M.Wood)
		ball(ctx, s, "Head", sx, a.y + 7.6, sz, 1.6, rgb(215, 185, 95), M.Fabric)
	end
	fenceAround(ctx, f, a, rgb(140, 110, 80))
end

local function farmstead(ctx, blk, a)
	local rng = ctx.rng
	local f = group(blk.model, "Farmstead")
	local flip = chance(rng, 0.5) and 1 or -1
	local hx, hz = a.x - flip * a.w / 4, a.z - a.d / 4
	local house = building(ctx, f, "Farmhouse", hx, a.y, hz, 28, 22, 20, -1, WHITE, M.WoodPlanks)
	gableRoof(ctx, house, hx, a.y + 20, hz, 30, 24, 7, pick(rng, ROOF_COLORS))
	barn(ctx, f, a.x + flip * a.w / 5, a.y, a.z + a.d / 6, rng)
	silo(ctx, f, a.x + flip * (a.w / 5 + 30), a.y, a.z + a.d / 6)
	box(ctx, f, "Yard", a.x, a.y, a.z - a.d / 2 + 30, 10, 0.1, 50, rgb(130, 100, 70), M.Ground)
	hayBales(ctx, f, { x = a.x, z = a.z + a.d / 3, w = a.w / 2, d = a.d / 4, y = a.y }, rng, rng:NextInteger(4, 8))
	scatterTrees(ctx, f, a, 4, { { x = a.x, z = a.z, w = a.w * 0.8, d = a.d * 0.7 } }, false)
	fenceAround(ctx, f, a, WHITE)
end

local function pasture(ctx, blk, a)
	local rng = ctx.rng
	local p = group(blk.model, "Pasture")
	cylinder(ctx, p, "Pond", a.x + a.w / 5, a.y, a.z - a.d / 5, 0.3, 40, rgb(70, 140, 190), M.Glass, { transparency = 0.2 })
	for _ = 1, rng:NextInteger(4, 8) do
		cow(ctx, p, rng:NextNumber(a.x - a.w / 2 + 12, a.x + a.w / 2 - 12), a.y, rng:NextNumber(a.z, a.z + a.d / 2 - 12), rng)
	end
	fenceAround(ctx, p, a, rgb(140, 110, 80))
end

local function orchard(ctx, blk, a)
	local rng = ctx.rng
	local o = group(blk.model, "Orchard")
	local x = a.x - a.w / 2 + 16
	while x <= a.x + a.w / 2 - 16 do
		local z = a.z - a.d / 2 + 16
		while z <= a.z + a.d / 2 - 16 do
			tree(ctx, o, x, a.y, z, rng, 0.8)
			z = z + 26
		end
		x = x + 26
	end
	fenceAround(ctx, o, a, rgb(140, 110, 80))
end

local function farmLandmark(ctx, blk, a)
	local rng = ctx.rng
	local t = group(blk.model, "TownCentre")
	local store = building(ctx, t, "GeneralStore", a.x - a.w / 4, a.y, a.z - a.d / 2 + 30, 36, 26, 14, -1, pick(rng, BRICK_COLORS), M.WoodPlanks)
	box(ctx, store, "FalseFront", a.x - a.w / 4, a.y + 14, a.z - a.d / 2 + 16.8, 36, 6, 0.6, WHITE, M.WoodPlanks)
	local w = group(t, "WaterTower")
	local wx, wz = a.x + a.w / 4, a.z
	for _, sx in ipairs({ -1, 1 }) do
		for _, sz in ipairs({ -1, 1 }) do
			box(ctx, w, "Leg", wx + sx * 7, a.y, wz + sz * 7, 1, 40, 1, rgb(170, 170, 175), M.Metal)
		end
	end
	cylinder(ctx, w, "Tank", wx, a.y + 40, wz, 16, 20, rgb(200, 200, 205), M.Metal)
	ball(ctx, w, "Cap", wx, a.y + 56, wz, 20, rgb(180, 180, 185), M.Metal)
	box(ctx, t, "Elevator", a.x - a.w / 4, a.y, a.z + a.d / 4, 24, 60, 24, rgb(200, 195, 185), M.Concrete)
	box(ctx, t, "ElevatorTop", a.x - a.w / 4, a.y + 60, a.z + a.d / 4, 12, 12, 12, rgb(160, 40, 35), M.WoodPlanks)
end

local function farmBlock(ctx, blk, a)
	local rng = ctx.rng
	if not ctx.hasFarmstead then
		ctx.hasFarmstead = true
		farmstead(ctx, blk, a)
		return
	end
	local r = rng:NextNumber()
	if r < 0.45 then
		field(ctx, blk, a)
	elseif r < 0.65 then
		farmstead(ctx, blk, a)
	elseif r < 0.85 then
		pasture(ctx, blk, a)
	else
		orchard(ctx, blk, a)
	end
end

------------------------------------------------------------------------
-- Beach town
------------------------------------------------------------------------

local function shopRows(ctx, blk, a)
	local rng = ctx.rng
	for _, fz in ipairs({ -1, 1 }) do
		local n = rng:NextInteger(2, 4)
		local lw = a.w / n
		for k = 1, n do
			local x = a.x - a.w / 2 + (k - 0.5) * lw
			local d = a.d / 2 - 14
			local z = a.z + fz * (a.d / 2 - 6 - d / 2)
			shop(ctx, blk.model, x, a.y, z, lw - 4, d, fz, rng, PASTELS)
		end
	end
	palm(ctx, blk.model, a.x, a.y, a.z, rng)
end

local function beachLandmark(ctx, blk, a)
	local rng = ctx.rng
	local p = building(ctx, blk.model, "Arcade", a.x, a.y, a.z, a.w * 0.7, a.d * 0.5, 16, -1, pick(rng, PASTELS), M.SmoothPlastic)
	box(ctx, p, "Sign", a.x, a.y + 16, a.z - a.d * 0.25 + 0.5, a.w * 0.5, 4, 0.6, rgb(255, 90, 160), M.Neon)
	box(ctx, p, "Stripe", a.x, a.y + 12, a.z - a.d * 0.25 - 0.3, a.w * 0.7, 1, 0.4, rgb(80, 220, 255), M.Neon)
	scatterTrees(ctx, blk.model, a, 6, { { x = a.x, z = a.z, w = a.w * 0.75, d = a.d * 0.55 } }, true)
end

local function beachBlock(ctx, blk, a)
	if chance(ctx.rng, 0.4) then
		shopRows(ctx, blk, a)
	else
		houseRows(ctx, blk, a, PASTELS, { rgb(240, 240, 235), rgb(200, 120, 90), rgb(90, 140, 170) }, true)
	end
end

local function lifeguardTower(ctx, parent, x, y, z)
	local t = group(parent, "LifeguardTower")
	for _, sx in ipairs({ -1, 1 }) do
		for _, sz in ipairs({ -1, 1 }) do
			box(ctx, t, "Leg", x + sx * 3, y, z + sz * 3, 0.6, 8, 0.6, WHITE, M.Wood)
		end
	end
	box(ctx, t, "Deck", x, y + 8, z, 8, 0.5, 8, WHITE, M.WoodPlanks)
	box(ctx, t, "Hut", x, y + 8.5, z, 6, 6, 6, rgb(220, 60, 50), M.WoodPlanks)
	box(ctx, t, "Roof", x, y + 14.5, z, 8, 0.6, 8, WHITE, M.WoodPlanks)
end

local function umbrella(ctx, parent, x, y, z, rng)
	local u = group(parent, "Umbrella")
	cylinder(ctx, u, "Pole", x, y, z, 7, 0.3, WHITE, M.Metal)
	cylinder(ctx, u, "Canopy", x, y + 7, z, 0.6, 9, pick(rng, PASTELS), M.Fabric)
	box(ctx, u, "Towel", x + 3, y, z + 2, 2.5, 0.1, 5, pick(rng, PASTELS), M.Fabric)
end

-- Boardwalk, sand, sea, a pier, lifeguard towers and a lighthouse on the +Z side.
local function beachFront(ctx, grid)
	local rng = ctx.rng
	local b = group(ctx.model, "Beach")
	local W = grid.W + 2 * grid.margin
	local edge = -grid.z0 + grid.margin -- where the ground plate ends
	local sandDepth, seaDepth = 70, 240
	box(ctx, b, "Boardwalk", 0, GROUND, edge - grid.margin / 2, W, 0.6, grid.margin - 4, rgb(160, 120, 80), M.WoodPlanks)
	box(ctx, b, "Sand", 0, 0, edge + sandDepth / 2, W, GROUND, sandDepth, rgb(230, 210, 160), M.Sand)
	local seaZ = edge + sandDepth + seaDepth / 2
	box(ctx, b, "SeaFloor", 0, 0, seaZ, W, GROUND - 6, seaDepth, rgb(200, 185, 140), M.Sand)
	box(ctx, b, "Sea", 0, GROUND - 6, seaZ, W, 4.5, seaDepth, rgb(60, 140, 200), M.Glass, { transparency = 0.35, collide = false })

	local pierX = rng:NextNumber(-W / 4, W / 4)
	local pier = group(b, "Pier")
	local pierLen = 150
	local pierZ = edge + 4 + pierLen / 2
	box(ctx, pier, "Deck", pierX, GROUND + 1.6, pierZ, 12, 0.6, pierLen, rgb(150, 110, 75), M.WoodPlanks)
	local z = edge + 20
	while z < edge + 4 + pierLen do
		for _, sx in ipairs({ -1, 1 }) do
			box(ctx, pier, "Post", pierX + sx * 5.5, GROUND - 6, z, 0.8, 7.6, 0.8, rgb(110, 80, 55), M.Wood)
		end
		z = z + 18
	end

	local lhX = (pierX > 0) and (-W / 2 + 30) or (W / 2 - 30)
	local lh = group(b, "Lighthouse")
	local lhZ = edge + sandDepth / 2
	local y = GROUND
	for k = 0, 4 do
		local color = (k % 2 == 0) and WHITE or rgb(200, 50, 45)
		cylinder(ctx, lh, "Tower", lhX, y, lhZ, 10, 14 - k, color, M.SmoothPlastic)
		y = y + 10
	end
	cylinder(ctx, lh, "LampRoom", lhX, y, lhZ, 6, 8, rgb(180, 220, 240), M.Glass, { transparency = 0.3 })
	box(ctx, lh, "Lamp", lhX, y + 1.5, lhZ, 3, 3, 3, rgb(255, 240, 180), M.Neon)
	cylinder(ctx, lh, "Cap", lhX, y + 6, lhZ, 2, 10, rgb(60, 60, 60), M.Metal)

	local taken = { { x = pierX, z = pierZ, r = 10 }, { x = lhX, z = lhZ, r = 14 } }
	local function free(x, zz, r)
		for _, t in ipairs(taken) do
			if math.abs(x - t.x) < r + t.r and math.abs(zz - t.z) < r + t.r then
				return false
			end
		end
		return true
	end
	for _, side in ipairs({ -1, 1 }) do
		local x = pierX + side * W / 5
		local tz = edge + sandDepth - 18
		if free(x, tz, 6) then
			lifeguardTower(ctx, b, x, GROUND, tz)
			table.insert(taken, { x = x, z = tz, r = 6 })
		end
	end
	for _ = 1, rng:NextInteger(8, 14) do
		local x = rng:NextNumber(-W / 2 + 10, W / 2 - 10)
		local uz = rng:NextNumber(edge + 10, edge + sandDepth - 10)
		if free(x, uz, 6) then
			umbrella(ctx, b, x, GROUND, uz, rng)
			table.insert(taken, { x = x, z = uz, r = 6 })
		end
	end
end

------------------------------------------------------------------------
-- Styles
------------------------------------------------------------------------

TB.STYLE_SETTINGS = {
	suburb = {
		cols = { 3, 5 }, rows = { 3, 4 }, block = 120, road = 20, sidewalk = 5,
		roadColor = rgb(60, 60, 62), roadMaterial = M.Asphalt, laneLines = true,
		groundColor = rgb(96, 150, 72), groundMaterial = M.Grass, lawnColor = rgb(100, 160, 75),
		fill = suburbBlock, landmark = suburbLandmark,
	},
	downtown = {
		cols = { 4, 5 }, rows = { 4, 5 }, block = 100, road = 24, sidewalk = 8,
		roadColor = rgb(50, 50, 52), roadMaterial = M.Asphalt, laneLines = true,
		groundColor = rgb(150, 150, 145), groundMaterial = M.Concrete, lawnColor = rgb(170, 170, 165),
		fill = downtownBlock, landmark = downtownLandmark,
	},
	farm = {
		cols = { 2, 3 }, rows = { 2, 3 }, block = 220, road = 14, sidewalk = 0,
		roadColor = rgb(140, 110, 75), roadMaterial = M.Ground, laneLines = false,
		groundColor = rgb(110, 155, 70), groundMaterial = M.Grass, lawnColor = rgb(110, 155, 70),
		fill = farmBlock, landmark = farmLandmark,
	},
	beach = {
		cols = { 3, 4 }, rows = { 2, 3 }, block = 100, road = 20, sidewalk = 5,
		roadColor = rgb(70, 70, 72), roadMaterial = M.Asphalt, laneLines = true,
		groundColor = rgb(200, 195, 150), groundMaterial = M.Sand, lawnColor = rgb(120, 170, 90),
		fill = beachBlock, landmark = beachLandmark, extra = beachFront,
	},
}

-- Builds one town and returns its model. Does not touch anything else.
function TB.build(style, seed, parent)
	local s = TB.STYLE_SETTINGS[style]
	if not s then
		error('Unknown STYLE "' .. tostring(style) .. '". Use suburb, downtown, farm or beach.')
	end
	local model = Instance.new("Model")
	model.Name = "InThisTown_" .. style .. "_" .. seed
	local ctx = { rng = Random.new(seed), model = model, parts = 0 }

	local grid = buildGrid(ctx, s)
	-- One block, away from the edge when possible, holds the landmark.
	local inner = {}
	for _, blk in ipairs(grid.blocks) do
		if not blk.edge then
			table.insert(inner, blk)
		end
	end
	local landmark = pick(ctx.rng, (#inner > 0) and inner or grid.blocks)
	for _, blk in ipairs(grid.blocks) do
		local area = blockBase(ctx, blk, s)
		if blk == landmark then
			s.landmark(ctx, blk, area)
		else
			s.fill(ctx, blk, area)
		end
	end
	if s.extra then
		s.extra(ctx, grid)
	end

	-- Spawn points at road crossings, hidden so they don't show on camera.
	local spawns = Instance.new("Folder")
	spawns.Name = "Spawns"
	spawns.Parent = model
	local order = {}
	for k = 1, #grid.crossings do
		order[k] = k
	end
	for k = #order, 2, -1 do
		local r = ctx.rng:NextInteger(1, k)
		order[k], order[r] = order[r], order[k]
	end
	for k = 1, math.min(6, #order) do
		local c = grid.crossings[order[k]]
		local sp = part(ctx, spawns, "Spawn", Vector3.new(6, 1, 6), CFrame.new(c.x, GROUND + 0.7, c.z), WHITE, M.SmoothPlastic, {
			class = "SpawnLocation", transparency = 1, collide = false,
		})
		sp.Neutral = true
		sp.Duration = 0
	end

	model:SetAttribute("SOETown", true)
	model:SetAttribute("Style", style)
	model:SetAttribute("Seed", seed)
	model:SetAttribute("Parts", ctx.parts)
	model.Parent = parent
	return model, ctx.parts
end

-- What running the file in Studio does.
function TB.run(config)
	local workspaceService = game:GetService("Workspace")
	local seed = config.SEED or Random.new():NextInteger(1, 999999)
	if config.CLEAR_OLD_TOWN then
		for _, child in ipairs(workspaceService:GetChildren()) do
			if child:GetAttribute("SOETown") == true then
				child:Destroy()
			end
		end
	end
	if config.DISABLE_OTHER_SPAWNS then
		for _, d in ipairs(workspaceService:GetDescendants()) do
			if d:IsA("SpawnLocation") then
				d.Enabled = false
			end
		end
	end
	local model, count = TB.build(config.STYLE, seed, workspaceService)
	print(("SOE town built: %s, seed %d, %d parts. Run again with SEED = %d to get this town back."):format(
		config.STYLE, seed, count, seed
	))
	return model
end

if TOWN_BUILDER_TEST then
	return TB
end
TB.run(CONFIG)
