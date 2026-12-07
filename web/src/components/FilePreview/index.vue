<template>
  <el-dialog
    v-model="dialogVisible"
    :title="dialogTitle"
    width="80%"
    max-height="90vh"
    :close-on-click-modal="false"
    @close="handleClose"
  >
    <div class="preview-container">
      <!-- 图片预览 -->
      <div v-if="fileType === 'image'" class="image-preview">
        <div class="image-zoom-wrapper" @wheel.prevent="handleWheel">
          <img
            ref="imageRef"
            :src="previewUrl"
            alt="预览图片"
            class="preview-image"
            :class="{ 'zoomable': scale > 1 }"
            :style="imageStyle"
            @mousedown.prevent="handleMouseDown"
            @mousemove.prevent="handleMouseMove"
            @mouseup.prevent="handleMouseUp"
            @mouseleave.prevent="handleMouseUp"
          />
        </div>
        <div class="zoom-controls">
          <el-button-group>
            <el-button size="small" @click="zoomOut" :disabled="scale <= 0.25">
              <el-icon><ZoomOut /></el-icon>
            </el-button>
            <el-button size="small" @click="resetZoom" style="min-width: 60px;">
              {{ Math.round(scale * 100) }}%
            </el-button>
            <el-button size="small" @click="zoomIn" :disabled="scale >= 4">
              <el-icon><ZoomIn /></el-icon>
            </el-button>
          </el-button-group>
        </div>
      </div>

      <!-- PDF预览 - 连续滚动模式 -->
      <div v-else-if="fileType === 'pdf'" ref="pdfContainerRef" class="pdf-preview">
        <div class="zoom-controls pdf-zoom-controls">
          <el-button-group>
            <el-button size="small" @click="pdfZoomOut" :disabled="pdfScale <= 0.25">
              <el-icon><ZoomOut /></el-icon>
            </el-button>
            <el-button size="small" @click="resetPdfZoom" style="min-width: 60px;">
              {{ Math.round(pdfScale * 100) }}%
            </el-button>
            <el-button size="small" @click="pdfZoomIn" :disabled="pdfScale >= 4">
              <el-icon><ZoomIn /></el-icon>
            </el-button>
          </el-button-group>
        </div>
        <div v-if="pdfLoading" class="pdf-loading">
          <el-icon class="is-loading" size="32"><Loading /></el-icon>
          <p>PDF加载中...</p>
        </div>
        <div v-for="page in pdfPageCount" :key="page" class="pdf-page-wrapper">
          <canvas :ref="(el) => setCanvasRef(el, page)" class="pdf-canvas"></canvas>
          <div class="pdf-page-number">{{ page }} / {{ pdfPageCount }}</div>
        </div>
      </div>

      <!-- Word、Excel文件提示 -->
      <div v-else-if="fileType === 'document'" class="document-tip">
        <el-icon size="48"><Document /></el-icon>
        <p>当前文件无法在弹窗预览，请下载或新开窗口预览</p>
        <div class="button-group">
          <el-button type="primary" @click="downloadFile">下载文件</el-button>
          <el-button v-if="specificFileExtension === 'pdf'" @click="openInNewWindow">新窗口预览</el-button>
        </div>
      </div>

      <!-- 不支持的文件类型 -->
      <div v-else class="unsupported-preview">
        <el-icon size="48"><Document /></el-icon>
        <p>不支持预览此文件类型</p>
        <el-button type="primary" @click="downloadFile">下载文件</el-button>
      </div>
    </div>
  </el-dialog>
</template>

<script lang="ts" setup name="FilePreview">
import { ref, computed, onMounted, watch, nextTick } from 'vue';
import { getBaseURL } from '/@/utils/baseUrl';
import { Document, Loading, ZoomIn, ZoomOut } from '@element-plus/icons-vue';
import * as pdfjsLib from 'pdfjs-dist';

// 设置PDF.js worker
pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.mjs',
  import.meta.url
).href;

const props = defineProps({
  // 是否显示弹窗
  modelValue: {
    type: Boolean,
    default: false
  },
  // 文件数据或链接
  fileData: {
    type: [Object, String],
    required: true
  },
  // 文件类型（可选，自动检测）
  fileType: {
    type: String,
    default: ''
  },
  // 文件标题
  title: {
    type: String,
    default: '文件预览'
  }
});

const emit = defineEmits(['update:modelValue', 'close']);

// 弹窗状态
const dialogVisible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
});

// 弹窗标题
const dialogTitle = computed(() => props.title || '文件预览');

// 文件类型
const fileExtension = ref('');
const specificFileExtension = ref(''); // 保存具体的文件扩展名
const fileType = computed(() => {
  if (props.fileType) {
    // 如果明确指定了文件类型，直接返回
    if (['image', 'pdf', 'document'].includes(props.fileType)) {
      return props.fileType;
    }
  }

  const extension = fileExtension.value.toLowerCase();
  specificFileExtension.value = extension; // 保存具体的文件扩展名
  const imageTypes = ['png', 'jpg', 'jpeg', 'bmp'];
  const documentTypes = ['doc', 'docx', 'xls', 'xlsx'];

  if (imageTypes.includes(extension)) {
    return 'image';
  } else if (extension === 'pdf') {
    return 'pdf';
  } else if (documentTypes.includes(extension)) {
    return 'document';
  }
  return 'other';
});

