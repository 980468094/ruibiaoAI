/**
 * Markdown ↔ ProseMirror JSON 双向转换。
 *
 * 策略：MD → HTML（markdown-it） → DOM（浏览器 DOMParser） → ProseMirror Doc（DOMParser）
 * 复用 ProseMirror 成熟的 HTML 解析器，避免手写 MD 解析。
 */

import MarkdownIt from 'markdown-it'
import { DOMParser as PMDOMParser } from '@tiptap/pm/model'
import { biddingSchema } from './schema'

// markdown-it 实例（带配置）
const md = new MarkdownIt({
  html: false, // 禁止原始 HTML（安全 + 一致性）
  breaks: false, // 单换行不转 <br>
  linkify: true, // 自动识别链接
  typographer: false, // 禁用智能引号（中文场景不需要）
})

/**
 * 将完整 Markdown 文本转换为 ProseMirror JSON 对象。
 * 用于：模型输出累积全文 → 编辑器 JSON
 */
export function markdownToProseMirrorJSON(mdText: string): any {
  if (!mdText || !mdText.trim()) {
    return { type: 'doc', content: [] }
  }
  const html = md.render(mdText)
  return htmlToProseMirrorJSON(html)
}

/**
 * 将 HTML 字符串转换为 ProseMirror JSON 对象。
 * 用于：存量 HTML 迁移 → JSON
 */
export function htmlToProseMirrorJSON(html: string): any {
  if (!html || !html.trim()) {
    return { type: 'doc', content: [] }
  }
  const domParser = PMDOMParser.fromSchema(biddingSchema)
  const div = document.createElement('div')
  div.innerHTML = html
  const doc = domParser.parse(div)
  return doc.toJSON()
}

/**
 * 将 ProseMirror JSON 对象转换为 HTML 字符串。
 * 用于：导出时 JSON → HTML → docx
 */
export function proseMirrorJSONToHTML(json: any): string {
  if (!json || json.type !== 'doc') {
    return ''
  }
  // 动态导入 TipTap 的 generateHTML 以避免循环依赖
  // 这里用纯 ProseMirror 方式：JSON → Doc → DOM → innerHTML
  const { DOMSerializer, Node: PMNode } = require('@tiptap/pm/model')
  const doc = PMNode.fromJSON(biddingSchema, json)
  const serializer = DOMSerializer.fromSchema(biddingSchema)
  const frag = serializer.serializeFragment(doc.content)
  const div = document.createElement('div')
  div.appendChild(frag)
  return div.innerHTML
}

/**
 * 将 ProseMirror JSON 对象转换为 Markdown 文本。
 * 用于：编辑器内容 → 模型改写（需要 MD 输入的场景）
 */
export function proseMirrorJSONToMarkdown(json: any): string {
  const html = proseMirrorJSONToHTML(json)
  return htmlToMarkdown(html)
}

/**
 * HTML → Markdown（简单实现，覆盖常用标签）。
 * 用于：导出/改写时需要 MD 格式的场景。
 */
function htmlToMarkdown(html: string): string {
  if (!html) return ''
  let md = html

  // 标题
  md = md.replace(/<h1[^>]*>(.*?)<\/h1>/gi, '# $1\n\n')
  md = md.replace(/<h2[^>]*>(.*?)<\/h2>/gi, '## $1\n\n')
  md = md.replace(/<h3[^>]*>(.*?)<\/h3>/gi, '### $1\n\n')
  md = md.replace(/<h4[^>]*>(.*?)<\/h4>/gi, '#### $1\n\n')
  md = md.replace(/<h5[^>]*>(.*?)<\/h5>/gi, '##### $1\n\n')
  md = md.replace(/<h6[^>]*>(.*?)<\/h6>/gi, '###### $1\n\n')

  // 粗体/斜体/删除线/下划线
  md = md.replace(/<strong[^>]*>(.*?)<\/strong>/gi, '**$1**')
  md = md.replace(/<b[^>]*>(.*?)<\/b>/gi, '**$1**')
  md = md.replace(/<em[^>]*>(.*?)<\/em>/gi, '*$1*')
  md = md.replace(/<i[^>]*>(.*?)<\/i>/gi, '*$1*')
  md = md.replace(/<s[^>]*>(.*?)<\/s>/gi, '~~$1~~')
  md = md.replace(/<del[^>]*>(.*?)<\/del>/gi, '~~$1~~')
  md = md.replace(/<u[^>]*>(.*?)<\/u>/gi, '$1')

  // 链接
  md = md.replace(/<a[^>]*href="([^"]*)"[^>]*>(.*?)<\/a>/gi, '[$2]($1)')

  // 图片
  md = md.replace(/<img[^>]*src="([^"]*)"[^>]*alt="([^"]*)"[^>]*\/?>/gi, '![$2]($1)')
  md = md.replace(/<img[^>]*src="([^"]*)"[^>]*\/?>/gi, '![]($1)')

  // 代码块
  md = md.replace(/<pre[^>]*data-language="([^"]*)"[^>]*><code[^>]*>([\s\S]*?)<\/code><\/pre>/gi, '```$1\n$2\n```')
  md = md.replace(/<pre[^>]*><code[^>]*>([\s\S]*?)<\/code><\/pre>/gi, '```\n$1\n```')
  md = md.replace(/<code[^>]*>(.*?)<\/code>/gi, '`$1`')

  // 段落和换行
  md = md.replace(/<p[^>]*>(.*?)<\/p>/gi, '$1\n\n')
  md = md.replace(/<br\s*\/?>/gi, '\n')

  // 清理残留标签
  md = md.replace(/<[^>]+>/g, '')

  // 清理多余空行
  md = md.replace(/\n{3,}/g, '\n\n')

  return md.trim()
}
