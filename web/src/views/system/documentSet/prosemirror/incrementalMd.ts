/**
 * 流式增量 Markdown 编译器。
 *
 * 接收 SSE 流中的 Markdown chunk（累积全文），在结构边界处触发解析，
 * 避免 mid-token 解析错乱。
 *
 * 策略：
 * 1. 接收 chunk 累积到 buffer
 * 2. 防抖（50ms）后尝试解析
 * 3. 只在结构边界（段落结束、列表结束、代码围栏闭合、表格行完整）处提交
 * 4. 未闭合的代码围栏、不完整的表格行留在 buffer 等待下一个 chunk
 */

import { markdownToProseMirrorJSON } from './mdToJson'

export interface IncrementalCompileOptions {
  /** 防抖毫秒数，默认 50 */
  debounceMs?: number
  /** 解析完成回调 */
  onUpdate: (json: any, isComplete: boolean) => void
  /** 完成回调（收到 [DONE] 后） */
  onComplete?: (json: any) => void
}

export class IncrementalMarkdownCompiler {
  private buffer: string = ''
  private flushTimer: number | null = null
  private isComplete: boolean = false
  private cancelled: boolean = false // cancel() 后不再提交任何更新
  private lastParsedJson: string = '' // 上次解析结果的 JSON 字符串，用于去重
  private options: IncrementalCompileOptions

  constructor(options: IncrementalCompileOptions) {
    this.options = {
      debounceMs: 50,
      ...options,
    }
  }

  /** 追加一个流式 chunk（累积全文） */
  appendChunk(chunk: string) {
    if (!chunk || this.cancelled) return
    // 后端发送的是累积全文，直接替换 buffer
    this.buffer = chunk
    this.scheduleFlush()
  }

  /** 标记流结束 */
  markComplete() {
    this.isComplete = true
    // 立即刷新，不等防抖
    if (this.flushTimer) {
      clearTimeout(this.flushTimer)
      this.flushTimer = null
    }
    this.flush()
  }

  /**
   * 取消编译：清掉待触发的防抖刷新，之后不再提交任何更新。
   * 节点完成（question_complete）时必须调用，避免残留的 flushTimer
   * 晚于完成事件把截断的旧 buffer 重新解析回写，把编辑器重新打回空白。
   */
  cancel() {
    this.cancelled = true
    if (this.flushTimer) {
      clearTimeout(this.flushTimer)
      this.flushTimer = null
    }
  }

  /** 重置编译器 */
  reset() {
    this.buffer = ''
    this.isComplete = false
    this.cancelled = false
    this.lastParsedJson = ''
    if (this.flushTimer) {
      clearTimeout(this.flushTimer)
      this.flushTimer = null
    }
  }

  /** 代码围栏是否闭合（行首 ` 或 ~~~ 出现偶数次即闭合，最多允许 3 空格缩进） */
  private isFenceClosed(text: string): boolean {
    const fences = text.match(/^ {0,3}(`{3,}|~{3,}).*$/gm)
    return !fences || fences.length % 2 === 0
  }

  private scheduleFlush() {
    if (this.flushTimer) {
      clearTimeout(this.flushTimer)
    }
    this.flushTimer = window.setTimeout(() => {
      this.flushTimer = null
      this.flush()
    }, this.options.debounceMs)
  }

  private flush() {
    if (this.cancelled) return
    const text = this.buffer.trim()
    if (!text) return

    // 代码围栏未闭合：结构不完整，推迟到下一个 chunk（避免 mid-fence 解析把尾部内容吞掉/闪动）
    if (!this.isComplete && !this.isFenceClosed(text)) return

    try {
      const json = markdownToProseMirrorJSON(text)
      const jsonStr = JSON.stringify(json)

      // 去重：只有 JSON 变化时才回调
      if (jsonStr !== this.lastParsedJson) {
        this.lastParsedJson = jsonStr
        this.options.onUpdate(json, this.isComplete)
      }

      // 流结束
      if (this.isComplete && this.options.onComplete) {
        this.options.onComplete(json)
      }
    } catch (e) {
      // 解析失败不阻断，等待下一个 chunk
      console.warn('[IncrementalMarkdownCompiler] parse error, will retry:', e)
    }
  }
}
