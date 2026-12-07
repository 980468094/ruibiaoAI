<template>
	<div style="display: flex;gap: 10px;background-color: #fff;height: calc(100vh - 210px);overflow: hidden;">
		<div class="stpefour-tree">
			  <el-tree
	            :data="documentInfoStore.tableData"
	            node-key="id"
	            :current-node-key="currentNodeKey"
	            default-expand-all
	            :expand-on-click-node="false"
	            highlight-current
	            @node-click="handleNodeClick"
	          >
	            <template #default="{ node, data }">
	              <div style="display: flex;justify-content: space-between;align-items: center;">
	                <div class="single-line" style="font-family: emoji;font-size: 12px;display: flex;align-items: center;gap: 4px;">
	                  <template v-if="!props.isSeccess">
	                <span v-if="data.children&&data.children.length>0 &&getStatusByIsstatus(data,data.children)==1"  class="tree-status"></span>
	                <span v-if="data.children&&data.children.length>0 &&getStatusByIsstatus(data,data.children)==2"  class="noStatus tree-status"></span>
	                 <span v-if="!data.children||data.children.length==0" :class="`${data.status == 1 ? 'tree-status' : 'noStatus tree-status'}`"></span>
	              </template>
	              <template v-else>
	                 <span class="tree-status"></span>
	              </template>
	                <!-- 标书类型徽章：仅混合模式时显示 -->
	                <span v-if="documentInfoStore.bid_type === 2" class="tree-bid-type" :class="data.is_business ? 'business' : 'technical'">
	                  {{ data.is_business ? '商' : '技' }}
	                </span>
	                <span>{{ data.title || node.label }}</span>
	                </div>

	                <div style="width: 30px;" v-if="(!data.children || data.children.length === 0) && data.status !== 1">
	                  <!-- <a @click="append(data)"> ... </a> -->
	                   <div v-if="data.isLoading">
	                    <el-loading type="spinner" color="#4caf50" />
	                   </div>
	                   <el-dropdown v-else>
	                    <span class="el-dropdown-link" v-if="!props.isSeccess">
	                      <el-icon class="el-icon--right">
	                        <arrow-down />
	                      </el-icon>
	                    </span>
	                    <!-- 确保在vue中正确使用arrow-down图标 -->
	                    <template #dropdown>
	                      <el-dropdown-menu>
	                        <el-dropdown-item @click="handleTextWriteClick(data)"> 正文编写 </el-dropdown-item>
	                      </el-dropdown-menu>
	                    </template>
	                    </el-dropdown>
	                  <div>

	                  </div>
	                  <!-- <a style="margin-left: 8px" @click="remove(node, data)"> </a> -->
	                </div>
	              </div>
	            </template>
	          </el-tree>
		</div>
		<div class="editor-container" :class="{ 'with-panel': showSourcePlan }">
			<div v-show="isViewEditor">

				<div style="display: flex; justify-content: space-between;align-items: center;margin-bottom: 10px;font-size: 14px;">
					<div>{{ documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.title || '标题' }}</div>
	        <!-- <div @click="startGeneration">流式输出</div> -->
					<div>
						<button class="spp-toggle" @click="showSourcePlan = !showSourcePlan" :class="{ active: showSourcePlan }">来源规划</button>
					<!-- word_count 为 0 表示商务章节不设字数，只显示实际字数 -->
					<template v-if="documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.word_count">
					{{documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.have_words || 0}}/ {{documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.word_count}}字
					</template>
					<template v-else>
					已写 {{documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.have_words || 0}} 字
					</template>
					</div>
				</div>
				<div class="editor-wrapper">
          <!-- 改写工具栏：润色/扩写/缩写/重写/自定义 -->
          <div class="rewrite-bar" :class="{ 'is-busy': rewriting }">
            <div class="rw-group">
              <button type="button" class="rw-op" :class="{ 'is-active': activeAction === 'polish' }" :disabled="rewriting" @click="applyRewrite('polish')">
                <el-icon><EditPen /></el-icon><span>润色</span>
              </button>
              <button type="button" class="rw-op" :class="{ 'is-active': activeAction === 'expand' }" :disabled="rewriting" @click="applyRewrite('expand')">
                <el-icon><DocumentAdd /></el-icon><span>扩写</span>
              </button>
              <button type="button" class="rw-op" :class="{ 'is-active': activeAction === 'shorten' }" :disabled="rewriting" @click="applyRewrite('shorten')">
                <el-icon><Fold /></el-icon><span>缩写</span>
              </button>
              <button type="button" class="rw-op" :class="{ 'is-active': activeAction === 'rewrite' }" :disabled="rewriting" @click="applyRewrite('rewrite')">
                <el-icon><RefreshRight /></el-icon><span>重写</span>
              </button>
            </div>
            <div class="rw-divider" />
            <div class="rw-custom">
              <el-icon class="rw-pencil"><EditPen /></el-icon>
              <textarea ref="rwInputRef" v-model="customPrompt" class="rw-input" rows="1" placeholder="输入修改要求（Ctrl+Enter 应用）" :disabled="rewriting" @input="autoResizeTextarea" @keyup.ctrl.enter="applyRewrite('custom')"></textarea>
              <button type="button" class="rw-apply" :disabled="rewriting || !customPrompt" @click="applyRewrite('custom')">
                {{ rewriting ? '改写中…' : '应用' }}
              </button>
            </div>
          </div>

          <!-- 改写进行中状态条：spinner + 后端进度文案 + 已生成字数（反馈口径与"开始编写"的进度层一致） -->
          <div v-if="rewriting" class="rewrite-status" role="status" aria-live="polite">
            <span class="rs-spinner" aria-hidden="true"></span>
            <span class="rs-tag">{{ actionLabel }}</span>
            <span class="rs-text">{{ rewriteStatus || '正在启动改写…' }}</span>
            <span v-if="rewriteWords > 0" class="rs-words">已生成 {{ rewriteWords }} 字</span>
          </div>

					<!-- tiptap 编辑器 -->
					<div class="tiptap-editor" v-if="editor">
						<div class="tiptap-toolbar">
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
							<!-- 段落样式下拉：正文 / 标题1~5（既能设置标题，也能切回正文） -->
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
							<button type="button" class="tip-item" title="从图库插入图片" @click="openGalleryDialog()">
								<svg viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></svg><span>图库图片</span>
							</button>
							<button type="button" class="tip-item" :class="{ uploading: uploadingImage }" title="上传本地图片" @click="triggerImageUpload">
								<svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="m17 8-5-5-5 5M12 3v12"/></svg><span>{{ uploadingImage ? '上传中…' : '上传图片' }}</span>
							</button>
							<input ref="imageUploadInput" type="file" accept="image/*" style="display: none"
							       @change="onImageUploadChange" />
						</div>
						<!-- :style 注入缩放系数，作用于纸张(.tiptap)；zoom 真实重排，滚动条自动跟随 -->
						<EditorContent :editor="editor" class="tiptap-content" :style="{ '--editor-zoom': String(editorZoom) }" />
						<!-- 页面缩放：独立悬浮在编辑区右下角，不随正文滚动 -->
						<div class="zoom-float">
							<button type="button" class="zf-btn" :disabled="editorZoom <= MIN_ZOOM" title="缩小" @click="zoomEditor(-ZOOM_STEP)">
								<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35M8 11h6"/></svg>
							</button>
							<button type="button" class="zf-pct" title="点击重置为 100%" @click="zoomReset">{{ Math.round(editorZoom * 100) }}%</button>
							<button type="button" class="zf-btn" :disabled="editorZoom >= MAX_ZOOM" title="放大" @click="zoomEditor(ZOOM_STEP)">
								<svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35M11 8v6M8 11h6"/></svg>
							</button>
						</div>
					</div>

					<!-- 来源规划屏 -->
					<SourcePlanPanel
						v-if="showSourcePlan"
						:node="currentPlanNode"
						@restore-snapshot="handleRestoreSnapshot"
						@update-slot-data="handleUpdateSlotData" />

          <!-- 进度显示层：正文尚未输出时展示等待进度，正文到达后自动隐藏 -->
          <div v-if="!currentHtml && currentProgress" class="progress-overlay">
            <div class="progress-spinner"><el-loading type="spinner" color="#4caf50" /></div>
            <div class="progress-text">{{ currentProgress }}</div>
          </div>

          <div class="go-btn">
				    <el-button type="primary" @click="save">保存</el-button>
				</div>
					<!-- 置顶按钮 -->

				</div>
			</div>
			<div v-show="!isViewEditor" style="height: 500px;width: 100%;padding-top:50px;">
				<el-empty description="当前章节有子章节，无法进行编写" />
			</div>
		</div>
		</div>

		<!-- 插入图库图片：检索任务关联图库，点选即插到光标处（方案B） -->
		<el-dialog v-model="galleryDialogVisible" title="插入图库图片" width="760px" append-to-body>
			<div class="gallery-dialog">
				<div class="gallery-search-bar">
					<el-input v-model="galleryKeyword" placeholder="输入关键词检索任务关联图库（如：现场、设备、结构图）" clearable @keyup.enter="searchGallery" @clear="searchGallery" />
					<el-button type="primary" :loading="galleryLoading" @click="searchGallery">搜索</el-button>
				</div>
				<div v-if="!galleryLoading && galleryImages.length === 0" class="gallery-empty">
					未找到匹配图片，可更换关键词重试
				</div>
				<div class="gallery-grid">
					<div v-for="img in galleryImages" :key="img.id" class="gallery-item" @click="insertGalleryImage(img)">
						<img :src="img.url" :alt="img.title || img.name" loading="lazy" />
						<span class="gallery-item-title">{{ img.title || img.name }}</span>
						<span v-if="isImageUsed(img)" class="gallery-item-used">已用</span>
					</div>
				</div>
			</div>
		</el-dialog>
	</template>

