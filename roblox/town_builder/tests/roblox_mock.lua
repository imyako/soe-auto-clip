-- Small stand-ins for the Roblox APIs that TownBuilder.lua uses, so its layout
-- can be tested outside Studio. Unknown classes, properties, enum items and
-- wrong value types raise errors, the way Roblox would.

local mock = {}

-- Vector3 ---------------------------------------------------------------
local V3 = {}
V3.__index = V3
local function v3(x, y, z)
	assert(type(x) == "number" and type(y) == "number" and type(z) == "number", "Vector3.new needs numbers")
	return setmetatable({ X = x, Y = y, Z = z }, V3)
end
Vector3 = { new = v3 }

-- CFrame (position and a 3x3 rotation) ----------------------------------
local CF = {}
CF.__index = CF
local function mat(m)
	return m
end
local IDENTITY = mat({ 1, 0, 0, 0, 1, 0, 0, 0, 1 })
local function mul3(a, b)
	local r = {}
	for i = 0, 2 do
		for j = 0, 2 do
			local s = 0
			for k = 0, 2 do
				s = s + a[i * 3 + k + 1] * b[k * 3 + j + 1]
			end
			r[i * 3 + j + 1] = s
		end
	end
	return r
end
local function cf(x, y, z, r)
	return setmetatable({ x = x, y = y, z = z, r = r or IDENTITY }, CF)
end
CF.__mul = function(a, b)
	assert(getmetatable(b) == CF, "CFrame can only be multiplied by a CFrame here")
	local r = a.r
	local px = a.x + r[1] * b.x + r[2] * b.y + r[3] * b.z
	local py = a.y + r[4] * b.x + r[5] * b.y + r[6] * b.z
	local pz = a.z + r[7] * b.x + r[8] * b.y + r[9] * b.z
	return cf(px, py, pz, mul3(a.r, b.r))
end
CFrame = {
	new = function(x, y, z)
		assert(type(x) == "number" and type(y) == "number" and type(z) == "number", "CFrame.new needs numbers")
		return cf(x, y, z)
	end,
	Angles = function(rx, ry, rz)
		local cx, sx = math.cos(rx), math.sin(rx)
		local cy, sy = math.cos(ry), math.sin(ry)
		local cz, sz = math.cos(rz), math.sin(rz)
		local X = { 1, 0, 0, 0, cx, -sx, 0, sx, cx }
		local Y = { cy, 0, sy, 0, 1, 0, -sy, 0, cy }
		local Z = { cz, -sz, 0, sz, cz, 0, 0, 0, 1 }
		return cf(0, 0, 0, mul3(mul3(X, Y), Z))
	end,
}

-- Color3 -----------------------------------------------------------------
local C3 = {}
C3.__index = C3
Color3 = {
	fromRGB = function(r, g, b)
		for _, v in ipairs({ r, g, b }) do
			assert(type(v) == "number" and v >= 0 and v <= 255 and v == math.floor(v), "Color3.fromRGB needs whole numbers 0-255")
		end
		return setmetatable({ R = r / 255, G = g / 255, B = b / 255 }, C3)
	end,
}

-- Enum -------------------------------------------------------------------
local ENUM_ITEM = {}
local function enumType(typeName, names)
	local t = {}
	for _, n in ipairs(names) do
		t[n] = setmetatable({ EnumType = typeName, Name = n }, ENUM_ITEM)
	end
	return setmetatable(t, {
		__index = function(_, k)
			error("Enum." .. typeName .. "." .. tostring(k) .. " does not exist", 2)
		end,
	})
end
-- Part materials that Roblox lists in Enum.Material.
Enum = {
	Material = enumType("Material", {
		"Plastic", "SmoothPlastic", "Neon", "Wood", "WoodPlanks", "Marble", "Slate", "Concrete",
		"Granite", "Brick", "Pebble", "Cobblestone", "CorrodedMetal", "DiamondPlate", "Foil",
		"Metal", "Grass", "Sand", "Fabric", "Ice", "Glass", "Asphalt", "Basalt", "Ground",
		"LeafyGrass", "Mud", "Pavement", "Rock", "Salt", "Sandstone", "Snow", "Limestone",
	}),
	PartType = enumType("PartType", { "Ball", "Block", "Cylinder" }),
}

