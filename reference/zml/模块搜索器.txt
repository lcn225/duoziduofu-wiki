getArgs = require('module:Arguments').getArgs
local libs = require('module:数据函数')
local p = {}
 
-- 这几个“大类”下的词条没有单独页面，名称／大类／种类 都跳向相应“大类”页面。
local OneTable = {
	["灵地"] = true, --57
	["符篆"] = true, --39
	["丹药"] = true, --21
	["炼术"] = true, --13
	["灵兽"] = true, --64
	["灵植"] = true, --33
	["灵材"] = true, --33
	["灵食"] = true, --5
	["尸鬼"] = true, --9
}
 
local function getTags(key, value, oneCat)
	local ret = '<div style = "margin:2px 0px;"><span style="background: #f5f5f5; color: #333; padding: 2px;">'
	  ..key..'</span> <span style="color: #333;">'
 
	if key == "名称" then
		ret = ret .. '[[' .. (oneCat and (oneCat .. "|") or "") .. value ..']]'
	elseif key == "大类" or key == "种类" then
		ret = ret .. '[[' .. (oneCat and oneCat or (':category:' .. value))  .. '|' .. value .. ']]'
	elseif libs.isArrayData(key) then
		ret = ret .. libs.getArrayData(libs.isArrayData(key), key, value)
	else
		ret = ret .. value
	end
	 
	 return ret .. '</span></div>'
end
 
local function addItem(args, name, oneCat, frame)
    if args[name] then
    	if name == "价格" then
    		return getTags(name, frame:preprocess(args[name]))
    	end
    	return getTags(name, args[name], oneCat)
    end
 
    return ""
end
 
local function addClass(jie, pin)
    if jie and pin then
    	return getTags("品阶", jie .. "阶" .. pin .. "品")
    elseif (jie) then
    	return getTags("品阶", jie .. "阶")
    end
 
    return ''
end
 
function p.items(frame)
    local res = '<div style="display: grid;gap: 4px;grid-template-columns: repeat(auto-fill,minmax(300px,auto));padding:12px;margin:6px 0;background: #e8e3d7;">'
    local args = getArgs(frame)
    local oneCat = OneTable[args["大类"]] and args["大类"] or nil
 
	res = res .. addItem(args, "名称", oneCat)
	res = res .. addItem(args, "大类", oneCat)
	res = res .. addItem(args, "种类", oneCat)
	res = res .. addClass(args["阶"], args["品"])
	res = res .. addItem(args, "作者")
	res = res .. addItem(args, "相关")
	res = res .. addItem(args, "器灵")
	res = res .. addItem(args, "属性")
	res = res .. addItem(args, "自带技能")
	res = res .. addItem(args, "配图")
	res = res .. addItem(args, "价格", nil, frame)
 
    return res..'</div>'
end
 
function p.people(frame)
    local res = '<div style="display: grid;gap: 4px;grid-template-columns: repeat(auto-fill,minmax(300px,auto));padding:12px;margin:6px 0;background: #e8e3d7;">'
    local args = getArgs(frame)
 
	res = res .. addItem(args, "名称")
	res = res .. addItem(args, "来源地")
	res = res .. addItem(args, "门派")
	res = res .. addItem(args, "境界")
	res = res .. addItem(args, "本命")
	res = res .. addItem(args, "灵根")
 
    return res..'</div>'
end
 
return p