/**
 * ResizableImage.ts — 可拖拽调整大小的图片扩展（Word 式）
 *
 * 基于 @tiptap/extension-image，额外：
 *  - 注册 width/height 属性：解析/渲染 <img width height>，宽高写回 HTML，
 *    与 html_to_prosemirror(解析 img width/height) / json_export(输出 width/height)
 *    保持一致，导出的 docx 不丢尺寸。
 *  - Vue NodeView：右下角拖拽手柄，按下拖动实时按比例改 width/height；
 *    松手后 updateAttributes 落库到节点 attrs。
 *
 * 与正文编辑器/商务模板编辑器共用(editorExtensions.tiptapEditorCore)，
 * 保证同一段 HTML 在两个编辑器中往返一致。
 */
import Image from '@tiptap/extension-image';
import { NodeViewWrapper, VueNodeViewRenderer } from '@tiptap/vue-3';
import { defineComponent, h, ref } from 'vue';
import type { NodeViewProps } from '@tiptap/core';

const MIN_W = 40;
const MAX_W = 4000;

// 拖拽状态（组件实例级，非响应式，避免每次 mousemove 触发渲染）
interface DragState {
	startX: number;
	startW: number;
	ratio: number; // height / width，天然比例
}

const ResizableImageView = defineComponent({
	name: 'ResizableImageView',
	props: {
		node: { type: Object, required: true },
		updateAttributes: { type: Function, required: true },
		editor: { type: Object, default: null },
		getPos: { type: Function, default: null },
	},
	setup(props: NodeViewProps) {
		const drag = {} as DragState;
		// 拖拽中标记：拖拽时给图片加边框，看清当前大小
		const dragging = ref(false);

		const clampW = (w: number) => Math.max(MIN_W, Math.min(MAX_W, Math.round(w)));

		const beginDrag = (e: MouseEvent) => {
			e.preventDefault();
			e.stopPropagation();
			const img = (e.currentTarget as HTMLElement).parentElement?.querySelector('img');
			const natW = (img && img.naturalWidth) || 0;
			const natH = (img && img.naturalHeight) || 0;
			drag.startX = e.clientX;
			drag.startW = Number(props.node.attrs.width) || (img ? img.getBoundingClientRect().width : 0) || 0;
			// 以图片原始像素比例锁定高宽比（img 未加载完时退化为 1）
			drag.ratio = natW && natH ? natH / natW : 1;

			const onMove = (ev: MouseEvent) => {
				const nextW = clampW(drag.startW + (ev.clientX - drag.startX));
				const nextH = Math.round(nextW * drag.ratio);
				props.updateAttributes({ width: nextW, height: nextH });
			};
			const onUp = () => {
				dragging.value = false;
				window.removeEventListener('mousemove', onMove);
				window.removeEventListener('mouseup', onUp);
				document.body.style.cursor = '';
			};
			dragging.value = true;
			window.addEventListener('mousemove', onMove);
			window.addEventListener('mouseup', onUp);
			document.body.style.cursor = 'se-resize';
		};

		return () => {
			const attrs = props.node.attrs || {};
			const src = attrs.src || '';
			const alt = attrs.alt || '';
			const imgW = attrs.width ? Number(attrs.width) : null;
			const imgH = attrs.height ? Number(attrs.height) : null;
			// 注意：宽度/高度变量不能命名 w/h，会遮蔽 Vue 的 h()(createVNode)，
			// 导致渲染时 "h is not a function"。此处统一用 imgW/imgH。
			// mermaid 整图：wrapper 撑满行宽，内层 <img> 仍可按原规则 display:block;margin:auto 居中
			const isMermaid = typeof src === 'string' && src.includes('/media/mermaid/');
			// 老数据兜底：早期生成的 mermaid 图 <img> 不带 width 属性，原始 PNG 是 2x 高清图
			// （可达 3200px），按原生尺寸展示会"特别大"。无 width 时展示默认按 550px
			// （A4 正文可用宽度留余量）等比缩放，仍受 maxWidth:100% 约束；用户可拖拽
			// 手柄调整，拖完 width/height 会写入节点 attrs，此后走正常渲染分支。
			const MERMAID_FALLBACK_WIDTH = 550;
			const fallbackW = isMermaid && !imgW ? MERMAID_FALLBACK_WIDTH : null;
			// 居中判定：mermaid，或该图所在段落去掉图片后无任何文本(该行只有这一张图) → 整行居中。
			// 上传/图库插入到空白行即默认居中；夹在句子文字里的行内小图保持随文左排。
			let aloneInParagraph = false;
			try {
				const pos = typeof props.getPos === 'function' ? props.getPos() : null;
				const doc = props.editor && props.editor.state ? props.editor.state.doc : null;
				if (typeof pos === 'number' && doc) {
					const $pos = doc.resolve(pos);
					const parent = $pos.parent;
					if (parent && !(parent.textContent || '').trim()) aloneInParagraph = true;
				}
			} catch (_e) {
				aloneInParagraph = false;
			}
			const centered = isMermaid || aloneInParagraph;

			return h(
				NodeViewWrapper,
				{
					as: 'span',
					class: 'rb-image',
					// data-dragging=true：拖拽中显示图片边框
					'data-dragging': dragging.value ? 'true' : undefined,
					style: {
						display: 'inline-block',
						verticalAlign: 'bottom',
						width: centered ? '100%' : 'auto',
						textAlign: centered ? 'center' : 'left',
						lineHeight: '0',
					},
				},
				{
					// 与 mermaid NodeView 一致：children 必须以 slots 对象传入，
					// 传裸函数会触发 Vue "X is not a function" 运行时错误
					default: () => [
						// 内层相对定位盒子：让拖拽手柄/边框始终锚定在图片自身(而非整行)上
						h(
							'span',
							{
								class: 'rb-image-box',
								style: {
									display: 'inline-block',
									position: 'relative',
									lineHeight: '0',
								},
							},
							[
								h('img', {
									src,
									alt,
									style: {
										display: 'block',
										maxWidth: '100%',
										...(fallbackW ? { width: `${fallbackW}px`, height: 'auto' } : {}),
										...(imgW ? { width: `${imgW}px` } : {}),
										...(imgH ? { height: `${imgH}px` } : {}),
									},
									draggable: false,
									contenteditable: 'false',
								}),
								// 定位与外形全部放 .rb-image-handle 的 scoped CSS(两端编辑器页各有)——
								// 不依赖 inline style 定位(Vue 序列化数值样式不稳定，right/bottom 会丢失)。
								h(
									'span',
									{ class: 'rb-image-handle', onMousedown: beginDrag },
									// 斜向拖拽箭头(右下角 resize 语义),避免被误认为图片缺角
									h(
										'svg',
										{
											viewBox: '0 0 24 24',
											width: '14',
											height: '14',
											fill: 'none',
											stroke: 'currentColor',
											'stroke-width': '2.2',
											'stroke-linecap': 'round',
											'stroke-linejoin': 'round',
										},
										[
											h('path', {
												d: 'M21 3 3 21M21 3H8M21 3v13',
											}),
										]
									)
								),
							]
						),
					],
				}
			);
		};
	},
});

/**
 * ResizableImage 扩展：在 Image 基础上补 width/height 属性 + NodeView。
 */
export const ResizableImage = Image.extend({
	addAttributes() {
		// 必须用 this.parent?.() 拿父扩展的 src/alt/title —— tiptap 扩展不是 class 继承，
		// JS 的 super.addAttributes 拿不到父实现，会丢 src 导致插入的图 src="" 不显示。
		const parentAttrs = (this.parent && (this.parent as any)()) || {};
		return {
			...parentAttrs,
			width: {
				default: null,
				parseHTML: (el: HTMLElement) => {
					const v = el.getAttribute('width');
					return v ? Math.round(Number(v)) : null;
				},
				renderHTML: (attributes: any) => (attributes?.width ? { width: String(attributes.width) } : {}),
			},
			height: {
				default: null,
				parseHTML: (el: HTMLElement) => {
					const v = el.getAttribute('height');
					return v ? Math.round(Number(v)) : null;
				},
				renderHTML: (attributes: any) => (attributes?.height ? { height: String(attributes.height) } : {}),
			},
		};
	},
	addNodeView() {
		return VueNodeViewRenderer(ResizableImageView);
	},
});

export default ResizableImage;
