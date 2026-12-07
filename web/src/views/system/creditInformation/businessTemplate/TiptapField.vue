<!-- web/src/views/system/creditInformation/businessTemplate/TiptapField.vue -->
<template>
	<div class="tiptap-field">
		<div class="tiptap-toolbar" v-if="editor">
			<!-- 文字样式（与正文编辑器 stpeFourMenu 同款：图标+文字 扁平按钮） -->
			<button type="button" class="tip-item" :class="{ on: editor.isActive('bold') }" title="加粗 (Ctrl+B)" @click="editor.chain().focus().toggleBold().run()">
				<svg viewBox="0 0 24 24"><path d="M14 12a4 4 0 0 0 0-8H6v8h8Z"/><path d="M15 20a4 4 0 0 0 0-8H6v8Z"/></svg><span>加粗</span>
			</button>
			<button type="button" class="tip-item" :class="{ on: editor.isActive('italic') }" title="斜体 (Ctrl+I)" @click="editor.chain().focus().toggleItalic().run()">
				<svg viewBox="0 0 24 24"><line x1="19" y1="4" x2="10" y2="4"/><line x1="14" y1="20" x2="5" y2="20"/><line x1="15" y1="4" x2="9" y2="20"/></svg><span>斜体</span>
			</button>
			<button type="button" class="tip-item" :class="{ on: editor.isActive('underline') }" title="下划线 (Ctrl+U)" @click="editor.chain().focus().toggleUnderline().run()">
				<svg viewBox="0 0 24 24"><path d="M6 3v7a6 6 0 0 0 12 0V3"/><line x1="4" y1="21" x2="20" y2="21"/></svg><span>下划线</span>
			</button>
			<button type="button" class="tip-item" :class="{ on: editor.isActive('strike') }" title="删除线" @click="editor.chain().focus().toggleStrike().run()">
				<svg viewBox="0 0 24 24"><path d="M16 4H9a3 3 0 0 0-2.8 4"/><path d="M14 12a4 4 0 0 1 0 8H6"/><line x1="4" y1="12" x2="20" y2="12"/></svg><span>删除线</span>
			</button>
			<span class="tip-sep" />
			<button type="button" class="tip-item" :class="{ on: currentAlign === 'left' }" title="左对齐 (Ctrl+Shift+L)" @click="setAlign('left')">
				<svg viewBox="0 0 24 24"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="15" y2="12"/><line x1="3" y1="18" x2="18" y2="18"/></svg><span>左对齐</span>
			</button>
			<button type="button" class="tip-item" :class="{ on: currentAlign === 'center' }" title="居中 (Ctrl+Shift+E)" @click="setAlign('center')">
				<svg viewBox="0 0 24 24"><line x1="3" y1="6" x2="21" y2="6"/><line x1="6" y1="12" x2="18" y2="12"/><line x1="4" y1="18" x2="20" y2="18"/></svg><span>居中</span>
			</button>
			<button type="button" class="tip-item" :class="{ on: currentAlign === 'right' }" title="右对齐 (Ctrl+Shift+R)" @click="setAlign('right')">
				<svg viewBox="0 0 24 24"><line x1="3" y1="6" x2="21" y2="6"/><line x1="9" y1="12" x2="21" y2="12"/><line x1="6" y1="18" x2="21" y2="18"/></svg><span>右对齐</span>
			</button>
			<button type="button" class="tip-item" :class="{ on: currentAlign === 'justify' }" title="两端对齐 (Ctrl+Shift+J)" @click="setAlign('justify')">
				<svg viewBox="0 0 24 24"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/></svg><span>两端对齐</span>
			</button>
			<span class="tip-sep" />

			<!-- 段落样式下拉：正文 / 标题1~5（与正文编辑器一致） -->
			<el-dropdown trigger="click" @command="(cmd: any) => applyBlock(cmd)">
				<button type="button" class="tip-item block-dd" :class="{ on: currentBlock > 0 }" title="段落样式">
					<svg viewBox="0 0 24 24"><path d="M5 6h14M5 12h14M5 18h9"/></svg><span>{{ blockItems[currentBlock]?.label ?? '正文' }}</span>
				</button>
				<template #dropdown>
					<el-dropdown-menu>
						<el-dropdown-item v-for="item in blockItems" :key="item.value" :command="item.value">
							{{ item.label }}
						</el-dropdown-item>
					</el-dropdown-menu>
				</template>
			</el-dropdown>
			<button type="button" class="tip-item" :class="{ on: editor.isActive('bulletList') }" title="无序列表" @click="editor.chain().focus().toggleBulletList().run()">
				<svg viewBox="0 0 24 24"><line x1="9" y1="6" x2="20" y2="6"/><line x1="9" y1="12" x2="20" y2="12"/><line x1="9" y1="18" x2="20" y2="18"/><circle cx="5" cy="6" r="1"/><circle cx="5" cy="12" r="1"/><circle cx="5" cy="18" r="1"/></svg><span>无序列表</span>
			</button>
			<button type="button" class="tip-item" :class="{ on: editor.isActive('orderedList') }" title="有序列表" @click="editor.chain().focus().toggleOrderedList().run()">
				<svg viewBox="0 0 24 24"><line x1="10" y1="6" x2="20" y2="6"/><line x1="10" y1="12" x2="20" y2="12"/><line x1="10" y1="18" x2="20" y2="18"/><path d="M4 6h1v4M4 10h2M6 18H4c0-1 2-2 2-3s-1-1.5-2-1"/></svg><span>有序列表</span>
			</button>
			<span class="tip-sep" />
			<button type="button" class="tip-item" title="插入表格" @click="editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()">
				<svg viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/></svg><span>表格</span>
			</button>
			<span class="tip-sep" />
			<button type="button" class="tip-item" :class="{ uploading: uploadingImage }" title="上传本地图片" @click="triggerImageUpload">
				<svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/></svg><span>{{ uploadingImage ? '上传中…' : '上传图片' }}</span>
			</button>
			<input ref="imageUploadInput" type="file" accept="image/*" style="display: none"
			       @change="onImageUploadChange" />
		</div>
		<EditorContent :editor="editor" class="tiptap-content" />
	</div>
