-- For reference data, see [[Module:Ref/data]]
local p = {}
 
-- Load data from [[Module:Ref/data]]
local refTable = mw.loadData('Module:Ref/data')
 
-- Search for anything that is not a digit
local function isInteger(str)
	return not (str == "" or str:find("%D"))  -- str:match("%D") also works
end
 
-- Fetch the data
local function gen(key, frame)
	return refTable[key][frame.args[1]]
end
 
-- Export to be invoked
function p.c(frame) 
  return (isInteger(frame.args[1]) and "第" .. frame.args[1] .. "章 " or "") .. gen("chapter", frame)
end
 
function p.v(frame) 
  return "第" .. frame.args[1] .. "卷 " .. gen("volume", frame)
end
 
return p