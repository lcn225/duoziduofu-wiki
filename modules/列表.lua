-- 调用范例：
--   {{#invoke:列表|load|法阵|名称|阶}} -- 名称按阶分类
--   {{#invoke:列表|load|法阵|名称|阶|state=off}}
--   state = off: 隐藏“折叠/展开”选项; collapsed: 初始状态设为折叠形式
--
-- 【移植到多子多福的注意点】
--   1. 输出的是 {{navbox|...}}，必须先装 Template:Navbox（灰机模板库一键安装）。
--   2. 参数：args[1]=类型，args[2]=显示字段，args[3]=一级分类字段，args[4]=二级分类字段。
--   3. db.find 过滤：人物/势力按「范畴」，其余按「大类」——所以 Data 页必须有这两个字段之一。
--   4. PHASE 表是境界排序权重，原版含 元婴/化神/炼虚，多子多福无这些境界，部署时应删去三行。
local p = {}
local libs = require('Module:数据函数')

local function addItem(item, row)
	local ret = '[[' .. row[item] .. ']]'
	if (item == "名称" and row["旧名"] and row["旧名"] ~= '') then
		return ret .. '（旧[[' .. row["旧名"] .. ']]）'
	end

	return ret
end

local PHASE = {
	["凡人"] = 0,
	["练气"] = 100,
	["筑基"] = 200,
	["金丹"] = 300,
	-- 本作无以下三境，部署时可删
	["元婴"] = 400,
	["化神"] = 500,
	["炼虚"] = 600,
	["一层"] = 10,
	["二层"] = 20,
	["三层"] = 30,
	["四层"] = 40,
	["五层"] = 50,
	["六层"] = 60,
	["七层"] = 70,
	["八层"] = 80,
	["九层"] = 90,
	["十层"] = 95,
	["初期"] = 45,
	["中期"] = 75,
	["后期"] = 96,
	["圆满"] = 97,
}

local function getNumPhase(phase)
	if not phase or phase == '' or mw.ustring.len(phase) < 2 then
		return 999
	end

	local lhs = PHASE[mw.ustring.sub(phase, 1, 2)]
	local rhs = PHASE[mw.ustring.sub(phase, 3, 4)]
	return (lhs and lhs or 0) + (rhs and rhs or 0)
end

local cache = {}
local sortKeys = {}
local keyMap = {}
local function addData(key, lvl1, item, row)
	if not cache[key] then
		local sortKey = lvl1 == "阶" and libs.getNumJie(key)
					 or lvl1 == "境界" and getNumPhase(key) or key
		table.insert(sortKeys, sortKey)
		keyMap[sortKey] = key
		cache[key] = addItem(item, row)
	else
		cache[key] = cache[key] .. ' {{!}} ' .. addItem(item, row)
	end
end

function p.load(frame)
	local type = frame.args[1]
	local data = mw.huiji.db.find((type == "人物" or type == "势力")
									and { ['范畴'] = type }
									 or { ['大类'] = type })
	local ret = '{{navbox|name=' .. type
				.. (frame.args["state"] and '|state=' .. frame.args["state"] or '')
				.. '|title=' .. type .. '列表'
	local item = frame.args[2]
	local lvl1 = frame.args[3]
	local lvl2 = frame.args[4]

	for _, row in ipairs(data) do
		local key = (row[lvl2] and row[lvl2] ~= '') and row[lvl2]
				 or (row[lvl1] and row[lvl1] ~= '') and row[lvl1] or ""
		if libs.isArrayData(lvl1) then
			local splited = mw.text.split(key, '[%s:：,，、]')
			for _, s in ipairs(splited) do
				addData(s, lvl1, item, row)
			end
		else
			addData(key, lvl1, item, row)
		end
	end

	table.sort(sortKeys)
	for i, k in ipairs(sortKeys) do
		local key = keyMap[k]
		ret = ret .. '|group' .. i .. '=' .. (lvl1 == "阶" and (key == '' and '？' or key) .. '阶' or key)
				  .. '|list' .. i .. '=' .. cache[key]
	end

	return frame:preprocess(ret .. '}}')
end

return p