</template>

<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { Editor, EditorContent } from '@tiptap/vue-3';
import CodeBlock from '@tiptap/extension-code-block';
import { tiptapEditorCore } from '/@/components/tiptap/editorExtensions';
import { getBaseURL } from '/@/utils/baseUrl';
import { Session } from '/@/utils/storage';

/**
 * fast-crud 自定义组件:tiptap 富文本编辑器(HTML)
 * 用于商务模板 content 字段,v-model 为 HTML 字符串。
 * 替代 VditorField(markdown)。占位符 【】 高亮为后续增强项,见 spec §4.2(不在 P0 必做范围)。
 *
 * 基础扩展(paragraph/heading 的 style 属性、image/underline/table/link)与正文编辑器
 * 共用 /@/components/tiptap/editorExtensions,保证模板与正文 HTML 往返一致。
 */
const props = defineProps<{ modelValue?: string; disabled?: boolean }>();
const emit = defineEmits(['update:modelValue']);

const editor = ref<Editor | null>(null);

// ── 段落样式下拉：正文 / 标题1~5（与正文编辑器一致，可随时切回正文） ──
const blockItems = [
	{ value: 0, label: '正文' },
	{ value: 1, label: '标题 1' },
	{ value: 2, label: '标题 2' },
	{ value: 3, label: '标题 3' },
	{ value: 4, label: '标题 4' },
	{ value: 5, label: '标题 5' },
]
const currentAlign = ref<string>('left')

const syncCurrentAlign = () => {
	const ed = editor.value
	if (!ed) return
	try {
		const align = ed.getAttributes('paragraph').textAlign || ed.getAttributes('heading').textAlign || 'left'
		currentAlign.value = align
	} catch (_e) {
		currentAlign.value = 'left'
	}
}

const setAlign = (align: string) => {
	const ed = editor.value
	if (!ed) return
	ed.chain().focus().setTextAlign(align).run()
	syncCurrentAlign()
}

const currentBlock = ref(0)

const syncCurrentBlock = () => {
	const ed = editor.value
	if (!ed) return
	try {
		let lv = 0
		for (let i = 1; i <= 5; i++) {
			if (ed.isActive('heading', { level: i })) { lv = i; break }
		}
		currentBlock.value = lv
	} catch (_e) {
		currentBlock.value = 0
	}
}

