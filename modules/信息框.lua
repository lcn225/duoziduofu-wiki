-- 调用范例:
--  {{#invoke:信息框|item|人物|桂冈}}
--  {{#invoke:信息框|item|势力|飞鹰门}}
--  {{#invoke:信息框|item|灵地|萧家山门}}
--  {{#invoke:信息框|item|法器|饕餮纹风磨铜镶青金石玉盾}}
local p = {}
local libs = require('Module:数据函数')
 
local gType = nil
local gCategory = nil
 
-- libs.getArrayData for 1: AT_STR, 2: AT_LINK, 3: AT_CAT, 11: AT_STR_ARROW
local INFOBOX = {
	["人物"] = {
		["来源地"] = "addLink",
		["生卒年"] = "addBirthDie",
		["出场年龄"] = "addAge",
		["登场章节"] = "addStr",
		["门派"] = 2,
		["派系"] = 2,
		["职位"] = 1,
		["称号"] = 1,
		["本命"] = 2,
		["灵根"] = 3,
		["境界"] = "addCategory",
		["炼体"] = "addStr",
		["功法"] = 2,
		["同参"] = 2,
		["法器"] = 2,
		["丹论"] = "addStr",
		["先辈"] = 2,
		["配偶"] = 2,
		["后辈"] = 2,
		["好友"] = 2,
		["仇敌"] = 2
	},
	["势力"] = {
		["大类"] = "addCategory",
		["体系"] = "addCategory",
		["地域"] = "addCategory",
		["山门"] = 2,
		["首领"] = 2,
		["主家"] = 2,
		["派系"] = 2,
		["盟友"] = 2,
		["存续"] = "addStr",
		["最高战力"] = 11,
		["形制"] = "addStr",
		["服饰"] = "addStr"
	},
	["灵地"] = {
		["旧名"] = 2,
		["种类"] = "addCategory",
		["品阶"] = "addPinJie",
		["地域"] = "addCategory",
		["势力"] = 2,
		["属性"] = "addStr",
		["介绍"] = "addStr",
	},
	["法器"] = {
		["品阶"] = "addPinJie",
		["种类"] = "addCategory",
		["价格"] = "addStr",
		["器灵"] = 2,
		["属性"] = 3,
		["自带技能"] = 3,
		["相关"] = 2,
		["介绍"] = "addStr",
	},
	["功法"] = {
		["品阶"] = "addPinJie",
		["种类"] = "addCategory",
		["体系"] = "addCategory",
		["修炼者"] = 2,
		["来源"] = 2,
		["属性"] = "addStr",
		["价格"] = "addStr",
		["介绍"] = "addStr",
	}
}
 
local COMMON = {
	["above"] = "addStr",
	["below"] = "addStr",
	["caption"] = "addStr",
	["配图"] = "addImage"
}
 
local function addAge(k, v)
	return "|" .. k .. "=" .. v .. (mw.ustring.sub(v, -1) == "岁" and "" or "岁")
end
 
local function addStr(k, v)
	return "|" .. k .. "=" .. v
end
 
local function addLink(k, v)
	return "|" .. k .. "=[[" .. v .. "]]"
end
 
local function addGCategory(cat)
	gCategory = gCategory .. "[[category:" .. cat .."]]"
end
 
-- 种类叶子名可读化：Data.种类 照云端《物事品阶》表 14 列原值填（植），
-- 但分类叶子用可读名（灵植）——叶子名要自解释（分类体系通则）。
-- 只映射渲染层，不动底层 data，也不动其余三值（兵/物/阵 暂保持原值）。
-- 2026-12-13 机长裁定：崖木参是灵植，wiki 分类不能挂「植」。
local KIND_ALIAS = {
	["法器"] = { ["植"] = "灵植" }
}
 
local function addCategory(k, v)
	local alias = (k == "种类") and KIND_ALIAS[gType] and KIND_ALIAS[gType][v]
	if alias then
		v = alias
	end
 
	if k == "体系" and gType == "功法" then
		local cat = v .. "系功法"
		addGCategory(cat)
		return "|" .. k .. "=[[:Category:" .. cat .. "|" .. v .. "]]"
	elseif k == "地域" then
		-- 地域必须带类型后缀（势力→「鄂水中游势力」、地点→「鄂水流域地点」）。
		-- 裸写地域值会让同一地名把势力与地点混进同一个分类（2026-12-12 萧家即如此）。
		local cat = v .. (gType == "地理" and "地点" or gType)
		addGCategory(cat)
		return "|" .. k .. "=[[:Category:" .. cat .. "|" .. v .. "]]"
	else
		addGCategory(v)
		return "|" .. k .. "=[[:Category:" .. v .. "|" .. v .. "]]"
	end
end
 
-- 法器形制叶子：Data.器类 取附图 21 形制（飞剑／盾牌／刀…），只加分类；
-- 信息框「种类」行仍显示该值，保持版面不变（2026-12-14 分类改造）。
local function addForm(v)
	addGCategory(v)
	return "|种类=[[:Category:" .. v .. "|" .. v .. "]]"
end

-- 云端《物事品阶》粗类 → 本作物事大类改判（2026-12-14 机长裁定）。
-- 崖木参（植）归「植物」，刃背乌鬣猪一类（兽）归「兽类」，三才幡阵（阵）归「法阵」；
-- 金钟罩／辟邪符（符）归「符篆」，回春生肌丹（丹）归「丹药」（2026-12-14 建页时补，
-- 与 schema/分类体系.md 九之三「实例页挂此」一致；此前这两支只有分类页、无自动映射）。
-- 这样 Data 仍在 data/法器/、首行仍写 |法器|，信息框照常渲染，只有分类根改掉。
local ROOT_BY_KIND = {
	["植"] = "植物",
	["兽"] = "兽类",
	["阵"] = "法阵",
	["符"] = "符篆",
	["丹"] = "丹药",
}

local function addImage(v)
	addGCategory("配图")
	return "|image=" .. v
end
 
local function convertToAge(v)
	if not v or v == "" then
		return ""
	end
 
	return (mw.ustring.find(v, "南迁") or mw.ustring.find(v, "{{")) and v or v .. "岁"
end
 
local function addBirthDie(from, to)
	local birth = convertToAge(from)
	local die = convertToAge(to)
 
	return (birth ~= "" or die ~= "") and "|生卒年=" .. birth .. "～" .. die or ""
end
 
local function addPinJie(jie, pin)
	local ret = "|品阶=[[:Category:"

	-- 品阶未知（jie 为空）时不建「？阶X」分类：功法/法器/地理原文多未标品阶，
	-- 一律归入「？阶」既无聚合意义，又制造一批空分类红链（站长 2026-12-13 裁定）。
	-- 信息框照样显示「？阶」，只是不 addGCategory，也不写分类链接。
	if not jie or jie == '' then
		return "|品阶=？阶 [[:Category:" .. gType .. "|" .. gType .. "]]"
	elseif jie == "无" then
		addGCategory("无品阶" .. gType)
		ret = ret .. "无品阶" .. gType .. "|无品阶]]"
	else
		addGCategory(jie .. "阶" .. gType)
		ret = ret .. jie .. "阶" .. gType .. "|" .. jie .. "阶]]"
		
		if pin and pin ~= "" then
			local jp = jie .. "阶" .. pin .. "品" .. gType
			addGCategory(jp)
			ret = ret .. " [[:Category:" .. jp .. "|" .. pin .. "品]]"
		end
	end
 
	return ret .. " [[:Category:" .. gType .. "|" .. gType .. "]]"
end
 
-- 灰机 db.findOne 在 _id 不存在时返回**空表**而非 nil：模板页、预载页首行同样会调用本模块，
-- 只判 not data 会把「查无此条」渲成一个只有类型名的空信息框，并照常写入类型分类
-- （2026-12-12：模板:人物、模板:人物页面/preload 因此混进 分类:人物）。
-- 除 _id 外一个键都没有，即视为查无此条。
local function isEmptyData(t)
	if type(t) ~= "table" then
		return true
	end
	-- 正常条目必有「名称」；先认这个键，避免 db 返回代理表时 pairs 取不到键而误判
	if t["名称"] ~= nil then
		return false
	end
	for k in pairs(t) do
		if k ~= "_id" then
			return false
		end
	end
	return true
end

-- Export to be invoked
function p.item(frame)
	gType = frame.args[1]
	gCategory = ""

	-- 【多子多福适配】本作用"地理"存聚落数据，而模块原生只有"灵地"类型；
	-- 不加映射时 INFOBOX["地理"] 为 nil，会直接返回空串、信息框完全不显示。
	-- 沿用掌门路既有的"法阵→法器"映射写法。
	local realType = (gType == "法阵" and "法器") or (gType == "地理" and "灵地") or gType
 
	local query = {
	    ['_id'] = "Data:" .. gType .. "/" .. frame.args[2] .. ".json"
	}
	local data = mw.huiji.db.findOne(query)
	local infobox = INFOBOX[realType]
 
	if isEmptyData(data) or not infobox then
		return ""
	end

	-- 只在主命名空间（条目页）加分类。模板、预载、模板说明页也会调用本模块，
	-- 不挡就会把 模板:人物 之类的页面塞进 分类:人物。
	if mw.title.getCurrentTitle().namespace ~= 0 then
		return ""
	end

	-- 物事大类改判：法器条目若种类为植／兽／阵，根分类改挂植物／兽类／法阵，
	-- 不再进 Category:法器（2026-12-14 机长裁定）。其余仍按 gType。
	local rootCat = ROOT_BY_KIND[data["种类"]] or gType
	addGCategory(rootCat)

	local str = "{{" .. realType .. "信息框"
	for k, v in pairs(infobox) do
			if v == "addPinJie" then
				if rootCat == gType then
					str = str .. addPinJie(data["阶"], data["品"])
				else
					-- 已改归植物／兽类／法阵的条目不进法器品阶支；
					-- 信息框照显品阶，分类链接只指根类（2026-12-14）。
					str = str .. "|品阶=" .. ((data["阶"] and data["阶"] ~= "") and
						(data["阶"] == "无" and "无品阶" or data["阶"] .. "阶") or "？阶") ..
						" [[:Category:" .. rootCat .. "|" .. rootCat .. "]]"
				end
		elseif v == "addBirthDie" then
			str = str .. addBirthDie(data["生"], data["卒"])
		elseif (data[k] and data[k] ~= '') then
			if v == "addAge" then
				str = str .. addAge(k, data[k])
			elseif v == "addStr" then
				str = str .. addStr(k, data[k])
			elseif v == "addLink" then
				str = str .. addLink(k, data[k])
			elseif v == "addCategory" then
				if k == "种类" and gType == "法器" then
					-- 法器种类改读「器类」（附图 21 形制）；「种类」只留作云端粗类、
					-- 走 ROOT_BY_KIND 判根分类，不再生成旧叶子（兵／物／植／阵）。
					if data["器类"] and data["器类"] ~= "" then
						str = str .. addForm(data["器类"])
					end
				-- 法阵类型改读「阵类」字段（2026-12-15）：三才幡阵 阵类=战阵，补挂「战阵」；
				-- 三才尸阵同为阵而非战阵，阵类留空则只做文字显示，不硬挂任何类型叶子。
				if data["种类"] == "阵" then
					if data["阵类"] and data["阵类"] ~= "" then
						str = str .. addForm(data["阵类"])
					else
						str = str .. "|种类=" .. data["种类"]
					end
				end
				else
					str = str .. addCategory(k, data[k])
				end
			elseif v == 3 or k == "本命" then
				local aCat = {}
				str = str .. libs.getArrayData(v, k, data[k], true, aCat)
				for _, cat in ipairs(aCat) do
					addGCategory(cat)
				end
			elseif v == 1 or v == 2 or v == 11 then
				str = str .. libs.getArrayData(v, k, data[k], true)
			end
		end
	end
 
	for k, v in pairs(COMMON) do
		if (data[k] and data[k] ~= '') then
			if v == "addStr" then
				str = str .. addStr(k, data[k])
			elseif v == "addImage" then
				str = str .. addImage(data[k])
			end
		end
	end
 
	return frame:preprocess(str .. "}}" .. gCategory)
end
 
return p