<script setup lang="ts" name="wngEditor">
import * as fileApi from '../api';
import { reactive, watch, onBeforeUnmount, ref, computed, nextTick, onMounted } from 'vue';
import { ElTree, ElDropdown, ElDropdownMenu, ElDropdownItem, ElButton, ElEmpty, ElIcon, ElLoading, ElDialog, ElInput } from 'element-plus';
import { ArrowDown } from '@element-plus/icons-vue';

import { useRoute } from 'vue-router'
import SourcePlanPanel from './SourcePlanPanel.vue'
import { documentInfo } from '/@/stores/documentSetInfo';
import { ElMessage } from 'element-plus';
import { EditPen, DocumentAdd, Fold, RefreshRight } from '@element-plus/icons-vue';

// tiptap
import { Editor, EditorContent } from '@tiptap/vue-3';
import { MermaidCodeBlock } from './tiptap-mermaid';
import { tiptapEditorCore } from '/@/components/tiptap/editorExtensions';

import { SSEPostClient } from '/@/utils/ssePostClient';
import { getBaseURL } from '/@/utils/baseUrl';
import { countWords } from '/@/utils/wordCount';
import { Session } from '/@/utils/storage';

const route = useRoute()
const props = defineProps({
  isSeccess: {
    type: Boolean,
    default: false
  }
})
function getStatusByIsstatus(data:any,children:any) {

  // 处理空数组（根据业务需求，这里默认返回1，可修改）
  if (!children || children.length === 0)
    return 1;

  // 提取所有子节点的 isDone 状态
  const statusList = children.map((item: { status: any; }) => item.status);

  // 检查是否全为 1
  const allIsTwo = statusList.every((status: number) => status === 1);
  if (allIsTwo)
   {
    data.status = 1
    return 1;
   }

  // 检查是否全为 undefined
  const allIsUndefined = statusList.every((status: undefined) => status === undefined);
  if (allIsUndefined)
   {
      data.status = 2
      return 2;
    }
  return 2;
}
// 获取documentInfoStore实例
const documentInfoStore = documentInfo();

// 定义子组件向父组件传值/事件
const emit = defineEmits(['getCatalogue', 'textWrite']);
const showSourcePlan = ref(false);

// 初始化currentNodeKey和其他相关状态
let currentNodeKey = ref(documentInfoStore.selectedChapterId || 0);
const isViewEditor = ref(true)
const selectedNode = ref(null) // 存储当前选中的节点信息

// 来源规划：当前节点的完整数据（含 node_type/source_ref/snapshot/slot）
const currentPlanNode = computed(() => {
  const id = currentNodeKey.value
  const data = documentInfoStore.clientSides[id]
  if (!data) return null
  return { id, ...data }
})

function handleRestoreSnapshot(snapshot: string) {
  if (editor.value) editor.value.commands.setContent(snapshot || '', false)
}

async function handleUpdateSlotData(slotData: any) {
  const id = currentNodeKey.value
  if (!id) return
  try {
    await fetch(`/api/writecataloguefull1/${id}/`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ slot_data: JSON.stringify(slotData) }),
    })
    // 刷新本地数据
    if (documentInfoStore.clientSides[id]) {
      documentInfoStore.clientSides[id].slot_data = slotData
    }
  } catch (e) {
    console.error('更新槽位数据失败', e)
  }
}

// 处理正文编写点击事件
const handleTextWriteClick = (data) => {
  emit('textWrite', data);
}

// ── tiptap 编辑器 ──
// paragraph/heading 的 style 属性扩展与 StarterKit 等基础配置见
// /@/components/tiptap/editorExtensions（与商务模板 TiptapField 共用，保证 HTML 往返一致）
const editor = ref<Editor | null>(null);

// ── 段落样式下拉：正文 / 标题1~5 ──
// 用下拉替代多个标题按钮：既能设置标题，也能随时切回正文。
const blockItems = [
  { value: 0, label: '正文' },
  { value: 1, label: '标题 1' },
  { value: 2, label: '标题 2' },
  { value: 3, label: '标题 3' },
  { value: 4, label: '标题 4' },
  { value: 5, label: '标题 5' },
]

