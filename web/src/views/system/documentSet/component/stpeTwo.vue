<template>
  
  <div class="loading-container" ref="containerRef">
        <upload v-if="!isDetail" ref="uploadRef" api="api/crud_demo/"
                @filesChange="onFilesChange"
                @uploadComplete="onUploadComplete"
                @uploadError="onUploadError"
                @selectionChange="onSelectionChange"
                :isError="isError"
                class="upload-area" style="text-align: center; width: 80%;position: relative; align-items: center;margin-left: 10%;"/>
    <div v-if="!isDetail && !loading" style="text-align: center; margin-top: 20px;">
      <el-button type="primary" size="large" @click="submitAndParse"
                 :disabled="(!hasSelectedFiles && selectedFiles.length === 0) || isUploading">
        {{ isUploading ? '正在上传...' : '提交上传并解析' }}
      </el-button>
    </div>
    
  
    <!-- PDF 转换进度（MinerU 解析阶段） -->
    <div v-if="loading && !isDetail && isConvertingPdf" class="progress-item">
      <div class="progress-header">
        <span class="progress-title">PDF 文档解析</span>
        <div class="progress-info">
          <span class="progress-percentage">{{ pdfConvertPercentage }}%</span>
        </div>
      </div>
      <div style="position: relative;">
        <div class="progress-ticks">
          <span
            v-for="tick in 100"
            :key="tick"
            class="progress-tick"
            :style="{ left: `${(tick - 1) * 1}%` }"
          ></span>
        </div>
        <div class="progress-bar-container">
          <div
            class="progress-bar"
            :style="{ width: `${pdfConvertPercentage}%` }"
          >
          </div>
        </div>
      </div>
      <div class="pdf-convert-tip">
        <el-icon class="is-loading"><Loading /></el-icon>
        <span>{{ pdfConvertProgress?.message || '正在解析 PDF，请稍候...' }}</span>
      </div>
      <div class="pdf-convert-warning">
        <el-icon><Warning /></el-icon>
        <span>PDF 文档需要逐页识别转换，耗时较长（约 2-5 分钟），请勿关闭页面</span>
      </div>
    </div>

    <!-- 业务类型自动识别结果 -->
    <el-alert
      v-if="bidKindLabel && !isDetail"
      class="bid-kind-alert"
      type="info"
      :closable="false"
      show-icon
      :title="`系统已根据招标文件自动识别业务类型：${bidKindLabel}`"
    />

    <div v-if="loading&&!isDetail && !isConvertingPdf">
      <div  class="progress-item" v-for="(item, index) in progressItems" :key="index">
        <div class="progress-header">
          <span class="progress-title">{{ item.title }}</span>
          <div class="progress-info">
            <span class="progress-percentage">{{ item.percentage }}%</span>
            <el-button
              v-if="!isError && !item.failed"
              class="progress-btn"
              :disabled="item.percentage < 100"
              type="primary"
              @click="handleView(index)"
              text
            >
              查看
            </el-button>
             <div  class="progress-btn" v-else-if="item.failed" style="color:red;top:17px;right:-30px">解析失败</div>
             <div  class="progress-btn" v-else style="color:red;top:17px;right:-30px">文件上传失败</div>
          </div>
        </div>
        <div style="position: relative;">
        <div class="progress-ticks">
            <span
              v-for="tick in 100"
              :key="tick"
              class="progress-tick"
              :style="{ left: `${(tick - 1) * 1}%` }"
            ></span>
          </div>
        <div class="progress-bar-container">
          <div
            class="progress-bar"
            :style="{ width: `${item.percentage}%` }"
            :class="{ completed: item.percentage === 100, failed: item.failed }"
          >

      </div>
      </div>
        </div>
      </div>
    </div>
    <div v-if="isDetail" style="position: relative;margin-top: 20px;">
    <el-tabs
      v-model="activeName"
      type="card"
      class="demo-tabs"
    >
      <el-tab-pane  :key="idx"  v-for="(item,idx) in fxDetail" :label="item['title']" :name="idx"/>
    </el-tabs>
      <EditorContent v-if="editor" :editor="editor" class="editor-wrapper" style="height: calc(100vh - 245px); width:100%;"/>
    </div>
    <div style="position: fixed;bottom: 10px; left: 50%;">
      <el-button type="primary" 	@click="step(0)"  :disabled="validateup">上一步</el-button>
      <el-button type="primary" 	@click="step(2)" :disabled="validate">下一步</el-button>
  </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted, defineAsyncComponent,nextTick } from 'vue';
