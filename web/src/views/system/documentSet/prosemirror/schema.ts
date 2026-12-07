/**
 * ProseMirror Schema — 与 TipTap 扩展对齐的文档模型。
 *
 * 节点类型：doc / heading / paragraph / text / image / table / tableRow / tableCell / tableHeader /
 *          bulletList / orderedList / listItem / horizontalRule / codeBlock (mermaid)
 * 标记类型：bold / italic / underline / strike / link
 *
 * 此 schema 节点名必须与 stpeFourMenu.vue 中 TipTap 扩展注册名严格一致（camelCase）。
 * tiptap 的 setContent(JSON) 按编辑器 schema 做 nodeFromJSON，遇到未注册节点名会抛错
 * 并把整个文档替换为空（见 @tiptap/core createNodeFromContent）。此前这里用 snake_case
 * （table_row/table_cell/…），流式输出到表格/列表/代码块时正文被整体清空，
 * 是"写着写着闪一下就不显示内容"的直接原因。
 */

import { Schema } from '@tiptap/pm/model'

// 节点 DOM 解析/渲染规则
const nodes = {
  // 文档根节点
  doc: {
    content: 'block+',
  },

  // 段落（带可选 style 属性，用于 Word 排版内联样式）
  paragraph: {
    content: 'inline*',
    group: 'block',
    attrs: { style: { default: null } },
    parseDOM: [
      {
        tag: 'p',
        getAttrs: (el: HTMLElement) => ({
          style: el.getAttribute('style') || null,
        }),
      },
    ],
    toDOM: (node: any) => [
      'p',
      { style: node.attrs.style || null },
      0,
    ],
  },

  // 标题（1-6 级，带 style）
  heading: {
    content: 'inline*',
    group: 'block',
    attrs: { level: { default: 1 }, style: { default: null } },
    defining: true,
    parseDOM: [1, 2, 3, 4, 5, 6].map((n) => ({
      tag: `h${n}`,
      getAttrs: (el: HTMLElement) => ({
        level: n,
        style: el.getAttribute('style') || null,
      }),
    })),
    toDOM: (node: any) => [
      `h${node.attrs.level}`,
      { style: node.attrs.style || null },
      0,
    ],
  },

  // 文本节点
  text: {
    group: 'inline',
  },

  // 图片（内联，支持 src/alt/title/width/height）
  image: {
    inline: true,
    group: 'inline',
    draggable: true,
    attrs: {
      src: {},
      alt: { default: '' },
      title: { default: null },
      width: { default: null },
      height: { default: null },
    },
    parseDOM: [
      {
        tag: 'img[src]',
        getAttrs: (dom: HTMLElement) => ({
          src: dom.getAttribute('src'),
          alt: dom.getAttribute('alt') || '',
          title: dom.getAttribute('title'),
          width: dom.getAttribute('width'),
          height: dom.getAttribute('height'),
        }),
      },
    ],
    toDOM: (node: any) => [
      'img',
      {
        src: node.attrs.src,
        alt: node.attrs.alt,
        title: node.attrs.title,
        width: node.attrs.width,
        height: node.attrs.height,
      },
    ],
  },

  // 代码块（含 mermaid）
  codeBlock: {
    content: 'text*',
    group: 'block',
    code: true,
    defining: true,
    attrs: { language: { default: null } },
    parseDOM: [
      {
        tag: 'pre',
        preserveWhitespace: 'full',
        getAttrs: (dom: HTMLElement) => ({
          language: dom.getAttribute('data-language') || null,
        }),
      },
    ],
    toDOM: (node: any) => [
      'pre',
      { 'data-language': node.attrs.language || null },
      ['code', 0],
    ],
  },

  // 无序列表
  bulletList: {
    content: 'listItem+',
    group: 'block',
    attrs: { start: { default: 1 } },
    parseDOM: [{ tag: 'ul' }],
    toDOM: () => ['ul', 0],
  },

  // 有序列表
  orderedList: {
    content: 'listItem+',
    group: 'block',
    attrs: { start: { default: 1 } },
    parseDOM: [{ tag: 'ol' }],
    toDOM: () => ['ol', 0],
  },

  // 列表项
  listItem: {
    content: 'paragraph block*',
    group: 'block',
    parseDOM: [{ tag: 'li' }],
    toDOM: () => ['li', 0],
  },

  // 分隔线
  horizontalRule: {
    group: 'block',
    parseDOM: [{ tag: 'hr' }],
    toDOM: () => ['hr'],
  },

  // 表格
  table: {
    content: 'tableRow+',
    group: 'block',
    tableRole: 'table',
    parseDOM: [{ tag: 'table' }],
    toDOM: () => ['table', ['tbody', 0]],
  },

  // 表格行
  tableRow: {
    content: '(tableCell | tableHeader)*',
    tableRole: 'row',
    parseDOM: [{ tag: 'tr' }],
    toDOM: () => ['tr', 0],
  },

  // 表格单元格
  tableCell: {
    content: 'block+',
    tableRole: 'cell',
    attrs: {
      colspan: { default: 1 },
      rowspan: { default: 1 },
      colwidth: { default: null },
    },
    parseDOM: [
      {
        tag: 'td',
        getAttrs: (dom: HTMLElement) => ({
          colspan: Number(dom.getAttribute('colspan') || 1),
          rowspan: Number(dom.getAttribute('rowspan') || 1),
          colwidth: dom.getAttribute('colwidth'),
        }),
      },
    ],
    toDOM: (node: any) => [
      'td',
      {
        colspan: node.attrs.colspan,
        rowspan: node.attrs.rowspan,
        colwidth: node.attrs.colwidth,
      },
      0,
    ],
  },

  // 表头单元格
  tableHeader: {
    content: 'block+',
    tableRole: 'header_cell',
    attrs: {
      colspan: { default: 1 },
      rowspan: { default: 1 },
      colwidth: { default: null },
    },
    parseDOM: [
      {
        tag: 'th',
        getAttrs: (dom: HTMLElement) => ({
          colspan: Number(dom.getAttribute('colspan') || 1),
          rowspan: Number(dom.getAttribute('rowspan') || 1),
          colwidth: dom.getAttribute('colwidth'),
        }),
      },
    ],
    toDOM: (node: any) => [
      'th',
      {
        colspan: node.attrs.colspan,
        rowspan: node.attrs.rowspan,
        colwidth: node.attrs.colwidth,
      },
      0,
    ],
  },
}

// 标记（行内格式）
const marks = {
  bold: {
    parseDOM: [{ tag: 'strong' }, { tag: 'b', getAttrs: (n: HTMLElement) => n.style.fontWeight !== 'normal' && null }],
    toDOM: () => ['strong', 0],
  },
  italic: {
    parseDOM: [{ tag: 'em' }, { tag: 'i' }],
    toDOM: () => ['em', 0],
  },
  underline: {
    parseDOM: [{ tag: 'u' }],
    toDOM: () => ['u', 0],
  },
  strike: {
    parseDOM: [{ tag: 's' }, { tag: 'del' }, { tag: 'strike' }],
    toDOM: () => ['s', 0],
  },
  link: {
    attrs: { href: {}, target: { default: '_blank' } },
    inclusive: false,
    parseDOM: [
      {
        tag: 'a[href]',
        getAttrs: (dom: HTMLElement) => ({
          href: dom.getAttribute('href'),
          target: dom.getAttribute('target') || '_blank',
        }),
      },
    ],
    toDOM: (node: any) => [
      'a',
      { href: node.attrs.href, target: node.attrs.target },
      0,
    ],
  },
}

export const biddingSchema = new Schema({ nodes, marks })

export type BiddingSchema = typeof biddingSchema
