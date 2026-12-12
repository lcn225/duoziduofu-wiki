-- For reference data, see [[Module:Ref/data]]
local p = {}
 
-- Load data from [[Module:Ref/data]]
local refTable = mw.loadData('Module:Ref/data')
 
-- Search for anything that is not a digit
local function isInteger(str)
	return not (str == "" or str:find("%D"))  -- str:match("%D") also works
end
 
-- 占位容错：预载模板里写着 {{Ref|c|}}（等填章号）与 {{Ref|cc|章号}}，
-- 此时查表得 nil，原写法直接拼接会抛 Lua 错误、把页面塞进「有脚本错误的页面」。
-- 空/非数字章号统一渲染成「第？章」，既是占位提示，也不报错。
local function chapterTitle(n)
	if type(n) ~= "string" or not isInteger(n) then
		return nil
	end
	return refTable["chapter"][n]
end

-- Export to be invoked
function p.c(frame)
	local n = frame.args[1]
	local title = chapterTitle(n)
	if not title then
		return isInteger(n or "") and ("第" .. n .. "章") or "第？章"
	end
	return "第" .. n .. "章 " .. title
end

function p.v(frame)
	local n = frame.args[1]
	local title = isInteger(n or "") and refTable["volume"][n] or nil
	if not title then
		return isInteger(n or "") and ("第" .. n .. "卷") or "第？卷"
	end
	return "第" .. n .. "卷 " .. title
end
 
return p