// 当前光标所在对齐方式：left/center/right/justify（与段落/标题样式共用 style 属性）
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

// 当前光标所在块级格式：0=正文，1..5=标题
const currentBlock = ref(0)

// 读取当前选区块级格式，刷新下拉显示（用 isActive 判断，跨节点/边界更稳）
const syncCurrentBlock = () => {
  const ed = editor.value
  if (!ed) return
  try {
    let lv = 0
    for (let i = 1; i <= 5; i++) {
      if (ed.isActive('heading', { level: i })) {
        lv = i
        break
      }
    }
    currentBlock.value = lv
  } catch (_e) {
    currentBlock.value = 0
  }
}

// 应用块级格式：0=正文(setParagraph)，否则 toggleHeading 到对应级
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

// 改写功能：润色/扩写/缩写/重写/自定义
const rewriting = ref(false)
const customPrompt = ref('')
const rwInputRef = ref<HTMLTextAreaElement | null>(null)
// 改写进行中的反馈状态：后端进度文案 / 已生成字数 / 当前动作（驱动状态条与按钮动画）
const rewriteStatus = ref('')
const rewriteWords = ref(0)
const activeAction = ref('')
const ACTION_LABELS: Record<string, string> = {
  polish: '润色', expand: '扩写', shorten: '缩写', rewrite: '重写', custom: '自定义改写',
}
const actionLabel = computed(() => ACTION_LABELS[activeAction.value] || '改写')
// ── 插入图库图片（方案B：占位符 + 人工检索插入） ──
const galleryDialogVisible = ref(false)
const galleryKeyword = ref('')
const galleryLoading = ref(false)
const galleryImages = ref<any[]>([])
const usedImageUrls = ref<Set<string>>(new Set())
const taskGalleryIds = ref<number[]>([])
// textarea 随内容自适应高度（上限 120px，超出滚动）
const autoResizeTextarea = () => {
  const el = rwInputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(el.scrollHeight, 120) + 'px'
}
watch(customPrompt, () => { nextTick(autoResizeTextarea) })
const hasAutoSelectedChapter = ref(false);

// 当前选中章节的正文与进度（响应式计算）
const currentHtml = computed(() =>
  documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.html || ''
);
const currentProgress = computed(() =>
  documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.progress || ''
);

// 字数统计：与后端 word_budget.count_words 同口径（汉字 + 中文标点 + 英文单词）
// 注意：不能再用编辑器 doc 的字符长度 —— 那是「字符数」，与后端口径不一致
const updateWordCount = (html: string) => {
  const currentId = documentInfoStore.selectedChapterId;
  if (currentId && documentInfoStore.clientSides[currentId] && editor.value) {
    documentInfoStore.clientSides[currentId].have_words = countWords(editor.value?.state.doc.textContent || '');
  }
};

/**
 * 设置编辑器内容。
 * 支持两种格式：
 * - string: HTML（兼容旧模式）
 * - object: ProseMirror JSON（新模式）
 */
const setEditorContent = (content: string | any = '') => {
  if (!editor.value) return;
  if (content && typeof content === 'object') {
    // ProseMirror JSON 模式
    const currentJSON = editor.value.getJSON();
    if (JSON.stringify(content) !== JSON.stringify(currentJSON)) {
      editor.value.commands.setContent(content, false);
    }
  } else {
    // HTML 字符串模式（兼容）
    const html = content || '';
    if (html !== editor.value.getHTML()) {
      editor.value.commands.setContent(html, false);
    }
  }
  updateWordCount('');
};

const handleNodeClick = (data) => {
  try {
    // 确保documentInfoStore和clientSides存在
    if (!documentInfoStore || !documentInfoStore.clientSides) {
      console.error('documentInfoStore或clientSides未正确初始化');
      return;
    }

    // 先更新当前节点状态
    currentNodeKey.value = data.id;
    selectedNode.value = data; // 保存当前选中的节点信息

    // 判断节点是否有子节点
    const hasChildren = data.children && data.children.length > 0;
    // 只有无子节点时才显示富文本编辑框
    isViewEditor.value = !hasChildren;

    if(isViewEditor.value){
      // 避免在组件初始化阶段触发不必要的更新
      if (documentInfoStore.selectedChapterId !== data.id) {
        documentInfoStore.selectedChapterId = data.id;
      }

      // 使用nextTick确保DOM更新完成后再更新编辑器内容
      nextTick(() => {
        // 只有在有路由ID、状态为1且没有缓存时才获取目录
        if(route.query.id && data.status === 1 && !documentInfoStore.clientSides[data.id]){
          emit('getCatalogue', data.id);
        } else {
          // 如果没有缓存数据，初始化一个空对象
          if (!documentInfoStore.clientSides[data.id]) {
            const str = {
              html: '',
              word_count: data.word_count ?? 4000,
              have_words: 0,
              title: data.title,
              id: data.id,
              isLoading: false
            };
            documentInfoStore.clientSides[data.id] = str;
          }

          // 同步 word_count，确保目录模式修改后正文模式也能更新
          documentInfoStore.clientSides[data.id].word_count = data.word_count ?? 4000;

          // 确保编辑器已初始化并更新内容
          if (editor.value) {
            setEditorContent(documentInfoStore.clientSides[data.id]?.html || '');
          }
        }
      });
    }
  } catch (error) {
    console.error('处理节点点击事件时发生错误:', error);
    ElMessage.error('切换章节时发生错误，请重试');
  }
};

