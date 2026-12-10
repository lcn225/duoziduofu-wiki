-- 调用范例：
--   {{#invoke:数据表|wikitable|灵植|名称|种类|品阶|相关|介绍}}
--   {{#invoke:数据表|wikitable|丹药|名称|品阶|相关|介绍}}
--   {{#invoke:数据表|table|法阵|名称|品阶|link=名称}}
--   {{#invoke:数据表|table|灵地|名称|地域|势力|种类|品阶|属性|cat=地域,种类|link=名称,势力}}
local p = {}
local gCat
local gLink
 
local libs = require('Module:数据函数')
 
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
	local val = row[key]
	if not val or val == '' then
		return ' '
	end
 
	local lhsLnk = gLink and mw.ustring.find(gLink, key)
 
	if lhsLnk then
		return "[[" .. row[key] .. "]]"
	else
		local lhsCat = gCat and mw.ustring.find(gCat, key)
		return lhsCat and "[[:category:" .. row[key] .. "|" .. row[key] .. "]]"
					   or row[key]
	end
end
 
local function parseArg(key, row)
	return key == '品阶' and getPinJie(row["阶"], row["品"])
		or (libs.isArrayData(key) and libs.getArrayData(libs.isArrayData(key), key, row[key])
								   or getValue(key, row))
end
 
local function inner(frame, ret)
	local title = ''
	local body = ''
	local data = mw.huiji.db.find({ ['大类'] = frame.args[1] })
	local index = 2
 
	gCat = frame.args["cat"] and frame.args["cat"] or nil
	gLink = frame.args["link"] and frame.args["link"] or nil
	
	while frame.args[index] do
		title = title .. (index == 2 and '!' or '!!') .. frame.args[index]
		index = index + 1
	end
 
	for _i, row in ipairs(data) do
		body = body .. '|-\n'
		index = 2
		while frame.args[index] do
			body = body .. (index == 2 and '|' or '||')
						.. parseArg(frame.args[index], row)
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