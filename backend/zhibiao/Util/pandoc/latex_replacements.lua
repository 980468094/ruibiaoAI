-- Pandoc 过滤器：正文公式中常见的 \kern 间距命令无法被 DOCX 写入器识别，
-- 统一替换为等效的 \qquad，避免导出后公式排版错乱。
local function normalize_math(text)
	text = text:gsub("{\\kern%s*[^}]+}", "\\qquad")
	text = text:gsub("\\kern%s*%-?%d*%.?%d+%a%a", "\\qquad")
	return text
end

return {
	{
		Math = function(el)
			el.text = normalize_math(el.text)
			return el
		end,
	},
}