const applyBlock = (val: number | string) => {
	const ed = editor.value
	if (!ed) return
	const v = Number(val)
	if (v === 0) {
		ed.chain().focus().setParagraph().run()
	} else {
		ed.chain().focus().toggleHeading({ level: Math.min(6, v) }).run()
	}
	syncCurrentBlock()
}

// ── 上传本地图片：POST /api/system/file/ → 长期有效 proxy URL 插到光标处（与正文编辑器一致） ──
const imageUploadInput = ref<HTMLInputElement | null>(null)
const uploadingImage = ref(false)

const triggerImageUpload = () => {
	if (!editor.value) return
	imageUploadInput.value?.click()
}

const onImageUploadChange = async (e: Event) => {
	const input = e.target as HTMLInputElement
	const file = input.files?.[0]
	input.value = ''
	if (!file) return
	if (!/^image\//.test(file.type)) { ElMessage.warning('请选择图片文件'); return }
	if (file.size > 20 * 1024 * 1024) { ElMessage.warning('图片不能超过 20MB'); return }

	uploadingImage.value = true
	try {
		const formData = new FormData()
		formData.append('file', file)
		const token = Session.get('token')
		const resp = await fetch(getBaseURL() + 'api/system/file/', {
			method: 'POST',
			headers: token ? { Authorization: 'JWT ' + token } : {},
			body: formData,
		})
		const json = await resp.json()
		if (json?.code !== 2000 || !json?.data?.id) {
			throw new Error(json?.message || '上传失败')
		}
		// 优先用后端返回的带签名 proxy URL（proxy 端点强制验签），回退自行拼接。
		// 导出时后端按代理 URL 内嵌 file id 反查 FileList。
		const uploadedProxy: string = json.data.proxy_url || `api/system/file/${json.data.id}/proxy/`
		const proxyUrl = /^https?:\/\//.test(uploadedProxy) ? uploadedProxy : getBaseURL() + uploadedProxy.replace(/^\//, '')
		editor.value.chain().focus().setImage({ src: proxyUrl, alt: file.name }).run()
	} catch (err: any) {
		ElMessage.error(err?.message || '图片上传失败，请重试')
	} finally {
		uploadingImage.value = false
	}
}

onMounted(() => {
	editor.value = new Editor({
		extensions: [
			...tiptapEditorCore(),
			CodeBlock,
		],
		content: props.modelValue || '',
		editable: !props.disabled,
		editorProps: {
			// 段首空格→全角空格(U+3000)：模板正文缩进/对齐用全角空格表达(与导入 docx 的一致)，
			// 半角空格在 HTML 中会被折叠、看不出效果；光标位于段首或段首空白串内按空格时改为插入 U+3000。
			handleKeyDown: (view: any, event: KeyboardEvent) => {
				if (event.key !== ' ' || event.code !== 'Space') return false;
				if (event.isComposing || event.altKey || event.ctrlKey || event.metaKey) return false;
				const { selection, doc } = view.state;
				if (!selection.empty) return false; // 有选区时保持默认(替换选区)
				const $pos = doc.resolve(selection.from);
				// 仅普通段落生效；列表项/标题/代码块不转换(代码块内缩进需保留 ASCII 空格)
				if (!$pos.parent.isTextblock || $pos.parent.type.name !== 'paragraph') return false;
				const before = $pos.parent.textBetween(0, $pos.parentOffset, '￼', '￼');
				if (!/^[\s\u3000]*$/.test(before)) return false; // 不在段首空白串内 → 正常空格
				event.preventDefault();
				view.dispatch(view.state.tr.insertText('\u3000'));
				return true;
			},
		},
		onUpdate: ({ editor }) => {
			emit('update:modelValue', editor.getHTML());
			syncCurrentBlock();
			syncCurrentAlign();
		},
	})
	editor.value.on('selectionUpdate', syncCurrentBlock)
	editor.value.on('selectionUpdate', syncCurrentAlign)
});

watch(
	() => props.modelValue,
	(v) => {
		// 2nd arg 是 boolean emitUpdate(见 @tiptap/core setContent 签名),传 false 避免
		// setContent 触发 onUpdate,从而外部赋值不会反向 emit 覆盖用户编辑。
		if (editor.value && v !== undefined && v !== editor.value.getHTML()) {
			editor.value.commands.setContent(v || '', false);
		}
	}
);

onBeforeUnmount(() => {
	if (editor.value) editor.value.destroy();
});
</script>

<style scoped>
.tiptap-field { border: 1px solid #dcdfe6; border-radius: 4px; }
.tiptap-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  padding: 5px 8px;
  border-bottom: 1px solid #e6e9ef;
  background: #fff;
}
/* 扁平"图标+文字"按钮（与正文编辑器一致，参考链企 umo-toolbar） */
.tiptap-toolbar .tip-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 28px;
  padding: 0 8px;
  border: none;
  border-radius: 5px;
  background: transparent;
  color: #3b4048;
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
  user-select: none;
  transition: background-color 0.12s, color 0.12s;
}
.tiptap-toolbar .tip-item:hover { background: #f0f2f5; }
.tiptap-toolbar .tip-item:active { background: #e6e9ef; }
.tiptap-toolbar .tip-item.on { background: #e7f0ff; color: #2060df; }
.tiptap-toolbar .tip-item.on:hover { background: #d9e8ff; }
.tiptap-toolbar .tip-item svg {
  width: 16px;
  height: 16px;
  flex: none;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.tiptap-toolbar .tip-item > span { white-space: nowrap; }
/* 段落样式下拉触发器：带小三角 */
.tiptap-toolbar .tip-item.block-dd::after {
  content: '▾';
  margin-left: 2px;
  font-size: 9px;
  color: #9aa1ac;
  transition: color 0.12s;
}
.tiptap-toolbar .tip-item.block-dd.on::after { color: #2060df; }
.tiptap-toolbar .tip-item.uploading { color: #2060df; }
/* 分组间竖分隔 */
.tiptap-toolbar .tip-sep {
  width: 1px;
  height: 16px;
  background: #e3e6ea;
  margin: 0 6px;
}
.tiptap-content { padding: 12px 16px; min-height: 360px; }
.tiptap-content :deep(.tiptap) { outline: none; min-height: 336px; }
.tiptap-content :deep(.tiptap) :where(h1, h2, h3) { margin: 0.6em 0 0.3em; }
.tiptap-content :deep(.tiptap) table { border-collapse: collapse; width: 100%; }
.tiptap-content :deep(.tiptap) img { max-width: 100%; height: auto; }
/* 可调整图片(ResizableImage NodeView)：hover 时右下角出现圆形拖拽徽标(链企式)。
   结构：.rb-image(外层，居中时撑满整行) > .rb-image-box(内层相对定位，包住图与手柄)。
   定位与外形放这里而非 inline style(Vue 数值样式序列化会丢 right/bottom)。
   默认隐藏且不拦截事件；hover 图片时出现、可拖。 */
.tiptap-content :deep(.rb-image-box) {
  max-width: 100%;
}
.tiptap-content :deep(.rb-image-handle) {
  position: absolute;
  right: -8px;
  bottom: -8px;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #fff;
  border: 1px solid #c9d6e5;
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.18);
  cursor: se-resize;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #409eff;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.15s;
}
.tiptap-content :deep(.rb-image:hover .rb-image-handle),
.tiptap-content :deep(.rb-image .rb-image-handle:active) {
  opacity: 1;
  pointer-events: auto;
}
/* 拖拽调整大小时显示图片边框(看清当前尺寸)；仍把手柄高亮。
   用 box-shadow 而非 outline(全局 reset 可能把 outline 覆盖成 none) */
.tiptap-content :deep(.rb-image[data-dragging="true"] .rb-image-box) {
  outline: 1px dashed #409eff !important;
  outline-offset: 1px;
  box-shadow: 0 0 0 1px #409eff;
}
.tiptap-content :deep(.rb-image[data-dragging="true"] .rb-image-handle) {
  opacity: 1;
  pointer-events: auto;
}
.tiptap-content :deep(.tiptap) th, .tiptap-content :deep(.tiptap) td { border: 1px solid #333; padding: 4px 8px; }
.tiptap-content :deep(.tiptap) th { background: #f0f0f0; }
</style>
