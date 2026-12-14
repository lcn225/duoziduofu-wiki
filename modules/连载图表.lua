-- 模块:连载图表
-- 《专题:连载情况》的图表渲染器。全部数字来自 Data:连载/连载数据.json，
-- 本模块不硬编码任何统计值；data 重新生成并推送后，页面图表自动跟着变。
--
-- 为什么是表格而不是 SVG：灰机会过滤正文里的 <svg>/<canvas>/<script>，
-- 也没有 Widget 扩展（内嵌活页面要走 HTML 命名空间 + 开发者权限）。
-- 所以图表一律用 table + 内联样式拼出来，信息等价、移动端还能自适应。
--
-- 调用（页面里写 {{#invoke:连载图表|xxx}}，或 {{连载图表|xxx}}）：
--   kpi       指标卡：章数 / 累计字数 / 章均字 / 最长连更
--   daily     逐日热力图（104 天，7 行 × N 周）
--   hours     24 小时发布分布（竖条）
--   weekday   星期对比（章数 + 章均字，双条）
--   weekheat  星期 × 时段热力
--   dist      单章字数分布（竖条）
--   monthly   逐月（章数 + 章均字，双条）
--   streak    连更条带（按日历比例，断更处留白）
--   more      多更日分布
--   all       以上全部串起来，供沙盒预览
--   check     自检：打印读到的顶层键与各节条目数
--
-- 表格（输出 class="wikitable"，与条目页同款）：
--   lead      首段活句（统计截止 / 正文章数）
--   scope     「数据口径」里的区间与跨度
--   overview  总览
--   slot      时段分布
--   wdtable   星期对比
--   wdslot    星期 × 时段
--   wdband    星期 × 单章字数（合并成三档）
--   gap       章际间隔分布
--   gaplong   最长间隔 Top5
--   band      单章字数分布（表下附四分位）
--   longest   最长十章
--   shortest  最短十章
--   monthlytable  逐月
--   moretable 三更 / 四更明细
--   daystat   按日字数口径的校验

local p = {}

local DATA_TITLE = 'Data:连载/连载数据.json'

-- 配色：跟站内 wikitable 的浅色骨架协调，不用饱和度过高的色
local C = {
	bar     = '#2563eb',   -- 主条
	bar2    = '#93c5fd',   -- 次级条
	track   = '#e5e7eb',   -- 槽
	ink     = '#1f2937',
	gray    = '#6b7280',
	line    = '#d1d5db',
	empty   = '#f3f4f6',
	warn_bg = '#fef2f2',
	warn_bd = '#fca5a5',
	warn_fg = '#991b1b',
}

-- 热力 5 档（0 / 1–3k / 3–5k / 5–7k / 7k+），返回 底色, 字色
local function heatColor(w)
	if not w or w == 0 then return C.empty, '#9ca3af' end
	if w <= 3000 then return '#dbeafe', '#1e3a8a' end
	if w <= 5000 then return '#93c5fd', '#1e3a8a' end
	if w <= 7000 then return '#60a5fa', '#ffffff' end
	return C.bar, '#ffffff'
end

-- ---------------------------------------------------------------- 基础工具

local cache
local trail = {}   -- 每条通道的尝试结果，只给 debug 看

local function mark(msg)
	trail[#trail + 1] = msg
end

-- 依次试三条通道，谁先给出 table 就用谁。
-- 顺序有讲究：mw.huiji.db 是灰机自己的 Data 索引，站内信息框走的就是它，
-- 由它读才会把「本页依赖这个 Data 页」记进链接表，data 一改页面才自动失效；
-- 另两条只是兜底（loadData 只认真 Module 命名空间的 JSON 子页，getContent 不记依赖）。
local function loadData()
	if cache ~= nil then return cache or nil end
	trail = {}

	local function try(tag, fn)
		local okk, got = pcall(fn)
		if not okk then
			mark(tag .. ' → 报错：' .. tostring(got))
			return nil
		end
		if type(got) == 'table' then
			mark(tag .. ' → 成功')
			return got
		end
		mark(tag .. ' → 返回 ' .. type(got))
		return nil
	end

	local d = try('mw.huiji.db.findOne', function()
		return mw.huiji.db.findOne({ ['_id'] = DATA_TITLE })
	end)

	if not d then
		d = try('mw.loadData', function()
			return mw.loadData(DATA_TITLE)
		end)
	end

	if not d then
		d = try('title.getContent', function()
			local t = mw.title.new(DATA_TITLE)
			local txt = t and t:getContent()
			if not txt then error('取不到正文', 0) end
			return mw.text.jsonDecode(txt)
		end)
	end

	cache = d or false
	return cache or nil
end

-- Data 页的 JSON 由 PHP 解析，`{"3": ...}` 这类数字字符串键会被 PHP 转成整数键 3。
-- 所以凡按数字取键，字符串和数字两种都要试；只写 t['3'] 在站上一定取到 nil。
local function nkey(t, k)
	if type(t) ~= 'table' then return nil end
	local v = t[k]
	if v ~= nil then return v end
	return t[tonumber(k)]
end

local function num(n)
	n = tonumber(n) or 0
	if n == math.floor(n) then return tostring(math.floor(n)) end
	return string.format('%.1f', n)
end

-- 459011 → 459,011
local function fmt(n)
	local s = tostring(math.floor((tonumber(n) or 0) + 0.5))
	local k
	repeat
		s, k = s:gsub('^(-?%d+)(%d%d%d)', '%1,%2')
	until k == 0
	return s
end

local function nan() return '<span style="color:' .. C.gray .. '">—</span>' end

local function nodata()
	return '<div style="border:1px solid ' .. C.warn_bd .. ';background:' .. C.warn_bg
		.. ';color:' .. C.warn_fg .. ';padding:8px 10px;font-size:13px;line-height:1.6">'
		.. '图表数据未就绪：读不到 ' .. DATA_TITLE .. '。'
		.. '请确认该 Data 页已在站上且内容为合法 JSON。</div>'
end

local function cap(text)
	return '<div style="font-size:12px;color:' .. C.gray .. ';margin:0 0 4px;font-weight:600">'
		.. text .. '</div>'
end

local function note(text)
	return '<div style="font-size:11px;color:#9ca3af;margin:4px 0 0;line-height:1.6">'
		.. text .. '</div>'
end

local function barCell(ratio, color, height)
	local w = math.floor(ratio * 100 + 0.5)
	if w > 100 then w = 100 end
	if w < 0 then w = 0 end
	height = height or 8
	return '<div style="background:' .. C.track .. ';height:' .. height .. 'px;width:100%">'
		.. '<div style="background:' .. color .. ';height:' .. height .. 'px;width:' .. w .. '%"></div>'
		.. '</div>'
end

-- ---------------------------------------------------------------- 指标卡

function p.kpi()
	local d = loadData()
	if not d then return nodata() end
	local meta = d.meta or {}
	local stats = d.stats or {}
	local streak = stats['连更'] or {}
	local longest = streak[1]
	local cells = {
		{ fmt(meta['正文章数']), '正文章数', '章' },
		{ fmt(meta['累计字数']), '累计字数', '字' },
		{ fmt(meta['章均字数']), '章均字数', '中位 ' .. fmt(meta['章均字数中位']) },
		{ longest and fmt(longest['天']) or '—', '最长连更', '天（' .. (longest and longest['起'] or '') .. ' 起）' },
	}
	local out = { '<table style="border-collapse:separate;border-spacing:6px 0;width:100%;max-width:660px;font-size:12px;line-height:1.3"><tr>' }
	for i = 1, #cells do
		local c = cells[i]
		out[#out + 1] = '<td style="width:25%;padding:10px 12px;border:1px solid #e5e7eb;background:#fafafa;vertical-align:top">'
			.. '<div style="font-size:20px;font-weight:700;color:' .. C.bar .. '">' .. c[1] .. '</div>'
			.. '<div style="color:' .. C.gray .. ';margin-top:4px">' .. c[2]
			.. ' <span style="color:#9ca3af">' .. c[3] .. '</span></div>'
			.. '</td>'
	end
	out[#out + 1] = '</tr></table>'
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 逐日热力

local DOW = { '一', '二', '三', '四', '五', '六', '日' }

local function parseDay(s)
	local y, m, d = string.match(s or '', '^(%d%d%d%d)-(%d%d)-(%d%d)')
	if not y then return nil end
	return tonumber(y), tonumber(m), tonumber(d)
end

-- "2026-09-01" → 1（周一）… 7（周日）
local function weekdayOf(s)
	local y, m, d = parseDay(s)
	if not y then return nil end
	local t = os.time({ year = y, month = m, day = d, hour = 12 })
	local w = tonumber(os.date('%w', t))   -- 0=周日
	return (w == 0) and 7 or w
end

local function dayRange(from, to)
	local y1, m1, d1 = parseDay(from)
	local y2, m2, d2 = parseDay(to)
	if not y1 or not y2 then return {} end
	local t0 = os.time({ year = y1, month = m1, day = d1, hour = 12 })
	local t1 = os.time({ year = y2, month = m2, day = d2, hour = 12 })
	local list = {}
	local t = t0
	while t <= t1 do
		list[#list + 1] = os.date('%Y-%m-%d', t)
		t = t + 86400
	end
	return list
end

-- 逐日聚合：date → { n=章数, w=字数 }
local function dailyAgg(d)
	local map = {}
	local chapters = d.chapters or {}
	for i = 1, #chapters do
		local c = chapters[i]
		local t = c['首发时间']
		if t then
			local day = string.sub(t, 1, 10)
			local r = map[day]
			if not r then r = { n = 0, w = 0 }; map[day] = r end
			r.n = r.n + 1
			r.w = r.w + (tonumber(c['字数']) or 0)
		end
	end
	return map
end

function p.daily()
	local d = loadData()
	if not d then return nodata() end
	local meta = d.meta or {}
	local from = meta['区间起'] and string.sub(meta['区间起'], 1, 10)
	local to = meta['区间止'] and string.sub(meta['区间止'], 1, 10)
	if not from or not to then return nodata() end

	local days = dayRange(from, to)
	if #days == 0 then return nodata() end
	local map = dailyAgg(d)

	-- 按周排格：列=周，行=周一…周日
	local grid = {}
	local col = 1
	local row = weekdayOf(days[1]) or 1
	for i = 1, #days do
		local day = days[i]
		grid[col] = grid[col] or {}
		grid[col][row] = day
		row = row + 1
		if row > 7 then row = 1; col = col + 1 end
	end

	local out = {}
	out[#out + 1] = cap('逐日发布热力（' .. from .. ' 至 ' .. to .. '，共 ' .. fmt(#days) .. ' 天）')
	out[#out + 1] = '<table style="border-collapse:collapse;font-size:10px;line-height:1"><tr>'
		.. '<td style="padding:0 4px 0 0;color:' .. C.gray .. ';text-align:right;white-space:nowrap"></td>'
	for w = 1, col do
		out[#out + 1] = '<td style="width:17px;height:12px"></td>'
	end
	out[#out + 1] = '</tr>'
	for r = 1, 7 do
		out[#out + 1] = '<tr><td style="padding:0 4px 0 0;color:' .. C.gray .. ';text-align:right;white-space:nowrap">'
			.. DOW[r] .. '</td>'
		for c = 1, col do
			local day = (grid[c] or {})[r]
			if not day then
				out[#out + 1] = '<td style="width:17px;height:17px"></td>'
			else
				local rec = map[day] or { n = 0, w = 0 }
				local bg = heatColor(rec.w)
				local tip = string.sub(day, 6, 10) .. ' 周' .. DOW[r]
					.. ' · ' .. fmt(rec.n) .. ' 章 · ' .. fmt(rec.w) .. ' 字'
				out[#out + 1] = '<td style="width:17px;height:17px;padding:0;border:1px solid #ffffff;background:'
					.. bg .. '" title="' .. tip .. '"></td>'
			end
		end
		out[#out + 1] = '</tr>'
	end
	out[#out + 1] = '</table>'

	-- 图例
	local legend = { { 0, '无更新' }, { 1500, '1–3 千' }, { 4000, '3–5 千' }, { 6000, '5–7 千' }, { 9000, '7 千以上' } }
	out[#out + 1] = '<div style="font-size:10px;color:' .. C.gray .. ';margin-top:4px">'
	for i = 1, #legend do
		local bg = heatColor(legend[i][1])
		out[#out + 1] = '<span style="display:inline-block;width:10px;height:10px;background:' .. bg
			.. ';border:1px solid #ffffff;margin:0 3px 0 6px;vertical-align:-1px"></span>' .. legend[i][2]
	end
	out[#out + 1] = '</div>'
	out[#out + 1] = note('每格一天，深浅=当日正文字数，鼠标悬停看章数。空白格在区间外。')
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 24 小时

function p.hours()
	local d = loadData()
	if not d then return nodata() end
	local hours = (d.stats or {})['小时'] or {}
	local max, vals = 1, {}
	for i = 0, 23 do
		local v = tonumber(nkey(hours, i)) or 0
		vals[i] = v
		if v > max then max = v end
	end

	local out = {}
	out[#out + 1] = cap('按发布小时分布（章数，共 ' .. fmt(d.meta and d.meta['正文章数']) .. ' 章）')
	out[#out + 1] = '<table style="border-collapse:collapse;table-layout:fixed;width:576px;max-width:100%;font-size:9px;line-height:1"><tr>'
	for i = 0, 23 do
		local v = vals[i]
		local h = math.floor(v / max * 92 + 0.5)
		if v > 0 and h < 3 then h = 3 end
		if v == 0 then h = 1 end   -- 零值留一条底痕，横轴看起来是连续的
		out[#out + 1] = '<td style="padding:0 1px;vertical-align:bottom;text-align:center">'
			.. '<div style="color:' .. C.ink .. ';padding-bottom:1px">' .. (v > 0 and num(v) or '') .. '</div>'
			.. '<div style="height:' .. h .. 'px;background:' .. (v > 0 and C.bar or C.track) .. '"></div>'
			.. '</td>'
	end
	out[#out + 1] = '</tr><tr>'
	for i = 0, 23 do
		out[#out + 1] = '<td style="padding:0 1px;text-align:center;color:' .. C.gray .. ';padding-top:2px">'
			.. (i % 2 == 0 and num(i) or '') .. '</td>'
	end
	out[#out + 1] = '</tr></table>'
	out[#out + 1] = note('横轴为北京时间 0–23 时（隔一个标一次）；竖条高度按章数等比。')
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 星期对比

function p.weekday()
	local d = loadData()
	if not d then return nodata() end
	local st = (d.stats or {})['星期'] or {}

	local maxN, maxW = 1, 1
	for i = 1, 7 do
		local r = st[DOW[i]]
		if r then
			local n = tonumber(r['章数']) or 0
			local w = tonumber(r['章均字数']) or 0
			if n > maxN then maxN = n end
			if w > maxW then maxW = w end
		end
	end

	local out = {}
	out[#out + 1] = cap('星期对比（上条=章数，下条=章均字数）')
	out[#out + 1] = '<table style="border-collapse:collapse;table-layout:fixed;width:100%;max-width:640px;font-size:11px;line-height:1.35">'
	for i = 1, 7 do
		local r = st[DOW[i]]
		out[#out + 1] = '<tr>'
			.. '<td style="width:28px;color:' .. C.gray .. ';white-space:nowrap">周' .. DOW[i] .. '</td>'
			.. '<td style="padding:2px 0">'
			.. '<div style="padding:1px 0">' .. barCell((r and tonumber(r['章数']) or 0) / maxN, C.bar) .. '</div>'
			.. '<div style="padding:1px 0">' .. barCell((r and tonumber(r['章均字数']) or 0) / maxW, C.bar2) .. '</div>'
			.. '</td>'
			.. '<td style="width:104px;text-align:right;color:' .. C.ink .. ';white-space:nowrap;font-size:10px">'
			.. (r and (fmt(r['章数']) .. ' 章 · ' .. fmt(r['章均字数']) .. ' 字') or nan())
			.. '</td>'
			.. '</tr>'
	end
	out[#out + 1] = '</table>'
	out[#out + 1] = note('两条各自归一化（章数对齐最大值、章均字对齐最大值），只比形状不比长度。')
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 星期 × 时段

local PERIODS = { '凌晨', '上午', '中午', '晚间' }

function p.weekheat()
	local d = loadData()
	if not d then return nodata() end
	local st = (d.stats or {})['星期'] or {}

	local max = 1
	for i = 1, 7 do
		local r = st[DOW[i]]
		if r and r['时段'] then
			for j = 1, #PERIODS do
				local v = tonumber(r['时段'][PERIODS[j]]) or 0
				if v > max then max = v end
			end
		end
	end

	local out = {}
	out[#out + 1] = cap('星期 × 时段（章数）')
	out[#out + 1] = '<table style="border-collapse:collapse;font-size:11px;line-height:1.3">'
	out[#out + 1] = '<tr><td></td>'
	for j = 1, #PERIODS do
		out[#out + 1] = '<td style="padding:2px 6px;color:' .. C.gray .. ';text-align:center">' .. PERIODS[j] .. '</td>'
	end
	out[#out + 1] = '</tr>'
	for i = 1, 7 do
		local r = st[DOW[i]]
		out[#out + 1] = '<tr><td style="padding:2px 6px 2px 0;color:' .. C.gray .. ';white-space:nowrap">周' .. DOW[i] .. '</td>'
		for j = 1, #PERIODS do
			local v = r and tonumber(r['时段'] and r['时段'][PERIODS[j]]) or 0
			v = v or 0
			-- 用章数换算成「字数档」喂 heatColor，视觉上沿用同一套色阶
			local bg, fg
			if v > 0 then
				bg, fg = heatColor(1000 + (v / max) * 8000)
			else
				bg, fg = heatColor(0)
			end
			out[#out + 1] = '<td style="padding:4px 0;width:52px;text-align:center;background:' .. bg
				.. ';color:' .. fg .. ';font-weight:600">' .. num(v) .. '</td>'
		end
		out[#out + 1] = '</tr>'
	end
	out[#out + 1] = '</table>'
	out[#out + 1] = note('颜色深浅按本表最大值等比；空格为 0 章。')
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 单章字数分布

local DIST_ORDER = { '2500以下', '2500-3000', '3000-3500', '3500-4000', '4000以上' }
local DIST_LABEL = { '2,500 以下', '2,500–3,000', '3,000–3,500', '3,500–4,000', '4,000 以上' }

function p.dist()
	local d = loadData()
	if not d then return nodata() end
	local dist = ((d.stats or {})['字数'] or {})['分布'] or {}

	local max, total = 1, 0
	for i = 1, #DIST_ORDER do
		local v = tonumber(dist[DIST_ORDER[i]]) or 0
		total = total + v
		if v > max then max = v end
	end
	if total == 0 then return nodata() end

	local out = {}
	out[#out + 1] = cap('单章字数分布（共 ' .. fmt(total) .. ' 章）')
	out[#out + 1] = '<table style="border-collapse:collapse;table-layout:fixed;width:100%;max-width:640px;font-size:10px;line-height:1"><tr>'
	for i = 1, #DIST_ORDER do
		local v = tonumber(dist[DIST_ORDER[i]]) or 0
		local h = math.floor(v / max * 92 + 0.5)
		if v > 0 and h < 3 then h = 3 end
		out[#out + 1] = '<td style="width:20%;padding:0 3px;vertical-align:bottom;text-align:center">'
			.. '<div style="color:' .. C.ink .. ';padding-bottom:1px">' .. num(v) .. '</div>'
			.. '<div style="height:' .. h .. 'px;background:' .. C.bar .. '"></div>'
			.. '</td>'
	end
	out[#out + 1] = '</tr><tr>'
	for i = 1, #DIST_ORDER do
		out[#out + 1] = '<td style="padding:3px 3px 0;text-align:center;color:' .. C.gray .. '">' .. DIST_LABEL[i] .. '</td>'
	end
	out[#out + 1] = '</tr></table>'
	out[#out + 1] = note('纵条高度按章数等比；上限档「4,000 以上」只有少数孤峰。')
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 逐月

function p.monthly()
	local d = loadData()
	if not d then return nodata() end
	local months = (d.stats or {})['月度'] or {}
	local keys = {}
	for k in pairs(months) do keys[#keys + 1] = k end
	table.sort(keys)
	if #keys == 0 then return nodata() end

	local maxN, maxW = 1, 1
	for i = 1, #keys do
		local r = months[keys[i]] or {}
		local n = tonumber(r['章数']) or 0
		local w = tonumber(r['章均字数']) or 0
		if n > maxN then maxN = n end
		if w > maxW then maxW = w end
	end

	local out = {}
	out[#out + 1] = cap('逐月节奏（上条=章数，下条=章均字数）')
	out[#out + 1] = '<table style="border-collapse:collapse;table-layout:fixed;width:100%;max-width:640px;font-size:11px;line-height:1.35">'
	for i = 1, #keys do
		local r = months[keys[i]] or {}
		out[#out + 1] = '<tr>'
			.. '<td style="width:64px;color:' .. C.gray .. ';white-space:nowrap">' .. keys[i] .. '</td>'
			.. '<td style="padding:2px 0">'
			.. '<div style="padding:1px 0">' .. barCell((tonumber(r['章数']) or 0) / maxN, C.bar) .. '</div>'
			.. '<div style="padding:1px 0">' .. barCell((tonumber(r['章均字数']) or 0) / maxW, C.bar2) .. '</div>'
			.. '</td>'
			.. '<td style="width:118px;text-align:right;color:' .. C.ink .. ';white-space:nowrap;font-size:10px">'
			.. fmt(r['章数']) .. ' 章 · ' .. fmt(r['章均字数']) .. ' 字</td>'
			.. '</tr>'
	end
	out[#out + 1] = '</table>'
	out[#out + 1] = note('末月为不完整月（截至统计截止日）。')
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 连更条带

function p.streak()
	local d = loadData()
	if not d then return nodata() end
	local segs = (d.stats or {})['连更'] or {}
	if #segs == 0 then return nodata() end

	-- 按日历比例铺：段之间插入断更日
	local sorted = {}
	for i = 1, #segs do sorted[i] = segs[i] end
	table.sort(sorted, function(a, b) return (a['起'] or '') < (b['起'] or '') end)

	local total = 0
	for i = 1, #sorted do total = total + (tonumber(sorted[i]['天']) or 0) end
	-- 断更日天数
	local gaps = 0
	local meta = d.meta or {}
	local span = tonumber(meta['跨度天数']) or total
	gaps = span - total
	if gaps < 0 then gaps = 0 end
	local unit = 100 / (total + gaps)

	local out = {}
	out[#out + 1] = cap('连更条带（按日历比例，留白=当天无更新；共 ' .. fmt(span) .. ' 天）')
	out[#out + 1] = '<table style="border-collapse:collapse;table-layout:fixed;width:100%;max-width:660px;font-size:10px;line-height:1.2"><tr>'

	local prevEnd
	for i = 1, #sorted do
		local s = sorted[i]
		local days = tonumber(s['天']) or 0
		-- 与上一段之间空出断更天数
		if prevEnd then
			local y1, m1, d1 = parseDay(prevEnd)
			local y2, m2, d2 = parseDay(s['起'])
			if y1 and y2 then
				local gapDays = math.floor((os.time({ year = y2, month = m2, day = d2, hour = 12 })
					- os.time({ year = y1, month = m1, day = d1, hour = 12 })) / 86400) - 1
				if gapDays > 0 then
					out[#out + 1] = '<td style="width:' .. string.format('%.2f', gapDays * unit)
						.. '%;background:#f9fafb;border-left:1px solid #ffffff;border-right:1px solid #ffffff"></td>'
				end
			end
		end
		local shade = (days >= 30) and C.bar or ((days >= 7) and '#3b82f6' or C.bar2)
		local label = (days >= 13) and (num(days) .. ' 天') or ''
		out[#out + 1] = '<td style="width:' .. string.format('%.2f', days * unit)
			.. '%;background:' .. shade .. ';color:#ffffff;text-align:center;padding:5px 0;white-space:nowrap">'
			.. label .. '</td>'
		prevEnd = s['止']
	end
	out[#out + 1] = '</tr></table>'

	-- 明细表
	out[#out + 1] = '<table style="border-collapse:collapse;font-size:11px;line-height:1.5;margin-top:4px">'
	out[#out + 1] = '<tr style="color:' .. C.gray .. '"><td style="padding:1px 10px 1px 0">长度</td>'
		.. '<td style="padding:1px 10px 1px 0">起止</td>'
		.. '<td style="padding:1px 10px 1px 0">章数</td>'
		.. '<td style="padding:1px 0">字数</td></tr>'
	for i = 1, #sorted do
		local s = sorted[i]
		out[#out + 1] = '<tr><td style="padding:1px 10px 1px 0;font-weight:600">' .. fmt(s['天']) .. ' 天</td>'
			.. '<td style="padding:1px 10px 1px 0;color:' .. C.gray .. '">' .. (s['起'] or '') .. ' 至 ' .. (s['止'] or '') .. '</td>'
			.. '<td style="padding:1px 10px 1px 0">' .. fmt(s['章数']) .. '</td>'
			.. '<td style="padding:1px 0">' .. fmt(s['字数']) .. '</td></tr>'
	end
	out[#out + 1] = '</table>'
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 多更日

function p.more()
	local d = loadData()
	if not d then return nodata() end
	local more = (d.stats or {})['多更'] or {}
	local dist = more['日数分布'] or {}

	local order, labels = { '1', '2', '3', '4' }, { '单更', '双更', '三更', '四更' }
	local max, total = 1, 0
	for i = 1, #order do
		local v = tonumber(nkey(dist, order[i])) or 0
		total = total + v
		if v > max then max = v end
	end
	if total == 0 then return nodata() end

	local out = {}
	out[#out + 1] = cap('更新日节奏（共 ' .. fmt(total) .. ' 个更新日）')
	out[#out + 1] = '<table style="border-collapse:collapse;table-layout:fixed;width:100%;max-width:560px;font-size:11px;line-height:1.4">'
	for i = 1, #order do
		local v = tonumber(nkey(dist, order[i])) or 0
		local pct = total > 0 and (v / total * 100) or 0
		out[#out + 1] = '<tr><td style="width:44px;color:' .. C.gray .. ';white-space:nowrap">' .. labels[i] .. '</td>'
			.. '<td style="padding:2px 0">' .. barCell(v / max, i <= 2 and C.bar or C.bar2) .. '</td>'
			.. '<td style="width:96px;text-align:right;white-space:nowrap;font-size:10px">'
			.. fmt(v) .. ' 天（' .. num(math.floor(pct * 10 + 0.5) / 10) .. '%）</td></tr>'
	end
	out[#out + 1] = '</table>'
	out[#out + 1] = note('「多更日」合计 ' .. fmt((tonumber(nkey(dist, '2')) or 0) + (tonumber(nkey(dist, '3')) or 0) + (tonumber(nkey(dist, '4')) or 0))
		.. ' 天；多更靠加章数，单章并未写短。')
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 表格（wikitable）
-- 页面里的统计表全部由这里生成，用站内 class="wikitable" 保持与条目页同款外观。
-- 目的：data 一更新，图和表一起变，页面不再手抄任何数字。

local PERIOD_LABEL = {
	['凌晨'] = '凌晨 0—6 时',
	['上午'] = '上午 6—12 时',
	['中午'] = '中午 12—18 时',
	['晚间'] = '晚间 18—24 时',
}

local function md(s)          -- 2026-12-14 → 12-14
	return string.sub(tostring(s or ''), 6, 10)
end

local function clock(v)       -- 11.0 → 11:00；12.39 → 12:23
	v = tonumber(v)
	if not v then return '—' end
	local h = math.floor(v)
	local m = math.floor((v - h) * 60 + 0.5)
	if m >= 60 then h, m = h + 1, 0 end
	return string.format('%02d:%02d', h, m)
end

local function pct(a, b)
	if not b or b == 0 then return '—' end
	return string.format('%.1f%%', a / b * 100)
end

local function esc(s)
	s = tostring(s or ''):gsub('|', '&#124;')
	s = s:gsub('\n', ' ')
	return s
end

local function chWordMap(d)
	local m = {}
	for _, c in ipairs(d.chapters or {}) do
		m[tonumber(c['章']) or 0] = tonumber(c['字数']) or 0
	end
	return m
end

-- 页面首段与「数据口径」的活句子：只吐纯文本，供正文嵌在句子里
function p.lead()
	local d = loadData()
	if not d then return '数据未就绪' end
	local meta = d.meta or {}
	local extra = meta['非正文条目'] or {}
	return '统计依据起点官方章节目录所载「首发时间」与「章节字数」，数据截至 '
		.. string.sub(tostring(meta['统计截止'] or ''), 1, 10) .. '；正文共 '
		.. fmt(meta['正文章数']) .. ' 章'
		.. (#extra > 0 and ('，另有上架感言等非正文条目 ' .. fmt(#extra) .. ' 篇。') or '。')
end

function p.scope()
	local d = loadData()
	if not d then return '数据未就绪' end
	local meta = d.meta or {}
	return string.sub(tostring(meta['区间起'] or ''), 1, 16) .. ' 至 '
		.. string.sub(tostring(meta['区间止'] or ''), 1, 16) .. '，跨 '
		.. fmt(meta['跨度天数']) .. ' 个自然日。'
end

function p.overview()
	local d = loadData()
	if not d then return nodata() end
	local meta, stats = d.meta or {}, d.stats or {}
	local gap = stats['间隔'] or {}
	local streak = (stats['连更'] or {})[1] or {}
	local wmax = ((stats['字数'] or {})['最长10章'] or {})[1] or {}
	local wmin = ((stats['字数'] or {})['最短10章'] or {})[1] or {}

	local mdist = (stats['多更'] or {})['日数分布'] or {}
	local topN, topDay = 0, nil
	for k in pairs(mdist) do
		local n = tonumber(k) or 0
		if n > topN then topN = n end
	end
	if topN >= 2 then
		local rec = nkey((stats['多更'] or {})['记录'], topN)
		if rec and rec[1] then topDay = rec[1]['日期'] end
	end

	local rows = {
		{ '正文章数', fmt(meta['正文章数']) },
		{ '覆盖自然日', fmt(meta['跨度天数']) .. '（有更新 ' .. fmt(meta['有更新日'])
			.. '，无更新 ' .. fmt(#(meta['无更新日'] or {})) .. '）' },
		{ '累计字数', fmt(meta['累计字数']) },
		{ '章均字数', fmt(meta['章均字数']) .. '（中位 ' .. fmt(meta['章均字数中位'])
			.. '，标准差 ' .. fmt(meta['字数标准差']) .. '）' },
		{ '章际中位间隔', num(gap['中位小时']) .. ' 小时' },
		{ '最长连更', fmt(streak['天']) .. ' 天（' .. md(streak['起']) .. ' 至 ' .. md(streak['止']) .. '）' },
		{ '单章字数极值', fmt(wmax['字数']) .. '（章 ' .. fmt(wmax['章']) .. '）／'
			.. fmt(wmin['字数']) .. '（章 ' .. fmt(wmin['章']) .. '）' },
		{ '单日最多更新', fmt(topN) .. ' 章' .. (topDay and ('（' .. md(topDay) .. '）') or '') },
	}

	local out = { '{| class="wikitable"', '! 指标 !! 数值', '|-' }
	for i = 1, #rows do
		out[#out + 1] = '| ' .. rows[i][1] .. ' || ' .. rows[i][2]
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'

	local none = meta['无更新日'] or {}
	if #none > 0 then
		local labels = {}
		for i = 1, #none do labels[i] = md(none[i]) end
		out[#out + 1] = note('无更新日：' .. table.concat(labels, '、') .. '，均在开更首月。')
	end
	return table.concat(out, '\n')
end

function p.slot()
	local d = loadData()
	if not d then return nodata() end
	local slot = (d.stats or {})['时段'] or {}
	local totalC, totalW = 0, 0
	for _, k in ipairs(PERIODS) do
		local r = slot[k] or {}
		totalC = totalC + (tonumber(r['章数']) or 0)
		totalW = totalW + (tonumber(r['字数']) or 0)
	end

	local out = {
		'{| class="wikitable"',
		'! 时段 !! 章数 !! 章数占比 !! 字数 !! 字数占比',
		'|-',
	}
	for _, k in ipairs(PERIODS) do
		local r = slot[k] or {}
		out[#out + 1] = '| ' .. (PERIOD_LABEL[k] or k) .. ' || ' .. fmt(r['章数'])
			.. ' || ' .. pct(tonumber(r['章数']) or 0, totalC)
			.. ' || ' .. fmt(r['字数']) .. ' || ' .. pct(tonumber(r['字数']) or 0, totalW)
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

function p.wdtable()
	local d = loadData()
	if not d then return nodata() end
	local st = (d.stats or {})['星期'] or {}
	local total = 0
	for i = 1, 7 do total = total + (tonumber((st[DOW[i]] or {})['章数']) or 0) end

	local out = {
		'{| class="wikitable"',
		'! 星期 !! 章数 !! 占比 !! 总字数 !! 章均字 !! 平均发布 !! 单更日 !! 多更日',
		'|-',
	}
	for i = 1, 7 do
		local r = st[DOW[i]] or {}
		out[#out + 1] = '| ' .. DOW[i] .. ' || ' .. fmt(r['章数'])
			.. ' || ' .. pct(tonumber(r['章数']) or 0, total)
			.. ' || ' .. fmt(r['总字数']) .. ' || ' .. fmt(r['章均字数'])
			.. ' || ' .. clock(r['平均发布钟点'])
			.. ' || ' .. fmt(r['单更日']) .. ' || ' .. fmt(r['多更日'])
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

function p.wdslot()
	local d = loadData()
	if not d then return nodata() end
	local st = (d.stats or {})['星期'] or {}

	local out = {
		'{| class="wikitable"',
		'! 星期 !! 凌晨 !! 上午 !! 中午 !! 晚间',
		'|-',
	}
	for i = 1, 7 do
		local r = st[DOW[i]] or {}
		local s = r['时段'] or {}
		out[#out + 1] = '| ' .. DOW[i]
			.. ' || ' .. fmt(s['凌晨']) .. ' || ' .. fmt(s['上午'])
			.. ' || ' .. fmt(s['中午']) .. ' || ' .. fmt(s['晚间'])
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

-- 页面原表是三档（2500 以下 / 2500—3500 / 3500 以上），data 是五档，这里按档合并
function p.wdband()
	local d = loadData()
	if not d then return nodata() end
	local st = (d.stats or {})['星期'] or {}

	local out = {
		'{| class="wikitable"',
		'! 星期 !! 2500 以下 !! 2500—3500 !! 3500 以上',
		'|-',
	}
	for i = 1, 7 do
		local r = st[DOW[i]] or {}
		local b = r['字数段'] or {}
		local lo = tonumber(b['2500以下']) or 0
		local mid = (tonumber(b['2500-3000']) or 0) + (tonumber(b['3000-3500']) or 0)
		local hi = (tonumber(b['3500-4000']) or 0) + (tonumber(b['4000以上']) or 0)
		out[#out + 1] = '| ' .. DOW[i] .. ' || ' .. fmt(lo) .. ' || ' .. fmt(mid) .. ' || ' .. fmt(hi)
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

function p.gap()
	local d = loadData()
	if not d then return nodata() end
	local gap = (d.stats or {})['间隔'] or {}
	local dist = gap['分布'] or {}
	local order = { '12小时以内', '12-24小时', '24-36小时', '36-48小时', '48小时以上' }
	local labels = { '12 小时以内', '12—24 小时', '24—36 小时', '36—48 小时', '48 小时以上' }
	local total = tonumber(gap['次数']) or 0

	local out = {
		'{| class="wikitable"',
		'! 相邻章间隔 !! 次数 !! 占比',
		'|-',
	}
	for i = 1, #order do
		local v = tonumber(dist[order[i]]) or 0
		if v > 0 then
			out[#out + 1] = '| ' .. labels[i] .. ' || ' .. fmt(v) .. ' || ' .. pct(v, total)
			out[#out + 1] = '|-'
		end
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

function p.gaplong()
	local d = loadData()
	if not d then return nodata() end
	local tops = ((d.stats or {})['间隔'] or {})['最长TOP10'] or {}
	if #tops == 0 then return nodata() end

	local out = {
		'{| class="wikitable"',
		'! 章号 !! 间隔 !! 首发时间',
		'|-',
	}
	for i = 1, math.min(5, #tops) do
		local r = tops[i]
		out[#out + 1] = '| ' .. fmt(r['前章']) .. ' → ' .. fmt(r['后章'])
			.. ' || ' .. string.format('%.1f', (tonumber(r['小时']) or 0) / 24) .. ' 天'
			.. ' || ' .. md(r['前时间']) .. ' ' .. string.sub(tostring(r['前时间'] or ''), 12, 16)
			.. ' → ' .. md(r['后时间']) .. ' ' .. string.sub(tostring(r['后时间'] or ''), 12, 16)
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

function p.band()
	local d = loadData()
	if not d then return nodata() end
	local dist = ((d.stats or {})['字数'] or {})['分布'] or {}
	local meta = d.meta or {}

	local total = 0
	for i = 1, #DIST_ORDER do total = total + (tonumber(dist[DIST_ORDER[i]]) or 0) end

	local out = {
		'{| class="wikitable"',
		'! 单章字数 !! 章数 !! 占比',
		'|-',
	}
	for i = 1, #DIST_ORDER do
		local v = tonumber(dist[DIST_ORDER[i]]) or 0
		out[#out + 1] = '| ' .. DIST_LABEL[i] .. ' || ' .. fmt(v) .. ' || ' .. pct(v, total)
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'

	local q = meta['字数四分位'] or {}
	if #q == 3 then
		out[#out + 1] = note('四分位点 ' .. fmt(q[1]) .. '、' .. fmt(q[2]) .. '、' .. fmt(q[3])
			.. ' 字；四分位距 ' .. fmt((tonumber(q[3]) or 0) - (tonumber(q[1]) or 0)) .. ' 字。')
	end
	return table.concat(out, '\n')
end

local function topTable(list, cap_text)
	if not list or #list == 0 then return nodata() end
	local out = {
		'{| class="wikitable"',
		'! 章号 !! 标题 !! 字数 !! 日期 !! 星期 !! 时刻',
		'|-',
	}
	for i = 1, #list do
		local r = list[i]
		out[#out + 1] = '| ' .. fmt(r['章']) .. ' || ' .. esc(r['标题'])
			.. ' || ' .. fmt(r['字数']) .. ' || ' .. md(r['日期'])
			.. ' || ' .. (r['星期'] or '') .. ' || ' .. (r['时刻'] or '')
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

function p.longest()
	local d = loadData()
	if not d then return nodata() end
	return topTable(((d.stats or {})['字数'] or {})['最长10章'])
end

function p.shortest()
	local d = loadData()
	if not d then return nodata() end
	return topTable(((d.stats or {})['字数'] or {})['最短10章'])
end

function p.monthlytable()
	local d = loadData()
	if not d then return nodata() end
	local months = (d.stats or {})['月度'] or {}
	local keys = {}
	for k in pairs(months) do keys[#keys + 1] = k end
	table.sort(keys)
	if #keys == 0 then return nodata() end

	local cutoff = tostring((d.meta or {})['统计截止'] or '')
	local lastMonth = string.sub(cutoff, 1, 7)
	local lastDay = tonumber(string.sub(cutoff, 9, 10)) or 0

	local out = {
		'{| class="wikitable"',
		'! 月份 !! 章数 !! 总字数 !! 章均字 !! 更新日 !! 多更日 !! 平均发布',
		'|-',
	}
	for i = 1, #keys do
		local r = months[keys[i]] or {}
		local label = keys[i]
		if keys[i] == lastMonth and lastDay > 0 then
			label = label .. '（至 ' .. fmt(lastDay) .. ' 日）'
		end
		out[#out + 1] = '| ' .. label .. ' || ' .. fmt(r['章数'])
			.. ' || ' .. fmt(r['总字数']) .. ' || ' .. fmt(r['章均字数'])
			.. ' || ' .. fmt(r['更新日']) .. ' || ' .. fmt(r['多更日'])
			.. ' || ' .. clock(r['平均发布钟点'])
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	out[#out + 1] = note('末月为不完整月（截至统计截止日）。')
	return table.concat(out, '\n')
end

-- 三更、四更日的逐章明细（双更日太多，只列表不列明细）
function p.moretable()
	local d = loadData()
	if not d then return nodata() end
	local rec = ((d.stats or {})['多更'] or {})['记录'] or {}
	local wmap = chWordMap(d)

	local out = {
		'{| class="wikitable"',
		'! 更数 !! 日期 !! 章号 !! 各章字数 !! 当日合计',
		'|-',
	}
	local wrote = 0
	for _, n in ipairs({ '3', '4' }) do
		local list = nkey(rec, n) or {}
		for i = 1, #list do
			local r = list[i]
			local cs, ws = {}, {}
			for j = 1, #(r['章'] or {}) do
				local no = tonumber(r['章'][j]) or 0
				cs[#cs + 1] = fmt(no)
				ws[#ws + 1] = fmt(wmap[no])
			end
			out[#out + 1] = '| ' .. n .. ' 更 || ' .. md(r['日期'])
				.. ' || ' .. table.concat(cs, ' / ')
				.. ' || ' .. table.concat(ws, ' / ')
				.. ' || ' .. fmt(r['字数'])
			out[#out + 1] = '|-'
			wrote = wrote + 1
		end
	end
	if wrote == 0 then
		-- 数据读到了、只是这段时间没有三更／四更日；不能报成「数据未就绪」
		return note('统计区间内没有三更或四更的更新日。')
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

-- 按「日字数」口径的校验表
function p.daystat()
	local d = loadData()
	if not d then return nodata() end
	local more = (d.stats or {})['多更'] or {}
	local day = more['日字数'] or {}
	local lo, hi = day['最低'] or {}, day['最高'] or {}

	local rows = {
		{ '更新日数', fmt((d.meta or {})['有更新日']) },
		{ '日字数平均', fmt(day['平均']) },
		{ '日字数中位', fmt(day['中位']) },
		{ '最低', fmt(lo[1]) .. (lo[2] and ('（' .. md(lo[2]) .. '）') or '') },
		{ '最高', fmt(hi[1]) .. (hi[2] and ('（' .. md(hi[2]) .. '）') or '') },
		{ '单更日章均', fmt(more['单更章均字']) },
		{ '多更日章均', fmt(more['多更章均字']) },
	}

	local out = { '{| class="wikitable"', '! 指标 !! 数值', '|-' }
	for i = 1, #rows do
		out[#out + 1] = '| ' .. rows[i][1] .. ' || ' .. rows[i][2]
		out[#out + 1] = '|-'
	end
	out[#out] = nil
	out[#out + 1] = '|}'
	return table.concat(out, '\n')
end

-- ---------------------------------------------------------------- 汇总

function p.all()
	local blocks = {
		p.kpi(), p.daily(), p.hours(), p.weekday(), p.weekheat(),
		p.dist(), p.monthly(), p.streak(), p.more(),
	}
	local out = {}
	for i = 1, #blocks do
		out[#out + 1] = '<div style="margin:0 0 18px">' .. blocks[i] .. '</div>'
	end
	return table.concat(out, '')
end

-- ---------------------------------------------------------------- 自检

function p.check()
	local d = loadData()
	if not d then
		return '<pre style="font-size:12px;line-height:1.6">读不到 ' .. DATA_TITLE
			.. '\n\n排查顺序：\n1. 该 Data 页是否已在站上（不是红链）\n'
			.. '2. 内容模型是否为 JSON、能否被 mw.text.jsonDecode 解析\n'
			.. '3. 标题是否写作 Data:连载/连载数据.json（注意是全角斜杠还是半角）</pre>'
	end

	local keys = {}
	for k in pairs(d) do keys[#keys + 1] = tostring(k) end
	table.sort(keys)

	local function sizeOf(v)
		if type(v) ~= 'table' then return tostring(v) end
		local n = 0
		for _ in ipairs(v) do n = n + 1 end
		if n > 0 then return '数组 ' .. n .. ' 项' end
		local m = 0
		for _ in pairs(v) do m = m + 1 end
		return m .. ' 个键'
	end

	local lines = {
		'数据页：' .. DATA_TITLE,
		'顶层键：' .. table.concat(keys, ' / '),
		'chapters：' .. sizeOf(d.chapters),
		'stats：' .. sizeOf(d.stats),
		'meta：' .. sizeOf(d.meta),
		'meta.正文章数 = ' .. tostring((d.meta or {})['正文章数']),
		'meta.区间 = ' .. tostring((d.meta or {})['区间起']) .. ' → ' .. tostring((d.meta or {})['区间止']),
		'stats.连更段数 = ' .. tostring(#((d.stats or {})['连更'] or {})),
	}
	return '<pre style="font-size:12px;line-height:1.7">' .. table.concat(lines, '\n') .. '</pre>'
end

-- 诊断：三条读法分别成没成、标题认成什么、Data 页内容模型是什么。
-- 数据出问题时先用它，比猜快。
function p.debug()
	local d = loadData()
	local okc, t = pcall(mw.title.new, DATA_TITLE)
	local lines = {
		'DATA_TITLE = ' .. DATA_TITLE,
		'最终读到数据：' .. (d and '是' or '否'),
		'',
		'通道尝试：',
	}
	if #trail == 0 then lines[#lines + 1] = '  （未执行，缓存已命中）' end
	for i = 1, #trail do lines[#lines + 1] = '  ' .. i .. '. ' .. trail[i] end

	if okc and t then
		lines[#lines + 1] = ''
		lines[#lines + 1] = '标题：' .. tostring(t.prefixedText)
		lines[#lines + 1] = '  exists = ' .. tostring(t.exists)
		lines[#lines + 1] = '  namespace = ' .. tostring(t.namespace)
		local okm, cm = pcall(function() return t.contentModel end)
		lines[#lines + 1] = '  contentModel = ' .. (okm and tostring(cm) or '取不到')
		local okg, txt = pcall(function() return t:getContent() end)
		lines[#lines + 1] = '  getContent = ' .. (not okg and '报错'
			or (txt and ('长度 ' .. #txt) or 'nil'))
	else
		lines[#lines + 1] = ''
		lines[#lines + 1] = 'mw.title.new 直接报错：' .. tostring(t)
	end

	if d then
		local keys = {}
		for k in pairs(d) do keys[#keys + 1] = tostring(k) end
		table.sort(keys)
		lines[#lines + 1] = ''
		lines[#lines + 1] = '顶层键：' .. table.concat(keys, ' / ')
		lines[#lines + 1] = 'meta.正文章数 = ' .. tostring((d.meta or {})['正文章数'])
	end

	return '<pre style="font-size:12px;line-height:1.7">' .. table.concat(lines, '\n') .. '</pre>'
end

return p
