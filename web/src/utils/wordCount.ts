/**
 * 字数口径与页→字换算。
 *
 * ⚠️ 必须与 `backend/zhibiao/services/word_budget.py` 的
 *    `count_words()` / `words_per_page()` **逐条保持一致** ——
 *    改这里就要同步改那里（反之亦然），否则页面字数与系统目标对不上。
 *
 * 口径：汉字 + 中文标点 + 英文单词。不含空白、不含英文字标点、
 *      不含 markdown 结构符、不含 HTML 标签。
 *
 * 顺序与后端一致：**先解 HTML 实体，再剥标签**（顺序不能反 —— 后端
 * `html.unescape()` 在 `_TAG_RE.sub()` 之前，所以 `&lt;p&gt;` 必须先还原成
 * `<p>` 才能被当标签剥掉）。
 *
 * 调用点的输入形态有两类，都要走同一套口径：
 * - ProseMirror `doc.textContent`（DOM 已解码的纯文本）—— 解实体对它是无操作；
 * - 存库 HTML（`stpeFour.vue` 重新打开章节时传 `processImages(content)`，
 *   内容是编辑器 `getHTML()` 序列化产物，含 `&nbsp;` / `&amp;` / `&lt;`）
 *   —— 必须解实体，否则 `&nbsp;`、`&amp;` 会被当成拉丁串各多算 1 个字。
 */

// 与 word_budget.py 常量一一对应
const BASE_WORDS_PER_PAGE = 720
const TABLE_FACTOR: Record<number, number> = { 0: 1.0, 1: 0.75, 2: 0.55 }
const FLOW_FACTOR = 0.9
const LAYOUT_FACTOR = 0.85
const MIN_WORDS_PER_PAGE = 300

// 汉字：中日韩统一表意文字（含扩展 A）
const CJK_RE = /[㐀-䶿一-鿿]/g
// 中文标点：CJK 标点（排除 　 表意空格）+ 全角形式 + 全角货币符号
const CJK_PUNCT_RE = /[、-〿！-～￠-￮]/g
// 英文/数字串：整串计 1
const LATIN_RE = /[A-Za-z0-9]+/g
// HTML 标签
const TAG_RE = /<[^>]+>/g

// ---- HTML 实体解码（对齐后端 `html.unescape()`）----

// 非 DOM 环境兜底用的命名实体表。浏览器环境不用它（走 <textarea> 的完整
// HTML5 实体表），仅在无 `document` 时（Node 单测 / 构建期求值）生效。
const NAMED_ENTITY_MAP = new Map<string, string>([
  ['amp', '&'],
  ['lt', '<'],
  ['gt', '>'],
  ['quot', '"'],
  ['apos', "'"],
  ['nbsp', '\u00A0'],
])

// 兜底解码的匹配式：`&#xHH;` / `&#NNN;` / `&name`，分号可选（对齐 html.unescape
// 对 `&lt` 这类省略分号的遗留写法也解码；无分号时按「整名精确命中才替换」处理，
// 于是 `&ampx` 原样保留，与 Python 的最长匹配 + 查表语义一致）。
const ENTITY_RE = /&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z][a-zA-Z0-9]*);?/g

/** 兜底解码：命名实体表 + 十进制 / 十六进制数字实体。无法识别的原样保留。 */
function decodeEntitiesFallback(s: string): string {
  return s.replace(ENTITY_RE, (whole: string, body: string) => {
    if (body.charCodeAt(0) === 35 /* '#' */) {
      const isHex = body.charCodeAt(1) === 120 || body.charCodeAt(1) === 88 /* xX */
      const code = parseInt(isHex ? body.slice(2) : body.slice(1), isHex ? 16 : 10)
      if (!Number.isFinite(code) || code < 0 || code > 0x10ffff) return whole
      try {
        return String.fromCodePoint(code)
      } catch {
        return whole
      }
    }
    const named = NAMED_ENTITY_MAP.get(body)
    return named === undefined ? whole : named
  })
}

// 解码中转元素。用 <textarea> 而非 DOMParser：textarea 的内容按 HTML 的
// RCDATA 规则解析 —— 解字符引用、但**不**把 `<p>` 当元素解析，语义恰好等于
// `html.unescape()`（DOMParser 会真解析标签，反而错）。
let decodeEl: HTMLTextAreaElement | null = null

/** HTML 实体解码，与后端 `html.unescape()` 对齐。无实体时为零开销直通。 */
function decodeEntities(s: string): string {
  // 热路径：流式输出每帧都会重算累积正文，绝大多数帧不含 '&'，直接返回。
  if (s.indexOf('&') === -1) return s
  if (typeof document === 'undefined' || typeof document.createElement !== 'function') {
    return decodeEntitiesFallback(s)
  }
  if (!decodeEl) decodeEl = document.createElement('textarea')
  decodeEl.innerHTML = s
  return decodeEl.value
}

/** 统计字数：汉字 + 中文标点 + 英文单词。异常输入返回 0。 */
export function countWords(text?: string | null): number {
  if (typeof text !== 'string' || !text) return 0
  const plain = decodeEntities(text).replace(TAG_RE, '')
  return (
    (plain.match(CJK_RE)?.length ?? 0) +
    (plain.match(CJK_PUNCT_RE)?.length ?? 0) +
    (plain.match(LATIN_RE)?.length ?? 0)
  )
}

/** 每页正文文字量，随排版设置联动。 */
export function wordsPerPage(bidLayout = 0, bidTable = 0, bidFlow = 0): number {
  const factor = TABLE_FACTOR[Number(bidTable ?? 0)] ?? TABLE_FACTOR[0]
  let f = factor
  if (Number(bidFlow ?? 0) === 1) f *= FLOW_FACTOR
  if (Number(bidLayout ?? 0) === 1) f *= LAYOUT_FACTOR
  return Math.max(MIN_WORDS_PER_PAGE, Math.floor(BASE_WORDS_PER_PAGE * f))
}

/** 目标页数 → 全书正文目标字数。 */
export function estimateWordCount(pages = 0, bidLayout = 0, bidTable = 0, bidFlow = 0): number {
  const p = Number(pages)
  if (!Number.isFinite(p) || p <= 0) return 0
  return Math.floor(p) * wordsPerPage(bidLayout, bidTable, bidFlow)
}