import { SSEFetchService  } from '/@/utils/sseService';
import { getBaseURL } from '/@/utils/baseUrl';
import { ElLoading,ElMessage,ElMessageBox } from 'element-plus'
import { Loading, Warning } from '@element-plus/icons-vue'
import * as fileApi from '../api';
import { documentInfo } from '/@/stores/documentSetInfo'
const documentInfoStore = documentInfo()
const upload = defineAsyncComponent(() => import('/@/components/upload/index.vue'));
import { useRoute } from 'vue-router'
import { Editor, EditorContent } from '@tiptap/vue-3';
import { tiptapEditorCore } from '/@/components/tiptap/editorExtensions';
import MarkdownIt from 'markdown-it';

const route = useRoute()
const emit = defineEmits(['nextStep']);
defineProps({
	taskId: {
		type: Number,
		default: null
	}
})

const isError = ref(false)
// upload 组件引用，用于手动触发上传
const uploadRef = ref<any>(null)
// 已选中的文件列表（已上传成功的）
interface SelectedFile { id: number; name: string; size?: number }
const selectedFiles = ref<SelectedFile[]>([])
// 是否正在上传文件到服务器
const isUploading = ref(false)
// 是否有文件被选中（含未上传的，用于启用提交按钮）
const hasSelectedFiles = ref(false)

// 定义进度项接口
interface ProgressItem {
  name?: string;
  title: string;
  percentage: number;
  completed: boolean;
  status?: string;
  error?: string;
  failed?: boolean;
}
// const fxlist = fxDetail
const activeName = ref(0)
const validateup = ref(false)
const validate = ref(true)

//点击查看滚动到定义目标区域的ref（类型为HTMLDivElement或undefined）
// 1. 滚动容器的引用
const containerRef = ref<HTMLDivElement | undefined>(undefined);
// 2. 目标区域的引用

// 切换 tab：把编辑器当前内容缓存到旧 tab 下标，再加载新 tab 内容。
// 用 watch 而非 el-tabs 的 tab-click：v-model 先于 tab-click 更新，
// 在点击回调里保存会把旧内容存到新 tab 下标下。
watch(activeName, (newIdx, oldIdx) => {
  if (editor.value && dirtyTabs.has(oldIdx)) {
    editedHtml.set(oldIdx, editor.value.getHTML());
    dirtyTabs.delete(oldIdx);
  }
  updateEditorContent();
});

// markdown-it 与 prosemirror/mdToJson.ts 同配置：解析结果为纯 markdown 文本
const mdRenderer = new MarkdownIt({
  html: false, // 禁止原始 HTML（安全 + 一致性）
  breaks: true, // 单换行转 <br>：投标文件格式等解析结果为单换行纯文本目录，不转会被并成一段
  linkify: true, // 自动识别链接
  typographer: false, // 禁用智能引号（中文场景不需要）
});
const mdToHtml = (text: string): string => (text ? mdRenderer.render(text) : '');

// 每个 tab 用户编辑后的 HTML 缓存（key 为 tab 下标），切回时优先使用，避免编辑内容丢失。
// 只缓存真正编辑过的 tab：onUpdate 仅在用户输入时触发（setContent(x, false) 不触发），
// 避免把未编辑的空视图缓存住、掩盖稍后到达的解析结果
const editedHtml = new Map<number, string>();
const dirtyTabs = new Set<number>();

