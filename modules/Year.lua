local p = {}

-- 年表页名与纪年词缀。改年表页标题时只需改这里。
local PAGE = '多子多福大事年表'
local PRE  = '飞鹰'
local POST = '年'

local function labelOf(year)
    local n = tonumber(year)
    if n == nil then
        return nil
    end
    if n < 0 then
        return PRE .. '前' .. (-n) .. POST
    end
    return PRE .. n .. POST
end

-- {{#invoke:Year|get|1}}      -> [[多子多福大事年表#飞鹰1年|飞鹰1年]]
-- {{#invoke:Year|get|-3}}     -> [[多子多福大事年表#飞鹰前3年|飞鹰前3年]]
-- {{#invoke:Year|get|1|a}}    -> <span id="飞鹰1年"></span>飞鹰1年（年表页内显式锚点）
function p.get(frame)
    local year = frame.args[1]
    local mode = mw.ustring.lower(frame.args[2] or 'n')

    local label = labelOf(year)
    if label == nil then
        return '<span style="color:#d33">无效纪年：' .. tostring(year) .. '</span>'
    end

    if mode == 'a' then
        return '<span id="' .. label .. '"></span>' .. label
    end

    return '[[' .. PAGE .. '#' .. label .. '|' .. label .. ']]'
end

return p
