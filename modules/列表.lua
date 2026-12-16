-- 调用范例：
--   {{#invoke:列表|load|法阵|名称|阶}} -- 名称按阶分类
--   {{#invoke:列表|load|法阵|名称|阶|state=off}}
--   state = off: 隐藏“折叠/展开”选项; collapsed: 初始状态设为折叠形式
--   {{#invoke:列表|inline|人物|名称|where=派系:十三太保|sort=称号}} -- 一行内链名单
--
-- 【移植到多子多福的注意点】
--   1. 输出的是 {{navbox|...}}，必须先装 Template:Navbox（灰机模板库一键安装）。
--   2. 参数：args[1]=类型，args[2]=显示字段，args[3]=一级分类字段，args[4]=二级分类字段。
--   3. db.find 过滤：人物/势力按「范畴」，其余按「大类」——所以 Data 页必须有这两个字段之一。
--   4. PHASE 表是境界排序权重，原版含 元婴/化神/炼虚，多子多福无这些境界，部署时应删去三行。
local p = {}
local libs = require('Module:数据函数')

local RANK_NUM = {
    ["大"] = 1, ["一"] = 1, ["二"] = 2, ["三"] = 3, ["四"] = 4,
    ["五"] = 5, ["六"] = 6, ["七"] = 7, ["八"] = 8, ["九"] = 9,
    ["十"] = 10, ["十一"] = 11, ["十二"] = 12, ["十三"] = 13,
}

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

-- 注意：cache/sortKeys/keyMap 必须每次 load 重置——同一页可能多次 #invoke:列表|load
-- （如 分类:人物 的按境界/地域/门派三签），模块级状态会让三份列表互相串组。
local function addData(cache, sortKeys, keyMap, key, lvl1, item, row)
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

local function matchesWhere(row, expr)
	if not expr or expr == '' then
		return true
	end
	for _, part in ipairs(mw.text.split(expr, ';')) do
		part = mw.text.trim(part)
		if part ~= '' then
			local k, v = mw.ustring.match(part, '^([^:]+):(.*)$')
			if k then
				local rv = row[mw.text.trim(k)]
				if rv == nil or tostring(rv) ~= mw.text.trim(v) then
					return false
				end
			end
		end
	end
	return true
end

local function titleRank(row, field)
	local v = row[field]
	if not v or v == '' then
		return 999
	end
	local first = mw.text.split(tostring(v), '、')[1] or ''
	first = mw.text.trim(first)
	local prefix = mw.ustring.match(first, '^(.-)太保$')
	if prefix and RANK_NUM[prefix] then
		return RANK_NUM[prefix]
	end
	return 999
end

local function sortRows(rows, field)
	table.sort(rows, function(a, b)
		if field == '称号' then
			local ra = titleRank(a, field)
			local rb = titleRank(b, field)
			if ra ~= rb then
				return ra < rb
			end
		end
		return tostring(a[field] or '') < tostring(b[field] or '')
	end)
end

local function query(frame)
	local t = frame.args[1]
	local cond = (t == '人物' or t == '势力') and { ['范畴'] = t } or { ['大类'] = t }
	local rows = mw.huiji.db.find(cond) or {}

	local where = frame.args['where']
	if where and where ~= '' then
		local kept = {}
		for _, row in ipairs(rows) do
			if matchesWhere(row, where) then
				table.insert(kept, row)
			end
		end
		rows = kept
	end

	local sortField = frame.args['sort']
	if sortField and sortField ~= '' then
		sortRows(rows, sortField)
	end
	return rows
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

	local cache, sortKeys, keyMap = {}, {}, {}
	for _, row in ipairs(data) do
		local key = (row[lvl2] and row[lvl2] ~= '') and row[lvl2]
				 or (row[lvl1] and row[lvl1] ~= '') and row[lvl1] or ""
		if libs.isArrayData(lvl1) then
			local splited = mw.text.split(key, '[%s:：,，、]')
			for _, s in ipairs(splited) do
				addData(cache, sortKeys, keyMap, s, lvl1, item, row)
			end
		else
			addData(cache, sortKeys, keyMap, key, lvl1, item, row)
		end
	end

	table.sort(sortKeys)
	for i, k in ipairs(sortKeys) do
		local key = keyMap[k]
		-- 空值归入「其他」，与掌门路 分类:人物 的呈现一致；阶仍沿用「？阶」。
		local label = lvl1 == "阶" and ((key == '' and '？' or key) .. '阶')
				  or (key == '' and '其他' or key)
		ret = ret .. '|group' .. i .. '=' .. label
				  .. '|list' .. i .. '=' .. cache[key]
	end

	return frame:preprocess(ret .. '}}')
end

function p.inline(frame)
	local item = frame.args[2] or '名称'
	local sep = frame.args['sep'] or '、'
	local rows = query(frame)
	local out = {}
	for _, row in ipairs(rows) do
		local v = row[item]
		if v and v ~= '' then
			table.insert(out, '[[' .. tostring(v) .. ']]')
		end
	end
	return table.concat(out, sep)
end

return p