// 设置编辑器内容（内容相同则跳过，避免重置光标）
const setEditorContent = (html: string) => {
  if (!editor.value || html === editor.value.getHTML()) return;
  editor.value.commands.setContent(html, false);
};

// 更新编辑器内容：优先用已编辑缓存，否则把解析结果 markdown 转为 HTML 渲染
const updateEditorContent = () => {
  if (!editor.value || fxDetail.value.length === 0) return;
  const idx = activeName.value;
  const item = fxDetail.value[idx];
  if (!item) return;
  setEditorContent(editedHtml.has(idx) ? (editedHtml.get(idx) as string) : mdToHtml(item.result));
};
// 初始化进度数据
let progressItems = ref<ProgressItem[]>([]);
const ticksContainer = ref(null)
const insertElement = () => {
    const tickCount = 50; // 刻度数量
  // 确保容器已存在
  if (ticksContainer.value) {
    // 创建新元素
    const newElement = document.createElement('div')
    newElement.className = 'progress-tick'
      for (let i = 0; i < tickCount; i++) {
            const tick = document.createElement('div');
            tick.classList.add('progress-tick');
            // 均匀分布刻度
            tick.style.left = `${(i / tickCount) * 100}%`;
            ticksContainer.value.appendChild(newElement);
        }
  }
}
const max = ref(95)

// PDF 转换进度百分比（基于已解析页数 / 总页数）
const pdfConvertPercentage = computed(() => {
  const p = pdfConvertProgress.value
  if (!p) return 0
  // 全部完成
  if (p.event_type === 'pdf_convert_done') return 100
  // 批次完成事件不带批内页数字段，退回用整体页码范围估算
  if (p.event_type === 'pdf_convert_batch_done' && p.total_pages && p.page_end) {
    return Math.min(Math.round((p.page_end / p.total_pages) * 100), 99)
  }
  // 多批次：按批次进度加权
  if (p.total_batches && p.total_batches > 1 && p.batch_index) {
    const batchBase = ((p.batch_index - 1) / p.total_batches) * 100
    let batchPercent = 0
    if (p.total_pages_in_batch && p.extracted_pages !== undefined) {
      batchPercent = (p.extracted_pages / p.total_pages_in_batch) * (100 / p.total_batches)
    }
    return Math.min(Math.round(batchBase + batchPercent), 99)
  }
  // 单批次
  if (p.total_pages_in_batch && p.extracted_pages !== undefined && p.total_pages_in_batch > 0) {
    return Math.min(Math.round((p.extracted_pages / p.total_pages_in_batch) * 100), 99)
  }
  // 刚开始，尚无进度细节
  if (p.event_type === 'pdf_convert_start') return 5
  return 0
})

// 模拟长连接更新进度的函数
const simulateProgressUpdate = () => {
  // 找到未完成的进度项
  const incompleteItems = progressItems.value.filter(item => !item.completed);

  if (incompleteItems.length === 0) return;

  // 随机选择一个未完成项更新进度
  const randomIndex = Math.floor(Math.random() * incompleteItems.length);
  const itemToUpdate = incompleteItems[randomIndex];

  // 随机增加1-5%的进度
  const increment = Math.floor(Math.random() * 5) + 1;
  const newPercentage = Math.min(itemToUpdate.percentage + increment, max.value);
  insertElement()
  // 更新进度
  progressItems.value = progressItems.value.map(item => {
    if (item.title === itemToUpdate.title) {
      return {
        ...item,
        percentage: newPercentage,
        completed: newPercentage === 100
      };
    }
    return item;
  });
};
const isDetail = ref(false)
// 查看详情处理函数
const handleView = (index: number) => {
  const item = progressItems.value[index];
  const detailIndex = fxDetail.value.findIndex((detail: any) => {
    return detail.name === item?.name || detail.title === item?.title;
  });
  if (detailIndex < 0) {
    ElMessage({
      type: 'warning',
      message: '解析结果正在同步，请稍后再试',
    });
    return;
  }
  activeName.value = detailIndex
  isDetail.value = true
  nextTick(() => {
    updateEditorContent();
  });
};
let load
const loading = ref(false)