const applyRewrite = (action: string) => {
  const id = documentInfoStore.selectedChapterId
  if (!id) { ElMessage.warning('请先选择节点'); return }
  if (action === 'custom' && !customPrompt.value) { ElMessage.warning('请输入修改要求'); return }
  // 内容来源：优先编辑器 HTML，编辑器为空时用 store 缓存（后端还会兜底从 DB 读取）
  let content = editor.value?.getHTML() || ''
  const side = documentInfoStore.clientSides[id] || {}
  if (!content.trim() || content.trim() === '<p></p>' || content.trim() === '<p><br></p>') {
    content = side.html || ''
  }
  if (!content.trim()) { ElMessage.warning('请先编写节点内容'); return }
  rewriting.value = true
  rewriteStatus.value = '正在启动改写…'
  rewriteWords.value = 0
  activeAction.value = action
  let fullText = ''
  const sse = new SSEPostClient()
  sse.on('message', (event: any) => {
    const data = String(event.data || '')
    if (data.includes('rewrite_progress')) {
      // 后端改写链路的进度消息（连接智能体/查询招标解析等），展示在状态条
      try {
        const str = data.replace(/^event: rewrite_progress\s*\n?/, '')
        const arr = JSON.parse(str)
        const msg = (Array.isArray(arr) ? arr[0]?.progress : arr?.progress) || ''
        if (msg) rewriteStatus.value = msg
      } catch (_e) { }
    } else if (data.includes('question_starting')) {
      try {
        const str = data.replace(/^event: question_starting\s*\n?/, '')
        const arr = JSON.parse(str)
        const chunk = (Array.isArray(arr) ? arr[0]?.chunk : arr?.chunk) || ''
        if (chunk) {
          fullText += chunk
          rewriteWords.value = countWords(fullText)
          const prev = documentInfoStore.clientSides[id] || {}
          // 流式期间丢弃 contentJson：html watcher 对 contentJson 优先、跳过 html 同步，
          // 不清掉的话编辑器全程看不到流式输出（手动保存过的章节必现）
          const { contentJson: _stale, ...rest } = prev
          documentInfoStore.clientSides[id] = { ...rest, html: fullText }
        }
      } catch (_e) { }
    } else if (data.includes('full_complete')) {
      rewriting.value = false
      rewriteStatus.value = ''
      activeAction.value = ''
      // 完成事件携带清洗后的完整正文（流式阶段可能混入工具调用前的叙述性消息），优先采用
      let serverText = ''
      try {
        const str = data.replace(/^event: full_complete\s*\n?/, '')
        serverText = JSON.parse(str)?.content || ''
      } catch (_e) { }
      const prev = documentInfoStore.clientSides[id] || {}
      const finalText = serverText || fullText || prev.html || ''
      documentInfoStore.clientSides[id] = { ...prev, html: finalText, progress: '' }
      // 同步到编辑器
      setEditorContent(finalText)
      ElMessage.success('修改完成')
      sse.close()
    }
  })
  sse.on('error', (err: any) => {
    rewriting.value = false
    rewriteStatus.value = ''
    activeAction.value = ''
    // 后端业务错误（event: error）携带 message，优先展示；网络错误用默认文案
    let msg = typeof err?.message === 'string' && err.message ? err.message : '修改失败，请重试'
    try {
      const parsed = JSON.parse(String(err?.data || ''))
      if (parsed?.message) msg = parsed.message
    } catch (_e) { }
    ElMessage.error(msg)
    sse.close()
  })
  // 流结束兜底：未收到 full_complete 就被服务端断开时复位状态并提示，避免按钮永久禁用
  sse.on('end', () => {
    if (!rewriting.value) return
    rewriting.value = false
    rewriteStatus.value = ''
    activeAction.value = ''
    ElMessage.error('改写中断：服务端未返回完成事件，请重试')
  })
  // 携带字数目标与写作要点，供扩写/重写时参考（与第一次编写节点对齐）
  const payload: any = { id, content, action, custom_prompt: customPrompt.value }
  if (side.word_count) payload.word_count = side.word_count
  sse.connect(getBaseURL() + 'api/rewritecontent/', {}, payload)
}

const save = function(){
  const l = documentInfoStore.clientSides[documentInfoStore.selectedChapterId]
  // 优先使用 JSON 格式保存，fallback 到 HTML
  const contentJson = editor.value?.getJSON()
  const contentHtml = editor.value?.getHTML() || ''
  l.content = contentHtml
  l.content_json = contentJson
  l.content_format = 'json'
  // 实时更新字数
  if (documentInfoStore.clientSides[documentInfoStore.selectedChapterId]) {
    documentInfoStore.clientSides[documentInfoStore.selectedChapterId].have_words = countWords(editor.value?.state.doc.textContent || '')
  }
  fileApi.Updatecontent(l).then(res=>{
    if (res.code === 2000) {
      // 赋值给documentInfoStore.tableData
     ElMessage.success("保存成功")
    } else {
      ElMessage.error(res.message || '获取目录失败')
    }
  })
}

// ── 插入图库图片：检索任务关联图库，点选即插到光标处 ──
// 扫描正文中已使用的图片 URL，用于标记"已用"（辅助去重，不强制）
const collectUsedImageUrls = (): Set<string> => {
  const urls = new Set<string>()
  const html = editor.value?.getHTML() || ''
  const re = /<img[^>]+src=["\']([^"\'']+)["\']/gi
  let m: RegExpExecArray | null
  while ((m = re.exec(html))) {
    const u = (m[1] || '').trim()
    if (u) urls.add(u)
  }
  return urls
}

// 获取任务关联图库 ID（TaskBid.picture_id，JSONField 数组）
const loadTaskGalleryIds = async (): Promise<number[]> => {
  const taskId = route.query.id
  if (!taskId) return []
  try {
    const res: any = await fileApi.GetOneData(taskId)
    let picIds = res?.data?.[0]?.picture_id
    if (typeof picIds === 'string') {
      try { picIds = JSON.parse(picIds) } catch { picIds = [] }
    }
    if (!Array.isArray(picIds)) return []
    return picIds.filter((x: any) => Number.isInteger(Number(x))).map(Number)
  } catch {
    return []
  }
}

const openGalleryDialog = async () => {
  galleryDialogVisible.value = true
  galleryImages.value = []
  usedImageUrls.value = collectUsedImageUrls()
  if (!taskGalleryIds.value.length) {
    taskGalleryIds.value = await loadTaskGalleryIds()
  }
  if (!taskGalleryIds.value.length) {
    ElMessage.warning('当前任务未关联图库，请先在任务设置中选择图库')
    return
  }
  searchGallery()
}

const searchGallery = async () => {
  if (!taskGalleryIds.value.length) return
  galleryLoading.value = true
  try {
    const res: any = await fileApi.getGallerySearch({
      gallery_ids: taskGalleryIds.value.join(','),
      keyword: galleryKeyword.value.trim() || undefined,
    })
    galleryImages.value = res?.data ?? []
  } catch {
    ElMessage.error('图库检索失败')
  } finally {
    galleryLoading.value = false
  }
}

const isImageUsed = (img: any): boolean => !!img.url && usedImageUrls.value.has(img.url)

// 点击正文占位符段落：从占位符描述提取检索词，预填后打开图库弹窗
// 占位符形态统一为 `[图：xxx]`（后端写入链 _normalize_gallery_placeholders 已归一）
const openGalleryDialogForPlaceholder = async (placeholderText: string) => {
  const keyword = (placeholderText || '')
    .replace(/^[【\[]*\s*(图|图片)[：:]\s*/, '')
    .replace(/\s*[】\]]*\s*$/, '')
    .trim()
  galleryKeyword.value = keyword
  await openGalleryDialog()
}

// 点选即插到光标处：用 tiptap setImage 命令插入行内图片。
// 光标位于占位符段落内时，先清掉该段的 data-placeholder 标记再插图，
// 避免图片插入后残留一条空占位提示条。
const insertGalleryImage = (img: any) => {
  if (!editor.value || !img.url) return
  const name = img.title || img.name || '图片'
  editor.value
    .chain()
    .focus()
    .updateAttributes('paragraph', { 'data-placeholder': null })
    .setImage({ src: img.url, alt: name })
    .run()
  galleryDialogVisible.value = false
}

// ── Word 式页面缩放：zoom 系数经 --editor-zoom 作用到纸张(.tiptap) ──
const MIN_ZOOM = 0.5
const MAX_ZOOM = 2
const ZOOM_STEP = 0.1
const editorZoom = ref(1)