// 预览URL
const previewUrl = ref('');

// 图片缩放相关状态
const imageRef = ref<HTMLImageElement | null>(null);
const scale = ref(1);
const offsetX = ref(0);
const offsetY = ref(0);
const isDragging = ref(false);
const dragStartX = ref(0);
const dragStartY = ref(0);

// 图片样式计算属性
const imageStyle = computed(() => ({
  transform: `scale(${scale.value}) translate(${offsetX.value}px, ${offsetY.value}px)`,
  cursor: scale.value > 1 ? (isDragging.value ? 'grabbing' : 'grab') : 'default',
  transition: isDragging.value ? 'none' : 'transform 0.2s ease',
}));

// 缩放控制
const ZOOM_STEP = 0.25;
const MIN_SCALE = 0.25;
const MAX_SCALE = 4;

const zoomIn = () => {
  if (scale.value < MAX_SCALE) {
    scale.value = Math.min(scale.value + ZOOM_STEP, MAX_SCALE);
  }
};

const zoomOut = () => {
  if (scale.value > MIN_SCALE) {
    scale.value = Math.max(scale.value - ZOOM_STEP, MIN_SCALE);
    if (scale.value === 1) {
      offsetX.value = 0;
      offsetY.value = 0;
    }
  }
};

const resetZoom = () => {
  scale.value = 1;
  offsetX.value = 0;
  offsetY.value = 0;
};

// 鼠标滚轮缩放
const handleWheel = (event: WheelEvent) => {
  if (event.deltaY < 0) {
    zoomIn();
  } else {
    zoomOut();
  }
};

// 拖拽平移
const handleMouseDown = (event: MouseEvent) => {
  if (scale.value > 1) {
    isDragging.value = true;
    dragStartX.value = event.clientX - offsetX.value * scale.value;
    dragStartY.value = event.clientY - offsetY.value * scale.value;
  }
};

const handleMouseMove = (event: MouseEvent) => {
  if (isDragging.value) {
    offsetX.value = (event.clientX - dragStartX.value) / scale.value;
    offsetY.value = (event.clientY - dragStartY.value) / scale.value;
  }
};

const handleMouseUp = () => {
  isDragging.value = false;
};

// PDF缩放相关状态
const pdfScale = ref(1);

const pdfZoomIn = () => {
  if (pdfScale.value < MAX_SCALE) {
    pdfScale.value = Math.min(pdfScale.value + ZOOM_STEP, MAX_SCALE);
    renderAllPages();
  }
};

const pdfZoomOut = () => {
  if (pdfScale.value > MIN_SCALE) {
    pdfScale.value = Math.max(pdfScale.value - ZOOM_STEP, MIN_SCALE);
    renderAllPages();
  }
};

const resetPdfZoom = () => {
  pdfScale.value = 1;
  renderAllPages();
};

// 重新渲染所有PDF页面
const renderAllPages = async () => {
  if (!pdfDoc) return;
  for (let i = 1; i <= pdfDoc.numPages; i++) {
    await renderPage(i);
  }
};

// PDF相关状态
const pdfContainerRef = ref<HTMLElement | null>(null);
const pdfLoading = ref(false);
const pdfPageCount = ref(0);
const canvasRefs = ref<Map<number, HTMLCanvasElement>>(new Map());
let pdfDoc: any = null;

// 设置canvas引用
const setCanvasRef = (el: any, pageNum: number) => {
  if (el) {
    canvasRefs.value.set(pageNum, el as HTMLCanvasElement);
  }
};

// 渲染单个PDF页面
const renderPage = async (pageNum: number) => {
  if (!pdfDoc) return;

  const canvas = canvasRefs.value.get(pageNum);
  if (!canvas) return;

  const page = await pdfDoc.getPage(pageNum);
  const ctx = canvas.getContext('2d');

  // 获取容器宽度
  const container = pdfContainerRef.value;
  const containerWidth = container ? container.clientWidth - 40 : 800;

  const viewport = page.getViewport({ scale: 1 });
    const baseScale = containerWidth / viewport.width;
    const finalScale = baseScale * pdfScale.value;
    const scaledViewport = page.getViewport({ scale: finalScale });

  canvas.height = scaledViewport.height;
  canvas.width = scaledViewport.width;

  const renderContext = {
    canvasContext: ctx!,
    viewport: scaledViewport
  };

  await page.render(renderContext).promise;
};