// PDF 转换进度（MinerU 解析阶段）
interface PdfConvertProgress {
  event_type: string
  total_pages?: number
  total_batches?: number
  batch_index?: number
  page_start?: number
  page_end?: number
  extracted_pages?: number
  total_pages_in_batch?: number
  message?: string
}
const pdfConvertProgress = ref<PdfConvertProgress | null>(null)
const isConvertingPdf = ref(false)
// 业务类型自动识别结果（来自 SSE bid_kind 事件）
const bidKindLabel = ref('')

const getSseEventName = (data: string) => {
  const match = data.match(/event:\s*([^\n\r]+)/);
  return match ? match[1].trim() : 'message';
};

const getSsePayload = (data: string) => {
  const jsonText = trimBeforeBracket(data);
  return JSON.parse(jsonText);
};

const normalizeProgressItems = (items: any[] = []) => {
  return items.map((item: any) => ({
    name: item.name,
    title: item.title,
    percentage: Number(item.percentage || 0),
    completed: item.status === 'completed',
    status: item.status || 'pending',
    error: item.error || '',
  }));
};

const syncAnalysisResults = (payload: any) => {
  if (Array.isArray(payload?.results)) {
    fxDetail.value = payload.results;
  }
};

// PDF 转换进度处理（MinerU 解析阶段）
const applyPdfConvertProgress = (payload: any) => {
  const { event_type, ...rest } = payload;
  pdfConvertProgress.value = { event_type, ...rest };

  if (event_type === 'pdf_convert_start') {
    // 开始 PDF 转换：关闭 loading，显示进度区域
    if (load) {
      load.close();
    }
    isConvertingPdf.value = true;
    loading.value = true;
    validateup.value = true;
  } else if (event_type === 'pdf_convert_done') {
    // PDF 转换完成：清除进度，后续进入 question_start 阶段
    isConvertingPdf.value = false;
    pdfConvertProgress.value = null;
  }
};

const applyQuestionStart = (payload: any) => {
  const items = Array.isArray(payload?.items) ? payload.items : Array.isArray(payload) ? payload : [];
  progressItems.value = normalizeProgressItems(items);
  syncAnalysisResults(payload);
};

const applyQuestionProgress = (payload: any) => {
  // 处理新的进度格式：{ completed, total, percentage, current, result }
  if (payload?.completed !== undefined && payload?.total !== undefined) {
    const { completed, total, percentage, current, result } = payload;
    // 更新进度显示
    if (progressItems.value.length > 0) {
      progressItems.value = progressItems.value.map((item, index) => {
        // 失败项不参与批量完成标记：后端把出错项也计入 completed，
        // 若按 index<completed 标记会把失败项刷成 100% 已完成
        if (item.failed) {
          return item;
        }
        if (index < completed) {
          return { ...item, percentage: 100, completed: true };
        }
        return item;
      });
    }

    // 实时更新fxDetail
    if (result && result.name) {
      // 创建新数组触发响应式更新
      const newFxDetail = [...fxDetail.value];
      const existingIndex = newFxDetail.findIndex((item: any) => item.name === result.name);
      if (existingIndex >= 0) {
        newFxDetail[existingIndex] = result;
      } else {
        newFxDetail.push(result);
      }
      fxDetail.value = newFxDetail;
    }
  } else {
    // 兼容旧格式
    const items = Array.isArray(payload?.items) ? payload.items : [];
    if (items.length > 0) {
      progressItems.value = normalizeProgressItems(items);
    }
  }
};