const zoomEditor = (delta: number) => {
  const next = Math.round((editorZoom.value + delta) * 10) / 10
  editorZoom.value = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, next))
}
const zoomReset = () => {
  editorZoom.value = 1
}

// ── 手动上传本地图片：选文件 → POST /api/system/file/ → 用长期有效 proxy URL 插到光标处 ──
const imageUploadInput = ref<HTMLInputElement | null>(null)
const uploadingImage = ref(false)

const triggerImageUpload = () => {
  if (!editor.value) return
  imageUploadInput.value?.click()
}

const onImageUploadChange = async (e: Event) => {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  // 清空 input，保证同一文件可重复选择后仍触发 change
  input.value = ''
  if (!file) return
  // 仅图片
  if (!/^image\//.test(file.type)) {
    ElMessage.warning('请选择图片文件')
    return
  }
  if (file.size > 20 * 1024 * 1024) {
    ElMessage.warning('图片不能超过 20MB')
    return
  }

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
    // 优先用后端返回的带签名 proxy URL（proxy 端点强制验签）；老版本后端无 proxy_url 时回退自行拼接。
    // 导出时后端按代理 URL 内嵌的 file id 反查 FileList（见 material_resolver.lookup_file_list_by_proxy）。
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
  // 初始化 tiptap 编辑器
  editor.value = new Editor({
    extensions: [
      ...tiptapEditorCore(),
      MermaidCodeBlock,
    ],
    content: '',
    editable: true,
    onUpdate: ({ editor: ed }) => {
      const currentId = documentInfoStore.selectedChapterId;
      if (currentId && documentInfoStore.clientSides[currentId]) {
        documentInfoStore.clientSides[currentId].have_words = countWords(ed.state.doc.textContent || '');
      }
      syncCurrentBlock();
      syncCurrentAlign();
    },
  })
  // 光标移动/选区变化时刷新段落样式下拉
  editor.value.on('selectionUpdate', syncCurrentBlock)
  editor.value.on('selectionUpdate', syncCurrentAlign)

  // 拦截编辑器内点击：占位符段落→检索图库回填；链接→新标签页打开预览
  nextTick(() => {
    const editableEl = document.querySelector('.tiptap-content .tiptap')
    if (editableEl) {
      editableEl.addEventListener('click', (e: MouseEvent) => {
        const target = (e.target as HTMLElement);
        // 图库图片占位符：点击直接预填检索词打开弹窗
        const ph = target.closest('p[data-placeholder]');
        if (ph) {
          e.preventDefault();
          openGalleryDialogForPlaceholder(ph.getAttribute('data-placeholder') || '');
          return;
        }
        const a = target.closest('a');
        if (a && (a as HTMLAnchorElement).href) {
          e.preventDefault();
          window.open((a as HTMLAnchorElement).href, '_blank', 'noopener,noreferrer');
        }
      }, true);
    }
  })

  // 初始化后，如果有选中的叶子节点，立即加载内容
  if (selectedNode.value && isViewEditor.value && documentInfoStore.selectedChapterId) {
    const chapterData = documentInfoStore.clientSides[documentInfoStore.selectedChapterId];
    if (chapterData && editor.value) {
      setEditorContent(chapterData.html || '');
    }
  }
})

// 页面销毁时
onBeforeUnmount(() => {
  if (editor.value) {
    editor.value.destroy();
    editor.value = null;
  }
});



// 定义树节点类型
interface TreeNode {
  id: number;
  label?: string;
  title?: string;
  status: number;
  children?: TreeNode[];
}

const findNodeById = (treeData: TreeNode[], targetId: number): TreeNode | null => {
  for (const node of treeData) {
    if (node.id === targetId) {
      return node;
    }
    if (node.children && node.children.length > 0) {
      const foundNode = findNodeById(node.children, targetId);
      if (foundNode) {
        return foundNode;
      }
    }
  }
  return null;
};

const findFirstLeafNode = (treeData: TreeNode[] = []): TreeNode | null => {
  for (const node of treeData) {
    if (!node.children || node.children.length === 0) {
      return node;
    }
    const child = findFirstLeafNode(node.children);
    if (child) {
      return child;
    }
  }
  return null;
};

// 监听documentInfoStore.selectedChapterId的变化
watch(() => documentInfoStore.selectedChapterId, (newId) => {
  if (newId !== undefined && newId !== null && editor.value) {
    currentNodeKey.value = newId;
    const chapter = documentInfoStore.clientSides[newId];
    // 优先使用 contentJson，fallback 到 html
    if (chapter?.contentJson) {
      setEditorContent(chapter.contentJson);
    } else if (chapter?.html) {
      setEditorContent(chapter.html);
    } else {
      setEditorContent('');
    }
  }
});

// 监听当前选中章节的 contentJson 内容变化（新模式）
watch(() => documentInfoStore.selectedChapterId && documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.contentJson,
  (newJson, oldJson) => {
    if (newJson !== undefined && newJson !== oldJson && editor.value) {
      nextTick(() => {
        if (editor.value) {
          setEditorContent(newJson);
        }
      });
    }
  },
  { deep: true, immediate: false }
);

// 监听当前选中章节的 html 内容变化（兼容旧模式）
watch(() => documentInfoStore.selectedChapterId && documentInfoStore.clientSides[documentInfoStore.selectedChapterId]?.html,
  (newHtml, oldHtml) => {
    // 只有当内容真正发生变化且编辑器已初始化时才更新
    // 且当前没有 contentJson（避免覆盖 JSON 数据）
    if (newHtml !== undefined && newHtml !== oldHtml && editor.value) {
      const chapter = documentInfoStore.clientSides[documentInfoStore.selectedChapterId];
      if (chapter?.contentJson) return; // JSON 优先，跳过 html 更新
      nextTick(() => {
        if (editor.value) {
          setEditorContent(newHtml || '');
        }
      });
    }
  },
  { deep: true, immediate: false } // 深度监听，确保能捕获对象内部变化
);

watch(() => documentInfoStore.tableData,
  (nodes) => {
    if (hasAutoSelectedChapter.value || !nodes || nodes.length === 0) {
      return;
    }
    const firstLeafNode = findFirstLeafNode(nodes);
    if (firstLeafNode) {
      hasAutoSelectedChapter.value = true;
      nextTick(() => handleNodeClick(firstLeafNode));
    }
  },
  { deep: true, immediate: true }
);

// 暴露方法给父组件
defineExpose({
  handleNodeClick
});
</script>

<style scoped lang="scss">
/* 不同级别标题缩进 */
.level-1 { padding-left: 0; font-weight: 600; }
.level-2 { padding-left: 12px; }
.level-3 { padding-left: 24px; }
.level-4 { padding-left: 36px; }
.level-5 { padding-left: 48px; }
.level-6 { padding-left: 60px; }

:deep(.el-progress__text){
 color:#fff;
}