// 加载PDF - 连续滚动模式
const loadPdf = async (url: string) => {
  pdfLoading.value = true;
  pdfPageCount.value = 0;
  pdfDoc = null;
  canvasRefs.value.clear();

  try {
    const loadingTask = pdfjsLib.getDocument(url);
    pdfDoc = await loadingTask.promise;
    pdfPageCount.value = pdfDoc.numPages;

    // 等待DOM更新
    await nextTick();

    // 逐页渲染
    for (let i = 1; i <= pdfDoc.numPages; i++) {
      await renderPage(i);
    }
  } catch (error) {
    console.error('PDF加载失败:', error);
  } finally {
    pdfLoading.value = false;
  }
};

// 处理文件数据
const processFileData = () => {
  if (!props.fileData || !dialogVisible.value) {
    return;
  }

  fileExtension.value = '';
  specificFileExtension.value = '';
  previewUrl.value = '';

  try {
    if (props.fileData instanceof File) {
      // 处理File对象
      const file = props.fileData;
      fileExtension.value = file.name.split('.').pop() || '';
      const url = URL.createObjectURL(file);
      previewUrl.value = url;

      // 如果是PDF，使用PDF.js加载
      if (fileExtension.value.toLowerCase() === 'pdf') {
        loadPdf(url);
      }
    } else if (props.fileData.url) {
      // 处理带url的对象
      const url = props.fileData.url;

      // 提取文件扩展名
      const cleanUrl = (props.fileData.url || '').split('?')[0].split('#')[0];
      const match = cleanUrl.match(/\.([^.\/]+)$/);
      if (match && match[1]) {
        fileExtension.value = match[1];
      }

      // PDF文件使用代理API（优先带签名的 proxy_url），其他文件直接使用原URL
      if (fileExtension.value.toLowerCase() === 'pdf' && props.fileData.id) {
        const proxy: string = props.fileData.proxy_url || `api/system/file/${props.fileData.id}/proxy/`;
        previewUrl.value = /^https?:\/\//.test(proxy) ? proxy : getBaseURL() + proxy.replace(/^\//, '');
        loadPdf(previewUrl.value);
      } else {
        // 图片等其他文件直接使用原URL
        previewUrl.value = url.startsWith('http') ? url : getBaseURL(url);
      }
    }
  } catch (error) {
    console.error('处理文件数据失败:', error);
  }
};

// 下载文件
const downloadFile = () => {
  if (previewUrl.value) {
    const link = document.createElement('a');
    link.href = previewUrl.value;
    link.download = props.fileData?.name || 'download';
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }
};

// 新窗口预览
const openInNewWindow = () => {
  if (previewUrl.value) {
    window.open(previewUrl.value, '_blank');
  }
};

// 处理弹窗关闭
const handleClose = () => {
  // 重置缩放状态
  resetZoom();
  resetPdfZoom();
  // 清理资源
  if (previewUrl.value.startsWith('blob:')) {
    URL.revokeObjectURL(previewUrl.value);
  }
  pdfDoc = null;
  canvasRefs.value.clear();
  emit('close');
};

// 监听文件数据变化
watch([() => props.fileData, dialogVisible], () => {
  processFileData();
   // 文件切换时重置缩放
   resetZoom();
   resetPdfZoom();
 }, { deep: true });

// 组件挂载时处理文件数据
onMounted(() => {
  processFileData();
});
</script>

<style scoped lang="scss">
.preview-container {
  height: 70vh;
  overflow: auto;
  display: flex;
  flex-direction: column;
}

/* 图片预览样式 */
.image-preview {
  display: flex;
  justify-content: center;
  align-items: center;
  height: 100%;
  background: #f5f5f5;
  position: relative;
  overflow: hidden;
}

.image-zoom-wrapper {
  display: flex;
  justify-content: center;
  align-items: center;
  width: 100%;
  height: 100%;
  overflow: hidden;
}

.preview-image {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  user-select: none;
  -webkit-user-drag: none;
}

.preview-image.zoomable {
  max-width: none;
  max-height: none;
}

.zoom-controls {
  position: absolute;
  bottom: 20px;
  left: 50%;
  transform: translateX(-50%);
  background: rgba(255, 255, 255, 0.9);
  border-radius: 8px;
  padding: 4px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.15);
}

/* PDF预览样式 - 连续滚动 */
.pdf-preview {
  min-height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  background: #e0e0e0;
  padding: 20px;
  gap: 16px;
  position: relative;
}

.pdf-zoom-controls {
  position: sticky;
  top: 0;
  z-index: 10;
  background: rgba(255, 255, 255, 0.9);
  border-radius: 8px;
  padding: 4px;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.15);
}

.pdf-loading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  color: #666;
  padding: 40px;
}

.pdf-page-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}

.pdf-canvas {
  max-width: 100%;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.15);
  background: white;
}

.pdf-page-number {
  font-size: 12px;
  color: #666;
  background: rgba(255, 255, 255, 0.8);
  padding: 4px 12px;
  border-radius: 12px;
}

/* 文档提示样式 */
.document-tip {
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  height: 100%;
  color: #666;
  gap: 20px;
}

.button-group {
  display: flex;
  gap: 10px;
}

/* 不支持的文件类型样式 */
.unsupported-preview {
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  height: 100%;
  color: #666;
  gap: 20px;
}
</style>