-- Random (deterministic, not Roblox's own sequence) ----------------------
local RNG = {}
RNG.__index = RNG
Random = {
	new = function(seed)
		local s = seed and seed or 12345
		assert(type(s) == "number", "Random.new needs a number")
		local r = setmetatable({ s = (math.floor(s) * 48271 % 2147483646) + 1 }, RNG)
		for _ = 1, 4 do
			r:_next() -- small seeds start with small numbers; skip those
		end
		return r
	end,
}
function RNG:_next()
	self.s = (self.s * 16807) % 2147483647
	return self.s / 2147483647
end
function RNG:NextInteger(a, b)
	assert(a == math.floor(a) and b == math.floor(b) and a <= b, "NextInteger needs whole numbers, min <= max")
	return a + math.floor(self:_next() * (b - a + 1))
end
function RNG:NextNumber(a, b)
	a, b = a or 0, b or 1
	assert(a <= b, "NextNumber needs min <= max")
	return a + self:_next() * (b - a)
end

-- Instances --------------------------------------------------------------
local BASEPART = {
	Anchored = "boolean", CanCollide = "boolean", CastShadow = "boolean", Transparency = "number",
	Reflectance = "number", Size = "Vector3", CFrame = "CFrame", Color = "Color3", Material = "Material",
}
local CLASSES = {
	Part = { basepart = true, extra = { Shape = "PartType" } },
	WedgePart = { basepart = true, extra = {} },
	SpawnLocation = { basepart = true, extra = { Shape = "PartType", Neutral = "boolean", Enabled = "boolean", Duration = "number" } },
	Model = { extra = {} },
	Folder = { extra = {} },
	Workspace = { extra = {} },
}

local INSTANCE = {}
local methods = {}

local function typeOf(v)
	local mt = getmetatable(v)
	if mt == V3 then
		return "Vector3"
	elseif mt == CF then
		return "CFrame"
	elseif mt == C3 then
		return "Color3"
	elseif mt == ENUM_ITEM then
		return v.EnumType
	elseif mt == INSTANCE then
		return "Instance"
	end
	return type(v)
end

local function propType(inst, key)
	if key == "Name" then
		return "string"
	end
	local c = CLASSES[inst._class]
	if c.basepart and BASEPART[key] then
		return BASEPART[key]
	end
	return c.extra[key]
end

INSTANCE.__index = function(inst, key)
	if methods[key] then
		return methods[key]
	end
	if key == "Parent" then
		return rawget(inst, "_parent")
	end
	if key == "ClassName" then
		return inst._class
	end
	if propType(inst, key) then
		return inst._props[key]
	end
	error(inst._class .. "." .. tostring(key) .. " is not a valid member", 2)
end

INSTANCE.__newindex = function(inst, key, value)
	if key == "Parent" then
		assert(value == nil or getmetatable(value) == INSTANCE, "Parent must be an Instance")
		local old = rawget(inst, "_parent")
		if old then
			local kids = old._children
			for k = #kids, 1, -1 do
				if kids[k] == inst then
					table.remove(kids, k)
				end
			end
		end
		rawset(inst, "_parent", value)
		if value then
			table.insert(value._children, inst)
		end
		return
	end
	local want = propType(inst, key)
	if not want then
		error(inst._class .. "." .. tostring(key) .. " is not a valid member", 2)
	end
	if typeOf(value) ~= want then
		error(inst._class .. "." .. key .. " needs " .. want .. ", got " .. typeOf(value), 2)
	end
	if key == "Size" then
		for _, d in ipairs({ value.X, value.Y, value.Z }) do
			if d < 0.05 or d > 2048 then
				error("Part size out of range: " .. d, 2)
			end
		end
	end
	inst._props[key] = value
end

local function newInstance(class)
	local c = CLASSES[class]
	if not c then
		error('Unable to create an Instance of type "' .. tostring(class) .. '"', 2)
	end
	local props = { Name = class }
	if c.basepart then
		props.Anchored = false
		props.CanCollide = true
		props.Transparency = 0
		props.Size = v3(4, 1, 2)
		props.CFrame = cf(0, 0, 0)
	end
	if class == "SpawnLocation" then
		props.Enabled = true
	end
	return setmetatable({ _class = class, _props = props, _children = {}, _attrs = {} }, INSTANCE)
end
Instance = { new = newInstance }

function methods:GetChildren()
	local out = {}
	for k, v in ipairs(self._children) do
		out[k] = v
	end
	return out
end
function methods:GetDescendants()
	local out = {}
	local function walk(i)
		for _, c in ipairs(i._children) do
			table.insert(out, c)
			walk(c)
		end
	end
	walk(self)
	return out
end
function methods:Destroy()
	self.Parent = nil
end
function methods:IsA(name)
	if name == self._class or name == "Instance" then
		return true
	end
	return name == "BasePart" and CLASSES[self._class].basepart == true
end
function methods:SetAttribute(k, v)
	local t = type(v)
	assert(t == "string" or t == "number" or t == "boolean" or v == nil, "bad attribute type")
	self._attrs[k] = v
end
function methods:GetAttribute(k)
	return self._attrs[k]
end

workspace = newInstance("Workspace")
game = {
	GetService = function(_, name)
		assert(name == "Workspace", "service not mocked: " .. tostring(name))
		return workspace
	end,
}

-- Test helpers -----------------------------------------------------------

-- Every part under root with its world box and the names above it.
function mock.parts(root)
	local out = {}
	local function walk(inst, path)
		for _, c in ipairs(inst._children) do
			local p = path .. "/" .. c._props.Name
			if CLASSES[c._class].basepart then
				local s, f = c._props.Size, c._props.CFrame
				local r = f.r
				local hx = (math.abs(r[1]) * s.X + math.abs(r[2]) * s.Y + math.abs(r[3]) * s.Z) / 2
				local hy = (math.abs(r[4]) * s.X + math.abs(r[5]) * s.Y + math.abs(r[6]) * s.Z) / 2
				local hz = (math.abs(r[7]) * s.X + math.abs(r[8]) * s.Y + math.abs(r[9]) * s.Z) / 2
				table.insert(out, {
					path = p, class = c._class, anchored = c._props.Anchored, enabled = c._props.Enabled,
					minx = f.x - hx, maxx = f.x + hx, miny = f.y - hy, maxy = f.y + hy, minz = f.z - hz, maxz = f.z + hz,
				})
			end
			walk(c, p)
		end
	end
	walk(root, "")
	return out
end

function mock.reset()
	for _, c in ipairs(workspace:GetChildren()) do
		c.Parent = nil
	end
end

function mock.addSpawn()
	local s = newInstance("SpawnLocation")
	s.Parent = workspace
	return s
end

return mock