.writing-header{
  background: #f8f9fa;
  padding: 10px 20px;

  border-bottom: 1px solid #e9ecef;

  display: flex;
  justify-content: space-between;
  align-items: center;
}
:deep(.el-button--warning){
  background: #FFD338!important;
  color: #000000 !important;
}
.single-line {
  white-space: nowrap; /* 禁止文字换行 */
  overflow: hidden;    /* 超出容器部分隐藏 */
  text-overflow: ellipsis; /* 超出部分显示省略号 */
}
.editor-container{
  width: calc(100% - 380px);
  z-index: 1;
  display: flex;
}
.editor-container .tiptap-editor { flex: 1; min-width: 0; }
.editor-container.with-panel .tiptap-editor { width: calc(100% - 280px); }
.spp-toggle {
  font-size: 12px; padding: 2px 8px; border: 1px solid #dcdfe6; background: #fff;
  border-radius: 4px; cursor: pointer; color: #606266;
}
.spp-toggle.active { background: #409eff; color: #fff; border-color: #409eff; }
.spp-toggle:hover { border-color: #409eff; color: #409eff; }
.spp-toggle.active:hover { color: #fff; }
.spp-snapshot-html :deep(img) { max-width: 100%; }
/* mermaid 生成的整图独立成行：居中、四周留白，避免 inline 撑出多余行高/左对齐 */
.spp-snapshot-html :deep(img[src*="/media/mermaid/"]) {
  display: block;
  margin: 10px auto;
}
.spp-slot-status { display: flex; align-items: center; gap: 4px; }
.Textcontainer{
	height: 380px;
	overflow-y: scroll;
	width: 100%;
    margin: 0;

}
 .stpefour-tree{
    width: 360px;
    min-width: 360px;
    height: 100%;
    overflow: scroll;
    flex-shrink: 0; /* 防止被压缩 */
    flex-grow: 0; /* 防止自动伸展 */
  }
  .tree-status{
      display: inline-block;
      background: #20B759;
      width: 8px;
      height: 8px;
      margin-right: 5px;
      border-radius: 5px;
  }
  .noStatus{
    background: #999999;
  }
  /* 标书类型徽章：商务标(橙红) / 技术标(蓝) */
  .tree-bid-type {
    flex-shrink: 0;
    width: 16px;
    height: 16px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    font-size: 10px;
    font-weight: 600;
    line-height: 1;
    border-radius: 3px;
    color: #fff;
  }
  .tree-bid-type.business { background: #e6a23c; }
  .tree-bid-type.technical { background: #409eff; }

/* 加载提示样式 */
.editor-wrapper {
  position: relative;
  display: flex;
  flex-direction: column;
  width: 100%;
  height: calc(100vh - 260px);
  background-color: #fff;
  border: 1px solid #e8e8e8;
  overflow: hidden;
  border-radius: 4px;
}

/* 改写工具条 */
.rewrite-bar {
  position: sticky;
  top: 0;
  z-index: 20;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 10px 14px;
  margin-bottom: 12px;
  background: #fff;
  border: 1px solid #e3e8f0;
  border-radius: 10px;
  box-shadow: 0 2px 10px rgba(31, 42, 73, 0.06);
  transition: opacity 0.2s ease, border-color 0.2s ease;
  &.is-busy {
    opacity: 0.75;
    border-color: #c6dbff;
    box-shadow: 0 2px 10px rgba(47, 111, 237, 0.12);
  }
}
.rw-group { display: flex; gap: 4px; }
.rw-op {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  color: #4a5468;
  font-size: 13px;
  font-family: inherit;
  line-height: 1.2;
  cursor: pointer;
  transition: color 0.15s ease, background-color 0.15s ease, border-color 0.15s ease;
  .el-icon { font-size: 15px; }
  &:hover:not(:disabled) {
    color: #2f6fed;
    background: #eef4ff;
    border-color: #dbe7ff;
  }
  &:disabled { opacity: 0.5; cursor: not-allowed; }
  &:focus-visible { outline: 2px solid #2f6fed; outline-offset: 1px; }
  /* 正在执行的改写动作：高亮 + 图标旋转（明确的"进行中"信号） */
  &.is-active {
    opacity: 1;
    color: #2f6fed;
    background: #eef4ff;
    border-color: #dbe7ff;
    .el-icon { animation: spin 1s linear infinite; }
  }
}
.rw-divider { width: 1px; height: 18px; background: #eceff4; }
.rw-custom { display: flex; align-items: center; gap: 8px; flex: 1; min-width: 0; }
.rw-pencil { color: #b8c0cf; font-size: 15px; margin-left: 2px; flex-shrink: 0; }
.rw-input {
  flex: 1;
  min-width: 0;
  min-height: 30px;
  max-height: 120px;
  padding: 5px 10px;
  border: 1px solid #e3e8f0;
  border-radius: 8px;
  background: #f8fafd;
  color: #1f2733;
  font-size: 13px;
  font-family: inherit;
  line-height: 1.5;
  resize: none;
  overflow-y: auto;
  transition: border-color 0.15s ease, box-shadow 0.15s ease, background-color 0.15s ease;
  &::placeholder { color: #a6b0bf; }
  &:focus {
    outline: none;
    border-color: #2f6fed;
    background: #fff;
    box-shadow: 0 0 0 3px rgba(47, 111, 237, 0.12);
  }
  &:disabled { opacity: 0.6; cursor: not-allowed; }
}
.rw-apply {
  flex-shrink: 0;
  height: 30px;
  padding: 0 16px;
  border: none;
  border-radius: 8px;
  background: #2f6fed;
  color: #fff;
  font-size: 13px;
  font-weight: 500;
  font-family: inherit;
  cursor: pointer;
  transition: background-color 0.15s ease, opacity 0.15s ease;
  &:hover:not(:disabled) { background: #1d5bd8; }
  &:disabled { opacity: 0.55; cursor: not-allowed; }
  &:focus-visible { outline: 2px solid #1d5bd8; outline-offset: 1px; }
}
/* 改写进行中状态条：spinner + 动作标签 + 后端进度文案 + 已生成字数 */
.rewrite-status {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  padding: 7px 14px;
  border: 1px solid #d5e3ff;
  border-radius: 8px;
  background: linear-gradient(90deg, #f0f6ff 0%, #fbfdff 100%);
  color: #2f6fed;
  font-size: 13px;
}
.rs-spinner {
  flex-shrink: 0;
  width: 14px;
  height: 14px;
  border: 2px solid #c6dbff;
  border-top-color: #2f6fed;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
.rs-tag {
  flex-shrink: 0;
  padding: 1px 8px;
  border-radius: 999px;
  background: #2f6fed;
  color: #fff;
  font-size: 12px;
  line-height: 18px;
}
.rs-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  animation: progress-pulse 1.6s ease-in-out infinite;
}
.rs-words {
  flex-shrink: 0;
  margin-left: auto;
  color: #6a9be8;
  font-variant-numeric: tabular-nums;
}
@media (prefers-reduced-motion: reduce) {
  .rw-op, .rw-input, .rw-apply { transition: none; }
  .rs-spinner, .rw-op.is-active .el-icon, .rs-text { animation: none; }
}

/* 进度显示层 */
.progress-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  background-color: rgba(255, 255, 255, 0.92);
  z-index: 10;
}
.progress-spinner {
  display: flex;
  align-items: center;
  justify-content: center;
}
.progress-text {
  color: #606266;
  font-size: 14px;
  letter-spacing: 1px;
  animation: progress-pulse 1.6s ease-in-out infinite;
}
@keyframes progress-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.55; }
}

/* 置顶按钮样式 */
.go-top-btn {
  position: absolute;
  bottom: 30px;
  right: 30px;
  background-color: #25A5FF;
  color: white;
  border: none;
  border-radius: 50%;
  padding: 8px 14px;
  cursor: pointer;
  font-size: 20px;
  z-index: 9999;
  transition: all 0.3s ease;
}
.go-btn{
  position:absolute;
  bottom: 20px;
  left:45%;
  z-index: 999;
}

/* el-tree 选中高亮样式增强 */
:deep(.el-tree-node.is-current > .el-tree-node__content) {
  background-color: #e6f4ff !important;
  color: #1890ff !important;
  font-weight: 500;
}

:deep(.el-tree-node.is-current > .el-tree-node__content:hover) {
  background-color: #bae0ff !important;
}

.go-top-btn:hover {
  background-color: #1a95e0;
  transform: translateY(-2px);
}

.go-top-btn:active {
  transform: translateY(0);
}

.loading-overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  bottom: 0;
  background-color: rgba(255, 255, 255, 0.8);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  backdrop-filter: blur(2px);
}

.loading-spinner {
  width: 30px;
  height: 30px;
  border: 3px solid #f3f3f3;
  border-top: 3px solid #25A5FF;
  border-radius: 50%;
  animation: spin 1s linear infinite;
  margin-bottom: 10px;
}

.loading-overlay span {
  color: #333;
  font-size: 14px;
  font-weight: 500;
}

@keyframes spin {
  0% { transform: rotate(0deg); }
  100% { transform: rotate(360deg); }
}

/* 编辑器内附件链接样式：醒目可点击 */
:deep(.tiptap-content .tiptap a) {
  color: #1890ff;
  text-decoration: none;
  border-bottom: 1px dashed #1890ff;
  cursor: pointer;
  transition: all 0.2s;
}
:deep(.tiptap-content .tiptap a:hover) {
  color: #40a9ff;
  border-bottom-color: #40a9ff;
  background-color: rgba(24, 144, 255, 0.06);
}

/* 图库图片占位符：可见提示条（段落为空，内容由 data-placeholder 属性渲染），
   点击可直接预填检索词打开图库弹窗回填 */
:deep(.tiptap-content .tiptap p[data-placeholder]) {
  border: 1px dashed #e6a23c;
  background: rgba(230, 162, 60, 0.07);
  border-radius: 6px;
  padding: 8px 12px;
  margin: 10px 0;
  cursor: pointer;
  min-height: 18px;
}
:deep(.tiptap-content .tiptap p[data-placeholder]:hover) {
  background: rgba(230, 162, 60, 0.15);
  border-color: #cf8a1d;
}
:deep(.tiptap-content .tiptap p[data-placeholder]::before) {
  content: '\1F5BC\00A0' attr(data-placeholder) '\00A0（点击检索图库插入）';
  color: #b8741a;
  font-size: 13px;
}

/* 插入图库图片弹窗 */
.gallery-dialog {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.gallery-search-bar {
  display: flex;
  gap: 8px;
}
.gallery-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  max-height: 420px;
  overflow-y: auto;
}
.gallery-item {
  position: relative;
  border: 1px solid #e3e8f0;
  border-radius: 8px;
  overflow: hidden;
  cursor: pointer;
  transition: all 0.15s ease;
  background: #fff;
}
.gallery-item:hover {
  border-color: #2f6fed;
  box-shadow: 0 2px 8px rgba(47, 111, 237, 0.15);
}
.gallery-item img {
  width: 100%;
  height: 90px;
  object-fit: cover;
  display: block;
  background: #f2f4f7;
}
.gallery-item-title {
  display: block;
  padding: 6px 8px;
  font-size: 12px;
  color: #4a5468;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.gallery-item-used {
  position: absolute;
  top: 6px;
  right: 6px;
  background: rgba(230, 162, 60, 0.92);
  color: #fff;
  font-size: 11px;
  padding: 2px 6px;
  border-radius: 4px;
}
.gallery-empty {
  text-align: center;
  color: #a6b0bf;
  font-size: 13px;
  padding: 30px 0;
}

/* ===== tiptap 编辑器样式 ===== */
.tiptap-editor {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  border: 1px solid #e3e8f0;
  border-radius: 6px;
  overflow: hidden;
  /* 缩放浮层(.zoom-float)的定位参照：悬浮在编辑区右下角，不随正文滚动 */
  position: relative;
}
.tiptap-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
  padding: 5px 8px;
  border-bottom: 1px solid #e6e9ef;
  background: #fff;
  flex-shrink: 0;
}
/* 扁平"图标+文字"按钮（参考链企 umo-toolbar：无边框、hover 浅灰、激活浅蓝） */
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
.tiptap-toolbar .tip-item:hover {
  background: #f0f2f5;
}
.tiptap-toolbar .tip-item:active {
  background: #e6e9ef;
}
.tiptap-toolbar .tip-item.on {
  background: #e7f0ff;
  color: #2060df;
}
.tiptap-toolbar .tip-item.on:hover {
  background: #d9e8ff;
}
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
/* 按钮内文字 */
.tiptap-toolbar .tip-item > span {
  white-space: nowrap;
}
/* 段落样式下拉触发器：带小三角，跟随当前块样式高亮 */
.tiptap-toolbar .tip-item.block-dd::after {
  content: '▾';
  margin-left: 2px;
  font-size: 9px;
  color: #9aa1ac;
  transition: color 0.12s;
}
.tiptap-toolbar .tip-item.block-dd.on::after {
  color: #2060df;
}
/* 分组间竖分隔 */
.tiptap-toolbar .tip-sep {
  width: 1px;
  height: 16px;
  background: #e3e6ea;
  margin: 0 6px;
}
/* ── 页面缩放浮层：独立悬浮在编辑区右下角，脱离工具栏 ── */
.zoom-float {
  position: absolute;
  right: 18px;
  bottom: 18px;
  z-index: 20;
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 3px;
  background: #fff;
  border: 1px solid #e3e8f0;
  border-radius: 10px;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.14);
  user-select: none;
}
.zoom-float .zf-btn,
.zoom-float .zf-pct {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 26px;
  border: none;
  border-radius: 7px;
  background: transparent;
  color: #3b4048;
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
  transition: background-color 0.12s, color 0.12s;
}
.zoom-float .zf-btn { width: 26px; }
/* 百分比按钮：点击即重置为 100% */
.zoom-float .zf-pct {
  min-width: 48px;
  padding: 0 4px;
  color: #2060df;
  font-variant-numeric: tabular-nums;
}
.zoom-float .zf-btn:hover,
.zoom-float .zf-pct:hover { background: #f0f2f5; }
.zoom-float .zf-btn:active { background: #e6e9ef; }
.zoom-float .zf-btn:disabled {
  color: #c3c8d1;
  background: transparent;
  cursor: not-allowed;
}
.zoom-float .zf-btn svg {
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.7;
  stroke-linecap: round;
  stroke-linejoin: round;
}
/* 禁用态 */
.tiptap-toolbar .tip-item:disabled {
  color: #c3c8d1 !important;
  background: transparent !important;
  cursor: not-allowed;
}
.tiptap-toolbar .tip-item.uploading {
  color: #2060df;
}
.tiptap-content {
  /* 灰底"画布"：编辑器外壳固定不动，正文"纸张"放在灰里。
     纸张放大超出可视宽度时允许横向滚动(左对齐滚动，左侧内容始终可达) */
  padding: 24px 0;
  flex: 1;
  min-height: 0;
  overflow: auto;
  background: #e8eaed;
}
.tiptap-content :deep(.tiptap) {
  outline: none;
  /* Word 式页面缩放：--editor-zoom 由工具栏控制。
     CSS zoom 为整体等比(字体/行距/纸宽同比例)，不会让文字重新换行，
     只会让整张纸在灰底上放大缩小、四周灰边随之变化。 */
  zoom: var(--editor-zoom, 1);
  /* 固定"纸宽"的一页(Word 桌面感)：不铺满容器，四周留灰、水平居中。
     纸宽超可用宽(容器窄或放大后)时 margin auto 自动退化为左对齐+右溢出，
     由上层灰底容器横向滚动。纸宽可用 --sheet-w 调整。 */
  width: min(var(--sheet-w, 1000px), 100%);
  margin: 0 auto;
  min-height: 70vh;
  padding: 72px 96px;
  box-sizing: border-box;
  background: #fff;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.12);
  /* 正文默认版式：AI 生成的正文为纯语义 HTML，不带行内样式；
     在此给容器兜底默认 字号/行距/字族，让编辑器所见接近 Word 正文 */
  font-family: '宋体', SimSun, 'Songti SC', serif;
  font-size: 16px;   /* ≈ 小四 12pt */
  line-height: 2.0;
  color: #000;
}
/* 正文段落默认：首行缩进 2 字符（与导出 config 的 paragraph 一致，全部普通段落都缩进） */
.tiptap-content :deep(.tiptap) p {
  text-indent: 2em;
  margin: 0 0 0.3em;
}
/* 居中段落（图名/表名题注，后端落库带 text-align: center；含用户手动居中）：
   与导出 Word 题注样式一致，居中且不做首行缩进，否则视觉上偏右 */
.tiptap-content :deep(.tiptap) p[style*="text-align: center"],
.tiptap-content :deep(.tiptap) p[style*="text-align:center"] {
  text-indent: 0;
}
/* 列表项 / 表格单元格内的段落不做首行缩进 */
.tiptap-content :deep(.tiptap) li > p,
.tiptap-content :deep(.tiptap) th p,
.tiptap-content :deep(.tiptap) td p {
  text-indent: 0;
}
.tiptap-content :deep(.tiptap) :where(h1, h2, h3, h4, h5, h6) { margin: 0.8em 0 0.4em; }
/* 标题字号默认（若带行内 style 则以 style 为准） */
.tiptap-content :deep(.tiptap) h1 { font-size: 22px; font-weight: bold; }
.tiptap-content :deep(.tiptap) h2 { font-size: 18px; font-weight: bold; }
.tiptap-content :deep(.tiptap) h3 { font-size: 16px; font-weight: bold; }
.tiptap-content :deep(.tiptap) h4, .tiptap-content :deep(.tiptap) h5, .tiptap-content :deep(.tiptap) h6 { font-size: 14px; font-weight: bold; }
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
/* mermaid 生成的整图独立成行：居中、四周留白，避免 inline 撑出多余行高/左对齐。
   src 经 processImages 会拼成绝对地址(http://host/media/mermaid/...)，不能用 ^= 前缀匹配，需 *= 包含匹配 */
.tiptap-content :deep(.tiptap) img[src*="/media/mermaid/"],
.tiptap-content :deep(.tiptap) img[src^="data:image/svg+xml"][alt*="mermaid"],
.tiptap-content :deep(.tiptap) img[alt*="mermaid"] {
  display: block;
  margin: 10px auto;
}
.tiptap-content :deep(.tiptap) th, .tiptap-content :deep(.tiptap) td { border: 1px solid #333; padding: 4px 8px; }
.tiptap-content :deep(.tiptap) th { background: #f0f0f0; }
.tiptap-content :deep(.tiptap) pre {
  background: #f6f8fa;
  border-radius: 6px;
  padding: 12px 16px;
  overflow-x: auto;
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  font-size: 13px;
}
.tiptap-content :deep(.tiptap) code {
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
}

/* mermaid 代码块 */
.tiptap-content :deep(.mermaid-code-block) {
  border: 1px solid #d0d7de;
  border-radius: 6px;
  margin: 12px 0;
  overflow: hidden;
  background: #fff;
}
.tiptap-content :deep(.mermaid-toolbar) {
  display: flex;
  align-items: center;
  padding: 4px 10px;
  background: #f6f8fa;
  border-bottom: 1px solid #d0d7de;
}
.tiptap-content :deep(.mermaid-lang-tag) {
  font-size: 11px;
  color: #656d76;
  background: #eaeef2;
  padding: 1px 6px;
  border-radius: 3px;
}
.tiptap-content :deep(.mermaid-source) {
  display: block;
  width: 100%;
  box-sizing: border-box;
  min-height: 80px;
  padding: 10px 12px;
  border: none;
  outline: none;
  resize: vertical;
  font-family: 'SFMono-Regular', Consolas, 'Liberation Mono', Menlo, monospace;
  font-size: 13px;
  line-height: 1.5;
  background: #fafbfc;
  color: #1f2328;
}
.tiptap-content :deep(.mermaid-preview-wrap) {
  border-top: 1px solid #d0d7de;
  padding: 10px 12px;
  background: #fff;
}
.tiptap-content :deep(.mermaid-preview-label) {
  font-size: 11px;
  color: #656d76;
  margin-bottom: 6px;
}
.tiptap-content :deep(.mermaid-preview) {
  display: flex;
  justify-content: center;
  min-height: 40px;
}
.tiptap-content :deep(.mermaid-preview svg) {
  max-width: 100%;
  height: auto;
}
.tiptap-content :deep(.mermaid-error) {
  color: #cf222e;
  font-size: 12px;
  padding: 8px 10px;
  background: #ffebe9;
  border-radius: 4px;
}
</style>