// 单个解析项失败（后端会话中断重试耗尽 / 目录类空结果闸门，SSE 事件 question_error）
const applyQuestionError = (payload: any) => {
  if (load) {
    load.close();
  }
  const err = payload?.error || {};
  // 后端把出错项也计入 completed，不能按 index<completed 批量标记，
  // 必须按错误事件里的 name/title 精确匹配定位失败项
  progressItems.value = progressItems.value.map((item) => {
    const hit = (err.name && item.name === err.name) || (err.title && item.title === err.title);
    return hit ? { ...item, failed: true, completed: false, error: err.message || '解析失败' } : item;
  });
  ElMessage({
    type: 'error',
    duration: 6000,
    message: err.message || `「${err.title || '解析项'}」解析失败，请重新解析招标文件`,
  });
};

// 文件选择变化回调：更新已选文件列表
const onFilesChange = function(files: SelectedFile[]) {
  selectedFiles.value = files
}
// 文件选中状态变化（含未上传的文件）：用于启用提交按钮
const onSelectionChange = function(count: number) {
  hasSelectedFiles.value = count > 0
}
// 全部文件上传完成回调：触发 SSE 解析
const onUploadComplete = function(files: SelectedFile[]) {
  isUploading.value = false
  if (!files || files.length === 0) {
    ElMessage({ type: 'error', message: '没有文件上传成功，请重试' })
    return
  }
  // 复位错误状态
  isError.value = false
  // 显示 loading
  load = ElLoading.service({
    lock: false,
    target:'.loading-container',
    text: '正在检查招标文件，请勿离开当前页面',
    background: '#ffffff00',
  })
  validateup.value = true
  // 用所有已上传文件 id 拼接为逗号分隔字符串传给后端
  const fileIdsStr = files.map(f => f.id).join(',')
  sseConnt(fileIdsStr)
}
// 上传出错回调
const onUploadError = function(failedFiles: string[]) {
  isUploading.value = false
  isError.value = true
  ElMessage({
    type: 'error',
    message: `以下文件上传失败: ${failedFiles.join(', ')}，请移除后重新选择`,
  })
}
// 点击"提交上传并解析"按钮
const submitAndParse = function() {
  if (!uploadRef.value) {
    ElMessage({ type: 'error', message: '上传组件未就绪' })
    return
  }
  isUploading.value = true
  // 触发 el-upload 上传所有已选文件（已成功的不会重复上传）
  uploadRef.value.submit()
}
const sseConnt = function(fileIds: string){
  const sseFetchService = new SSEFetchService()

  // 监听错误事件：解析接口返回非 SSE 错误（如"暂不支持当前文件类型"）或网络异常时，
  // 必须置 isError 以解除上传组件禁用，否则 disabled 卡在 true 导致再次上传无反应
  sseFetchService.on('error', (error) => {
    console.error('SSE连接错误:', error);
    // 关闭loading
    if (load) {
      load.close();
    }
    // 断流/网络异常时完整复位解析态，避免进度条冻结在页面上永久“加载中”
    loading.value = false;
    isConvertingPdf.value = false;
    pdfConvertProgress.value = null;
    isUploading.value = false;
    isError.value = true
    validateup.value = false
    sseFetchService.close();
    ElMessage({
      type: 'error',
      message: error?.message || '接口调用失败，请重新上传文件',
    })
  });

  sseFetchService.connect(getBaseURL() + `api/analybid/?file_ids=${fileIds}&task_id=${documentInfoStore.task_id}`, {})
  // 监听数据消息事件
  sseFetchService.on('message', (event) => {
    try {
      const eventName = getSseEventName(event.data);
      const payload = getSsePayload(event.data);
      switch (eventName) {
        case 'start':
        case 'preprocess':
          if (load) {
            load.close();
          }
          loading.value = true;
          validateup.value = true;
          return;
        case 'question_start':
          if (load) {
            load.close();
          }
          loading.value = true;
          validateup.value = true;
          // 兜底：已进入问答阶段说明 PDF 转换必已结束，
          // 防止 pdf_convert_done 丢失时页面一直卡在解析进度
          isConvertingPdf.value = false;
          pdfConvertProgress.value = null;
          applyQuestionStart(payload);
          return;
        case 'question_progress':
          applyQuestionProgress(payload);
          return;
        case 'question_error':
          // 单个解析项失败：标记该项为失败态并提示，页面继续等待其余项
          applyQuestionError(payload);
          return;
        case 'bid_kind':
          // 后端解析阶段自动识别的业务类型（规则/LLM）
          if (payload?.label) {
            bidKindLabel.value = payload.label;
          }
          return;
        case 'complete':
          // 兜底：收尾时退出 PDF 转换进度显示
          isConvertingPdf.value = false;
          pdfConvertProgress.value = null;
          applyQuestionProgress(payload);
          validateup.value = false;
          validate.value = false;
          sseFetchService.close();
          return;
        case 'pdf_convert':
          // PDF 转换进度（MinerU 解析阶段）
          applyPdfConvertProgress(payload);
          return;
        case 'error':
          if (load) {
            load.close();
          }
          loading.value = false;
          validateup.value = false;
          isError.value = true;
          isConvertingPdf.value = false;
          pdfConvertProgress.value = null;
          ElMessageBox.confirm(
            payload.message || payload.error || '文件解析失败，请重新上传',
            '解析失败',
            {
              confirmButtonText: '确定',
              cancelButtonText: '取消',
              type: 'error',
            }
          ).then(() => {
            sseFetchService.close();
          });
          return;
      }
    } catch {
      // Fall back to the legacy SSE parser below.
    }
    if(event.data.includes('event: start')){
       if (load) {
            load.close();
          }
        loading.value = true
        validateup.value = true
        progressInter = setInterval(simulateProgressUpdate, 2000);
    }
    if(event.data.includes('event: error')){
         if (load) {
      load.close();
    }
    // ElMessage({
    //   type: 'error',
    //   message: '接口调用失败，请重新上传文件',
    // })
     ElMessageBox.confirm(
    '文件解析失败，请重新上传？',
    '解析失败',
    {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: 'error',
    }
  )
    .then(() => {
      isError.value = true
      isUploading.value = false
       sseFetchService.close()
    })

    }
    if(!event.data.includes('event: start')&&!event.data.includes('event: complete')&&!event.data.includes('event: error')){
      try {
        // 检查是否包含code为400的错误

        const str = trimBeforeBracket(event.data)
        const res = JSON.parse(str)

        // 确保res是数组
        const dataArray = Array.isArray(res) ? res : [res];
        if(progressItems.value.length === 0){
          // 首次接收到数据时，为每个item添加随机小于20的percentage属性
          dataArray.forEach(item => {
            if (item && item.title) { // 确保item有必要的属性
              // 随机生成1-19之间的数作为初始进度
              const randomPercentage = Math.floor(Math.random() * 19) + 1;
              progressItems.value.push({...item, percentage: randomPercentage, completed: false});
            }
          });

          // 启动进度自增定时器
          // if (!progressInter && progressItems.value.length > 0) {
          //   load.close()

          // }
        }
      } catch {
        // 可选：可以尝试部分解析或其他恢复策略
      }
    }else if (event.data.includes('event: complete')) {

            if(progressInter){
              clearTimeout(progressInter as NodeJS.Timeout);
              progressInter = null;
            }
            // 清除现有的进度定时器
            if (progressInterval) {
              clearTimeout(progressInterval as NodeJS.Timeout);
              progressInterval = null;
            }
            const str = trimBeforeBracket(event.data)
            const res = JSON.parse(str)
            max.value = 100
            // 启动加速进度的定时器
          //  progressInterval = setInterval(simulateProgressUpdate, 300); // 加速定时器，每300ms更新一次
          progressItems.value.forEach(item=>{
            item.percentage = 100
            item.completed = true
          })

             fxDetail.value = res.results
             validateup.value = false
             validate.value = false
            sseFetchService.close()
        }
  });
}
const sseConnt1 = function(){
  fileApi.GetOTwoData(route.query.id).then((res) => {
    if(res.code==2000){
      load.close()
      if(res.data.length>0){
        fxDetail.value = res.data
        validate.value = false
        validateup.value = false
        isDetail.value = true
      } else {
       isDetail.value = false
      }
      
    } else {
       ElMessage({
              type: 'error',
              message: res.msg,
            })
    }
  
  }).catch(error => {
    ElMessage({
              type: 'error',
              message: error,
            })
  })
}
 const fxDetail = ref([]) 
 const  trimBeforeBracket = (str) => {
  // 匹配第一个 [ 或 { 及其后面的所有字符
  const match = str.match(/([\[{].*)/);
  // 如果匹配到则返回匹配结果，否则返回原字符串
  return match ? match[1] : str;
}

let progressInterval: NodeJS.Timeout | null = null;
let progressInter: NodeJS.Timeout | null = null;
// 初始化编辑器函数（tiptap，无工具栏，纯正文编辑；扩展集与正文编辑器共用）
const initEditor = () => {
  if (editor.value) return;

  editor.value = new Editor({
    extensions: [...tiptapEditorCore()],
    content: '',
    editable: true,
    // 标记当前 tab 已被用户编辑（setContent(x, false) 不会触发此回调）
    onUpdate: () => {
      dirtyTabs.add(activeName.value);
    },
  });
  // 编辑器就绪后更新内容
  updateEditorContent();
};

onMounted(()=>{
 if(route.query.id){
  load = ElLoading.service({
    lock: false,
    target:'.loading-container',
    text: '正在检查招标文件，请勿离开当前页面',
    background: 'rgba(0, 0, 0, 0.7)',
  })
  documentInfoStore.task_id = route.query.id
  sseConnt1(route.query.id)
 }
 
 // 当isDetail变为true时初始化编辑器
 watch(isDetail, (v) => {
   if (v && !editor.value) {
     nextTick(() => {
       initEditor();
     });
   }
 });

})
  // 添加组件卸载时的清理逻辑
  onUnmounted(() => {
    // 清除进度自增定时器
    if (progressInterval) {
      clearInterval(progressInterval);
      progressInterval = null;
    }
    if(progressInter){
      clearInterval(progressInter);
      progressInter = null;
    }
    // 销毁 tiptap 编辑器
    if (editor.value) {
      editor.value.destroy();
      editor.value = null;
    }
  });

const step = function(id:number){
   emit('nextStep',id)
}
const editor = ref<Editor | null>(null);

</script>

<style scoped lang="scss">
/* ── tiptap 编辑器（与 stpeFourMenu 正文编辑器同款"纸张"观感，无工具栏） ── */
.editor-wrapper {
  position: relative;
  width: 100%;
  height: 100%;
  padding: 24px 0;
  overflow: auto;
  background: #e8eaed;
}
.editor-wrapper :deep(.tiptap) {
  outline: none;
  width: min(var(--sheet-w, 1000px), 100%);
  margin: 0 auto;
  min-height: 70vh;
  padding: 48px 72px;
  box-sizing: border-box;
  background: #fff;
  box-shadow: 0 2px 12px rgba(0, 0, 0, 0.12);
  font-family: '宋体', SimSun, 'Songti SC', serif;
  font-size: 16px;
  line-height: 2.0;
  color: #000;
}
.editor-wrapper :deep(.tiptap) p { margin: 0 0 0.4em; }
.editor-wrapper :deep(.tiptap) :where(h1, h2, h3, h4, h5, h6) { margin: 0.8em 0 0.4em; }
.editor-wrapper :deep(.tiptap) h1 { font-size: 22px; font-weight: bold; }
.editor-wrapper :deep(.tiptap) h2 { font-size: 18px; font-weight: bold; }
.editor-wrapper :deep(.tiptap) h3 { font-size: 16px; font-weight: bold; }
.editor-wrapper :deep(.tiptap) h4, .editor-wrapper :deep(.tiptap) h5, .editor-wrapper :deep(.tiptap) h6 { font-size: 14px; font-weight: bold; }
.editor-wrapper :deep(.tiptap) ul, .editor-wrapper :deep(.tiptap) ol { padding-left: 1.6em; }
.editor-wrapper :deep(.tiptap) table { border-collapse: collapse; width: 100%; }
.editor-wrapper :deep(.tiptap) th, .editor-wrapper :deep(.tiptap) td { border: 1px solid #333; padding: 4px 8px; }
.editor-wrapper :deep(.tiptap) th { background: #f0f0f0; }
.editor-wrapper :deep(.tiptap) img { max-width: 100%; height: auto; }
.editor-wrapper :deep(.tiptap) a { color: #1890ff; }
.editor-wrapper :deep(.tiptap) ::selection { background: #d8e8fe; }

:deep(.el-loading-mask){
  position: fixed;
}
.loading-container {
  height: calc(100vh - 260px); /* 基于视口高度减去顶部导航栏高度 */
  // overflow-y: auto; /* 只在垂直方向内容超出时显示滚动条 */
  // overflow-x: hidden; /* 隐藏水平滚动条 */
  width: 100%;
  margin: 20px auto;
  padding: 20px;
  background-color: #fff;
  border-radius: 8px;
  /* box-shadow: 0 2px 10px rgba(0, 0, 0, 0.1); */
}

.progress-item {
  width: 80%;
  margin-left:10%;
  position: relative;
  padding-right: 60px;
  margin-bottom: 10px;
}

.bid-kind-alert {
  width: 80%;
  margin: 0 10% 12px;
}

.pdf-convert-tip {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 10px;
  font-size: 13px;
  color: #333;
}

.pdf-convert-warning {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
  font-size: 12px;
  color: #e6a23c;
  background: #fdf6ec;
  padding: 6px 10px;
  border-radius: 4px;
}

.progress-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 5px;
  z-index: 3;
}
.progress-btn{
    position: absolute;
    right: 0;
    top: 12px;
}
.progress-title {
  font-size: 12px;
  color: #333;
}

.progress-info {
  display: flex;
  align-items: center;
  gap: 12px;
}

.progress-percentage {
  font-size: 12px;
  font-weight: 500;
  color: #666;
}


.view-button:enabled:hover {
  background-color: #4285f4;
  color: white;
}

.view-button:disabled {
  color: #ccc;
  border-color: #ccc;
  cursor: not-allowed;
}

.progress-bar-container {
  height: 12px;
  width: 100%;
  background-color: #f0f0f0;
  /* border-radius: 4px; */
  overflow: hidden;
  position: relative;
}

/* 刻度容器 */
.progress-ticks {
  position: absolute;
  top: 0;
  left: 0;
  height: 100%;
  width: 100%;
  pointer-events: none;
}

/* 单个刻度 */
.progress-tick {
  position: absolute;
  top: 0;
  width: 2px;
  height: 12px;
  background: #FFFFFF;
  opacity: 0.7;
  z-index: 1;
}

.progress-bar {
  height: 100%;
  background: linear-gradient(90deg, rgb(135, 195, 240) 0%, #4285f4 100%);
  transition: width 0.5s ease-in-out;
}
/* 解析失败项：红色进度条（配合右侧红色"解析失败"标记） */
.progress-bar.failed {
  background: linear-gradient(90deg, rgb(245, 155, 155) 0%, #f56c6c 100%);
}
:deep(.el-radio-button){
  margin-bottom: 15px;
}
:deep(.html-container) {
   color: #333;
}
.html-container {
  :deep(table){
    color: #333;
  }
  :deep(td){
    padding: 0 10px;
  }
}

/* 让el-tab-pane居中显示 */
:deep(.demo-tabs .el-tabs__header) {
  display: flex;
  justify-content: center;
}

:deep(.demo-tabs .el-tabs__nav-wrap) {
  display: flex;
  justify-content: center;
}

:deep(.demo-tabs .el-tabs__nav) {
  display: flex;
  justify-content: center;
  float: none;
}
</style>
