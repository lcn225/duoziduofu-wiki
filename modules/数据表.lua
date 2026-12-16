-- 调用范例：
--   {{#invoke:数据表|wikitable|灵植|名称|种类|品阶|相关|介绍}}
--   {{#invoke:数据表|wikitable|丹药|名称|品阶|相关|介绍}}
--   {{#invoke:数据表|table|法阵|名称|品阶|link=名称}}
--   {{#invoke:数据表|table|灵地|名称|地域|势力|种类|品阶|属性|cat=地域,种类|link=名称,势力}}
--   {{#invoke:数据表|wikitable|人物|排行|名称|诨号|修为·境界|灵根·本命|门中职司|幡阵职司|状态|where=派系:十三太保|sort=称号|link=名称}}
--
-- 取数：人物/势力按「范畴」，其余按「大类」（与 模块:列表 一致）。
-- 可选参数：
--   where=字段:值[;字段:值]  字段等值过滤
--   sort=字段                排序；称号按首位「X太保」排行（大=1、二=2…），未识别排最后
--   cat= / link=             同旧用法
-- 伪列（不落 Data 字段，仅供成员表）：
--   排行（排序后的行序）、诨号（称号去掉首位排行）、修为·境界、灵根·本命、
--   门中职司（Data.门职）、幡阵职司（Data.阵职）
local p = {}
local gCat
local gLink

local libs = require('Module:数据函数')

local RANK_NUM = {
    ["大"] = 1, ["一"] = 1, ["二"] = 2, ["三"] = 3, ["四"] = 4,
    ["五"] = 5, ["六"] = 6, ["七"] = 7, ["八"] = 8, ["九"] = 9,
    ["十"] = 10, ["十一"] = 11, ["十二"] = 12, ["十三"] = 13,
}

local function getPinJie(jie, pin)
    if jie and jie ~= '' then
    	local j = libs.getNumJie(jie)

    	if pin and pin ~= '' then
    		local p = libs.getNumPin(pin)

	    	return 'data-sort-value=' .. j .. p .. '|' .. jie .. "阶" .. pin .. "品"
	    end

    	return 'data-sort-value=' .. j .. '|' .. jie .. "阶"
    end

    return 'data-sort-value=9| '
end

local function getValue(key, row)
	-- 名册列别名：姓名/出生名 取 Data 的「名称」，走与十三太保相同的 link= 通道
	local realKey = (key == '姓名' or key == '出生名') and '名称' or key
	local val = row[realKey]
	if not val or val == '' then
		return ' '
	end

	local lhsLnk = gLink and (mw.ustring.find(gLink, realKey) or mw.ustring.find(gLink, key))

	if lhsLnk then
		return "[[" .. val .. "]]"
	else
		local lhsCat = gCat and mw.ustring.find(gCat, realKey)
		return lhsCat and "[[:category:" .. val .. "|" .. val .. "]]"
					   or val
	end
end

local function raw(row, key)
	local v = row[key]
	if v == nil then
		return ''
	end
	return tostring(v)
end

local function dash(s)
	if not s or s == '' then
		return '—'
	end
	return s
end

local function getNickname(row)
	local v = raw(row, '称号')
	if v == '' then
		return ''
	end
	local parts = mw.text.split(v, '、')
	if #parts > 1 then
		local first = mw.text.trim(parts[1])
		local prefix = mw.ustring.match(first, '^(.-)太保$')
		if prefix and RANK_NUM[prefix] then
			local rest = {}
			for i = 2, #parts do
				table.insert(rest, mw.text.trim(parts[i]))
			end
			return table.concat(rest, '、')
		end
	end
	return v
end

local function getRealm(row)
	local v = raw(row, '修为')
	if v ~= '' then
		return v
	end
	return raw(row, '境界')
end

local function getRootLife(row)
	local parts = {}
	local a = raw(row, '灵根')
	if a ~= '' then
		table.insert(parts, a)
	end
	local b = raw(row, '本命')
	if b ~= '' then
		table.insert(parts, b)
	end
	return table.concat(parts, '<br>')
end

local function parseArg(key, row, ordinal)
	if key == '排行' then
		return tostring(ordinal)
	elseif key == '诨号' then
		return dash(getNickname(row))
	elseif key == '修为·境界' then
		return dash(getRealm(row))
	elseif key == '灵根·本命' then
		return dash(getRootLife(row))
	elseif key == '门中职司' then
		return dash(raw(row, '门职'))
	elseif key == '幡阵职司' then
		return dash(raw(row, '阵职'))
	end

	return key == '品阶' and getPinJie(row["阶"], row["品"])
		or (libs.isArrayData(key) and libs.getArrayData(libs.isArrayData(key), key, row[key])
								   or getValue(key, row))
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

local function fetch(frame)
	local typ = frame.args[1]
	local cond = (typ == '人物' or typ == '势力') and { ['范畴'] = typ } or { ['大类'] = typ }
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

local function inner(frame, ret)
	local title = ''
	local body = ''
	local data = fetch(frame)
	local index = 2

	gCat = frame.args["cat"] and frame.args["cat"] or nil
	gLink = frame.args["link"] and frame.args["link"] or nil

	while frame.args[index] do
		title = title .. (index == 2 and '!' or '!!') .. frame.args[index]
		index = index + 1
	end

	for ordinal, row in ipairs(data) do
		body = body .. '|-\n'
		index = 2
		while frame.args[index] do
			body = body .. (index == 2 and '|' or '||')
						.. parseArg(frame.args[index], row, ordinal)
			index = index + 1
		end

		body = body .. '\n'
	end

	return frame:preprocess(ret .. title .. '\n' .. body .. '|}')
end

function p.table(frame)
	return inner(frame, '{|class="table sortable table-striped"\n')
end

function p.wikitable(frame)
	return inner(frame, '{|class="wikitable sortable"\n')
end

return p
