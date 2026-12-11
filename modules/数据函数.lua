local p = {}
 
local AT_STR  = 1 -- array of strings
local AT_LINK = 2 -- array of links
local AT_CAT  = 3 -- array of categories
local AT_STR_ARROW = 11 -- array of strings. use arrow to separate.
local ArrayData = {
	["作者"] = AT_LINK,
	["相关"] = AT_LINK,
	["门派"] = AT_LINK,
	["势力"] = AT_LINK,
	["修炼者"] = AT_LINK,
	["来源"] = AT_LINK,
	["本命"] = AT_CAT,
	["灵根"] = AT_CAT,
	["器灵"] = AT_CAT,
	["属性"] = AT_CAT,
	["自带技能"] = AT_CAT
}
 
local COLUMN = {
	["单灵根"] = true,
	["双灵根"] = true,
	["三灵根"] = true,
	["四灵根"] = true,
	["杂灵根"] = true,
	["单本命"] = true,
	["双本命"] = true,
	["三本命"] = true,
	["四本命"] = true,
	["杂本命"] = true,
}
 
local JIE = {
	["无"] = '0',
	["一"] = '1',
	["二"] = '2',
	["三"] = '3',
	["四"] = '4',
	["五"] = '5',
	["六"] = '6',
	["七"] = '7'
}
 
local JIE_REV = {
	["0"] = '无',
	["1"] = '一',
	["2"] = '二',
	["3"] = '三',
	["4"] = '四',
	["5"] = '五',
	["6"] = '六',
	["7"] = '七'
}
 
local PIN = {
	["下"] = '.1',
	["中"] = '.2',
	["上"] = '.3',
	["极"] = '.4'
}
 
local function getSep(byInfobox, type)
	return type == AT_STR_ARROW and "{{fa|angle-double-right}}"
				or byInfobox and "<br>"
				or "、"
end
 
local function toAddColumn(val, idx, len)
	return idx < len and COLUMN[val]
end
 
function p.isArrayData(key)
	return ArrayData[key]
end
 
function p.getArrayData(t, k, v, byInfobox, aCat) -- t = AT_STR|AT_LINK|AT_CAT|AT_STR_ARROW
	if not v or v == '' then
		return ""
	end
 
	local ret = ""
	local splited = mw.text.split(v, '[%s:：,，、]')
	local inline = nil
	for idx, val in ipairs(splited) do
		if val and val ~="" then
			local pre = ""
			local post = ""
			if toAddColumn(val, idx, table.getn(splited)) then
				inline = idx + 1
			elseif mw.ustring.sub(val, 1, 1) == "含" then
				pre = "含"
				val = mw.ustring.sub(val, 2)
			else
				local from1 = mw.ustring.find(val, "(", 1, true)
				local from2 = mw.ustring.find(val, "（", 1, true)
				if from1 or from2 then
					local from = from1 and from1 or from2
					post = mw.ustring.sub(val, from)
					val = mw.ustring.sub(val, 1, from - 1)
				end
			end
 
		    ret = ret .. (ret == "" and (byInfobox and "|" .. k .. "= " or "")
		    			  or (not inline and getSep(byInfobox, t)
		    			  	  or (idx > inline and "、" or "：")))
                      .. pre
 
			if val ~= "" then
				if mw.ustring.sub(val, 1, 1) == "_" then
					ret = ret .. mw.ustring.sub(val, 2)
				elseif mw.ustring.sub(val, 1, 1) == "@" then
					-- 【多子多福适配】@分类名|显示文本：链接到分类页，但不把本页归入该分类。
					-- 用于"派系"这类只有分类、没有独立条目页的值（如十三太保 → 分类:十三太保人物）。
					local rest = mw.ustring.sub(val, 2)
					local cat, text = mw.ustring.match(rest, "^(.-)|(.*)$")
					if not cat then
						cat, text = rest, rest
					end
					ret = ret .. "[[:Category:" .. cat .. "|" .. text .. "]]"
				elseif t == AT_CAT or (k == "本命" and mw.ustring.sub(val, -2) == "本命") then
					ret = ret .. "[[:Category:" .. val .. "|" .. val .. "]]"
					if aCat then
						table.insert(aCat, val)
					end
				elseif t == AT_LINK then
					ret = ret .. "[[" .. val .. "]]"
				else
					ret = ret .. val
				end
			end
 
		    ret = ret .. post
		end
	end
	return ret
end
 
function p.getNumJie(jie)
	return JIE[jie] and JIE[jie] or '99'
end
 
function p.getNumPin(pin)
	return PIN[pin] and PIN[pin] or ''
end
 
function p.getStrJie(jie)
	return JIE_REV[jie] and JIE_REV[jie] or ''
end
 
return p