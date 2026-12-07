/**
 * tiptap-mermaid.ts — 自定义 MermaidCodeBlock 扩展
 *
 * 基于原生 CodeBlock 扩展,为 language: 'mermaid' 的代码块挂载一个 Vue NodeView:
 *  - mermaid:编辑态显示源码 textarea(可编辑) + 底部预览面板(用 mermaid.render 渲染为 SVG)
 *  - 其他语言:走原生 <pre><code> 渲染(ProseMirror 管理文本)
 *
 * 设计取舍(见 task-9-brief "genuine uncertainty"):
 *  mermaid 完整编辑态(NodeView 渲染预览面板)是 P1 前端最大难点。这里采用
 *  "编辑态显示代码 + 预览面板" 方案:NodeView 内嵌 textarea 编辑源码,debounce 后
 *  调 mermaid.render 输出 SVG 到预览区;语法不完整时预览区静默保留上一次的合法结果。
 *  保存时保留 code-block(不渲染为 img),保证往返可编辑。
 */
import { Node, mergeAttributes } from '@tiptap/core';
import { NodeViewWrapper, VueNodeViewRenderer } from '@tiptap/vue-3';
import { ref, h, onMounted, onBeforeUnmount, defineComponent } from 'vue';
import type { NodeViewProps } from '@tiptap/core';
import mermaid from 'mermaid';

// 初始化 mermaid(幂等)
let mermaidReady = false;
const ensureMermaid = () => {
	if (mermaidReady) return;
	try {
		mermaid.initialize({
			startOnLoad: false,
			securityLevel: 'loose',
			flowchart: { useMaxWidth: true, htmlLabels: true, curve: 'basis' },
			theme: 'default',
		});
		mermaidReady = true;
	} catch (_e) { /* ignore */ }
};
ensureMermaid();

/**
 * NodeView 组件:仅对 mermaid 语言渲染(编辑态源码 + 底部预览面板)
 */
const MermaidNodeView = defineComponent({
	name: 'MermaidNodeView',
	props: {
		node: { type: Object, required: true },
		editor: { type: Object, required: true },
		getPos: { type: Function, required: true },
		updateAttributes: { type: Function, required: true },
	},
	setup(props: NodeViewProps) {
		const code = ref(String(props.node?.textContent || ''));
		const preview = ref('');
		const error = ref('');
		let renderId = 0;
		let timer: ReturnType<typeof setTimeout> | null = null;

		const renderDiagram = async (src: string) => {
			const myId = ++renderId;
			if (!src.trim()) {
				preview.value = '';
				error.value = '';
				return;
			}
			try {
				const { svg } = await mermaid.render(`mermaid-preview-${myId}`, src);
				if (myId !== renderId) return; // 有过新的渲染请求,丢弃本次
				preview.value = svg;
				error.value = '';
			} catch (e: any) {
				// 语法不完整(用户正在输入)静默保留上一次的合法预览
				const msg = e?.message || String(e);
				if (preview.value && /parse error|syntax error|unexpected|expecting/i.test(msg)) {
					// 保留旧预览,不覆盖
				} else {
					error.value = msg;
				}
			}
		};

		const scheduleRender = () => {
			if (timer) clearTimeout(timer);
			timer = setTimeout(() => renderDiagram(code.value), 400);
		};

		// 编辑源码 → 同步到文档(替换 code-block 内的文本节点) + 触发预览渲染
		const onCodeInput = (e: Event) => {
			const v = (e.target as HTMLTextAreaElement).value;
			code.value = v;
			const pos = (props.getPos as () => number)();
			if (typeof pos !== 'number') return;
			const nodeSize = props.node?.nodeSize || 0;
			if (nodeSize > 2) {
				const from = pos + 1;
				const to = pos + nodeSize - 1;
				props.editor.chain().focus().insertContentAt({ from, to }, v).run();
			}
			scheduleRender();
		};

		onMounted(() => {
			ensureMermaid();
			renderDiagram(code.value);
		});

		onBeforeUnmount(() => {
			if (timer) clearTimeout(timer);
		});

		return () =>
			h(
				NodeViewWrapper,
				{ class: 'mermaid-code-block', 'data-language': 'mermaid' },
				{
					default: () => [
						h('div', { class: 'mermaid-toolbar' }, [h('span', { class: 'mermaid-lang-tag' }, 'mermaid')]),
						h('textarea', {
							class: 'mermaid-source',
							value: code.value,
							spellcheck: false,
							rows: Math.max(4, code.value.split('\n').length + 1),
							onInput: onCodeInput,
						}),
						h('div', { class: 'mermaid-preview-wrap' }, [
							h('div', { class: 'mermaid-preview-label' }, '预览'),
							error.value
								? h('div', { class: 'mermaid-error' }, `渲染错误: ${error.value}`)
								: h('div', { class: 'mermaid-preview', innerHTML: preview.value }),
						]),
					],
				}
			);
	},
});

/**
 * MermaidCodeBlock 扩展 — 继承 CodeBlock,复用其语法(```mermaid)、language 属性。
 * 通过 addNodeView 按语言分流:mermaid 走自定义 NodeView(源码+预览),
 * 其他语言返回原生 <pre><code data-node-view-content>,由 ProseMirror 管理文本。
 *
 * 返回值类型符合 addNodeView 签名: (props) => NodeView | null。
 * 对非 mermaid 节点返回 undefined,tiptap 会回退到默认渲染。
 */
export const MermaidCodeBlock = Node.create({
	name: 'codeBlock',
	addOptions() {
		return {
			languageClassPrefix: 'language-',
			exitOnTripleEnter: true,
			exitOnArrowDown: true,
			defaultLanguage: null,
			HTMLAttributes: {},
		};
	},
	content: 'text*',
	marks: '',
	group: 'block',
	code: true,
	defining: true,
	addAttributes() {
		return {
			language: {
				default: this.options.defaultLanguage,
				parseHTML: (element: HTMLElement) => {
					const { languageClassPrefix } = this.options;
					const classNames = [...(element.firstElementChild?.classList || [])];
					const languages = classNames
						.filter((c: string) => c.startsWith(languageClassPrefix))
						.map((c: string) => c.replace(languageClassPrefix, ''));
					return languages[0] || null;
				},
				rendered: false,
			},
		};
	},
	parseHTML() {
		return [{ tag: 'pre', preserveWhitespace: 'full' }];
	},
	renderHTML({ node, HTMLAttributes }) {
		return [
			'pre',
			mergeAttributes(this.options.HTMLAttributes, HTMLAttributes),
			['code', { class: node.attrs.language ? `language-${node.attrs.language}` : '' }, 0],
		];
	},
	addNodeView() {
		// 返回一个 renderer function（符合 addNodeView 签名），
		// tiptap 用它为每个 code-block 节点创建 NodeView。
		// 仅 mermaid 走自定义 NodeView；非 mermaid 返回 undefined，回退默认渲染。
		return (props: NodeViewProps) => {
			if (props.node?.attrs?.language !== 'mermaid') {
				// 返回 undefined → tiptap 使用默认 DOM 渲染(<pre><code>)
				return undefined as any;
			}
			// 动态构造一个 VueNodeViewRenderer 包装的 NodeView
			const renderer = VueNodeViewRenderer(MermaidNodeView);
			return renderer(props);
		};
	},
});

export default MermaidCodeBlock;
