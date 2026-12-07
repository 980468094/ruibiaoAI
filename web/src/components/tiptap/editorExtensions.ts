/**
 * 商务模板编辑器与正文编辑器共用的 tiptap 扩展集合（HTML 唯一真源）。
 *
 * 两处编辑器的差异只应在"页面专属能力"上（正文额外有 mermaid/图库），
 * 共有节点必须用同一套定义，保证同一段 HTML 在模板页与正文页往返一致：
 * - paragraph / heading 都注册 style 属性（load 读入、render 输出，往返不丢）；
 * - StarterKit 关闭 paragraph/heading/codeBlock：前两者用带 style 的扩展接管，
 *   代码块由页面各自补充（正文 MermaidCodeBlock，模板原生 CodeBlock）；
 * - 其余（image/underline/table/link）两处配置完全一致。
 */
import StarterKit from '@tiptap/starter-kit';
import Paragraph from '@tiptap/extension-paragraph';
import Heading from '@tiptap/extension-heading';
import ResizableImage from './ResizableImage';
import Underline from '@tiptap/extension-underline';
import Table from '@tiptap/extension-table';
import TableRow from '@tiptap/extension-table-row';
import TableCell from '@tiptap/extension-table-cell';
import TableHeader from '@tiptap/extension-table-header';
import Link from '@tiptap/extension-link';
import TextAlign from '@tiptap/extension-text-align';

/** ProseMirror 默认丢弃块级元素未知属性(含 style)。为往返不丢，注册 style。
 *  data-placeholder：图库图片占位符 <p data-placeholder="[图：xxx]"></p>，
 *  同样必须注册，否则正文加载进编辑器时占位符标记被丢弃、变回空段落。 */
const ParagraphWithStyle = Paragraph.extend({
	addAttributes() {
		return {
			style: {
				default: null,
				parseHTML: (el: HTMLElement) => el.getAttribute('style'),
				renderHTML: (attrs: any) => (attrs.style ? { style: attrs.style } : {}),
			},
			'data-placeholder': {
				default: null,
				parseHTML: (el: HTMLElement) => el.getAttribute('data-placeholder'),
				renderHTML: (attrs: any) => (attrs['data-placeholder'] ? { 'data-placeholder': attrs['data-placeholder'] } : {}),
			},
		};
	},
});

const HeadingWithStyle = Heading.extend({
	addAttributes() {
		return {
			style: {
				default: null,
				parseHTML: (el: HTMLElement) => el.getAttribute('style'),
				renderHTML: (attrs: any) => (attrs.style ? { style: attrs.style } : {}),
			},
		};
	},
});

/**
 * 返回两处编辑器共用的扩展数组（不含代码块——由调用方按页面补充）。
 * 返回 any[]：跨 @tiptap 版本放宽联合类型，避免各扩展泛型不一致。
 */
export function tiptapEditorCore(): any[] {
	return [
		StarterKit.configure({ paragraph: false, heading: false, codeBlock: false }),
		ParagraphWithStyle,
		HeadingWithStyle,
		ResizableImage.configure({ inline: true, allowBase64: true }),
		Underline,
		Table.configure({ resizable: false }),
		TableRow,
		TableCell,
		TableHeader,
		Link.configure({ openOnClick: false, target: '_blank' }),
		TextAlign.configure({ types: ['paragraph', 'heading'] }),
	];
}
